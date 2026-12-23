"""Navegador de cards (spec 089, T041/T042): busca no estilo do Anki e ações em massa com Desfazer.

A busca vira um filtro SQL montado só com trechos fixos deste arquivo; tudo que a pessoa digitou vai
como parâmetro (``%s``), então nunca é interpretado como comando.

Cada ação em massa fotografa as notas e os cards antes e depois e grava só a diferença em
``anki_note_revisions`` (``reason`` = ``bulk_<ação>``). O Desfazer só age se tudo ainda está como a ação
deixou. Nada é apagado de verdade (``delete`` só marca ``deleted_at``), o histórico de revisões nunca é tocado e um
card que a pessoa apagou antes nunca volta.

Usage:
    >>> from agents.kurisu.cards import browser
    >>> browser.search("deck:Kaishi* prop:lapses>=3 -is:suspended")  # doctest: +SKIP
    >>> browser.bulk("suspend", card_ids=[1, 2], approved=True)  # doctest: +SKIP
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any, Mapping

import psycopg2
import psycopg2.extras
from psycopg2 import sql

from agents.kurisu.cards import filtered, occlusion, structure_undo, templates, tools
from agents.kurisu.cards import scheduler as sch

# Tetos que protegem o servidor de uma busca ou seleção absurda.
MAX_QUERY_CHARS = 1000
MAX_TOKENS = 100
MAX_DEPTH = 20
MAX_SELECTION = 50_000
MAX_DUPLICATE_GROUPS = 200
# Tamanho máximo do texto das colunas Frente e Verso (é uma linha de tabela, não o card inteiro).
MAX_SIDE_CHARS = 300

# ── busca: texto → pedaços ───────────────────────────────────────────────────────────────────────────────────


def _tokenize(query: str) -> list[tuple[str, str, bool]]:
    """Quebrar a busca em ``(tipo, texto, veio_entre_aspas)``; tipo é ``word``, ``(``, ``)`` ou ``-``."""
    tokens: list[tuple[str, str, bool]] = []
    word, quoted, inside = "", False, False
    index = 0

    def flush() -> None:
        nonlocal word, quoted
        if word or quoted:
            tokens.append(("word", word, quoted))
        word, quoted = "", False

    while index < len(query):
        char = query[index]
        if char == "\\" and index + 1 < len(query):
            following = query[index + 1]
            # Aspas e parênteses viram texto comum; os outros escapes seguem para quem monta o padrão.
            word += following if following in '"()' else char + following
            index += 2
            continue
        if char == '"':
            inside, quoted = not inside, True
        elif inside:
            word += char
        elif char.isspace():
            flush()
        elif char in "()":
            flush()
            tokens.append((char, char, False))
        elif char == "-" and not word and not quoted:
            tokens.append(("-", "-", False))
        else:
            word += char
        index += 1
    if inside:
        raise ValueError("Faltou fechar as aspas.")
    flush()
    return tokens


def _like(text: str) -> str:
    """Padrão do ``LIKE`` a partir do texto: ``*`` e ``_`` são coringas (como no Anki); ``\\`` os anula."""
    out, index = "", 0
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            index += 1
            char = text[index]
            out += "\\" + char if char in "%_\\" else char
        elif char == "*":
            out += "%"
        elif char in "%\\":
            out += "\\" + char
        else:
            out += char
        index += 1
    return out


def literal(text: str) -> str:
    """Escapar um texto para a busca: coringas e aspas valem como texto comum.

    Args:
        text: Nome de baralho, etiqueta, tipo de nota...

    Returns:
        O texto pronto para ir entre aspas depois de ``deck:``, ``tag:``, ``note:`` ou ``card:``.

    Example:
        >>> literal('a_b*')
        'a\\\\_b\\\\*'
    """
    for char in ("\\", '"', "*", "_"):
        text = text.replace(char, "\\" + char)
    return text


def _term_for(key: str, name: str) -> str:
    """Termo de busca que acha exatamente ``name`` (ex.: ``tag:"JLPT::N5"``)."""
    # ``tag:none`` e ``card:2`` têm sentido próprio; a barra faz a palavra valer só como nome.
    special = name.lower() == "none" or (name.isascii() and name.isdigit())
    return f'{key}:"{chr(92) if special else ""}{literal(name)}"'


# ── busca: pedaços → SQL (só constantes; valores sempre em parâmetros) ───────────────────────────────────────

_OPERATORS = {"<=": sql.SQL("<="), ">=": sql.SQL(">="), "!=": sql.SQL("<>"),
              "=": sql.SQL("="), "<": sql.SQL("<"), ">": sql.SQL(">")}
_PROP_RE = re.compile(r"(ivl|d|s|r|lapses|reps)(<=|>=|!=|=|<|>)(\d{1,9}(?:\.\d{1,9})?)")
# Tipo do card mesmo quando ele está suspenso ou enterrado (a fila de origem fica em ``prev_queue``).
_KIND = ("(CASE WHEN c.queue IN ('suspended', 'user_buried', 'sched_buried')"
         " THEN regexp_replace(COALESCE(c.prev_queue, 'new'), '^.*:', '') ELSE c.queue END)")
_STATES = {
    "new": _KIND + " = 'new'",
    "learn": _KIND + " IN ('learn', 'day_learn')",
    "review": _KIND + " = 'review'",
    "suspended": "c.queue = 'suspended'",
    "buried": "c.queue IN ('user_buried', 'sched_buried')",
}
# Chance de lembrar agora (FSRS-6): o peso 21 do preset do baralho de origem define a curva.
_RETRIEVABILITY = (
    "(SELECT CASE WHEN c.stability > 0 AND c.last_review_at IS NOT NULL THEN"
    " power(1 + (power(0.9::float8, -1.0::float8 / p.fsrs_weights[21]) - 1)"
    " * GREATEST(EXTRACT(EPOCH FROM (%s::timestamptz - c.last_review_at))::float8 / 86400, 0) / c.stability,"
    " -p.fsrs_weights[21]) END FROM anki_decks pd JOIN anki_deck_presets p ON p.id = pd.preset_id"
    " WHERE pd.id = COALESCE(c.orig_deck_id, c.deck_id))")
_PROPERTIES = {"ivl": "c.interval_days", "s": "c.stability", "lapses": "c.lapses", "reps": "c.reps",
               # Como no Anki, a dificuldade é pesquisada de 0 a 1 (aqui ela é guardada de 1 a 10).
               "d": "((c.difficulty - 1) / 9)", "r": _RETRIEVABILITY}

# Nome do card (template) de um card. Em lacunas e oclusão há um template só, usado por todos os cards da nota.
_CARD_NAME = ("(SELECT e->>'name' FROM jsonb_array_elements(t.templates) e WHERE (e->>'ord')::int ="
              " CASE WHEN t.kind = 'standard' THEN c.template_ord ELSE 0 END LIMIT 1)")


class _Compiler:
    """Leitor da busca: ``ou`` de ``e`` de termos, com ``-`` e parênteses.

    Attributes:
        params: Valores dos ``%s``, na ordem em que aparecem no SQL.
        fields: Nomes de campo usados como filtro (conferidos contra os tipos de nota).
    """

    def __init__(self, tokens: list, now: datetime, rollover: int) -> None:
        self._tokens, self._pos, self._depth = tokens, 0, 0
        self._now, self._rollover = now, rollover
        self._today = sch.study_day(now, rollover)
        self.params: list[Any] = []
        self.fields: list[str] = []

    def _peek(self) -> tuple[str, str, bool] | None:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _is_word(self, token: tuple | None, text: str) -> bool:
        return bool(token) and token[0] == "word" and not token[2] and token[1].lower() == text

    def parse(self) -> sql.Composable:
        """Montar o filtro da busca inteira."""
        if not self._tokens:
            return sql.SQL("TRUE")
        clause = self._any_of()
        if self._peek():
            raise ValueError("Há um parêntese fechando sem ter aberto.")
        return clause

    def _any_of(self) -> sql.Composable:
        parts = [self._all_of()]
        while self._is_word(self._peek(), "or"):
            self._pos += 1
            parts.append(self._all_of())
        return sql.SQL("({})").format(sql.SQL(" OR ").join(parts))

    def _all_of(self) -> sql.Composable:
        parts: list[sql.Composable] = []
        while True:
            token = self._peek()
            if token is None or token[0] == ")" or self._is_word(token, "or"):
                break
            if parts and self._is_word(token, "and"):
                self._pos += 1
            parts.append(self._unary())
        if not parts:
            raise ValueError("A busca está incompleta.")
        return sql.SQL("({})").format(sql.SQL(" AND ").join(parts))

    def _unary(self) -> sql.Composable:
        token = self._peek()
        if token is None or token[0] == ")" or self._is_word(token, "or") or self._is_word(token, "and"):
            raise ValueError("A busca está incompleta.")
        self._pos += 1
        self._depth += 1
        if self._depth > MAX_DEPTH:
            raise ValueError("A busca tem níveis demais.")
        if token[0] == "-":
            clause = sql.SQL("NOT {}").format(self._unary())
        elif token[0] == "(":
            clause = self._any_of()
            if not self._peek() or self._peek()[0] != ")":
                raise ValueError("Faltou fechar um parêntese.")
            self._pos += 1
        else:
            # COALESCE: card sem o dado (ex.: novo sem estabilidade) conta como "não bate", e o ``-`` inverte.
            clause = sql.SQL("COALESCE({}, FALSE)").format(self._term(token[1]))
        self._depth -= 1
        return clause

    def _sql(self, text: str, *params: Any) -> sql.Composable:
        """Trecho fixo do SQL + os valores dele (``text`` é sempre uma constante deste arquivo)."""
        self.params.extend(params)
        return sql.SQL(text)

    def _since(self, days: str) -> datetime:
        """Começo do dia de estudo de ``days - 1`` dias atrás."""
        if not (days.isascii() and days.isdigit()) or not 1 <= int(days) <= 36_500:
            raise ValueError("Use um número de dias de 1 a 36500.")
        return sch.study_day_start(self._today - timedelta(days=int(days) - 1), self._rollover)

    def _term(self, word: str) -> sql.Composable:
        parts = re.split(r"(?<!\\):", word, maxsplit=1)
        if len(parts) == 1:
            return self._sql("n.search_text ILIKE %s ESCAPE '\\'", "%" + _like(word) + "%")
        key, value = parts[0].lower(), parts[1]
        if key == "deck":
            if value.lower() == "filtered":
                return self._sql("c.orig_deck_id IS NOT NULL")
            pattern = _like(value)
            return self._sql("EXISTS (SELECT 1 FROM anki_decks x WHERE x.id IN (c.deck_id, c.orig_deck_id)"
                             " AND (x.name ILIKE %s ESCAPE '\\' OR x.name ILIKE %s ESCAPE '\\'))",
                             pattern, pattern + "::%")
        if key == "did":  # um baralho exato, pelo id, com os filhos: nomes parecidos nunca entram junto
            if not (value.isascii() and value.isdigit()) or not 1 <= int(value) < 2**63:
                raise ValueError("Use did: com o número do baralho.")
            family = ("(WITH RECURSIVE family AS (SELECT id FROM anki_decks WHERE id = %s"
                      " UNION SELECT x.id FROM anki_decks x JOIN family f ON x.parent_id = f.id WHERE x.deleted_at IS NULL)"
                      " SELECT id FROM family)")
            return self._sql(f"(c.deck_id IN {family} OR c.orig_deck_id IN {family})", int(value), int(value))
        if key == "tag":
            if value.lower() == "none":
                return self._sql("cardinality(n.tags) = 0")
            pattern = _like(value)
            return self._sql("EXISTS (SELECT 1 FROM unnest(n.tags) g WHERE g ILIKE %s ESCAPE '\\'"
                             " OR g ILIKE %s ESCAPE '\\')", pattern, pattern + "::%")
        # ``note:`` e ``card:`` leem o tipo de nota numa subconsulta própria, então valem em qualquer consulta que
        # use só ``c`` e ``n`` (inclusive a dos baralhos filtrados).
        if key == "note":
            return self._sql("EXISTS (SELECT 1 FROM anki_notetypes t WHERE t.id = n.notetype_id"
                             " AND t.name ILIKE %s ESCAPE '\\')", _like(value))
        if key == "card":
            if value.isascii() and value.isdigit():  # número é a posição do card na nota, como no Anki
                if len(value) > 5 or int(value) < 1:
                    raise ValueError("Use card: com o nome do card ou a posição dele (1, 2...).")
                return self._sql("c.template_ord = %s", int(value) - 1)
            return self._sql("EXISTS (SELECT 1 FROM anki_notetypes t WHERE t.id = n.notetype_id AND "
                             + _CARD_NAME + " ILIKE %s ESCAPE '\\')", _like(value))
        if key == "is":
            if value.lower() == "due":
                tomorrow = sch.study_day_start(self._today + timedelta(days=1), self._rollover)
                return self._sql("((c.queue IN ('review', 'day_learn') AND c.due_at < %s)"
                                 " OR (c.queue = 'learn' AND c.due_at <= %s))", tomorrow, self._now)
            if value.lower() in _STATES:
                return self._sql(_STATES[value.lower()])
            raise ValueError("Use is:new, is:learn, is:review, is:due, is:suspended ou is:buried.")
        if key == "flag":
            if value not in tuple("01234567"):
                raise ValueError("A bandeira vai de 0 a 7.")
            return self._sql("c.flag = %s", int(value))
        if key == "prop":
            found = _PROP_RE.fullmatch(value.lower())
            if not found:
                raise ValueError("Use prop: com ivl, d, s, r, lapses ou reps (ex.: prop:lapses>=3).")
            name, operator, number = found.groups()
            number = float(number)
            if not math.isfinite(number):
                raise ValueError("Número inválido.")
            left = self._sql(_PROPERTIES[name], *([self._now] if name == "r" else []))
            self.params.append(number)
            return sql.SQL("{} {} %s").format(left, _OPERATORS[operator])
        if key == "added":
            return self._sql("c.created_at >= %s", self._since(value))
        if key == "rated":
            days, _, rating = value.partition(":")
            since = self._since(days)
            if rating and rating not in ("1", "2", "3", "4"):
                raise ValueError("A resposta em rated: vai de 1 a 4.")
            extra = " AND v.rating = %s" if rating else ""
            return self._sql("EXISTS (SELECT 1 FROM anki_revlog v WHERE v.card_id = c.id AND v.undone_at IS NULL"
                             " AND v.reviewed_at >= %s" + extra + ")", since, *([int(rating)] if rating else []))
        # Qualquer outra chave só vale se for o nome de um campo de algum tipo de nota (conferido depois).
        self.fields.append(parts[0])
        return self._sql("EXISTS (SELECT 1 FROM jsonb_each_text(n.fields) f WHERE lower(f.key) = lower(%s)"
                         " AND f.value ILIKE %s ESCAPE '\\')", parts[0], _like(value))


def compile_query(query: str, now: datetime, rollover_hour: int) -> tuple[sql.Composable, list]:
    """Transformar a busca em ``(filtro SQL, parâmetros)`` sobre os apelidos ``c`` (card) e ``n`` (nota).

    Args:
        query: Texto no formato do Anki.
        now: Instante de referência (define o "hoje" de ``is:due``, ``added:`` e ``rated:``).
        rollover_hour: Hora da virada do dia de estudo.

    Returns:
        O filtro (só com constantes e ``%s``) e os valores dos ``%s``.

    Raises:
        ValueError: A busca está mal escrita (mensagem pronta para mostrar).
    """
    clause, params, _ = _compile(query, now, rollover_hour)
    return clause, params


def _compile(query: str, now: datetime, rollover_hour: int) -> tuple[sql.Composable, list, list[str]]:
    """Como :func:`compile_query`, devolvendo também os nomes de campo citados."""
    if len(query) > MAX_QUERY_CHARS:
        raise ValueError("A busca está longa demais.")
    tokens = _tokenize(query)
    if len(tokens) > MAX_TOKENS:
        raise ValueError("A busca tem termos demais.")
    compiler = _Compiler(tokens, now, rollover_hour)
    return compiler.parse(), compiler.params, compiler.fields


def _filter(cur: Any, query: str, now: datetime | None) -> tuple[sql.Composable, list]:
    """Filtro completo (cards e notas vivos + busca), recusando nome de filtro que não existe."""
    moment = tools._now(now)  # noqa: SLF001
    try:
        clause, params, fields = _compile(query or "", moment, tools._config(cur)["rollover_hour"])  # noqa: SLF001
    except ValueError as exc:
        raise tools._Fail(str(exc)) from exc  # noqa: SLF001
    for name in fields:
        cur.execute("SELECT 1 FROM anki_notetypes t, jsonb_array_elements(t.fields) f"
                    " WHERE lower(f->>'name') = lower(%s) LIMIT 1", (name,))
        if not cur.fetchone():
            raise tools._Fail(f"Filtro desconhecido: {name}:")  # noqa: SLF001
    return sql.SQL("c.deleted_at IS NULL AND n.deleted_at IS NULL AND {}").format(clause), params


_FROM = sql.SQL(" FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id JOIN anki_decks d ON d.id = c.deck_id"
                " JOIN anki_notetypes t ON t.id = n.notetype_id WHERE ")
# Ordenações permitidas: (no modo cards, no modo notas); ``None`` = não existe no modo notas.
_SORTS = {
    "sort_field": ("n.sort_field", "n.sort_field"), "created": ("c.created_at", "n.created_at"),
    "updated": ("c.updated_at", "n.updated_at"), "deck": ("d.name", "MIN(d.name)"),
    "due": ("c.due_at", "MIN(c.due_at)"), "interval": ("c.interval_days", "AVG(c.interval_days)"),
    "lapses": ("c.lapses", "SUM(c.lapses)"), "reps": ("c.reps", "SUM(c.reps)"),
    "difficulty": ("c.difficulty", "AVG(c.difficulty)"), "stability": ("c.stability", "AVG(c.stability)"),
    "card_type": (_CARD_NAME, None), "notetype": ("t.name", None), "retrievability": (_RETRIEVABILITY, None),
}
# Desempate no modo cards: novos pela posição na fila ("Novo #N") e lacunas pelo número (2 antes de 10).
_THEN_BY = {"due": "c.due_order", "card_type": "c.template_ord"}
# Campo de ordenação que é só um número vira número, para 2 vir antes de 10.
_SORT_NUMBER = ("CASE WHEN n.sort_field ~ '^-?[0-9]{1,30}([.][0-9]{1,30})?$' THEN n.sort_field::numeric END")


def _ordering(sort: str, order: str, notes: bool, moment: datetime) -> tuple[sql.Composable, list]:
    """Montar o ``ORDER BY`` (só com constantes) e os parâmetros dele.

    Args:
        sort: Chave de ``_SORTS``.
        order: ``asc`` ou ``desc``.
        notes: ``True`` no modo notas.
        moment: Instante de referência da chance de lembrar.

    Returns:
        ``(trecho SQL, parâmetros)``; o id fecha a ordem, para as páginas nunca repetirem uma linha.
    """
    way = "DESC" if order == "desc" else "ASC"
    parts = [f"{_SORTS[sort][1 if notes else 0]} {way} NULLS LAST"]
    if sort == "sort_field":
        # Números antes dos textos; ao inverter, a lista inteira se inverte (textos primeiro).
        parts = [f"{_SORT_NUMBER} {way} NULLS {'FIRST' if way == 'DESC' else 'LAST'}", f"n.sort_field {way}"]
    elif not notes and sort in _THEN_BY:
        parts.append(f"{_THEN_BY[sort]} {way}")
    parts.append("n.id" if notes else "c.id")
    return sql.SQL(" ORDER BY " + ", ".join(parts)), [moment] if sort == "retrievability" else []


# ── colunas Frente, Verso e Tipo de card ─────────────────────────────────────────────────────────────────────


def _one_line(values: list[str]) -> str:
    """Juntar o texto dos campos numa linha; se só há mídia, dizer qual (``(imagem)`` ou ``(áudio)``)."""
    texts = [" ".join(templates.clean_text(v, keep_cloze=False).split()) for v in values]
    line = " · ".join(text for text in texts if text)
    if not line:
        raw = " ".join(values).lower()
        return "(imagem)" if "<img" in raw else "(áudio)" if "[sound:" in raw else ""
    return line if len(line) <= MAX_SIDE_CHARS else line[:MAX_SIDE_CHARS - 1] + "…"


def _shown_fields(template: str, *, typed: bool = False) -> list[str]:
    """Campos de um template; um template quebrado não mostra campo nenhum (e não derruba a tabela)."""
    try:
        return templates.field_names(template, typed=typed)
    except templates.TemplateError:
        return []


def _sides(notetype: Mapping[str, Any], ord_: int, fields: Mapping[str, str], sort_field: str) -> dict[str, str]:
    """Frente, verso e tipo de um card, em texto simples.

    Args:
        notetype: ``kind`` e ``templates`` do tipo de nota.
        ord_: Posição do card na nota.
        fields: Campos da nota.
        sort_field: Texto usado quando a frente ficaria em branco.

    Returns:
        ``{"front", "back", "card_type"}``. Em lacunas, a frente esconde só a deste card e o verso começa pela resposta.
    """
    gaps = notetype["kind"] != "standard"
    template = next((x for x in notetype["templates"] if x["ord"] == (0 if gaps else ord_)), None)
    name = template["name"] if template else f"Card {ord_ + 1}"
    template = template or {"qfmt": "", "afmt": ""}
    # As máscaras de uma oclusão são coordenadas, não texto.
    values = {k: occlusion.MASK_RE.sub("", v or "") for k, v in fields.items()}
    asked = [f for f in _shown_fields(template["qfmt"]) if f in values]
    answer = [values[f] for f in _shown_fields(template["afmt"], typed=True) if f in values and f not in asked]
    front = [values[f] for f in asked]
    if gaps:
        answer = [p["answer"] for v in front for p in templates.cloze_parts(v) if p["n"] == ord_ + 1] + answer
        front = [templates._span_cloze(ord_ + 1, v, back=False) for v in front]  # noqa: SLF001
        name = f"{name} {ord_ + 1}"
    return {"front": _one_line(front) or sort_field, "back": _one_line(answer), "card_type": name}


def _add_sides(cur: Any, rows: list[dict]) -> None:
    """Trocar os campos crus de cada linha pelas colunas Frente, Verso e Tipo de card."""
    # Os tipos são poucos e se repetem: lidos uma vez, em vez de ir junto em cada linha.
    cur.execute("SELECT id, kind, templates FROM anki_notetypes WHERE id = ANY(%s)",
                (list({r["notetype_id"] for r in rows}),))
    types = {r["id"]: r for r in cur.fetchall()}
    for row in rows:
        row.update(_sides(types[row["notetype_id"]], row["template_ord"], row.pop("fields"), row["sort_field"]))


@tools._reject_nul  # noqa: SLF001
def search(query: str = "", mode: str = "cards", sort: str = "created", order: str = "asc", limit: int = 100,
           offset: int = 0, ids_only: bool = False, now: datetime | None = None) -> dict:
    """Buscar cards (ou notas) no formato do Anki.

    Args:
        query: Ex.: ``deck:"Kaishi*" prop:lapses>=3 -is:suspended``. Vazio traz tudo.
        mode: ``cards`` (uma linha por card) ou ``notes`` (uma por nota que tenha algum card encontrado).
        sort: ``sort_field``, ``created``, ``updated``, ``deck``, ``due``, ``interval``, ``lapses``, ``reps``,
            ``difficulty`` ou ``stability``; só no modo cards, também ``card_type``, ``notetype`` e ``retrievability``.
        order: ``asc`` ou ``desc``.
        limit: Linhas por página (1 a 1000).
        offset: Quantas pular.
        ids_only: Devolver só os ids (para "selecionar tudo"), até 50 mil.
        now: Instante de referência (testes).

    Returns:
        ``{"status": "ok", "mode", "total", "rows"}`` (ou ``"ids"``) ou erro.
    """
    notes = mode == "notes"
    if (mode not in ("cards", "notes") or sort not in _SORTS or order not in ("asc", "desc")
            or _SORTS[sort][1 if notes else 0] is None):
        return tools._err("Modo ou ordenação inválidos.")  # noqa: SLF001
    moment = tools._now(now)  # noqa: SLF001
    key = sql.SQL("n.id" if notes else "c.id")
    group = sql.SQL(" GROUP BY n.id, t.id" if notes else "")
    ordering, order_params = _ordering(sort, order, notes, moment)
    limit = MAX_SELECTION if ids_only else max(1, min(int(limit), 1000))
    offset = max(0, min(int(offset), 10**9))
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            where, params = _filter(cur, query, moment)
            count = sql.SQL("COUNT(DISTINCT n.id)" if notes else "COUNT(*)")
            cur.execute(sql.SQL("SELECT {} AS total").format(count) + _FROM + where, params)
            total = cur.fetchone()["total"]
            column_params: list[Any] = []
            if ids_only:
                columns = sql.SQL("{} AS id").format(key)
            elif notes:
                columns = sql.SQL(
                    "n.id AS note_id, n.sort_field, n.tags, n.notetype_id, t.name AS notetype_name, n.created_at,"
                    " COUNT(*) AS card_count, array_agg(c.id ORDER BY c.id) AS card_ids,"
                    " array_agg(DISTINCT d.name) AS deck_names")
            else:
                columns = sql.SQL(
                    "c.id AS card_id, n.id AS note_id, c.template_ord, c.deck_id, c.orig_deck_id, d.name AS deck_name,"
                    " c.queue, c.due_at, c.interval_days, c.stability, c.difficulty, c.reps, c.lapses, c.flag,"
                    " c.created_at, c.last_review_at, n.sort_field, n.tags, n.notetype_id, t.name AS notetype_name,"
                    # ``kind`` é a fila real mesmo suspenso ou enterrado; ``due_order`` é o N de "Novo #N".
                    " c.updated_at, c.due_order, n.fields, " + _KIND + " AS kind, " + _RETRIEVABILITY
                    + " AS retrievability")
                column_params = [moment]
            # No modo notas, ``card_count`` e ``card_ids`` contam só os cards que bateram na busca.
            cur.execute(sql.SQL("SELECT ") + columns + _FROM + where + group + ordering
                        + sql.SQL(" LIMIT %s OFFSET %s"), [*column_params, *params, *order_params, limit, offset])
            rows = cur.fetchall()
            if not ids_only and not notes:
                _add_sides(cur, rows)
            payload = {"ids": [r["id"] for r in rows]} if ids_only else {"rows": tools._ser(rows)}  # noqa: SLF001
            return {"status": "ok", "mode": mode, "total": total, **payload}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


# ── contagens da árvore de filtros ───────────────────────────────────────────────────────────────────────────

# Itens fixos da árvore: (seção, identificação, busca que o item aplica).
_FIXED_FACETS: list[tuple[str, dict, str]] = [
    ("today", {"key": "added"}, "added:1"), ("today", {"key": "studied"}, "rated:1"),
    ("today", {"key": "again"}, "rated:1:1"), ("today", {"key": "due"}, "is:due"),
    *[("flags", {"flag": n}, f"flag:{n}") for n in range(1, 8)],
    *[("states", {"key": state}, f"is:{state}") for state in _STATES],
    ("untagged", {}, "tag:none"),
]


@tools._reject_nul  # noqa: SLF001
def facets(query: str = "", now: datetime | None = None) -> dict:
    """Contar os cards de cada item da árvore de filtros, no escopo inteiro da busca (só leitura).

    Cada item traz a ``query`` dele, já escapada: buscar ``(<escopo>) <query do item>`` devolve exatamente
    ``count`` cards (sem escopo, só a do item). Os parênteses importam quando o escopo tem ``or``. Só vêm itens com pelo menos um card.

    Args:
        query: Escopo no formato do Anki (ex.: ``did:12``). Vazio conta tudo.
        now: Instante de referência (testes).

    Returns:
        ``{"status": "ok", "total", "today", "flags", "states", "decks", "notetypes", "tags", "untagged"}`` ou erro.
    """
    moment = tools._now(now)  # noqa: SLF001
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            where, params = _filter(cur, query, moment)
            rollover = tools._config(cur)["rollover_hour"]  # noqa: SLF001
            # Os itens fixos passam pelo mesmo compilador da busca, então a regra é uma só.
            columns, fixed_params = [sql.SQL("COUNT(*) AS total")], []
            for index, (_, _, term) in enumerate(_FIXED_FACETS):
                clause, values = compile_query(term, moment, rollover)
                columns.append(sql.SQL("COUNT(*) FILTER (WHERE {}) AS {}").format(clause, sql.Identifier(f"f{index}")))
                fixed_params += values
            cur.execute(sql.SQL("SELECT ") + sql.SQL(", ").join(columns) + _FROM + where, [*fixed_params, *params])
            counts = cur.fetchone()
            found: dict[str, list[dict]] = {"today": [], "flags": [], "states": [], "untagged": []}
            for index, (section, identity, term) in enumerate(_FIXED_FACETS):
                if counts[f"f{index}"]:
                    found[section].append({**identity, "query": term, "count": counts[f"f{index}"]})
            return {"status": "ok", "total": counts["total"], **found, "untagged": next(iter(found["untagged"]), None),
                    "decks": _deck_facets(cur, where, params), "notetypes": _notetype_facets(cur, where, params),
                    "tags": _tag_facets(cur, where, params)}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def _by_path(item: Mapping[str, Any]) -> list[str]:
    """Ordem de árvore: compara nível por nível (``A::B`` logo depois de ``A``), sem diferenciar maiúsculas."""
    return item["name"].lower().split("::")


def _deck_facets(cur: Any, where: sql.Composable, params: list) -> list[dict]:
    """Baralhos com cards no escopo; cada um conta os filhos e os cards que emprestou (a regra do ``did:``)."""
    cur.execute(sql.SQL("SELECT c.deck_id, c.orig_deck_id, COUNT(*) AS n") + _FROM + where
                + sql.SQL(" GROUP BY c.deck_id, c.orig_deck_id"), params)
    groups = cur.fetchall()
    cur.execute("SELECT id, name, parent_id, is_filtered FROM anki_decks WHERE deleted_at IS NULL")
    decks = {r["id"]: r for r in cur.fetchall()}
    counts: dict[int, int] = {}
    for group in groups:
        family: set[int] = set()  # conjunto: o card conta uma vez em cada baralho, mesmo por dois caminhos
        for deck_id in (group["deck_id"], group["orig_deck_id"]):
            while deck_id in decks and deck_id not in family:
                family.add(deck_id)
                deck_id = decks[deck_id]["parent_id"]
        for deck_id in family:
            counts[deck_id] = counts.get(deck_id, 0) + group["n"]
    return sorted(({**decks[i], "query": f"did:{i}", "count": n} for i, n in counts.items()), key=_by_path)


def _notetype_facets(cur: Any, where: sql.Composable, params: list) -> list[dict]:
    """Tipos de nota e, dentro de cada um, os tipos de card.

    Nomes que só diferem nas maiúsculas viram um item só, porque a busca também não os separa.
    """
    cur.execute(sql.SQL("SELECT t.name, " + _CARD_NAME + " AS card, MIN(c.template_ord) AS ord, COUNT(*) AS n")
                + _FROM + where + sql.SQL(" GROUP BY t.id, card ORDER BY t.id, ord"), params)
    kinds: dict[str, dict] = {}
    for row in cur.fetchall():
        kind = kinds.setdefault(row["name"].lower(), {"name": row["name"], "query": _term_for("note", row["name"]),
                                                      "count": 0, "cards": {}})
        kind["count"] += row["n"]
        if row["card"]:
            card = kind["cards"].setdefault(row["card"].lower(), {
                "name": row["card"], "query": f"{kind['query']} {_term_for('card', row['card'])}", "count": 0})
            card["count"] += row["n"]
    return [{**kind, "cards": list(kind["cards"].values())} for _, kind in sorted(kinds.items())]


def _tag_facets(cur: Any, where: sql.Composable, params: list) -> list[dict]:
    """Etiquetas em árvore: ``JLPT::N5`` também conta em ``JLPT``, uma vez por card."""
    cur.execute(sql.SQL("SELECT n.tags, COUNT(*) AS n") + _FROM + where
                + sql.SQL(" AND cardinality(n.tags) > 0 GROUP BY n.tags ORDER BY n.tags"), params)
    names: dict[str, str] = {}  # chave em minúsculas → nome para mostrar
    counts: dict[str, int] = {}
    for row in cur.fetchall():
        present: set[str] = set()
        for tag in row["tags"]:
            path = ""
            for index, part in enumerate(tag.split("::")):
                parent, path = path, f"{path}::{part}" if index else part
                # O nível herda a grafia do pai, para ``jlpt::n4`` aparecer dentro de ``JLPT``.
                names.setdefault(path.lower(), f"{names.get(parent.lower(), parent)}::{part}" if index else part)
                present.add(path.lower())
        for key in present - {""}:
            counts[key] = counts.get(key, 0) + row["n"]
    return sorted(({"name": names[k], "query": _term_for("tag", names[k]), "count": n} for k, n in counts.items()),
                  key=_by_path)


@tools._reject_nul  # noqa: SLF001
def find_duplicates(field: str | None = None, q: str = "") -> dict:
    """Achar notas com o mesmo conteúdo (só leitura).

    Args:
        field: Nome do campo a comparar. ``None`` compara o campo de ordenação dentro do mesmo tipo de nota.
        q: Busca que limita as notas comparadas.

    Returns:
        ``{"status": "ok", "groups": [{"value", "notetype_id", "note_ids"}], "truncated"}`` ou erro.
    """
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            where, params = _filter(cur, q, None)
            cur.execute(sql.SQL("SELECT DISTINCT n.id, n.notetype_id, n.fields, n.sort_field") + _FROM + where
                        + sql.SQL(" ORDER BY n.id"), params)
            found: dict[tuple, list[int]] = {}
            for row in cur.fetchall():
                if field is None:
                    group = (row["notetype_id"], row["sort_field"])
                else:
                    group = (None, tools._strip_html(row["fields"].get(field, "")))  # noqa: SLF001
                if group[1]:
                    found.setdefault(group, []).append(row["id"])
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    groups = [{"value": value, "notetype_id": notetype, "note_ids": ids}
              for (notetype, value), ids in found.items() if len(ids) > 1]
    return {"status": "ok", "groups": groups[:MAX_DUPLICATE_GROUPS], "truncated": len(groups) > MAX_DUPLICATE_GROUPS}


# ── ações em massa ───────────────────────────────────────────────────────────────────────────────────────────

_CARD_COLUMNS = ("deck_id", "orig_deck_id", "queue", "prev_queue", "buried_until_day", "buried_by_revlog_id",
                 "step_index", "due_at", "due_order", "interval_days", "stability", "difficulty", "last_review_at",
                 "reps", "lapses", "flag", "legacy_ease", "deleted_at", "manual_at")
_NOTE_COLUMNS = ("notetype_id", "fields", "tags", "kurisu_notes", "deleted_at")
# Parâmetros que cada ação aceita: (obrigatórios, opcionais).
_ACTIONS: dict[str, tuple[set[str], set[str]]] = {
    "move_deck": (set(), {"deck_id", "new_deck_name", "parent_id"}),  # um baralho pronto ou um subbaralho novo
    "tags": (set(), {"add", "remove"}),
    "suspend": (set(), {"suspended"}),
    "set_flag": ({"flag"}, set()),
    "delete": (set(), set()),
    "forget": (set(), set()),
    "reschedule": ({"days"}, set()),
    "change_notetype": ({"notetype_id", "field_map"}, set()),
    "find_replace": ({"find", "replace"}, {"field", "match_case"}),
}


def _ids(values: Any) -> list[int]:
    """Lista de ids válida (sem repetidos, em ordem)."""
    if not isinstance(values, (list, tuple)) or not values or len(values) > MAX_SELECTION:
        raise tools._Fail(f"Selecione de 1 a {MAX_SELECTION} itens.")  # noqa: SLF001
    if any(isinstance(v, bool) or not isinstance(v, int) or not 1 <= v < 2**62 for v in values):
        raise tools._Fail("A seleção tem um id inválido.")  # noqa: SLF001
    return sorted(set(values))


def _lock(cur: Any, note_ids: list[int], extra_decks: list[int], extra_types: list[int] | None = None) -> None:
    """Travar na ordem do resto do módulo: baralhos → tipos de nota → notas → cards.

    O tipo vem antes da nota porque quem edita um tipo trava o tipo e depois as notas dele.
    """
    cur.execute("SELECT id FROM anki_decks WHERE id IN (SELECT deck_id FROM anki_cards WHERE note_id = ANY(%s)"
                " UNION SELECT orig_deck_id FROM anki_cards WHERE note_id = ANY(%s))"
                " OR id = ANY(%s) ORDER BY id FOR SHARE", (note_ids, note_ids, extra_decks))
    cur.execute("SELECT id FROM anki_notetypes WHERE id IN (SELECT notetype_id FROM anki_notes WHERE id = ANY(%s))"
                " OR id = ANY(%s) ORDER BY id FOR SHARE", (note_ids, extra_types or []))
    locked = {r["id"] for r in cur.fetchall()}
    cur.execute("SELECT id, notetype_id FROM anki_notes WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (note_ids,))
    if any(r["notetype_id"] not in locked for r in cur.fetchall()):
        raise tools._Fail("O tipo de uma nota mudou agora há pouco; tente de novo.", "conflict")  # noqa: SLF001
    cur.execute("SELECT id FROM anki_cards WHERE note_id = ANY(%s) ORDER BY id FOR UPDATE", (note_ids,))


def _snapshot(cur: Any, table: str, columns: tuple[str, ...], key: str, ids: list[int]) -> dict[int, dict]:
    """``{id: {coluna: valor}}`` das linhas pedidas (inclusive as apagadas)."""
    cur.execute(sql.SQL("SELECT id, {} FROM {} WHERE {} = ANY(%s) ORDER BY id").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(table), sql.Identifier(key)), (ids,))
    return {r["id"]: tools._ser({c: r[c] for c in columns}) for r in cur.fetchall()}  # noqa: SLF001


def _diff(before: dict, after: dict) -> tuple[dict, dict]:
    """Só o que mudou, como ``({id: antes}, {id: depois})`` com as chaves em texto (vão para JSON)."""
    old, new = {}, {}
    for item, row in after.items():
        changed = [c for c in row if item in before and before[item][c] != row[c]]
        if changed:
            old[str(item)] = {c: before[item][c] for c in changed}
            new[str(item)] = {c: row[c] for c in changed}
    return old, new


def _write(cur: Any, table: str, changes: Mapping[int, Mapping[str, Any]]) -> None:
    """Gravar ``{id: {coluna: valor}}`` em lotes (linhas com as mesmas colunas vão juntas)."""
    batches: dict[tuple, list[list]] = {}
    for item, values in changes.items():
        adapted = [psycopg2.extras.Json(v) if c == "fields" else v for c, v in values.items()]
        batches.setdefault(tuple(values), []).append([*adapted, int(item)])
    for columns, rows in batches.items():
        query = sql.SQL("UPDATE {} SET {}, updated_at = NOW() WHERE id = %s").format(
            sql.Identifier(table), sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in columns))
        psycopg2.extras.execute_batch(cur, query, rows, page_size=500)


def _forget(cur: Any, cards: list[dict]) -> dict[int, dict]:
    """Voltar os cards para "novo", no fim da fila de novos do baralho (o histórico de revisões fica)."""
    cur.execute("SELECT deck_id, COALESCE(MAX(due_order), 0) AS m FROM anki_cards WHERE deck_id = ANY(%s)"
                " GROUP BY deck_id", (list({c["deck_id"] for c in cards}),))
    last = {r["deck_id"]: r["m"] for r in cur.fetchall()}
    changes = {}
    for card in cards:
        last[card["deck_id"]] += 1
        suspended = card["queue"] == "suspended"  # continua suspenso: esquecer não é reativar
        changes[card["id"]] = {
            "queue": "suspended" if suspended else "new", "prev_queue": "new" if suspended else None,
            "buried_until_day": None, "buried_by_revlog_id": None, "step_index": 0, "due_at": None,
            "due_order": last[card["deck_id"]], "interval_days": 0, "stability": None, "difficulty": None,
            "last_review_at": None, "reps": 0, "lapses": 0, "manual_at": tools._now(None),  # noqa: SLF001
        }
    return changes


def _reschedule(cur: Any, cards: list[dict], days: Any) -> dict[int, dict]:
    """Marcar os cards para revisão daqui a ``days`` dias de estudo (0 = hoje)."""
    if isinstance(days, bool) or not isinstance(days, int) or not 0 <= days <= 36_500:
        raise tools._Fail("O número de dias vai de 0 a 36500.")  # noqa: SLF001
    rollover = tools._config(cur)["rollover_hour"]  # noqa: SLF001
    due = sch.study_day_start(tools._study_day_now(cur, None) + timedelta(days=days), rollover)  # noqa: SLF001
    changes = {}
    for card in cards:
        suspended = card["queue"] == "suspended"
        values = {"queue": "suspended" if suspended else "review", "prev_queue": "review" if suspended else None,
                  "buried_until_day": None, "buried_by_revlog_id": None, "step_index": 0, "due_at": due,
                  "manual_at": tools._now(None)}  # noqa: SLF001
        # Quem já tem intervalo conserva o dele; card sem intervalo ganha o da data escolhida.
        if not card["interval_days"]:
            values["interval_days"] = max(days, 1)
        changes[card["id"]] = values
    return changes


def _change_tags(cur: Any, notes: list[dict], add: Any, remove: Any) -> None:
    """Acrescentar e remover etiquetas (a remoção não diferencia maiúsculas)."""
    try:
        add, remove = tools._clean_tags(add), tools._clean_tags(remove)  # noqa: SLF001
    except ValueError as exc:
        raise tools._Fail(str(exc)) from exc  # noqa: SLF001
    if not add and not remove:
        raise tools._Fail("Informe etiquetas para acrescentar ou remover.")  # noqa: SLF001
    gone = {t.lower() for t in remove}
    changes = {}
    for note in notes:
        tags = [t for t in note["tags"] if t.lower() not in gone]
        tags += [t for t in add if t not in tags]
        if tags != note["tags"]:
            changes[note["id"]] = {"tags": tags}
    _write(cur, "anki_notes", changes)


def _create_cards(cur: Any, note_id: int, deck_id: int, ords: list[int]) -> None:
    """Criar os cards novos da nota, conferindo que o baralho ainda os aceita."""
    if ords:
        tools._require_deck(cur, deck_id, "O baralho de um dos cards não aceita cards novos.")  # noqa: SLF001
        tools._insert_cards(cur, note_id, deck_id, ords)  # noqa: SLF001


def _find_replace(cur: Any, notes: list[dict], find: Any, replace: Any, field: Any = None,
                  match_case: Any = False) -> list[str]:
    """Trocar um texto (literal, sem expressão regular) nos campos das notas."""
    if not isinstance(find, str) or not isinstance(replace, str) or not find:
        raise tools._Fail("Informe o texto a localizar e o texto novo.")  # noqa: SLF001
    pattern = re.compile(re.escape(find), 0 if match_case else re.IGNORECASE)
    cur.execute("SELECT * FROM anki_notetypes WHERE id = ANY(%s)", (list({n["notetype_id"] for n in notes}),))
    types = {r["id"]: r for r in cur.fetchall()}
    if field is not None and not any(field in n["fields"] for n in notes):
        raise tools._Fail("Nenhuma nota selecionada tem esse campo.")  # noqa: SLF001
    kept_deleted = 0
    for note in notes:
        notetype = types[note["notetype_id"]]
        fields = {k: pattern.sub(lambda _: replace, v) if field in (None, k) else v
                  for k, v in note["fields"].items()}
        if fields == note["fields"]:
            continue
        had = set(tools._card_ords(notetype, note["fields"]))  # noqa: SLF001
        try:
            tools._check_cloze(notetype, fields)  # noqa: SLF001
        except ValueError as exc:
            raise tools._Fail(str(exc)) from exc  # noqa: SLF001
        keeps = set(tools._card_ords(notetype, fields))  # noqa: SLF001
        if had and (not keeps or (notetype["kind"] == "standard" and not had <= keeps)):
            raise tools._Fail(f"A nota {note['id']} ficaria com um card de frente vazia.")  # noqa: SLF001
        derived = tools._derive(notetype, fields, note["kurisu_notes"])  # noqa: SLF001
        _write(cur, "anki_notes", {note["id"]: {"fields": fields, **derived}})
        cards = tools._note_cards(cur, note["id"])  # noqa: SLF001
        if cards:
            missing, deleted = tools._new_ords(cur, note["id"], notetype, note["fields"], fields)  # noqa: SLF001
            kept_deleted += deleted
            _create_cards(cur, note["id"], tools._home(cards[0]), missing)
    return [f"{kept_deleted} nota(s) têm um card apagado antes, que continua apagado."] if kept_deleted else []


def _change_notetype(cur: Any, notes: list[dict], notetype_id: Any, field_map: Any) -> list[str]:
    """Levar as notas para outro tipo: ``field_map`` = ``{campo antigo: campo novo ou None}``.

    O card de mesma posição é mantido com o agendamento; posição que o tipo novo não pede é apagada (de
    forma recuperável) e posição que falta vira card novo.
    """
    old_ids = {n["notetype_id"] for n in notes}
    if len(old_ids) != 1:
        raise tools._Fail("Selecione notas de um tipo só para trocar.")  # noqa: SLF001
    old_id = old_ids.pop()
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s AND deleted_at IS NULL FOR SHARE", (notetype_id,))
    new = cur.fetchone()
    if not new or new["id"] == old_id:
        raise tools._Fail("Escolha outro tipo de nota existente.")  # noqa: SLF001
    cur.execute("SELECT * FROM anki_notetypes WHERE id = %s", (old_id,))
    old_names = {f["name"] for f in cur.fetchone()["fields"]}
    names = [f["name"] for f in new["fields"]]
    if not isinstance(field_map, Mapping):
        raise tools._Fail("Informe o mapa de campos.")  # noqa: SLF001
    targets = [v for v in field_map.values() if v is not None]
    if (not targets or set(field_map) - old_names or set(targets) - set(names)
            or len(targets) != len(set(targets))):
        raise tools._Fail("O mapa de campos não bate com os dois tipos de nota.")  # noqa: SLF001
    source = {new_name: old_name for old_name, new_name in field_map.items() if new_name is not None}
    kept_deleted = 0
    for note in notes:
        fields = {name: note["fields"].get(source.get(name), "") for name in names}
        try:
            tools._check_cloze(new, fields)  # noqa: SLF001
        except ValueError as exc:
            raise tools._Fail(str(exc)) from exc  # noqa: SLF001
        derived = tools._derive(new, fields, note["kurisu_notes"])  # noqa: SLF001
        _write(cur, "anki_notes", {note["id"]: {"notetype_id": new["id"], "fields": fields, **derived}})
        cards = tools._note_cards(cur, note["id"])  # noqa: SLF001
        if not cards:
            continue  # todos os cards foram apagados pela pessoa: nada volta
        wanted = set(tools._card_ords(new, fields))  # noqa: SLF001
        have = {c["template_ord"] for c in cards}
        allowed, _ = tools._new_ords(cur, note["id"], new, {}, fields)  # noqa: SLF001
        missing = [o for o in allowed if o not in have]
        kept_deleted += bool(wanted - have - set(missing))
        gone = [c["id"] for c in cards if c["template_ord"] not in wanted]
        if len(gone) == len(cards) and not missing:
            raise tools._Fail(f"A nota {note['id']} ficaria sem nenhum card nesse tipo.")  # noqa: SLF001
        _create_cards(cur, note["id"], tools._home(cards[0]), missing)
        cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW() WHERE id = ANY(%s)", (gone,))
    return [f"{kept_deleted} nota(s) têm um card apagado antes, que continua apagado."] if kept_deleted else []


# ── subbaralho criado junto com a mudança ────────────────────────────────────────────────────────────────────


# Alguma ação ainda desfazível cita o baralho ``{deck}``? (``r`` é a linha de ``anki_note_revisions``.) O Desfazer dela
# mexeria no baralho: devolveria um card, um filho, um nome ou o preset antigo.
_CITES_DECK = """(
    jsonb_path_exists(r.before_json, '$.**.deck_id ? (@ == $d)', jsonb_build_object('d', {deck}))
    OR jsonb_path_exists(r.before_json, '$.**.parent_id ? (@ == $d)', jsonb_build_object('d', {deck}))
    OR (r.reason = 'preset_delete' AND r.before_json->'decks' @> to_jsonb({deck}))
    OR (starts_with(r.reason, 'deck_') AND (
        r.before_json->'id' = to_jsonb({deck})
        OR r.before_json->'decks' @> to_jsonb({deck})
        OR r.before_json->'created' @> to_jsonb({deck})
        OR jsonb_exists(r.before_json->'decks', ({deck})::text)))
    OR (starts_with(r.reason, 'deck_filtered_') AND jsonb_path_exists(
        r.before_json, '$.cards.*[*] ? (@ == $d)', jsonb_build_object('d', {deck}))))"""
# O baralho ``f`` é só a sobra de um Desfazer: foi o próprio Desfazer do "mover para um subbaralho novo" que o apagou
# (os dois instantes são o mesmo ``NOW()``) e nada mais precisa dele. Baralho apagado pela pessoa nunca entra aqui.
_LEFTOVER = """(
    f.deleted_at IS NOT NULL
    AND EXISTS (SELECT 1 FROM anki_note_revisions m WHERE m.reason = 'bulk_move_deck' AND m.status = 'reverted'
                 AND m.after_json->'created_deck' = to_jsonb(f.id) AND m.after_json->'deck_removed' = 'true'::jsonb
                 AND m.reverted_at = f.deleted_at)
    AND NOT EXISTS (SELECT 1 FROM anki_cards x WHERE f.id IN (x.deck_id, x.orig_deck_id))
    AND NOT EXISTS (SELECT 1 FROM anki_note_revisions r WHERE r.status = 'applied' AND """ + _CITES_DECK.format(
    deck="f.id") + "))"


def _plan_subdeck(cur: Any, name: Any, parent_id: Any) -> tuple[str, dict, int | None]:
    """Conferir se dá para criar o subbaralho, sem gravar nada.

    Args:
        cur: Cursor aberto (com os baralhos já travados, quando a ação vai valer).
        name: Nome do subbaralho, sem o do pai.
        parent_id: Baralho pai.

    Returns:
        ``(nome completo, linha do pai, id da sobra de um Desfazer que tem esse nome ou None)``.

    Raises:
        tools._Fail: Nome inválido ou em uso (inclusive por um baralho que a pessoa apagou), ou pai que não serve.
    """
    if not isinstance(name, str):
        raise tools._Fail("Informe o nome do subbaralho.")  # noqa: SLF001
    clean = tools._valid_deck_name(name)  # noqa: SLF001
    if "::" in clean:
        raise tools._Fail("Escolha um nome sem “::”; o subbaralho já fica dentro do pai.")  # noqa: SLF001
    tools._int_between(parent_id, 1, 2**62, "Baralho pai inválido.")  # noqa: SLF001
    cur.execute("SELECT * FROM anki_decks WHERE id = %s AND deleted_at IS NULL AND NOT is_filtered", (parent_id,))
    parent = cur.fetchone()
    if not parent:
        raise tools._Fail("Baralho pai não encontrado.")  # noqa: SLF001
    full = f"{parent['name']}::{clean}"
    cur.execute("SELECT f.id, f.deleted_at, " + _LEFTOVER + " AS leftover FROM anki_decks f WHERE f.name = %s", (full,))
    old = cur.fetchone()
    if old and old["deleted_at"] is None:
        raise tools._Fail("Já existe um baralho com esse nome.")  # noqa: SLF001
    if old and not old["leftover"]:
        # Reaproveitar perderia o preset, o idioma e a descrição que a pessoa ainda pode querer de volta.
        raise tools._Fail("Esse nome já foi usado por um baralho apagado. Escolha outro nome.")  # noqa: SLF001
    return full, parent, old["id"] if old else None


def _create_subdeck(cur: Any, full: str, parent: Mapping[str, Any], old_id: int | None) -> int:
    """Criar o subbaralho com preset, idioma e indexação do pai.

    Args:
        cur: Cursor com todos os baralhos travados.
        full: Nome completo.
        parent: Linha do baralho pai.
        old_id: Sobra de um Desfazer com esse nome, que é reaproveitada (o nome é único até entre os apagados).

    Returns:
        O id do subbaralho.
    """
    values = {"parent_id": parent["id"], "preset_id": parent["preset_id"], "lang": parent["lang"],
              "rag_indexed": parent["rag_indexed"], "deleted_at": None}
    if old_id is not None:
        tools._update_row(cur, "anki_decks", old_id, values)  # noqa: SLF001
        return old_id
    cur.execute("INSERT INTO anki_decks (name, parent_id, preset_id, lang, rag_indexed) VALUES (%s, %s, %s, %s, %s)"
                " RETURNING id", (full, parent["id"], parent["preset_id"], parent["lang"], parent["rag_indexed"]))
    return cur.fetchone()["id"]


def _remove_subdeck(cur: Any, log: Mapping[str, Any]) -> bool:
    """Apagar o subbaralho que a ação criou, só se ele ficou vazio e ninguém mais precisa dele.

    Card apagado, filho apagado pela pessoa e ação ainda desfazível que cite o baralho também o seguram: o Desfazer
    deles precisa do baralho vivo e ficaria preso num conflito sem saída. Filho que é só a sobra de outro Desfazer
    não segura, para desfazer dois níveis de trás para a frente voltar ao começo.

    Args:
        cur: Cursor com todos os baralhos travados e os cards já devolvidos.
        log: Linha da ação em ``anki_note_revisions``.

    Returns:
        ``True`` se o baralho saiu (ou já tinha saído).
    """
    deck_id = log["after_json"]["created_deck"]
    cur.execute("SELECT deleted_at FROM anki_decks WHERE id = %s", (deck_id,))
    if cur.fetchone()["deleted_at"] is not None:
        return True
    cur.execute(
        "SELECT 1 FROM anki_decks k WHERE k.id = %s AND ("
        " EXISTS (SELECT 1 FROM anki_cards c WHERE k.id IN (c.deck_id, c.orig_deck_id))"
        " OR EXISTS (SELECT 1 FROM anki_decks f WHERE f.parent_id = k.id AND NOT " + _LEFTOVER + ")"
        " OR EXISTS (SELECT 1 FROM anki_note_revisions r WHERE r.id <> %s AND r.status = 'applied' AND "
        + _CITES_DECK.format(deck="k.id") + "))", (deck_id, log["id"]))
    if cur.fetchone():
        return False
    # O mesmo NOW() vai para ``reverted_at``: é assim que ``_LEFTOVER`` reconhece a sobra depois.
    cur.execute("UPDATE anki_decks SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (deck_id,))
    return True


@tools._reject_nul  # noqa: SLF001
def bulk(action: str, card_ids: list[int] | None = None, note_ids: list[int] | None = None, approved: bool = False,
         client_op_id: str | None = None, **params: Any) -> dict:
    """Aplicar uma ação a muitos cards ou notas, numa transação, com Desfazer.

    Args:
        action: ``move_deck`` (``deck_id``, ou ``new_deck_name`` + ``parent_id`` para criar um subbaralho e mover
            na mesma transação), ``tags`` (``add``, ``remove``), ``suspend`` (``suspended``),
            ``set_flag`` (``flag`` 0-7), ``delete`` (apaga a nota inteira, de forma recuperável),
            ``forget``, ``reschedule`` (``days``), ``change_notetype`` (``notetype_id``, ``field_map``) ou
            ``find_replace`` (``find``, ``replace``, ``field``, ``match_case``).
        card_ids: Cards selecionados (ou ``note_ids``, nunca os dois). Ações de nota valem para a nota inteira.
        note_ids: Notas selecionadas; ações de card valem para todos os cards vivos delas.
        approved: ``False`` só conta o que seria afetado; nada é gravado.
        client_op_id: UUID do pedido; repeti-lo não aplica duas vezes.
        **params: Parâmetros da ação.

    Returns:
        ``{"status": "ok", "preview": True, "action", "cards", "notes", "ignored"}`` sem aprovação; com ela,
        ``{"status": "ok", "preview": False, "duplicate", "action", "revision_id" (None = nada mudou),
        "changed_cards", "changed_notes", "created_cards", "removed_cards", "ignored", "avisos"}``; ou erro.
        Quando criou um subbaralho, traz também ``"created_deck": {"id", "name"}``.
    """
    try:
        if action not in _ACTIONS:
            raise tools._Fail("Ação desconhecida.")  # noqa: SLF001
        required, optional = _ACTIONS[action]
        if required - set(params) or set(params) - required - optional:
            raise tools._Fail("Parâmetros que não combinam com essa ação.")  # noqa: SLF001
        if action == "move_deck" and set(params) not in ({"deck_id"}, {"new_deck_name", "parent_id"}):
            raise tools._Fail("Informe o baralho de destino, ou o nome do subbaralho novo e o baralho pai.")  # noqa: SLF001
        if (card_ids is None) == (note_ids is None):
            raise tools._Fail("Informe card_ids ou note_ids (um dos dois).")  # noqa: SLF001
        selected = _ids(card_ids if card_ids is not None else note_ids)
        by_card = card_ids is not None
        request = tools._fingerprint("bulk", action, by_card, selected, params)  # noqa: SLF001
        op_id = tools._valid_op_id(client_op_id)  # noqa: SLF001
        with tools._cursor() as cur:  # noqa: SLF001
            if op_id is not None and approved:
                log = tools._find_op(cur, op_id, request)  # noqa: SLF001
                if log:
                    return {**log["after_json"]["summary"], "duplicate": True, "revision_id": log["id"]}
            target, created_deck = None, None
            if "deck_id" in params:
                target = tools._int_between(params["deck_id"], 1, 2**62, "Baralho inválido.")  # noqa: SLF001
            elif "new_deck_name" in params:
                if approved:  # baralhos antes de notas e cards, como no resto do módulo
                    filtered._lock_all_decks(cur)  # noqa: SLF001
                plan = _plan_subdeck(cur, params["new_deck_name"], params["parent_id"])
                if approved:
                    target = _create_subdeck(cur, *plan)
                    created_deck = {"id": target, "name": plan[0]}
            column = sql.Identifier("id" if by_card else "note_id")
            cur.execute(sql.SQL("SELECT c.id, c.note_id FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id"
                                " WHERE c.{} = ANY(%s) AND c.deleted_at IS NULL AND n.deleted_at IS NULL")
                        .format(column), (selected,))
            probe = cur.fetchall()
            notes_touched = sorted({r["note_id"] for r in probe})
            new_types = []
            if action == "change_notetype":
                new_types = [tools._int_between(params["notetype_id"], 1, 2**62, "Tipo de nota inválido.")]  # noqa: SLF001
            _lock(cur, notes_touched, [target] if target else [], new_types)
            # Relidos já travados: o que foi apagado no meio do caminho fica de fora.
            cur.execute("SELECT * FROM anki_notes WHERE id = ANY(%s) AND deleted_at IS NULL ORDER BY id",
                        (notes_touched,))
            notes = cur.fetchall()
            cur.execute(sql.SQL("SELECT * FROM anki_cards c WHERE c.{} = ANY(%s) AND c.note_id = ANY(%s)"
                                " AND c.deleted_at IS NULL ORDER BY c.id").format(column),
                        (selected, [n["id"] for n in notes]))
            cards = cur.fetchall()
            if action == "delete":  # apagar é da nota: entram todos os cards vivos dela, não só os marcados
                cur.execute("SELECT * FROM anki_cards WHERE note_id = ANY(%s) AND deleted_at IS NULL ORDER BY id",
                            ([n["id"] for n in notes],))
                cards = cur.fetchall()
            found = {c["id"] for c in cards} if by_card else {n["id"] for n in notes}
            ignored = len(selected) - len(found & set(selected))
            if not approved:
                return {"status": "ok", "preview": True, "action": action, "cards": len(cards), "notes": len(notes),
                        "ignored": ignored}
            if created_deck and not cards:  # a exceção desfaz também a criação do baralho
                raise tools._Fail("Os cards selecionados não existem mais.")  # noqa: SLF001
            ids = [n["id"] for n in notes]
            cards_before = _snapshot(cur, "anki_cards", _CARD_COLUMNS, "note_id", ids)
            notes_before = _snapshot(cur, "anki_notes", _NOTE_COLUMNS, "id", ids)
            avisos: list[str] = []
            if action == "move_deck":
                tools._require_deck(cur, target, "Baralho de destino não encontrado.")  # noqa: SLF001
                _write(cur, "anki_cards", {c["id"]: {"deck_id": target, "orig_deck_id": None}
                                           for c in cards})
            elif action == "suspend":
                suspended = params.get("suspended", True)
                today = tools._study_day_now(cur, None)  # noqa: SLF001
                _write(cur, "anki_cards", {c["id"]: v for c in cards
                                           if (v := tools._suspend_values(c, suspended, today))})  # noqa: SLF001
            elif action == "set_flag":
                flag = params["flag"]
                if type(flag) is not int or not 0 <= flag <= 7:  # "1" e True não valem como número
                    raise tools._Fail("A bandeira precisa ser um número de 0 a 7.")  # noqa: SLF001
                _write(cur, "anki_cards", {c["id"]: {"flag": flag} for c in cards if c["flag"] != flag})
            elif action == "delete":
                moment = tools._now(None)  # noqa: SLF001
                _write(cur, "anki_cards", {c["id"]: {"deleted_at": moment} for c in cards})
                _write(cur, "anki_notes", {n["id"]: {"deleted_at": moment} for n in notes})
            elif action == "forget":
                _write(cur, "anki_cards", _forget(cur, cards))
            elif action == "reschedule":
                _write(cur, "anki_cards", _reschedule(cur, cards, params["days"]))
            elif action == "tags":
                _change_tags(cur, notes, params.get("add"), params.get("remove"))
            elif action == "find_replace":
                avisos = _find_replace(cur, notes, **params)
            else:
                avisos = _change_notetype(cur, notes, **params)
            cards_after = _snapshot(cur, "anki_cards", _CARD_COLUMNS, "note_id", ids)
            old_cards, new_cards = _diff(cards_before, cards_after)
            old_notes, new_notes = _diff(notes_before, _snapshot(cur, "anki_notes", _NOTE_COLUMNS, "id", ids))
            created = sorted(set(cards_after) - set(cards_before))
            # Card que um Desfazer anterior tinha tirado e voltou agora conta como criado.
            created += [int(i) for i, v in old_cards.items() if v.get("deleted_at") is not None]
            for item in created:
                old_cards.pop(str(item), None)
                new_cards.pop(str(item), None)
            removed = sum(v.get("deleted_at") is not None for v in new_cards.values())
            summary = {"status": "ok", "preview": False, "duplicate": False, "action": action,
                       "changed_cards": len(new_cards), "changed_notes": len(new_notes),
                       "created_cards": len(created), "removed_cards": removed, "ignored": ignored, "avisos": avisos}
            before_json = {"cards": old_cards, "notes": old_notes}
            after_json = {"cards": new_cards, "notes": new_notes, "created": created, "request": request,
                          "summary": summary}
            if created_deck:  # o mesmo Desfazer cuida dos cards e do baralho
                summary["created_deck"] = created_deck
                after_json["created_deck"] = target
            revision_id = None
            if new_cards or new_notes or created:
                revision_id = tools._log_action(cur, f"bulk_{action}", before_json, after_json, op_id=op_id)  # noqa: SLF001
            return {**summary, "revision_id": revision_id}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    except psycopg2.errors.UniqueViolation:  # outro pedido criou o mesmo nome agora há pouco
        return tools._err("Já existe um baralho com esse nome.")  # noqa: SLF001
    except ValueError as exc:  # regras de tools (ex.: id fora de faixa)
        return tools._err(str(exc))  # noqa: SLF001


def undo_bulk(revision_id: int) -> dict:
    """Desfazer uma ação em massa inteira; se algo dela mudou depois, nada é alterado (``conflict``).

    Args:
        revision_id: O ``revision_id`` devolvido por :func:`bulk`.

    Returns:
        ``{"status": "ok", "duplicate", "revision_id", "action"}``, ``conflict`` ou erro. Se a ação criou um
        subbaralho, ``deck_removed`` diz se ele saiu (``False``: ficou, porque já tem outra coisa).
    """
    find = "SELECT * FROM anki_note_revisions WHERE id = %s AND starts_with(reason, 'bulk_')"
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            cur.execute(find, (revision_id,))
            log = cur.fetchone()
            if not log:
                raise tools._Fail("Ação não encontrada.")  # noqa: SLF001
            after = log["after_json"]
            card_ids = [int(i) for i in after["cards"]] + after["created"]
            cur.execute("SELECT note_id FROM anki_cards WHERE id = ANY(%s)", (card_ids,))
            note_ids = sorted({r["note_id"] for r in cur.fetchall()} | {int(i) for i in after["notes"]})
            old_decks = [v["deck_id"] for v in log["before_json"]["cards"].values() if "deck_id" in v]
            old_types = [v["notetype_id"] for v in log["before_json"]["notes"].values() if "notetype_id" in v]
            if after.get("created_deck"):  # apagar baralho pede a trava mais forte, e antes das outras
                filtered._lock_all_decks(cur)  # noqa: SLF001
            _lock(cur, note_ids, old_decks, old_types)
            cur.execute(find + " FOR UPDATE", (revision_id,))
            log = cur.fetchone()
            result = {"status": "ok", "duplicate": log["status"] == "reverted", "revision_id": revision_id,
                      "action": log["reason"].removeprefix("bulk_")}
            removed = _revert(cur, log, note_ids) if not result["duplicate"] else log["after_json"].get("deck_removed")
            return result if removed is None else {**result, "deck_removed": removed}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def _revert(cur: Any, log: Mapping[str, Any], note_ids: list[int]) -> bool | None:
    """Conferir que tudo está como a ação deixou e só então voltar (a exceção desfaz a transação).

    Returns:
        ``None`` se a ação não criou baralho; senão, se o subbaralho criado saiu.
    """
    before, after = log["before_json"], log["after_json"]
    changed = tools._Fail("Algo dessa seleção mudou depois da ação; não é seguro desfazer.", "conflict")  # noqa: SLF001
    cards = _snapshot(cur, "anki_cards", _CARD_COLUMNS, "note_id", note_ids)
    notes = _snapshot(cur, "anki_notes", _NOTE_COLUMNS, "id", note_ids)
    for table, current in (("cards", cards), ("notes", notes)):
        for item, done in after[table].items():
            row = current.get(int(item))
            # Sem ``deleted_at`` na mudança, a linha tem de continuar viva: apagado nunca volta por aqui.
            expected = {"deleted_at": None, **done}
            if row is None or any(row[c] != v for c, v in expected.items()):
                raise changed
    for card_id in after["created"]:
        row = cards.get(card_id)
        # Revisão desfeita não conta como uso; a linha dela continua no histórico.
        cur.execute("SELECT 1 FROM anki_revlog WHERE card_id = %s AND undone_at IS NULL LIMIT 1", (card_id,))
        if cur.fetchone() or row is None or row["deleted_at"] or row["reps"] or row["flag"] or row["queue"] != "new":
            raise changed
    orphans = structure_undo._orphans(cur)  # noqa: SLF001
    _write(cur, "anki_cards", before["cards"])
    cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW() WHERE id = ANY(%s)", (after["created"],))
    _write(cur, "anki_notes", before["notes"])
    _rederive(cur, [int(i) for i, v in before["notes"].items() if {"fields", "notetype_id", "deleted_at"} & set(v)])
    removed = _remove_subdeck(cur, log) if after.get("created_deck") else None
    if removed is not None:  # guardado para a repetição do pedido responder a mesma coisa
        cur.execute("UPDATE anki_note_revisions SET after_json = after_json || %s WHERE id = %s",
                    (psycopg2.extras.Json({"deck_removed": removed}), log["id"]))
    if structure_undo._orphans(cur) - orphans:  # noqa: SLF001
        raise tools._Fail("Há um baralho apagado no caminho; desfaça a exclusão dele antes.", "conflict")  # noqa: SLF001
    cur.execute("UPDATE anki_note_revisions SET status = 'reverted', reverted_at = NOW() WHERE id = %s", (log["id"],))
    return removed


def _rederive(cur: Any, note_ids: list[int]) -> None:
    """Recalcular texto de busca e ordenação, conferindo que o tipo de nota ainda comporta o que voltou."""
    cur.execute("SELECT * FROM anki_notes WHERE id = ANY(%s)", (note_ids,))
    notes = cur.fetchall()
    cur.execute("SELECT * FROM anki_notetypes WHERE id = ANY(%s) AND deleted_at IS NULL FOR SHARE",
                (list({n["notetype_id"] for n in notes}),))
    types = {r["id"]: r for r in cur.fetchall()}
    changes = {}
    for note in notes:
        notetype = types.get(note["notetype_id"])
        if not notetype or set(note["fields"]) != {f["name"] for f in notetype["fields"]}:
            raise tools._Fail("O tipo de nota mudou ou foi apagado depois; desfaça isso antes.", "conflict")  # noqa: SLF001
        cards = tools._note_cards(cur, note["id"])  # noqa: SLF001
        if notetype["kind"] == "standard" and any(c["template_ord"] >= len(notetype["templates"]) for c in cards):
            raise tools._Fail("O tipo de nota perdeu um template depois; desfaça isso antes.", "conflict")  # noqa: SLF001
        changes[note["id"]] = tools._derive(notetype, note["fields"], note["kurisu_notes"])  # noqa: SLF001
    _write(cur, "anki_notes", changes)
