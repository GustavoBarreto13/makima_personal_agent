"""Motor puro (sem banco) de leitura de conteúdo de cards: texto limpo, furigana legível, mídias e cloze.

Serve ao agente (tools MCP de leitura) e ao importador: transforma o HTML bruto dos campos de uma nota
do Anki em algo que uma pessoa (ou o Hermes) consegue ler, sem executar nem confiar em nada do HTML.

Usage:
    >>> from agents.kurisu.cards import templates
    >>> templates.clean_text("<ruby>食<rt>た</rt></ruby>べる")
    '食(た)べる'
    >>> templates.list_media("[sound:a.mp3] <img src='b.png'>")
    {'audio': ['a.mp3'], 'images': ['b.png']}
"""

from __future__ import annotations

import html
import re
from typing import Any, Mapping
from urllib.parse import unquote

# ── expressões regulares (compiladas uma vez) ─────────────────────────────────────────────────────────────────

# Blocos que nunca viram texto: o conteúdo de <script> e <style> é código, não conhecimento.
_SCRIPT_STYLE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
# Quebras de linha lógicas do HTML viram "\n" antes de remover as tags.
_BLOCK_BREAK = re.compile(r"<\s*(?:br\s*/?|/p|/div|/li|/tr|/h[1-6])\s*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")
_SOUND = re.compile(r"\[sound:([^\]]*)\]")
_RUBY = re.compile(r"<ruby\b[^>]*>(.*?)</ruby\s*>", re.IGNORECASE | re.DOTALL)
_RT = re.compile(r"<rt\b[^>]*>(.*?)</rt\s*>", re.IGNORECASE | re.DOTALL)
_RP = re.compile(r"<rp\b[^>]*>.*?</rp\s*>", re.IGNORECASE | re.DOTALL)
# Furigana do Anki: 食[た]べる. A base é uma sequência de kanji; "[sound:...]" nunca é furigana.
_BRACKET_FURIGANA = re.compile(r"[ ]?([\u4e00-\u9fff\u3400-\u4dbf々〆ヶ]+)\[(?!sound:)([^\]\[]+)\]")
# <img src="x.png"> com aspas duplas, simples ou sem aspas.
_IMG_SRC = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>]+))", re.IGNORECASE)
# Cloze: {{c1::resposta::dica}}; a dica é opcional e o miolo não pode conter outro cloze (aninhados saem de dentro pra fora).
_CLOZE = re.compile(r"\{\{c(\d+)::((?:(?!\{\{c\d+::|\}\}).)*?)(?:::((?:(?!\}\}).)*?))?\}\}", re.DOTALL)
_SPACES = re.compile(r"[ \t\u00a0\u3000]+")
# Qualquer coisa com esquema (http:, data:, javascript:...) ou "//host" é referência externa, não arquivo do pacote.
_EXTERNAL = re.compile(r"^(?:[a-z][a-z0-9+.\-]*:|//)", re.IGNORECASE)


# ── furigana ──────────────────────────────────────────────────────────────────────────────────────────────────


def _ruby_to_text(match: re.Match) -> str:
    """Converte um bloco ``<ruby>`` em ``base(leitura)``, ignorando ``<rp>`` e tags internas."""
    inner = _RP.sub("", match.group(1))
    readings = "".join(html.unescape(_TAG.sub("", r)) for r in _RT.findall(inner))
    base = html.unescape(_TAG.sub("", _RT.sub("", inner)))
    return f"{base}({readings})" if readings.strip() else base


def furigana_to_text(text: str) -> str:
    """Troca furigana (``<ruby>`` ou ``食[た]べる``) por ``食(た)べる``, legível para pessoas e agentes.

    Args:
        text: HTML ou texto de um campo.

    Returns:
        O mesmo conteúdo com a leitura entre parênteses logo após a base.

    Example:
        >>> furigana_to_text("<ruby>食<rt>た</rt></ruby>べる")
        '食(た)べる'
        >>> furigana_to_text("食[た]べる")
        '食(た)べる'
    """
    converted = _RUBY.sub(_ruby_to_text, text or "")
    return _BRACKET_FURIGANA.sub(lambda m: f"{m.group(1)}({m.group(2)})", converted)


# ── texto limpo ───────────────────────────────────────────────────────────────────────────────────────────────


