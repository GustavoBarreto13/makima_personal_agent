"""Filtro e conferências dos templates/CSS (motor puro, sem banco).

Usado pela melhoria da Kurisu (``improvements.py``) e pelo CRUD de modelos (``tools.py``): nenhuma das
duas portas pode **acrescentar** código, ``@import`` ou endereço remoto. O que o tipo de nota já tinha
(decks importados costumam trazer JavaScript próprio) continua permitido.

Usage:
    >>> from agents.kurisu.cards import safety
    >>> safety.adds_code("{{A}}", '{{A}}<a href="java&#9;script:x()">a</a>')
    True
"""

from __future__ import annotations

import html
import itertools
import re
from collections import Counter
from typing import Any, Iterator, Mapping, Sequence

from agents.kurisu.cards import templates

# Imagem com endereço ou áudio com nome: cards importados do Anki podem ter a frente só com isso.
MEDIA_RE = re.compile(r"<img\b[^>]*\bsrc\s*=|\[sound:[^\]]+\]", re.IGNORECASE)
TEMPLATE_TOKEN_RE = re.compile(r"\{\{([^{}]+)\}\}")
# Palavras que o Anki preenche sozinho num template (não são campos da nota).
SPECIAL_REFS = {"FrontSide", "Tags", "Type", "Deck", "Subdeck", "Card", "CardFlag"}

# Trechos que executam código, carregam outra página ou buscam algo fora da Makima.
_ACTIVE_RE = re.compile(
    r"<script\b.*?(?:</script\s*>|$)|<(?:iframe|object|embed|base|meta|link|form)\b[^>]*>"
    r"|(?<=[\s/\"'])on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)"
    r"|(?:javascript|vbscript)\s*:[^\"'\s>]*|data\s*:\s*text/html|</style"
    r"|@import\b|url\(\s*[\"']?\s*(?:https?:|ftp:|file:|//)[^)\"'\s]*"
    # Mídia remota carrega sozinha ao mostrar o card. Arquivo local, ``data:`` e ``{{Campo}}`` continuam valendo,
    # e o link ``<a href>`` também (só abre se a pessoa clicar).
    r"|(?<=[\s/\"'])(?:src|poster|background)\s*=\s*[\"']?\s*(?:https?:|ftp:|file:|//)[^\"'\s>]*"
    r"|(?<=[\s/\"'])srcset\s*=\s*(?:\"(?:[^\"]*[\s,])?(?:https?:|ftp:|//)[^\"]*\"|'(?:[^']*[\s,])?(?:https?:|ftp:|//)[^']*'"
    r"|(?:https?:|ftp:|//)[^\s>]*)"
    r"|<(?:image|use|feimage)\b[^>]*?href\s*=\s*[\"']?\s*(?:https?:|ftp:|//)[^\"'\s>]*",
    re.IGNORECASE | re.DOTALL)
# Só no CSS: um endereço remoto entre aspas já carrega (``image-set("https://...")``), mesmo sem ``url(``.
_CSS_REMOTE_RE = re.compile(r"[\"']\s*(?:https?:|ftp:|//)[^\"']*", re.IGNORECASE)
# Escape do CSS: ``\69`` é a letra "i"; sem decodificar, ``@\69mport`` passaria.
_CSS_ESCAPE_RE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})\s?|([^\r\n]))")
# Caracteres que o navegador ignora dentro de um endereço (``java<TAB>script:`` continua executando).
_URL_IGNORED_RE = re.compile(r"[\x00\t\r\n]")
# Acima disso não dá para conferir todas as combinações de seções: o template é recusado.
_MAX_SECTIONS = 10


def _css_unescape(text: str) -> str:
    """Decodificar os escapes do CSS."""
    def swap(match: re.Match) -> str:
        if match.group(2) is not None:
            return match.group(2)
        number = int(match.group(1), 16)
        return chr(number) if 0 < number <= 0x10FFFF else "\ufffd"

    return _CSS_ESCAPE_RE.sub(swap, text)


def _section_names(nodes: Sequence[tuple]) -> set[str]:
    """Nomes usados em ``{{#X}}``/``{{^X}}``, em qualquer profundidade."""
    found: set[str] = set()
    for node in nodes:
        if node[0] == "sec":
            found |= {node[1]} | _section_names(node[3])
    return found


def _literal(nodes: Sequence[tuple], filled: Mapping[str, bool]) -> str:
    """O HTML que sobra do template para uma combinação de campos cheios/vazios (variáveis viram vazio)."""
    out: list[str] = []
    for node in nodes:
        if node[0] == "text":
            out.append(node[1])
        elif node[0] == "sec" and filled[node[1]] != node[2]:
            out.append(_literal(node[3], filled))
    return "".join(out)


