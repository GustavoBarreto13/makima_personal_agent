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

from agents.kurisu.notes import mdparse
from agents.kurisu.notes.paths import normalize

# Ordem canônica das seções (usada para inserir uma seção nova no lugar certo).
ORDER = ("resenha", "marcacoes", "sessoes", "anotacoes")
TITLES = {"resenha": "Resenha", "marcacoes": "Marcações", "sessoes": "Sessões", "anotacoes": "Anotações"}
COLORS = ("rosa", "amarelo", "verde", "azul", "laranja")
DEFAULT_COLOR = "amarelo"

_MONTHS = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
_MONTH_ABBR = ["jan.", "fev.", "mar.", "abr.", "mai.", "jun.", "jul.", "ago.", "set.", "out.", "nov.", "dez."]

_HEAD_RE = re.compile(r"^(#{2,3})[ \t]+(.+?)[ \t]*#*[ \t]*$")
_QUOTE_RE = re.compile(r"^>[ \t]*\[!QUOTE(?:\|([^\]\s]+))?\][ \t]*(.*)$", re.I)
_ISO_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_SLASH_RE = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?$")
_LONG_RE = re.compile(r"^(\d{1,2})\s+de\s+([a-z]+)\.?(?:\s+de\s+(\d{4}))?$")


# ── datas ────────────────────────────────────────────────────────────────────────────────────────────────────


def parse_session_date(text: str, default_year: int) -> str | None:
    """Data de um título ``### …`` → ``AAAA-MM-DD`` ou ``None`` (trecho livre).

    Aceita ``02/12/2026``, ``02/12``, ``2 de dez.``, ``2 de dezembro de 2026`` e ``2026-12-02``.
    Sem ano usa ``default_year``. Datas impossíveis (31/02) devolvem ``None``.
    """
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
    date: str            # AAAA-MM-DD
    place: str           # o que vem depois de "·" no título ('' se não houver)
    text: str
    heading: str         # título original, sem os ###


@dataclass
class Quote:
    color: str
    page: int | None
    text: str


@dataclass
class ParsedItemNote:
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
    out = []
    for i, line in enumerate(masked):
        m = _HEAD_RE.match(line)
        if m and len(m[1]) == 2:
            out.append((i, normalize(m[2])))
    return out


def _key_of(name: str) -> str:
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
    start, end = 0, len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return "\n".join(lines[start:end])


def get_section_text(md: str, key: str) -> str | None:
    """Texto da seção (sem o cabeçalho, sem linhas em branco nas pontas) ou ``None`` se ela não existe."""
    span = find_section(md, key)
    if span is None:
        return None
    lines, _ = _split(md)
    return _trim(lines[span[0] + 1:span[1]])


def _h3_blocks(lines: list[str], masked: list[str], start: int, end: int) -> list[tuple[int, int, str]]:
    """Subseções ``###`` dentro de ``[start, end)``: ``(linha, fim, texto do título)``."""
    heads = []
    for i in range(start, end):
        m = _HEAD_RE.match(masked[i])
        if m and len(m[1]) == 3:
            heads.append((i, m[2].strip()))
    return [(i, heads[n + 1][0] if n + 1 < len(heads) else end, title) for n, (i, title) in enumerate(heads)]


def _split_heading(title: str) -> tuple[str, str]:
    date_part, _, place = title.partition("·")
    return date_part.strip(), place.strip()


def parse_quotes(text: str) -> list[Quote]:
    """Citações ``> [!QUOTE|cor] Pág. N`` + linhas ``> texto``. Parágrafos que não são citação são ignorados."""
    quotes: list[Quote] = []
    current: dict | None = None

    def close() -> None:
        nonlocal current
        if current is not None:
            body = "\n".join(current["lines"]).strip()
            if body:
                quotes.append(Quote(current["color"], current["page"], body))
        current = None

    for line in (text or "").split("\n"):
        m = _QUOTE_RE.match(line.strip("\r"))
        if m:
            close()
            color = normalize(m[1] or "")
            page = re.search(r"(\d{1,5})", m[2] or "")
            current = {"color": color if color in COLORS else DEFAULT_COLOR, "page": int(page[1]) if page else None, "lines": []}
        elif current is not None and line.startswith(">"):
            current["lines"].append(re.sub(r"^>[ \t]?", "", line))
        else:
            close()
    close()
    return quotes


def parse_item_note(md: str, default_year: int) -> ParsedItemNote:
    """Ler as seções de uma nota de item. ``default_year`` vale para datas sem ano (o ano em que a nota nasceu)."""
    lines, masked = _split(md)
    out = ParsedItemNote()
    out.review = get_section_text(md, "resenha")
    out.notes = get_section_text(md, "anotacoes")
    q = get_section_text(md, "marcacoes")
    out.quotes = None if q is None else parse_quotes(q)
    span = find_section(md, "sessoes")
    if span is not None:
        out.has_sessions_section = True
        for i, end, title in _h3_blocks(lines, masked, span[0] + 1, span[1]):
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
    if head:
        parts += head + [""]
    parts += block
    if tail:
        parts += [""] + tail
    return "\n".join(parts).rstrip("\n") + "\n"


