"""Motor PURO do Markdown do Caderno (sem banco, sem rede): frontmatter, título, tags, sumário e prévia.

Espelha ``webapp/frontend/src/design/core/notes.ts``: os dois lados rodam os MESMOS casos de
``specs/080-kurisu-caderno/fixtures/mdparse_cases.json`` (teste de paridade). Mudou aqui, mude lá.

Decisões (research.md R3): o frontmatter é lido com um parser mínimo e o bloco cru é preservado byte a
byte; só as chaves simples que a Makima usa são interpretadas.

Usage:
    >>> extract_tags('Oi #Projetos/Editor e #ideias')
    ['projetos/editor', 'ideias']
    >>> extract_title('# Plano\\n\\ntexto')
    'Plano'
"""

from __future__ import annotations

import re
import unicodedata

from agents.journal import markup as _markup
from agents.kurisu.notes.paths import fold_preserving

_FENCE_RE = re.compile(r"^(```|~~~)[^\n]*\n[\s\S]*?\n\1[^\n]*$", re.M)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_WIKILINK_RE = re.compile(r"!?\[\[[^\]\n]*\]\]")
# `\w` em Python (Unicode) equivale a letra, dígito ou `_`, igual ao [\p{L}\p{N}_] do TS.
_TAG_RE = re.compile(r"(?<![\w/#&])#([\w-]*(?:[^\W\d]|-)[\w-]*(?:/[\w-]+)*)")
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_WORD_RE = re.compile(r"[^\W_](?:[^\W_]|['’-])*")
# [[Alvo#Título|apelido]] e ![[embed]]: alvo sem `|`/`#`, título opcional, apelido opcional.
_LINK_RE = re.compile(r"(!?)\[\[([^\]\n|#]*)(?:#([^\]\n|]*))?(?:\|([^\]\n]*))?\]\]")
_MD_LINK_RE = re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)")
_TASK_RE = re.compile(r"^[ \t]*[-*+][ \t]+\[([ xX])\][ \t]+(.*)$", re.M)
_BLANK_RE = re.compile(r"[^\n]")
# Sintaxe do Obsidian que ninguém lê: o `%%` que abre/fecha um comentário e o id de bloco (`^txNotas`) no fim da linha.
# O id precisa vir depois de um espaço (ou sozinho na linha), para não cortar contas como `2^10`.
_COMMENT_MARK_RE = re.compile(r"%%")
_BLOCK_ID_RE = re.compile(r"(?:^|\s)\^[\w-]+$")
# Cor do texto/fundo (estilo Notion), no formato HTML que o Obsidian pinta sozinho:
# <span style="color:#D44C47">texto</span> e <mark style="background:#FDEBEC">texto</mark>.
# Uma linha só, sem aninhar o mesmo tipo. Espelho de COLOR_SPAN_RE em design/core/noteColors.ts.
_COLOR_RE = re.compile(r'<(span|mark) style="(?:color|background(?:-color)?):\s*#[0-9a-fA-F]{6};?">([^<\n]*?)</\1>')


def split_frontmatter(md: str) -> tuple[str | None, str]:
    """Separar o bloco ``---`` do topo: ``(bloco_cru_sem_delimitadores | None, corpo)``."""
    m = _FRONTMATTER_RE.match(md or "")
    if not m:
        return None, md or ""
    return m.group(1), (md or "")[m.end():]


def strip_frontmatter(md: str) -> str:
    """Devolve o texto sem o bloco de frontmatter ``---``."""
    return split_frontmatter(md)[1]


def _unquote(v: str) -> str:
    """Tirar aspas simples ou duplas que envolvem o valor"""
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_frontmatter(md: str) -> dict:
    """Chaves simples do frontmatter: ``chave: valor``, ``[a, b]`` ou itens ``- x``. Resto é ignorado."""
    raw, _ = split_frontmatter(md)
    if raw is None:
        return {}
    # Parser mínimo de YAML: suporta apenas escalares, listas inline `[a, b]` e listas `- item`.
    out: dict = {}
    current: str | None = None
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # Item de lista pertence à última chave lida (`current`).
        item = re.match(r"^\s+-\s+(.*)$", line) or re.match(r"^-\s+(.*)$", line)
        if item and current is not None:
            if not isinstance(out.get(current), list):
                out[current] = []
            out[current].append(_unquote(item.group(1)))
            continue
        kv = re.match(r"^([^\s:#][^:]*):\s*(.*)$", line)
        if not kv:
            continue
        current = kv.group(1).strip()
        value = kv.group(2).strip()
        if value == "":
            out[current] = ""
        elif value.startswith("[") and value.endswith("]"):
            out[current] = [_unquote(p) for p in value[1:-1].split(",") if p.strip()]
        else:
            # comentário no fim da linha (` # texto`) não faz parte do valor
            out[current] = _unquote(re.sub(r"\s+#.*$", "", value))
    return out


