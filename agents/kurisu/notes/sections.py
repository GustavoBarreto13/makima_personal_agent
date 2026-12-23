"""Motor PURO das seções de uma nota de item de agente (spec 080, fatia 3): sem banco, sem rede.

Uma nota ligada a um livro/filme/anime/série/pessoa tem o formato de ``contracts/note-format.md``::

    ---
    agente: frieren
    tipo: book
    id: 5c2f…
    ---
    # Título

    ## Resenha
    texto…

    ## Marcações
    > [!QUOTE|rosa] Pág. 27
    > trecho

    ## Sessões
    ### 2 de dez. de 2026 · casa
    texto da sessão

    ## Anotações

Este módulo LÊ essas seções (``parse_item_note``) e ESCREVE numa seção sem tocar no resto (``replace_section``,
``set_session``). Texto fora das seções conhecidas (introdução, links, seções do usuário) é preservado.
Seção ausente = ``None`` (nunca "vazia"): quem sincroniza só age sobre o que existe (FR-022).

Usage:
    >>> p = parse_item_note("# Dune\\n\\n## Resenha\\n\\nÓtimo.\\n", default_year=2026)
    >>> p.review
    'Ótimo.'
    >>> parse_session_date("2 de dez.", 2026)
    '2026-12-02'
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from agents.kurisu.notes import line_endings, mdparse
from agents.kurisu.notes.paths import normalize

# Ordem canônica das seções (usada para inserir uma seção nova no lugar certo).
ORDER = ("resenha", "marcacoes", "sessoes", "anotacoes", "interacoes", "cofre", "estantes")
TITLES = {
    "resenha": "Resenha",
    "marcacoes": "Marcações",
    "sessoes": "Sessões",
    "anotacoes": "Anotações",
    "interacoes": "Interações",
    "cofre": "Cofre",
    "estantes": "Estantes",
}

# Cartões (spec 080 fatia 7): o que vem de um agente (marcações, sessões, anotações/interações da Komi, cofre da Akane,
# estantes da Frieren) mora num bloco de callout ``> [!marcacoes] Marcações`` que o usuário arrasta para qualquer ponto
# da nota. O conteúdo de dentro (sem o ``> `` externo) é IGUAL ao corpo da seção antiga, então o resto do motor não muda.
# Texto livre (resenha, anotações do filme) continua em seção ``##``.
CARD_KEYS = ("marcacoes", "sessoes", "anotacoes", "interacoes", "cofre", "estantes")
DEFAULT_CARDS = ("marcacoes", "sessoes")    # viram cartão por padrão; "anotacoes" só nas pontes que declaram CARD_KEYS
COLORS = ("rosa", "amarelo", "verde", "azul", "laranja")
DEFAULT_COLOR = "amarelo"

_MONTHS = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
_MONTH_ABBR = ["jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."]

# Expressões regulares para cabeçalhos, citações, cartões e formatos de data aceitos em sessões.
_HEAD_RE = re.compile(r"^(#{2,3})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_QUOTE_RE = re.compile(r"^>[ \t]*\[!QUOTE(?:\|([^\]\s]+))?\][ \t]*(.*)$", re.I)
_QUOTE_ID_RE = re.compile(r"\s*<!--\s*q:([A-Za-z0-9_-]{1,64})\s*-->\s*")
_CARD_RE = re.compile(r"^>[ \t]*\[!([^\]\s|]+)\][+-]?(?:[ \t].*)?$")
_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_SLASH_RE = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?$")
_LONG_RE = re.compile(r"^(\d{1,2})\s+de\s+([a-z]+)\.?(?:\s+de\s+(\d{4}))?$")


# ── datas ────────────────────────────────────────────────────────────────────────────────────────────────────


def parse_session_date(text: str, default_year: int) -> str | None:
    """Data de um título ``### …`` → ``AAAA-MM-DD`` ou ``None`` (trecho livre).

    Aceita ``02/12/2026``, ``02/12``, ``2 de dez.``, ``2 de dezembro de 2026`` e ``2026-12-02``.
    Sem ano usa ``default_year``. Datas impossíveis (31/02) devolvem ``None``.
    """
    # Tenta os 3 formatos na ordem: ISO (AAAA-MM-DD), barra (DD/MM[/AA]) e extenso ("2 de dez.").
    raw = normalize(text)
    year = month = day = None
    m = _ISO_RE.match(raw)
    if m:
        year, month, day = int(m[1]), int(m[2]), int(m[3])
    else:
        m = _SLASH_RE.match(raw)
        if m:
            day, month = int(m[1]), int(m[2])
            year = default_year if not m[3] else (int(m[3]) + 2000 if len(m[3]) == 2 else int(m[3]))
        else:
            m = _LONG_RE.match(raw)
            if m:
                word = m[2]
                idx = next((i for i, name in enumerate(_MONTHS) if len(word) >= 3 and name.startswith(word)), None)
                if idx is None:
                    return None
                day, month = int(m[1]), idx + 1
                year = int(m[3]) if m[3] else default_year
    if year is None:
        return None
    # Valida no calendário real para rejeitar datas impossíveis (ex.: 31/02).
    try:
        return dt.date(year, month, day).isoformat()
    except (ValueError, TypeError):
        return None


def format_session_date(iso: str) -> str:
    """``2026-12-02`` → ``2 de dez. de 2026`` (sempre com ano: o título não depende do ano da nota)."""
    d = dt.date.fromisoformat(iso)
    return f"{d.day} de {_MONTH_ABBR[d.month - 1]} de {d.year}"


# ── leitura ──────────────────────────────────────────────────────────────────────────────────────────────────


@dataclass
class Session:
    """Uma sessão (leitura/exibição) da nota: data, local, texto e o título original."""
    date: str            # AAAA-MM-DD
    place: str           # o que vem depois de "·" no título ('' se não houver)
    text: str
    heading: str         # título original, sem os ###


@dataclass
class Quote:
    """Uma marcação/citação do livro: cor, página, texto e id opcional."""
    color: str
    page: int | None
    text: str
    id: str | None = None


@dataclass
class ParsedItemNote:
    """Nota de item já lida: resenha, sessões, citações, anotações e o que não coube em nenhum lugar (``loose``)."""
    review: str | None = None                       # None = seção ausente
    sessions: list[Session] = field(default_factory=list)
    loose: list[tuple[str, str]] = field(default_factory=list)   # (título, texto) de ### sem data válida
    quotes: list[Quote] | None = None               # None = seção ausente
    notes: str | None = None                        # "Anotações"
    has_sessions_section: bool = False


def _split(md: str) -> tuple[list[str], list[str]]:
    """Linhas do texto e linhas do texto SEM código nem frontmatter (mesmo tamanho): os cabeçalhos vêm da segunda."""
    md = md or ""
    return md.split("\n"), mdparse._masked(md).split("\n")  # noqa: SLF001 — mesmo módulo de domínio


def _h2(masked: list[str]) -> list[tuple[int, str]]:
    """Posições e títulos das linhas ``## …`` (ignorando código e frontmatter já mascarados)."""
    out = []
    for i, line in enumerate(masked):
        m = _HEAD_RE.match(line)
        if m and len(m[1]) == 2:
            out.append((i, normalize(m[2])))
    return out