def replace_section(md: str, key: str, content: str) -> str:
    """Trocar o conteúdo de uma seção (o resto da nota fica como está). Seção ausente é criada na ordem canônica;
    seção ausente com conteúdo vazio continua ausente."""
    md = md or ""
    lines, masked = _split(md)
    span = find_section(md, key)
    body = _body_lines(content)
    if span is not None:
        block = [lines[span[0]]] + ([""] + body if body else [])
        return _join(lines[:span[0]], block, lines[span[1]:])
    if not body:
        return md
    heads = _h2(masked)
    later = next((i for i, name in heads if _key_of(name) and ORDER.index(_key_of(name)) > ORDER.index(key)), None)
    at = later if later is not None else len(lines)
    return _join(lines[:at], [f"## {TITLES[key]}", ""] + body, lines[at:])


def _session_heading(iso: str, place: str | None) -> str:
    return f"### {format_session_date(iso)}" + (f" · {place}" if place else "")


def set_session(md: str, iso: str, text: str, place: str | None = None, default_year: int | None = None) -> str:
    """Escrever o texto da sessão de ``iso``: troca o corpo da subseção daquela data (mantendo o título que o usuário
    escreveu) ou cria ``### data`` em ordem cronológica. Texto vazio numa data que não existe não cria nada."""
    md = md or ""
    year = default_year or int(iso[:4])
    has_text = bool((text or "").strip())
    if find_section(md, "sessoes") is None:
        return replace_section(md, "sessoes", _session_heading(iso, place) + "\n\n" + text.strip()) if has_text else md
    lines, masked = _split(md)
    start, end = find_section(md, "sessoes")  # type: ignore[misc]
    blocks = _h3_blocks(lines, masked, start + 1, end)
    for i, b_end, title in blocks:
        if parse_session_date(_split_heading(title)[0], year) == iso:
            return _join(lines[:i], [lines[i]] + ([""] + _body_lines(text) if has_text else []), lines[b_end:])
    if not has_text:
        return md
    after = next((i for i, _, title in blocks if (parse_session_date(_split_heading(title)[0], year) or "9999-99-99") > iso), None)
    at = after if after is not None else end
    return _join(lines[:at], [_session_heading(iso, place), ""] + _body_lines(text), lines[at:])


def remove_session(md: str, iso: str, default_year: int | None = None) -> str:
    """Tirar de ``## Sessões`` a subseção ``###`` da data ``iso`` (título e texto). Usada quando a sessão muda de dia no
    agente: o texto passa a viver na data nova e a antiga não fica com uma cópia velha. Sem a data, nada muda."""
    md = md or ""
    span = find_section(md, "sessoes")
    if span is None:
        return md
    year = default_year or int(iso[:4])
    lines, masked = _split(md)
    for i, b_end, title in _h3_blocks(lines, masked, span[0] + 1, span[1]):
        if parse_session_date(_split_heading(title)[0], year) == iso:
            return _join(lines[:i], [], lines[b_end:])
    return md


def render_quote(q: Quote) -> str:
    head = f"> [!QUOTE|{q.color}]" + (f" Pág. {q.page}" if q.page else "")
    body = [("> " + ln) if ln.strip() else ">" for ln in q.text.strip().split("\n")]
    return "\n".join([head] + body)


def render_quotes(quotes: list[Quote]) -> str:
    return "\n\n".join(render_quote(q) for q in quotes)


def _ensure(md: str, key: str) -> str:
    """Garantir o cabeçalho da seção (mesmo vazia), na ordem canônica."""
    if find_section(md, key) is not None:
        return md
    lines, masked = _split(md)
    later = next((i for i, name in _h2(masked) if _key_of(name) and ORDER.index(_key_of(name)) > ORDER.index(key)), None)
    at = later if later is not None else len(lines)
    return _join(lines[:at], [f"## {TITLES[key]}"], lines[at:])


def render_new_note(title: str, agent: str, entity_type: str, entity_id: str, *, review: str = "", quotes: list[Quote] | None = None,
                    sessions: list[tuple[str, str]] | None = None, notes: str | None = None, with_notes_section: bool = False,
                    with_review: bool = True) -> str:
    """Texto de uma nota de item recém-criada: frontmatter, ``# Título`` e as seções que têm conteúdo
    (``## Resenha`` sempre, para o usuário ter onde escrever, salvo ``with_review=False`` — itens que só têm anotações,
    como o filme da Akane; ``## Anotações`` só quando pedida ou com texto)."""
    front = f"---\nagente: {agent}\ntipo: {entity_type}\nid: {entity_id}\n---\n"
    md = f"{front}# {title.strip() or 'Sem título'}\n"
    if with_review or review:
        md = _ensure(replace_section(md, "resenha", review or ""), "resenha")
    if quotes:
        md = replace_section(md, "marcacoes", render_quotes(quotes))
    for iso, text in sorted(sessions or []):
        md = set_session(md, iso, text)
    if notes or with_notes_section:
        md = _ensure(replace_section(md, "anotacoes", notes or ""), "anotacoes")
    return md.rstrip("\n") + "\n"


def _norm_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def remove_quote(md: str, text: str) -> str:
    """Tirar de ``## Marcações`` a citação com esse texto (apagar a marcação na página do item a tira da nota também,
    senão a próxima gravação da nota a traria de volta). Só essa citação muda; a seção é reescrita no formato padrão."""
    current = get_section_text(md, "marcacoes")
    if current is None:
        return md
    wanted = _norm_text(text)
    kept = [q for q in parse_quotes(current) if _norm_text(q.text) != wanted]
    if len(kept) == len(parse_quotes(current)):
        return md
    if not kept:
        span = find_section(md, "marcacoes")
        lines, _ = _split(md)
        return _join(lines[:span[0]], [], lines[span[1]:]) if span else md
    return replace_section(md, "marcacoes", render_quotes(kept))