def clean_text(value: str, *, keep_cloze: bool = True) -> str:
    """Extrair o texto limpo de um campo: sem HTML/script/style, sem ``[sound:]``, com furigana legível.

    Args:
        value: Conteúdo bruto do campo.
        keep_cloze: ``True`` mantém ``{{c1::..}}`` como está; ``False`` troca por ``resposta [dica]``.

    Returns:
        Texto simples com quebras de linha preservadas e espaços normalizados.

    Example:
        >>> clean_text("<div>Olá<br>mundo</div><script>alert(1)</script>[sound:a.mp3]")
        'Olá\\nmundo'
    """
    text = _SCRIPT_STYLE.sub("", value or "")
    text = furigana_to_text(text)
    text = _SOUND.sub("", text)
    text = _BLOCK_BREAK.sub("\n", text)
    text = html.unescape(_TAG.sub("", text))
    if not keep_cloze:
        text = cloze_readable(text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def clean_fields(fields: Mapping[str, Any]) -> dict[str, str]:
    """Aplica :func:`clean_text` a todos os campos de uma nota (``nome → texto limpo``)."""
    return {name: clean_text(str(content or "")) for name, content in fields.items()}


# ── mídias ────────────────────────────────────────────────────────────────────────────────────────────────────


def _is_local(name: str) -> bool:
    """Só nomes de arquivo do pacote contam: URL externa, ``data:`` e vazio ficam de fora."""
    return bool(name) and not _EXTERNAL.match(name)


def list_media(value: str) -> dict[str, list[str]]:
    """Lista os arquivos referenciados por ``[sound:...]`` e ``<img src="...">`` (sem repetir, na ordem).

    URLs externas (``http:``, ``//``) e ``data:`` são ignoradas: nunca viram arquivo da coleção.

    Args:
        value: Conteúdo bruto de um campo.

    Returns:
        ``{"audio": [...], "images": [...]}``.
    """
    audio: list[str] = []
    for raw in _SOUND.findall(value or ""):
        name = html.unescape(raw).strip()
        if _is_local(name) and name not in audio:
            audio.append(name)
    images: list[str] = []
    for double, single, bare in _IMG_SRC.findall(value or ""):
        name = unquote(html.unescape(double or single or bare)).strip()
        if _is_local(name) and name not in images:
            images.append(name)
    return {"audio": audio, "images": images}


def list_media_of_fields(fields: Mapping[str, Any]) -> dict[str, dict[str, list[str]]]:
    """Mídias de cada campo: ``{campo: {"audio": [...], "images": [...]}}`` (só campos que têm mídia)."""
    found: dict[str, dict[str, list[str]]] = {}
    for name, content in fields.items():
        media = list_media(str(content or ""))
        if media["audio"] or media["images"]:
            found[name] = media
    return found


# ── cloze ─────────────────────────────────────────────────────────────────────────────────────────────────────


def cloze_parts(text: str) -> list[dict[str, Any]]:
    """Extrai as lacunas ``{{cN::resposta::dica}}`` (inclusive aninhadas) como lista estruturada.

    Returns:
        Lista de ``{"n": int, "answer": str, "hint": str | None}`` na ordem em que aparecem.

    Example:
        >>> cloze_parts("{{c1::犬::いぬ}} と {{c2::猫}}")
        [{'n': 1, 'answer': '犬', 'hint': 'いぬ'}, {'n': 2, 'answer': '猫', 'hint': None}]
    """
    parts: list[dict[str, Any]] = []
    current = text or ""
    # Resolve de dentro pra fora: cada passada troca as lacunas "folha" pela resposta.
    for _ in range(10):
        found = list(_CLOZE.finditer(current))
        if not found:
            break
        for m in found:
            parts.append({"n": int(m.group(1)), "answer": m.group(2), "hint": m.group(3) or None})
        current = _CLOZE.sub(lambda m: m.group(2), current)
    return sorted(parts, key=lambda p: p["n"]) if parts else []


def cloze_readable(text: str, *, reveal: bool = True) -> str:
    """Mostra um texto com cloze de forma legível: ``{{c1::resp::dica}}`` vira ``resp [dica]``.

    Args:
        text: Texto com lacunas.
        reveal: ``True`` mostra a resposta (com a dica entre colchetes); ``False`` mostra só ``[...]``/``[dica]``.

    Example:
        >>> cloze_readable("A {{c1::capital::cidade}} é Brasília")
        'A capital [cidade] é Brasília'
        >>> cloze_readable("A {{c1::capital}} é Brasília", reveal=False)
        'A [...] é Brasília'
    """

    def _swap(match: re.Match) -> str:
        answer, hint = match.group(2), match.group(3)
        if reveal:
            return f"{answer} [{hint}]" if hint else answer
        return f"[{hint}]" if hint else "[...]"

    current = text or ""
    for _ in range(10):
        swapped = _CLOZE.sub(_swap, current)
        if swapped == current:
            break
        current = swapped
    return current