def _key_of(name: str) -> str:
    """Mapear o nome da seção (singular/plural) para a chave canônica; "" se desconhecido"""
    return {"resenha": "resenha", "sessoes": "sessoes", "sessao": "sessoes", "marcacoes": "marcacoes", "marcacao": "marcacoes",
            "anotacoes": "anotacoes", "anotacao": "anotacoes"}.get(name, "")


def find_section(md: str, key: str) -> tuple[int, int] | None:
    """``(linha do cabeçalho, linha seguinte ao fim)`` da seção ``key``; o fim é o próximo ``##`` ou o fim do texto."""
    lines, masked = _split(md)
    heads = _h2(masked)
    for n, (i, name) in enumerate(heads):
        if _key_of(name) == key:
            end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
            return i, end
    return None


def _trim(lines: list[str]) -> str:
    """Junta linhas tirando as vazias do começo e do fim."""
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[start:end])


def find_cards(md: str) -> list[tuple[str, int, int]]:
    """Cartões da nota: ``(chave, linha do cabeçalho, linha seguinte ao fim)``, na ordem em que aparecem. Um cartão é o
    ``> [!chave]`` e as linhas seguintes que também começam com ``>`` (uma linha em branco o encerra); fora de código;
    só o PRIMEIRO de cada chave vale (um segundo vira texto comum)."""
    lines, masked = _split(md)
    out: list[tuple[str, int, int]] = []
    # Só o primeiro cartão de cada chave é reconhecido; duplicatas permanecem como texto comum.
    seen: set[str] = set()
    i = 0
    while i < len(lines):
        m = _CARD_RE.match(masked[i].rstrip("\r"))
        key = normalize(m[1]) if m else ""
        if key in CARD_KEYS:
            j = i + 1
            while j < len(lines) and lines[j].startswith(">"):
                j += 1
            if key not in seen:
                out.append((key, i, j))
                seen.add(key)
            i = j
        else:
            i += 1
    return out