def _renderings(text: str) -> Iterator[str]:
    """O texto escrito e todas as formas que as seções do Mustache podem deixá-lo.

    Sem isso ``on{{#F}}{{/F}}error`` passaria: só vira ``onerror`` depois de renderizado.

    Raises:
        ValueError: Há seções demais para conferir.
    """
    yield text
    try:
        tree = templates._parse(text)  # noqa: SLF001
    except templates.TemplateError:
        yield TEMPLATE_TOKEN_RE.sub("", text)
        return
    names = sorted(_section_names(tree))
    if len(names) > _MAX_SECTIONS:
        raise ValueError(f"O template tem condições demais (máximo {_MAX_SECTIONS} campos em {{{{#...}}}}).")
    for values in itertools.product((False, True), repeat=len(names)):
        yield _literal(tree, dict(zip(names, values)))


def _active(text: str, *, css: bool) -> Counter:
    """Contar os trechos perigosos em todas as formas de ler o texto (o maior número de cada um)."""
    total: Counter = Counter()
    for shown in ([text] if css else _renderings(text)):
        decoded = shown if css else html.unescape(shown)
        unescaped = _css_unescape(decoded)
        for view in (decoded, _URL_IGNORED_RE.sub("", decoded), unescaped, unescaped.replace("\\", "/")):
            total |= Counter(_ACTIVE_RE.findall(view))
            if css:
                total |= Counter(_CSS_REMOTE_RE.findall(view))
    return total


def adds_code(old: str, new: str, *, css: bool = False) -> bool:
    """Dizer se ``new`` traz código, ``@import`` ou endereço remoto que ``old`` não tinha.

    Args:
        old: Template ou CSS atual (``""`` se é novo).
        new: Template ou CSS proposto.
        css: ``True`` para a folha de estilo do tipo de nota.

    Returns:
        ``True`` se a mudança deve ser recusada.

    Raises:
        ValueError: O template tem condições demais para ser conferido.
    """
    if str(new) == str(old):
        return False
    return bool(_active(str(new), css=css) - _active(str(old), css=css))


def check_css(old: str, new: str) -> None:
    """Recusar CSS que passe a importar ou buscar algo de fora.

    Raises:
        ValueError: Há código ou endereço remoto novo.
    """
    if adds_code(old, new, css=True):
        raise ValueError("Não dá para acrescentar script, @import ou endereço remoto no CSS.")


def _refs(template: Mapping[str, Any]) -> set[str]:
    """Nomes citados pela frente e pelo verso de um template."""
    text = f"{template.get('qfmt', '')} {template.get('afmt', '')}"
    return {token.strip().lstrip("#^/").split(":")[-1].strip() for token in TEMPLATE_TOKEN_RE.findall(text)}


def check_template(kind: str, names: list[str], old: Mapping[str, Any], new: Mapping[str, Any]) -> None:
    """Conferir um template antes de gravar.

    Args:
        kind: ``standard``, ``cloze`` ou ``image_occlusion``.
        names: Campos do tipo de nota.
        old: Template atual (``{}`` se é novo).
        new: Template proposto.

    Raises:
        ValueError: Frente vazia, campo inexistente, seção aberta ou código novo (mensagem pronta).
    """
    if not str(new.get("qfmt", "")).strip():
        raise ValueError("Todo template precisa de frente (qfmt).")
    if kind == "cloze" and "cloze:" not in new["qfmt"]:
        raise ValueError("Template de lacuna precisa manter o {{cloze:Campo}} na frente.")
    unknown = sorted(_refs(new) - _refs(old) - set(names) - SPECIAL_REFS)
    if unknown:
        raise ValueError(f"O template cita campo que não existe: {', '.join(unknown)}.")
    for side in ("qfmt", "afmt"):
        if adds_code(old.get(side, ""), new.get(side, "")):
            raise ValueError("Não dá para acrescentar ou alterar script, moldura, evento, @import ou "
                             "endereço remoto no template.")
    # Campos preenchidos com um texto qualquer: se nem assim aparece algo, a frente está em branco.
    sample = "{{c1::x}}" if kind != "standard" else "x"
    shown = templates.render_card(new["qfmt"], new.get("afmt", ""), {n: sample for n in names})
    if new["qfmt"] != old.get("qfmt"):
        front = re.sub(r"<!--.*?-->", "", shown["front_html"], flags=re.DOTALL)
        if not (templates.clean_text(front) or MEDIA_RE.search(front) or shown["sounds_front"]
                or "data-anki-type" in front):
            raise ValueError("Com essa mudança a frente do card ficaria em branco.")