def strip_colors(md: str) -> str:
    """Tirar as etiquetas de cor (``<span style="color:#…">``/``<mark style="background:#…">``), mantendo o texto.

    Sem isto o ``#D44C47`` de dentro do estilo viraria uma #tag, e a prévia/busca mostrariam o HTML.

    Example:
        >>> strip_colors('um <span style="color:#D44C47">aviso</span> aqui')
        'um aviso aqui'
    """
    prev = None
    # Repete até estabilizar: um <mark> pode conter um <span> (cor do texto + cor do fundo no mesmo trecho).
    while prev != md:
        prev, md = md, _COLOR_RE.sub(r"\2", md)
    return md


def strip_code(md: str) -> str:
    """Tirar blocos e trechos de código, que nunca contam como texto da nota."""
    return _INLINE_CODE_RE.sub("", _FENCE_RE.sub("", md))


def extract_tags(md: str) -> list[str]:
    """Tags da nota (minúsculas, sem repetição, na ordem em que aparecem), fora de código e do frontmatter."""
    # Remove wikilinks antes de buscar #tags para que `[[Nota#seção]]` não vire uma tag `#seção`.
    text = _WIKILINK_RE.sub(" ", strip_code(strip_colors(strip_frontmatter(md))))
    seen: dict[str, None] = {}
    for m in _TAG_RE.finditer(text):
        seen.setdefault(m.group(1).lower(), None)
    return list(seen)


def plain_text(md: str) -> str:
    """Texto "de ler": sem sintaxe de link, wikilink, token de agente nem marcadores."""
    t = strip_code(strip_colors(md))
    t = re.sub(r"!\[\[[^\]\n]*\]\]", " ", t)
    t = re.sub(r"\[\[(?:[^\]|\n]*\|)?([^\]\n]*)\]\]", r"\1", t)
    t = re.sub(r"@?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", t)
    t = re.sub(r"^\s*(?:>\s*)+\[![a-z]+(?:\|[^\]\n]*)?\][+-]?\s*", "", t, flags=re.I | re.M)   # callout, inclusive aninhado (cartão > citação)
    t = re.sub(r"[#>*_~=|`]", " ", t)
    t = re.sub(r"^\s*[-+]\s+(\[[ xX]\]\s+)?", "", t, flags=re.M)
    return t


def word_count(md: str) -> int:
    """Conta as palavras do texto visível (sem frontmatter nem marcação)."""
    return len(_WORD_RE.findall(plain_text(strip_frontmatter(md))))


def reading_minutes(words: int) -> int:
    """Tempo de leitura em minutos (200 palavras/min, no mínimo 1)."""
    return max(1, round(words / 200))


def extract_title(md: str) -> str:
    """Título: o primeiro ``# Título``; senão a primeira linha com texto; senão "Sem título"."""
    body = strip_colors(strip_frontmatter(md))
    h1 = re.search(r"^#\s+(.+?)\s*#*\s*$", body, flags=re.M)
    if h1:
        return h1.group(1)
    for line in body.split("\n"):
        line = line.strip()
        if line:
            text = re.sub(r"\s+", " ", plain_text(line)).strip()[:80]
            return text or "Sem título"
    return "Sem título"


