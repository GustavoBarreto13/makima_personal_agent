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

_FENCE_RE = re.compile(r"^(```|~~~)[^\n]*\n[\s\S]*?\n\1[^\n]*$", re.M)
_INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
_WIKILINK_RE = re.compile(r"!?\[\[[^\]\n]*\]\]")
# `\w` em Python (Unicode) equivale a letra, dígito ou `_`, igual ao [\p{L}\p{N}_] do TS.
_TAG_RE = re.compile(r"(?<![\w/#&])#([\w-]*(?:[^\W\d]|-)[\w-]*(?:/[\w-]+)*)")
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
_WORD_RE = re.compile(r"[^\W_](?:[^\W_]|['’-])*")


def split_frontmatter(md: str) -> tuple[str | None, str]:
    """Separar o bloco ``---`` do topo: ``(bloco_cru_sem_delimitadores | None, corpo)``."""
    m = _FRONTMATTER_RE.match(md or "")
    if not m:
        return None, md or ""
    return m.group(1), (md or "")[m.end():]


def strip_frontmatter(md: str) -> str:
    return split_frontmatter(md)[1]


def _unquote(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_frontmatter(md: str) -> dict:
    """Chaves simples do frontmatter: ``chave: valor``, ``[a, b]`` ou itens ``- x``. Resto é ignorado."""
    raw, _ = split_frontmatter(md)
    if raw is None:
        return {}
    out: dict = {}
    current: str | None = None
    for line in raw.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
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


def strip_code(md: str) -> str:
    """Tirar blocos e trechos de código, que nunca contam como texto da nota."""
    return _INLINE_CODE_RE.sub("", _FENCE_RE.sub("", md))


def extract_tags(md: str) -> list[str]:
    """Tags da nota (minúsculas, sem repetição, na ordem em que aparecem), fora de código e do frontmatter."""
    text = _WIKILINK_RE.sub(" ", strip_code(strip_frontmatter(md)))
    seen: dict[str, None] = {}
    for m in _TAG_RE.finditer(text):
        seen.setdefault(m.group(1).lower(), None)
    return list(seen)


def plain_text(md: str) -> str:
    """Texto "de ler": sem sintaxe de link, wikilink, token de agente nem marcadores."""
    t = strip_code(md)
    t = re.sub(r"!\[\[[^\]\n]*\]\]", " ", t)
    t = re.sub(r"\[\[(?:[^\]|\n]*\|)?([^\]\n]*)\]\]", r"\1", t)
    t = re.sub(r"@?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", t)
    t = re.sub(r"^\s*>\s*\[![a-z]+\]\s*", "", t, flags=re.I | re.M)
    t = re.sub(r"[#>*_~=|`]", " ", t)
    t = re.sub(r"^\s*[-+]\s+(\[[ xX]\]\s+)?", "", t, flags=re.M)
    return t


def word_count(md: str) -> int:
    return len(_WORD_RE.findall(plain_text(strip_frontmatter(md))))


def reading_minutes(words: int) -> int:
    return max(1, round(words / 200))


def extract_title(md: str) -> str:
    """Título: o primeiro ``# Título``; senão a primeira linha com texto; senão "Sem título"."""
    body = strip_frontmatter(md)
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
    """Prévia curta para a lista: primeira linha de texto depois do título (sem tags)."""
    lines = [l.strip() for l in strip_code(strip_frontmatter(md)).split("\n")]
    idx = next((i for i, l in enumerate(lines) if re.match(r"^#\s+", l)), -1)
    rest = [l for l in lines[idx + 1:] if l and not re.match(r"^#{1,6}\s", l) and not re.match(r"^[|:-]+$", l)]
    joined = _TAG_RE.sub("", " ".join(rest))
    text = re.sub(r"\s+", " ", plain_text(joined)).strip()
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


def outline(md: str) -> list[dict]:
    """Sumário: só H1–H3 fora de bloco de código, com ``from`` (offset de caractere da linha)."""
    out: list[dict] = []
    in_fence: str | None = None
    offset = 0
    frontmatter_len = len(md or "") - len(strip_frontmatter(md))
    offset = frontmatter_len
    for line in strip_frontmatter(md).split("\n"):
        fence = re.match(r"^(```|~~~)", line)
        if fence:
            in_fence = fence.group(1) if in_fence is None else (None if in_fence == fence.group(1) else in_fence)
        elif in_fence is None:
            m = re.match(r"^(#{1,3})\s+(.+?)\s*#*\s*$", line)
            if m:
                out.append({"level": len(m.group(1)), "text": m.group(2), "from": offset})
        offset += len(line) + 1
    return out