def find_card(md: str, key: str) -> tuple[int, int] | None:
    """Posição (início, fim) do primeiro cartão com a chave dada, ou ``None``."""
    return next(((s, e) for k, s, e in find_cards(md) if k == key), None)


def render_card(key: str, content: str) -> list[str]:
    """Linhas do cartão ``key`` com ``content`` dentro (vazio = só o cabeçalho)."""
    return [f"> [!{key}] {TITLES[key]}"] + [("> " + ln) if ln.strip() else ">" for ln in _body_lines(content)]


def card_inner(md: str, key: str) -> str | None:
    """Conteúdo do cartão sem o ``> `` externo (igual ao corpo da seção antiga) ou ``None`` se não há cartão."""
    span = find_card(md, key)
    if span is None:
        return None
    lines, _ = _split(md)
    return _trim([re.sub(r"^>[ \t]?", "", ln) for ln in lines[span[0] + 1:span[1]]])


def _cards_inside(md: str, start: int, end: int, skip: str | None = None) -> list[tuple[str, int, int]]:
    return [(k, s, e) for k, s, e in find_cards(md) if start <= s and e <= end and k != skip]


def get_section_text(md: str, key: str) -> str | None:
    """Texto da seção (sem o cabeçalho, sem linhas em branco nas pontas) ou ``None`` se ela não existe. Para as chaves de
    cartão, o conteúdo do cartão vence a seção antiga; numa seção de texto livre, os cartões que estiverem dentro dela
    (arrastados para lá) NÃO fazem parte do texto."""
    if key in CARD_KEYS:
        inner = card_inner(md, key)
        if inner is not None:
            return inner
    span = find_section(md, key)
    if span is None:
        return None
    lines, _ = _split(md)
    # Recorta cartões arrastados para dentro da seção livre para que não contaminem o texto dela.
    pieces: list[list[str]] = []
    pos = span[0] + 1
    for _, s, e in sorted(_cards_inside(md, span[0] + 1, span[1]), key=lambda c: c[1]):
        pieces.append(lines[pos:s])
        pos = e
    pieces.append(lines[pos:span[1]])
    return _trim(_assemble(pieces)) if len(pieces) > 1 else _trim(pieces[0])


def _h3_blocks(lines: list[str], masked: list[str], start: int, end: int) -> list[tuple[int, int, str]]:
    """Subseções ``###`` dentro de ``[start, end)``: ``(linha, fim, texto do título)``."""
    heads = []
    for i in range(start, end):
        m = _HEAD_RE.match(masked[i])
        if m and len(m[1]) == 3:
            heads.append((i, m[2].strip()))
    return [(i, heads[n + 1][0] if n + 1 < len(heads) else end, title) for n, (i, title) in enumerate(heads)]