def preview(md: str, max_len: int = 110) -> str:
    """Prévia curta para a lista: o texto depois do título, limpo linha a linha (sem tags nem sintaxe de Markdown)."""
    lines = [l.strip() for l in strip_code(strip_colors(strip_frontmatter(md))).split("\n")]
    # Se houver um H1, começa a prévia logo depois dele para não repetir o título na lista.
    idx = next((i for i, l in enumerate(lines) if re.match(r"^#\s+", l)), -1)
    parts: list[str] = []
    for line in lines[idx + 1:]:
        # Fora: vazio, títulos, régua (---), separador de tabela (| --- | :-: |).
        if not line or re.match(r"^#{1,6}\s", line) or re.match(r"^[|:\s-]+$", line):
            continue
        # Só na prévia: o texto salvo continua com os marcadores (o Obsidian e o desenho precisam deles).
        line = _BLOCK_ID_RE.sub("", _COMMENT_MARK_RE.sub("", line).strip())
        clean = re.sub(r"\s+", " ", plain_text(_TAG_RE.sub("", line))).strip()
        if clean:
            parts.append(clean)
        if sum(len(x) + 1 for x in parts) > max_len * 2:
            break
    text = " ".join(parts)
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


def outline(md: str) -> list[dict]:
    """Sumário: só H1–H3 fora de bloco de código, com ``from`` (offset de caractere da linha)."""
    out: list[dict] = []
    in_fence: str | None = None
    offset = 0
    frontmatter_len = len(md or "") - len(strip_frontmatter(md))
    offset = frontmatter_len
    # Rastreia cercas de código (``` ou ~~~) linha a linha para não incluir comentários `#` como títulos.
    for line in strip_frontmatter(md).split("\n"):
        fence = re.match(r"^(```|~~~)", line)
        if fence:
            in_fence = fence.group(1) if in_fence is None else (None if in_fence == fence.group(1) else in_fence)
        elif in_fence is None:
            m = re.match(r"^(#{1,3})\s+(.+?)\s*#*\s*$", line)
            if m:
                out.append({"level": len(m.group(1)), "text": strip_colors(m.group(2)), "from": offset})
        offset += len(line) + 1
    return out


# ── links, menções e referências (fatia 2) ────────────────────────────────────────────────────────────────────


def _blank(m: re.Match) -> str:
    return _BLANK_RE.sub(" ", m.group(0))


def mask_code(md: str) -> str:
    """Trocar blocos e trechos de código por espaços, mantendo o tamanho (os offsets continuam valendo)."""
    return _INLINE_CODE_RE.sub(_blank, _FENCE_RE.sub(_blank, md or ""))


def _masked(md: str) -> str:
    """Texto sem código e sem o frontmatter, do mesmo tamanho do original."""
    md = md or ""
    text = mask_code(md)
    m = _FRONTMATTER_RE.match(md)
    if m:
        text = _BLANK_RE.sub(" ", text[: m.end()]) + text[m.end():]
    return text


def link_key(target: str) -> str:
    """Chave de um ``[[link]]``: nome do arquivo sem ``.md``, em minúsculas e NFC (acento é mantido)."""
    name = (target or "").strip().replace("\\", "/").split("/")[-1].strip()
    if name.lower().endswith(".md"):
        name = name[:-3]
    return unicodedata.normalize("NFC", name).lower().strip()


