"""Sessões (``### <data>``) das notas de item ↔ o texto de cada sessão no agente (spec 080, fatia 3/3b/7c).

Frieren (``reading_logs.session_notes``), Akane (``diary_entries.review``), Marin (``watch_logs.notes``) e Mai
(``series_watch_logs.review``) guardam o texto de cada sessão numa linha de uma tabela com uma data. A regra de
sincronização é a mesma para todas e mora aqui, para as pontes só dizerem *onde* o texto está:

- a nota **só atualiza a data que já existe** no agente — sessão nova na nota, sem leitura/sessão registrada naquele dia,
  fica só na nota (com aviso);
- **mais de um registro com texto no mesmo dia** não é mexido (o aviso manda editar pela página do item);
- sem texto em nenhum dos registros do dia, vale o primeiro (``prefer`` põe na frente, por exemplo, as sessões que não
  vieram de uma sincronização externa);
- texto vazio na nota **só limpa** o campo no pedido explícito (``"sessao"`` em ``explicit``) — nunca numa edição geral.

**Rótulo da sessão (fatia 7c):** quando a ponte sabe dizer *onde/qual* foi a sessão (Akane: local e acompanhantes; Marin:
``ep. 11–12``; Mai: ``T2 · ep. 3–5``; Frieren: ``pág. 42–60``), o título na nota vira ``### <data> · <rótulo>`` e a chave da sessão passa a ser
**data + rótulo**. Dois registros no mesmo dia com rótulos diferentes deixam de ser "juntados e bloqueados": cada um tem o
seu bloco na nota e a nota grava no registro certo. ``SessionTable.labels`` devolve ``{id da linha: rótulo}``.

Nunca apaga linhas (FR-022).

Usage:
    >>> spec = SessionTable("reading_logs", "book_id", "date", "session_notes")
    >>> warnings = apply_sessions(cur, spec, book_id, parsed.sessions, explicit, noun="leitura", page="do livro")
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from agents.kurisu.notes.paths import normalize


@dataclass(frozen=True)
class SessionTable:
    """Onde o agente guarda o texto de cada sessão. Os nomes vêm das pontes (constantes), nunca de entrada do usuário."""

    table: str
    fk: str                 # coluna que liga a sessão ao item
    date_col: str           # coluna DATE da sessão
    text_col: str           # coluna com o texto
    prefer: str = ""        # trecho de ORDER BY que vem antes de created_at (ex.: "(source = 'mal_sync'),")
    on_write: Callable[[object, str], None] | None = None   # chamado (cur, item_id) antes de gravar
    labels: Callable[[object, list], dict] | None = None    # (cur, ids das linhas) -> {id: rótulo}; sem ele não há rótulo
    active_filter: str = ""  # SQL fixo da ponte, para tabelas com exclusão lógica


def label_key(label: str | None) -> str:
    """Forma de comparar rótulos: sem acento, caixa nem espaços repetidos."""
    return " ".join(normalize(label or "").split())


def format_range(start: int | None, end: int | None, count: int | None, prefix: str, plural: str | None = None) -> str:
    """Formatar intervalo de episódios/páginas para o rótulo da sessão (ex.: ``ep. 1–3``, ``pág. 42``, ``2 eps.``)."""
    if start is not None and end is not None:
        return f"{prefix} {start}" if start == end else f"{prefix} {start}–{end}"
    if start is not None:
        return f"{prefix} {start}"
    if end is not None:
        return f"{prefix} {end}"
    if count:
        return f"{count} {prefix if count == 1 else (plural or prefix)}"
    return ""


def group_sessions_by_day(rows: Iterable[tuple]) -> list[tuple]:
    """``[(data, texto[, rótulo])]`` em ordem → um texto por (dia, rótulo) (vários registros iguais, juntos por linha em
    branco). Vazios saem. Sem rótulo a saída é ``(data, texto)``; com rótulo, ``(data, texto, rótulo)``."""
    # Agrupa mantendo a grafia original do primeiro rótulo visto (`shown`), usando a chave normalizada para colapsar variantes.
    groups: dict[tuple[str, str], list[str]] = {}
    shown: dict[tuple[str, str], str] = {}
    for row in rows:
        day, text = row[0], row[1]
        label = (row[2] if len(row) > 2 else "") or ""
        if (text or "").strip():
            key = (day, label_key(label))
            groups.setdefault(key, []).append(text.strip())
            shown.setdefault(key, label.strip())
    out: list[tuple] = []
    for key, parts in groups.items():
        text = "\n\n".join(parts)
        out.append((key[0], text, shown[key]) if shown[key] else (key[0], text))
    return out


def snapshot_sessions(cur, spec: SessionTable, item_id: str) -> list[tuple]:
    """Sessões com texto do item, já agrupadas por (dia, rótulo) — o que a ponte põe em ``snapshot["sessions"]``."""
    cur.execute(
        f"SELECT id, {spec.date_col}::text AS date, {spec.text_col} AS text FROM {spec.table} "  # noqa: S608
        f"WHERE {spec.fk} = %s {spec.active_filter} AND {spec.text_col} IS NOT NULL AND btrim({spec.text_col}) <> '' "
        f"ORDER BY {spec.date_col}, created_at, id",
        (item_id,),
    )
    rows = cur.fetchall()
    # Só consulta rótulos se a ponte suportar e houver linhas com texto (evita query vazia).
    labels = spec.labels(cur, [r["id"] for r in rows]) if (spec.labels and rows) else {}
    return group_sessions_by_day((r["date"], r["text"], labels.get(r["id"], "")) for r in rows if r.get("date"))


def apply_sessions(cur, spec: SessionTable, item_id: str, sessions: list, explicit: set[str], *, noun: str = "sessão",
                   page: str = "do item") -> list[str]:
    """Gravar no agente o texto das sessões da nota. Devolve os avisos do que foi pulado."""
    # Para cada sessão (### data) da nota: acha o registro do agente naquele dia e só grava se houver exatamente um alvo claro.
    warnings: list[str] = []
    for s in sessions:
        cur.execute(
            f"SELECT id, {spec.text_col} AS text FROM {spec.table} WHERE {spec.fk} = %s AND {spec.date_col} = %s {spec.active_filter} "  # noqa: S608
            f"ORDER BY {spec.prefer} created_at, id",
            (item_id, s.date),
        )
        rows = cur.fetchall()
        # Sem registro naquele dia a nota nunca cria sessão no agente (FR-022): o texto fica só na nota, com aviso.
        if not rows:
            if s.text:
                warnings.append(f"Não há {noun} registrada em {s.date}: o texto fica só na nota.")
            continue
        rows, skip = _rows_of_title(cur, spec, rows, getattr(s, "place", ""), s.date, noun, page)
        if skip:
            warnings.append(skip)
            continue
        # Mais de um registro já preenchido no mesmo dia/rótulo gera ambiguidade: não sobrescreve.
        with_text = [r for r in rows if (r["text"] or "").strip()]
        if len(with_text) > 1:
            warnings.append(f"Há mais de uma {noun} com texto em {s.date}: edite pela página {page}.")
            continue
        # Escolhe o registro a atualizar: o único com texto; se nenhum tem, o primeiro (a ordem vem de `prefer`).
        target = with_text[0] if with_text else rows[0]
        old = (target["text"] or "").strip()
        # Nada mudou, ou a nota está vazia numa edição geral (não é pedido explícito de limpar): não mexe no agente.
        if s.text == old or (not s.text and "sessao" not in explicit):
            continue
        if spec.on_write:
            spec.on_write(cur, item_id)
        cur.execute(f"UPDATE {spec.table} SET {spec.text_col} = %s WHERE id = %s", (s.text or None, target["id"]))  # noqa: S608
    return warnings


def _rows_of_title(cur, spec: SessionTable, rows: list, place: str, day: str, noun: str, page: str) -> tuple[list, str]:
    """Dos registros do dia, os que o título ``### data · lugar`` da nota designa. Sem rótulo na ponte, ou título sem lugar,
    vale o dia inteiro (regra antiga). Lugar que não bate: se o dia tem um rótulo só, o usuário apenas renomeou o título;
    com vários, não dá para saber qual é — avisa e não mexe."""
    if not spec.labels or not (place or "").strip():
        return rows, ""
    labels = spec.labels(cur, [r["id"] for r in rows])
    wanted = label_key(place)
    chosen = [r for r in rows if label_key(labels.get(r["id"], "")) == wanted]
    if chosen:
        return chosen, ""
    # Se nenhum registro bateu com o rótulo, aceita o dia inteiro quando há no máximo 1 rótulo distinto
    # (caso em que o usuário apenas editou o subtítulo da sessão na nota).
    relevant = [r for r in rows if (r["text"] or "").strip()] or rows       # registros sem texto não disputam o dia
    if len({label_key(labels.get(r["id"], "")) for r in relevant}) <= 1:
        return rows, ""
    return [], f"Não achei a {noun} “{place}” em {day}: edite pela página {page}."