def _split_heading(title: str) -> tuple[str, str]:
    """Separar o título "data · local" em (data, local)"""
    date_part, _, place = title.partition("·")
    return date_part.strip(), place.strip()


def parse_quotes(text: str) -> list[Quote]:
    """Citações ``> [!QUOTE|cor] Pág. N <!--q:ID-->`` + linhas ``> texto``. Parágrafos que não são citação são ignorados."""
    quotes: list[Quote] = []
    current: dict | None = None

    def close() -> None:
        """Fecha a citação em montagem e a guarda na lista."""
        nonlocal current
        if current is not None:
            body = "\n".join(current["lines"]).strip()
            if body:
                quotes.append(Quote(current["color"], current["page"], body, current["id"]))
        current = None

    for line in (text or "").split("\n"):
        m = _QUOTE_RE.match(line.strip("\r"))
        if m:
            close()
            color = normalize(m[1] or "")
            rest = m[2] or ""
            # Extrai o identificador oculto `<!--q:ID-->` antes de procurar o número da página no cabeçalho.
            id_m = _QUOTE_ID_RE.search(rest)
            qid = id_m[1] if id_m else None
            clean_rest = _QUOTE_ID_RE.sub(" ", rest).strip()
            page = re.search(r"(\d{1,5})", clean_rest)
            current = {"color": color if color in COLORS else DEFAULT_COLOR, "page": int(page[1]) if page else None,
                       "id": qid, "lines": []}
        elif current is not None and line.startswith(">"):
            current["lines"].append(re.sub(r"^>[ \t]?", "", line))
        else:
            close()
    close()
    return quotes


def _sessions_doc(body: str) -> str:
    """Corpo das sessões como um mini-documento com ``## Sessões`` na linha 0 (o motor de seções trabalha sobre ele,
    seja o texto de um cartão ou de uma seção antiga)."""
    return f"## {TITLES['sessoes']}\n\n{body}\n" if body else f"## {TITLES['sessoes']}\n"


def parse_item_note(md: str, default_year: int) -> ParsedItemNote:
    """Ler as seções de uma nota de item. ``default_year`` vale para datas sem ano (o ano em que a nota nasceu)."""
    out = ParsedItemNote()
    out.review = get_section_text(md, "resenha")
    out.notes = get_section_text(md, "anotacoes")
    q = get_section_text(md, "marcacoes")
    out.quotes = None if q is None else parse_quotes(q)
    sessions = get_section_text(md, "sessoes")      # cartão ou seção antiga: o mesmo corpo de ``###``
    if sessions is not None:
        tmp = _sessions_doc(sessions)
        lines, masked = _split(tmp)
        out.has_sessions_section = True
        for i, end, title in _h3_blocks(lines, masked, 1, len(lines)):
            date_text, place = _split_heading(title)
            text = _trim(lines[i + 1:end])
            iso = parse_session_date(date_text, default_year)
            if iso:
                out.sessions.append(Session(iso, place, text, title))
            else:
                out.loose.append((title, text))
    return out


# ── escrita ──────────────────────────────────────────────────────────────────────────────────────────────────


def _body_lines(content: str) -> list[str]:
    return content.strip("\n").split("\n") if content and content.strip() else []


def _join(before: list[str], block: list[str], after: list[str]) -> str:
    """Juntar ``before`` + ``block`` + ``after`` com UMA linha em branco entre as partes que têm texto. Só mexe nas
    bordas do bloco: o resto do texto (inclusive linhas em branco repetidas dentro de outras seções) fica como está."""
    head = list(before)
    while head and not head[-1].strip():
        head.pop()
    tail = list(after)
    while tail and not tail[0].strip():
        tail.pop(0)
    parts: list[str] = []
    for seg in (head, list(block), tail):
        if seg:
            parts += ([""] if parts else []) + seg
    return "\n".join(parts).rstrip("\n") + "\n"