def _line_context(md: str, start: int, end: int, width: int = 240) -> str:
    """Trecho de até ``width`` caracteres em volta de uma posição, só da linha (contexto de um link)."""
    a = md.rfind("\n", 0, start) + 1
    b = md.find("\n", end)
    b = len(md) if b < 0 else b
    line = md[a:b]
    if len(line) <= width:
        return line.strip()
    lo = max(0, min(start - a - width // 3, len(line) - width))
    chunk = line[lo: lo + width].strip()
    return ("…" if lo > 0 else "") + chunk + ("…" if lo + width < len(line) else "")


def extract_links(md: str) -> list[dict]:
    """``[[links]]`` e ``![[embeds]]`` fora de código e do frontmatter, na ordem em que aparecem.

    Cada item: ``target`` (como escrito, sem ``#``/``|``), ``heading`` (ou ``None``), ``alias`` (ou ``None``),
    ``embed``, ``start``/``end`` (offsets no texto inteiro) e ``context`` (a linha em volta).
    """
    md = md or ""
    out: list[dict] = []
    for m in _LINK_RE.finditer(_masked(md)):
        out.append({
            "target": m.group(2).strip(),
            "heading": (m.group(3) or "").strip() or None,
            "alias": (m.group(4) or "").strip() or None,
            "embed": m.group(1) == "!",
            "start": m.start(),
            "end": m.end(),
            "context": _line_context(md, m.start(), m.end()),
        })
    return out


def extract_people(md: str) -> list[dict]:
    """Pessoas citadas com o token ``@[Nome](komi:id)`` (só as resolvidas, sem repetição)."""
    parsed = _markup.parse(_masked(md))
    seen: dict[str, dict] = {}
    for p in parsed.people:
        if p.person_id and p.person_id not in seen:
            seen[p.person_id] = {"id": p.person_id, "name": p.name}
    return list(seen.values())


def extract_refs(md: str) -> list[dict]:
    """Itens de outros agentes citados com ``[Rótulo](agente:tipo:id)``, sem repetição."""
    return [
        {"agent": r.agent, "entity_type": r.entity_type, "entity_id": r.entity_id, "label": r.label}
        for r in _markup.parse(_masked(md)).refs
    ]


def extract_tasks(md: str) -> list[dict]:
    """Itens ``- [ ]`` / ``- [x]`` fora de código, com o texto de cada um."""
    return [{"text": m.group(2).strip(), "done": m.group(1) != " "} for m in _TASK_RE.finditer(_masked(md))]


def rewrite_links(md: str, resolve) -> tuple[str, int]:
    """Reescrever o alvo dos ``[[links]]``/``![[embeds]]`` fora de código.

    Args:
        md: Texto da nota.
        resolve: ``resolve(link) -> novo_alvo | None`` (``link`` é um item de ``extract_links``);
            ``None`` ou o mesmo alvo mantém o link como está.

    Returns:
        ``(texto_novo, quantos_links_mudaram)``. ``#título``, ``|apelido`` e ``!`` são preservados.
    """
    out = md or ""
    changed = 0
    # Substitui de trás para frente para manter válidos os offsets (`start`/`end`) dos links anteriores.
    for link in reversed(extract_links(out)):
        new = resolve(link)
        if new is None or new == link["target"]:
            continue
        text = ("![[" if link["embed"] else "[[") + new
        if link["heading"]:
            text += "#" + link["heading"]
        if link["alias"]:
            text += "|" + link["alias"]
        text += "]]"
        out = out[: link["start"]] + text + out[link["end"]:]
        changed += 1
    return out, changed


def find_mentions(md: str, phrases: list[str]) -> list[dict]:
    """Trechos que citam alguma das frases (título, nome do arquivo) **sem** serem link.

    Casa sem acento e sem caixa, com borda de palavra. Ignora código, frontmatter, wikilinks, links Markdown e
    tokens de pessoa/agente. Devolve ``{start, end, text, phrase, context}`` em ordem, sem sobreposição.
    """
    md = md or ""
    text = _masked(md)
    # Mascara wikilinks e links Markdown para sugerir apenas menções ainda não linkadas.
    text = _MD_LINK_RE.sub(_blank, _LINK_RE.sub(_blank, text))
    folded = fold_preserving(text)
    cands: list[tuple[int, int, str]] = []
    # Ignora frases muito curtas (< 3 chars) para evitar falsos positivos em siglas/artigos.
    for phrase in {p.strip() for p in phrases if p and len(p.strip()) >= 3}:
        pattern = re.compile(r"(?<!\w)" + re.escape(fold_preserving(phrase)) + r"(?!\w)")
        cands += [(m.start(), m.end(), phrase) for m in pattern.finditer(folded)]
    # Ordena por posição inicial e, em empate, pela frase mais longa primeiro (greedy sem sobreposição).
    cands.sort(key=lambda c: (c[0], -(c[1] - c[0])))
    out: list[dict] = []
    last_end = -1
    for start, end, phrase in cands:
        if start < last_end:
            continue
        last_end = end
        out.append({"start": start, "end": end, "text": md[start:end], "phrase": phrase, "context": _line_context(md, start, end)})
    return out


def wrap_mention(md: str, start: int, end: int, target: str) -> str:
    """Transformar o trecho ``md[start:end]`` em ``[[alvo]]`` (ou ``[[alvo|trecho]]`` se o texto difere)."""
    seen = md[start:end]
    link = f"[[{target}]]" if seen == target else f"[[{target}|{seen}]]"
    return md[:start] + link + md[end:]