def _assemble(parts: list[list[str]]) -> list[str]:
    """Juntar pedaços de linhas com UMA linha em branco entre os que têm texto (pontas em branco de cada um saem)."""
    out: list[str] = []
    for part in parts:
        start, end = 0, len(part)
        while start < end and not part[start].strip():
            start += 1
        while end > start and not part[end - 1].strip():
            end -= 1
        if end > start:
            out += ([""] if out else []) + part[start:end]
    return out


def _insert_point(md: str, key: str) -> int:
    """Linha onde entra uma região nova de ``key``: antes da primeira região conhecida (seção ou cartão) que vem depois
    na ordem canônica; senão no fim da nota."""
    lines, masked = _split(md)
    pos = ORDER.index(key)
    later = [i for i, name in _h2(masked) if _key_of(name) and ORDER.index(_key_of(name)) > pos]
    later += [s for k, s, _ in find_cards(md) if ORDER.index(k) > pos]
    return min(later) if later else len(lines)


def _replace_card(md: str, key: str, content: str, create_empty: bool = False) -> str:
    """Pôr ``content`` no cartão ``key``: troca o cartão onde ele está; senão converte a seção antiga NO LUGAR dela
    (cartões de outras chaves que estavam dentro dela ficam logo depois); senão cria na ordem canônica."""
    lines, _ = _split(md)
    block = render_card(key, content)
    card = find_card(md, key)
    if card:
        return _join(lines[:card[0]], block, lines[card[1]:])
    span = find_section(md, key)
    if span:
        foreign = [lines[s:e] for _, s, e in _cards_inside(md, span[0] + 1, span[1])]
        return _join(lines[:span[0]], _assemble([block] + foreign), lines[span[1]:])
    if not _body_lines(content) and not create_empty:
        return md
    at = _insert_point(md, key)
    return _join(lines[:at], block, lines[at:])


def _replace_in_section(md: str, key: str, content: str) -> str:
    """Trocar o texto livre de uma seção ``##``. Cartões que o usuário arrastou para dentro dela ficam onde estão: o
    texto novo ocupa o lugar do primeiro trecho de texto (os outros trechos esvaziam, porque ``get_section_text`` já
    os juntou). Seção ausente é criada na ordem canônica; ausente com conteúdo vazio continua ausente."""
    lines, masked = _split(md)
    span = find_section(md, key)
    body = _body_lines(content)
    # Preserva cartões arrastados dentro da seção livre: substitui apenas o primeiro segmento de texto.
    if span is not None:
        cards = sorted(_cards_inside(md, span[0] + 1, span[1]), key=lambda c: c[1])
        if not cards:
            block = [lines[span[0]]] + ([""] + body if body else [])
            return _join(lines[:span[0]], block, lines[span[1]:])
        segments: list[tuple[str, list[str]]] = []
        pos = span[0] + 1
        for _, s, e in cards:
            segments += [("text", lines[pos:s]), ("card", lines[s:e])]
            pos = e
        segments.append(("text", lines[pos:span[1]]))
        first = next((n for n, (kind, seg) in enumerate(segments) if kind == "text" and any(x.strip() for x in seg)), None)
        if first is None:
            segments.insert(0, ("text", body))
        else:
            segments = [(k, (body if n == first else []) if k == "text" else seg) for n, (k, seg) in enumerate(segments)]
        block = _assemble([[lines[span[0]]]] + [seg for _, seg in segments])
        return _join(lines[:span[0]], block, lines[span[1]:])
    if not body:
        return md
    at = _insert_point(md, key)
    return _join(lines[:at], [f"## {TITLES[key]}", ""] + body, lines[at:])


@line_endings.preserved
def replace_section(md: str, key: str, content: str, card: bool | None = None) -> str:
    """Trocar o conteúdo de uma região da nota (o resto fica como está).

    ``card`` diz se a região é um cartão (``None`` = o padrão da chave: marcações e sessões são cartões; resenha e
    anotações são texto livre numa seção). Se já existe um cartão da chave, ele é o que se atualiza. Região ausente é
    criada na ordem canônica; ausente com conteúdo vazio continua ausente."""
    md = md or ""
    as_card = (key in DEFAULT_CARDS) if card is None else card
    if key in CARD_KEYS and (as_card or find_card(md, key)):
        return _replace_card(md, key, content)
    return _replace_in_section(md, key, content)


@line_endings.preserved
def to_cards(md: str, extra_keys: tuple[str, ...] = ()) -> str:
    """Converter no lugar as seções antigas (``## Marcações``, ``## Sessões`` e, se a ponte pede, ``## Anotações``) em
    cartões. Idempotente: quem já é cartão, ou não existe, não muda. Usada pela migração."""
    for key in DEFAULT_CARDS + tuple(k for k in extra_keys if k not in DEFAULT_CARDS):
        if find_card(md, key) is None and find_section(md, key) is not None:
            md = _replace_card(md, key, get_section_text(md, key) or "", create_empty=True)
    return md


def _remove_region(md: str, key: str) -> str:
    """Tirar a região inteira (cartão ou seção) — cartões de outras chaves que estavam dentro da seção ficam."""
    lines, _ = _split(md)
    card = find_card(md, key) if key in CARD_KEYS else None
    if card:
        return _join(lines[:card[0]], [], lines[card[1]:])
    span = find_section(md, key)
    if span is None:
        return md
    foreign = [lines[s:e] for _, s, e in _cards_inside(md, span[0] + 1, span[1])]
    return _join(lines[:span[0]], _assemble(foreign), lines[span[1]:])


def _session_heading(iso: str, place: str | None) -> str:
    return f"### {format_session_date(iso)}" + (f" · {place}" if place else "")


def _place_key(place: str) -> str:
    return " ".join(normalize(place or "").split())


def _block_of_session(same: list, place: str | None, sole: bool | None) -> tuple[tuple | None, bool]:
    """Qual dos blocos da mesma data recebe o texto. Sem lugar: o primeiro (``sole=False`` — o dia tem outros registros
    com rótulo —, só um bloco sem lugar; sem ele nasce um novo). Com lugar: o de título igual; senão um bloco sem lugar
    (que passa a ter o lugar no título — o segundo valor é ``True``); senão, se o dia tem um registro só (``sole=True``)
    e um bloco só, o bloco que o usuário já tinha (ele retitulou). Nada disso → ``None`` (nasce um bloco novo)."""
    if not same:
        return None, False
    if not (place or "").strip():
        if sole is False:
            return next((b for b in same if not _split_heading(b[2])[1]), None), False
        return same[0], False
    wanted = _place_key(place)
    exact = next((b for b in same if _place_key(_split_heading(b[2])[1]) == wanted), None)
    if exact:
        return exact, False
    empty = next((b for b in same if not _split_heading(b[2])[1]), None)
    if empty and sole is not False:         # com outros registros no dia, o bloco sem lugar pode ser de um deles
        return empty, True
    return (same[0], False) if sole is True and len(same) == 1 else (None, False)


def _set_session_doc(md: str, iso: str, text: str, place: str | None, year: int, sole: bool | None = None) -> str:
    """``set_session`` sobre um mini-documento que já tem ``## Sessões`` (ver ``_sessions_doc``)."""
    has_text = bool((text or "").strip())
    lines, masked = _split(md)
    start, end = find_section(md, "sessoes")  # type: ignore[misc]
    blocks = _h3_blocks(lines, masked, start + 1, end)
    same = [b for b in blocks if parse_session_date(_split_heading(b[2])[0], year) == iso]
    pick, relabel = _block_of_session(same, place, sole)
    if pick:
        i, b_end, _title = pick
        head = f"{lines[i]} · {place.strip()}" if relabel and has_text else lines[i]
        return _join(lines[:i], [head] + ([""] + _body_lines(text) if has_text else []), lines[b_end:])
    if not has_text:
        return md
    # Mantém ordem cronológica das subseções `###` inserindo antes da primeira data maior que `iso`.
    after = next((i for i, _, title in blocks if (parse_session_date(_split_heading(title)[0], year) or "9999-99-99") > iso), None)
    at = after if after is not None else end
    return _join(lines[:at], [_session_heading(iso, place), ""] + _body_lines(text), lines[at:])


@line_endings.preserved
def set_session(md: str, iso: str, text: str, place: str | None = None, default_year: int | None = None,
                sole: bool | None = None) -> str:
    """Escrever o texto da sessão de ``iso``: troca o corpo da subseção daquela data (mantendo o título que o usuário
    escreveu) ou cria ``### data · lugar`` em ordem cronológica. Texto vazio numa data que não existe não cria nada. As
    sessões vivem no cartão ``[!sessoes]`` (uma seção ``## Sessões`` antiga é convertida em cartão quando algo muda).

    ``place`` é o rótulo da sessão (local, ``ep 11–12``…): com ele, duas sessões do mesmo dia têm blocos separados — o de
    título igual recebe o texto, um bloco sem lugar passa a ter o lugar no título e, se ``sole=True`` (o dia só tem este
    registro), o único bloco que já existe é reaproveitado mesmo com outro título. ``sole=False``: o dia tem outros registros
    (sessão sem rótulo só usa bloco sem lugar). ``None``: não se sabe (regra antiga)."""
    md = md or ""
    year = default_year or int(iso[:4])
    current = get_section_text(md, "sessoes") or ""
    new_doc = _set_session_doc(_sessions_doc(current), iso, text or "", place, year, sole)
    new = get_section_text(new_doc, "sessoes") or ""
    return md if new == current else replace_section(md, "sessoes", new, card=True)


@line_endings.preserved
def remove_card(md: str, key: str) -> str:
    """Tirar o cartão (ou a seção) ``key`` da nota; sem ele, nada muda."""
    return _remove_region(md or "", key)


@line_endings.preserved
def remove_session(md: str, iso: str, default_year: int | None = None) -> str:
    """Tirar das sessões a subseção ``###`` da data ``iso`` (título e texto). Usada quando a sessão muda de dia no
    agente: o texto passa a viver na data nova e a antiga não fica com uma cópia velha. Sem a data, nada muda."""
    md = md or ""
    current = get_section_text(md, "sessoes")
    if current is None:
        return md
    year = default_year or int(iso[:4])
    doc = _sessions_doc(current)
    lines, masked = _split(doc)
    for i, b_end, title in _h3_blocks(lines, masked, 1, len(lines)):
        if parse_session_date(_split_heading(title)[0], year) == iso:
            new = get_section_text(_join(lines[:i], [], lines[b_end:]), "sessoes") or ""
            return replace_section(md, "sessoes", new, card=True)
    return md


def render_quote(q: Quote) -> str:
    """Escreve uma citação no formato de callout do Obsidian."""
    head = f"> [!QUOTE|{q.color}]" + (f" Pág. {q.page}" if q.page else "") + (f" <!--q:{q.id}-->" if q.id else "")
    body = [("> " + ln) if ln.strip() else ">" for ln in q.text.strip().split("\n")]
    return "\n".join([head] + body)


def render_quotes(quotes: list[Quote]) -> str:
    """Escreve várias citações separadas por linha em branco."""
    return "\n\n".join(render_quote(q) for q in quotes)


def _ensure(md: str, key: str, card: bool = False) -> str:
    """Garantir o cabeçalho da seção (ou o cartão), mesmo vazio, na ordem canônica."""
    if card:
        return _replace_card(md, key, "", create_empty=True) if find_card(md, key) is None and find_section(md, key) is None else md
    if find_section(md, key) is not None:
        return md
    lines, _ = _split(md)
    at = _insert_point(md, key)
    return _join(lines[:at], [f"## {TITLES[key]}"], lines[at:])


@line_endings.preserved
def set_entity_frontmatter(md: str, agent: str, entity_type: str, entity_id: str) -> str:
    """Gravar ``agente``, ``tipo`` e ``id`` no frontmatter da nota, preservando outras chaves já presentes."""
    raw, rest = mdparse.split_frontmatter(md or "")
    header = [f"agente: {agent}", f"tipo: {entity_type}", f"id: {entity_id}"]
    if raw is None:
        return "---\n" + "\n".join(header) + "\n---\n" + rest
    kept = [ln for ln in raw.splitlines() if not re.match(r"^\s*(?:agente|tipo|id)\s*:", ln)]
    return "---\n" + "\n".join(header + kept) + "\n---\n" + rest


def _unpack_session(entry: tuple) -> tuple[str, str, str | None]:
    """Padronizar a sessão para (data, texto, local ou None)"""
    if len(entry) >= 3:
        return entry[0], entry[1], (entry[2] or None)
    return entry[0], entry[1], None


def render_new_note(title: str, agent: str, entity_type: str, entity_id: str, *, review: str = "", quotes: list[Quote] | None = None,
                    sessions: list[tuple] | None = None, notes: str | None = None, with_notes_section: bool = False,
                    with_review: bool = True, card_keys: tuple[str, ...] = ()) -> str:
    """Texto de uma nota de item recém-criada: frontmatter, ``# Título``, a seção ``## Resenha`` (sempre, para o usuário
    ter onde escrever, salvo ``with_review=False`` — itens que só têm anotações, como o filme da Akane) e os cartões
    que têm conteúdo (marcações, sessões). ``## Anotações`` só quando pedida ou com texto; nas pontes cuja lista de
    anotações é um cartão (Komi: ``card_keys=("anotacoes",)``) ela nasce como cartão."""
    front = f"---\nagente: {agent}\ntipo: {entity_type}\nid: {entity_id}\n---\n"
    md = f"{front}# {title.strip() or 'Sem título'}\n"
    if with_review or review:
        md = _ensure(replace_section(md, "resenha", review or ""), "resenha")
    if quotes:
        md = replace_section(md, "marcacoes", render_quotes(quotes))
    for entry in sorted(sessions or [], key=lambda s: s[0]):
        iso, text, place = _unpack_session(entry)
        md = set_session(md, iso, text, place=place, sole=sum(1 for x in sessions if x[0] == iso) == 1)
    if notes or with_notes_section:
        as_card = "anotacoes" in card_keys
        md = _ensure(replace_section(md, "anotacoes", notes or "", card=as_card), "anotacoes", card=as_card)
    return md.rstrip("\n") + "\n"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


@line_endings.preserved
def remove_quote(md: str, text: str, quote_id: str | None = None) -> str:
    """Tirar de ``## Marcações`` a citação com esse ``quote_id`` ou texto (apagar a marcação na página do item a tira da
    nota também, senão a próxima gravação da nota a traria de volta). Só essa citação muda; a seção é reescrita no formato padrão."""
    current = get_section_text(md, "marcacoes")
    if current is None:
        return md
    quotes = parse_quotes(current)
    wanted = _norm_text(text)
    # Prioriza remoção por id (<!--q:ID-->) quando presente; sem id, faz fallback pelo texto normalizado.
    if quote_id and any(q.id == quote_id for q in quotes):
        kept = [q for q in quotes if q.id != quote_id]
    else:
        kept = [q for q in quotes if _norm_text(q.text) != wanted]
    if len(kept) == len(quotes):
        return md
    if not kept:
        return _remove_region(md, "marcacoes")
    return replace_section(md, "marcacoes", render_quotes(kept))
