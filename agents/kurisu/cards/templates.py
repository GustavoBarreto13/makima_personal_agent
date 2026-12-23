"""Motor puro (sem banco) de leitura de conteúdo de cards: texto limpo, furigana legível, mídias e cloze.

Serve ao agente (tools MCP de leitura) e ao importador: transforma o HTML bruto dos campos de uma nota
do Anki em algo que uma pessoa (ou o Hermes) consegue ler, sem executar nem confiar em nada do HTML.

Usage:
    >>> from agents.kurisu.cards import templates
    >>> templates.clean_text("<ruby>食<rt>た</rt></ruby>べる")
    '食(た)べる'
    >>> templates.list_media("[sound:a.mp3] <img src='b.png'>")
    {'audio': ['a.mp3'], 'images': ['b.png']}

Também renderiza o frente/verso de um card (:func:`render_card`): Mustache aninhado, filtros do Anki
(``text:``, ``type:``, ``cloze:``, ``cloze-only:``, ``hint:``, ``furigana:``, ``kana:``, ``kanji:``) e fila de áudios.
O espelho em TypeScript consome a mesma fixture ``tests/fixtures/templates_golden.json``.
"""

from __future__ import annotations

import difflib
import html
import re
from typing import Any, Mapping, Sequence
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


# ══ renderização de cards (Mustache + filtros do Anki) ═══════════════════════════════════════════════════════
#
# Só o TEMPLATE é analisado como Mustache; o valor dos campos entra como está (como no Anki), então ``{{`` dentro de
# uma fórmula KaTeX guardada num campo nunca vira tag. Delimitadores ``\(..\)``, ``\[..\]`` e ``$$..$$`` passam intactos.

FONT_EXTENSIONS = (".woff2", ".woff", ".ttf", ".otf")
_FONT_FORMATS = {".woff2": "woff2", ".woff": "woff", ".ttf": "truetype", ".otf": "opentype"}
_MEDIA_URL_PREFIX = "/api/kurisu/cards/media/"  # mesma rota autenticada de media.py (sem importar: evitaria ciclo)

# Tag Mustache: {{Campo}}, {{#Campo}}, {{^Campo}}, {{/Campo}}, {{filtro:Campo}}.
_MUSTACHE = re.compile(r"\{\{\s*([#^/])?\s*([^{}]+?)\s*\}\}")
_TYPE_INPUT = re.compile(r"<input\b[^>]*\bdata-anki-type=[^>]*>", re.IGNORECASE)
_FONT_FACE = re.compile(r"@font-face\s*\{[^}]*\}", re.IGNORECASE)
_CSS_URL = re.compile(r"url\(\s*(?:\"([^\"]*)\"|'([^']*)'|([^)\s]*))\s*\)", re.IGNORECASE)
_JAPANESE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\u3400-\u4dbf]")
_BASE_KANJI = r"([\u4e00-\u9fff\u3400-\u4dbf々〆ヶ]+)"
_BRACKET_PAIR = re.compile(r"[ ]?" + _BASE_KANJI + r"\[(?!sound:)([^\]\[]+)\]")


class TemplateError(ValueError):
    """Template com estrutura inválida (seção sem fechamento ou fechamento sem abertura)."""


_MATH_SPAN = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]|\$\$.*?\$\$", re.DOTALL)


def _parse(template: str, known: Sequence[str] | None = None) -> list[tuple]:
    """Transforma o template em árvore: ``("text", s)``, ``("var", nome)`` e ``("sec", nome, invertida, filhos)``.

    Dentro de uma fórmula (``\\(..\\)``, ``\\[..\\]``, ``$$..$$``) um ``{{x}}`` que NÃO aponta para um campo existente
    (nem ``FrontSide``) é grupo de chaves do TeX (``x^{{2}}``) e fica como texto; ``{{Campo}}`` continua interpolando.
    """
    spans = [m.span() for m in _MATH_SPAN.finditer(template or "")] if known is not None else []
    names = set(known or ()) | {"FrontSide"}
    root: list[tuple] = []
    stack: list[tuple[str, bool, list[tuple]]] = []  # (nome, invertida, filhos) das seções abertas
    current = root
    pos = 0
    for match in _MUSTACHE.finditer(template or ""):
        if (not match.group(1) and any(a <= match.start() and match.end() <= b for a, b in spans)
                and match.group(2).split(":")[-1].strip() not in names):
            continue  # chaves do TeX dentro de fórmula: seguem como texto literal
        if match.start() > pos:
            current.append(("text", template[pos:match.start()]))
        pos = match.end()
        kind, name = match.group(1), match.group(2).strip()
        if kind in ("#", "^"):
            children: list[tuple] = []
            current.append(("sec", name, kind == "^", children))
            stack.append((name, kind == "^", current))
            current = children
        elif kind == "/":
            if not stack or stack[-1][0] != name:
                raise TemplateError(f"Fechamento {{{{/{name}}}}} sem abertura correspondente.")
            current = stack.pop()[2]
        else:
            current.append(("var", name))
    if stack:
        raise TemplateError(f"Seção {{{{#{stack[-1][0]}}}}} sem fechamento.")
    if pos < len(template or ""):
        current.append(("text", template[pos:]))
    return root


def field_names(template: str, *, typed: bool = False) -> list[str]:
    """Listar os campos que um template mostra, na ordem e sem repetir.

    A condição de uma seção (``{{#Campo}}``) não conta, porque ela só decide se o miolo aparece; o miolo conta.
    ``{{FrontSide}}`` também não: é a frente inteira, não um campo.

    Args:
        template: Template da frente (``qfmt``) ou do verso (``afmt``).
        typed: ``True`` inclui os campos de ``type:``. Na frente eles são só a caixa de digitar, e listá-los
            entregaria a resposta; no verso eles mostram a resposta.

    Returns:
        Nomes dos campos, já sem os filtros (``furigana:``, ``cloze:``...).

    Raises:
        TemplateError: Seção aberta sem fechar (ou o contrário).

    Example:
        >>> field_names("{{FrontSide}}<hr>{{furigana:Frase}}{{#Dica}}{{Dica}}{{/Dica}}")
        ['Frase', 'Dica']
    """
    found: list[str] = []

    def visit(nodes: Sequence[tuple]) -> None:
        for node in nodes:
            if node[0] == "sec":
                visit(node[3])  # os filhos da seção
            elif node[0] == "var":
                # O nome do campo é o último pedaço; os anteriores são filtros.
                *filters, name = [part.strip() for part in node[1].split(":")]
                if name != "FrontSide" and (typed or "type" not in filters):
                    found.append(name)

    visit(_parse(template))
    return _unique(found)


def _plain(value: str) -> str:
    """Texto puro de um campo para comparar/digitar: sem HTML, sem ``[sound:]``, sem leitura de furigana, em uma linha."""
    text = _SCRIPT_STYLE.sub("", value or "")
    text = _RP.sub("", _RT.sub("", text))
    text = _BRACKET_PAIR.sub(lambda m: m.group(1), text)
    text = _BLOCK_BREAK.sub(" ", _SOUND.sub("", text))
    return _SPACES.sub(" ", html.unescape(_TAG.sub("", text))).strip()


def _non_empty(value: str) -> bool:
    """Um campo conta como preenchido se tem texto, imagem ou áudio (``<br>`` e espaços sozinhos são vazio)."""
    return bool(_plain(value)) or "<img" in (value or "").lower() or "[sound:" in (value or "")


def _span_cloze(ord_: int, text: str, *, back: bool) -> str:
    """Troca as lacunas ``{{cN::..}}`` de um texto: a do cartão ativo é escondida (frente) ou destacada (verso)."""
    def swap(match: re.Match) -> str:
        n, answer, hint = int(match.group(1)), match.group(2), match.group(3)
        if n != ord_:
            return answer
        return f'<span class="cloze">{answer}</span>' if back else f'<span class="cloze">[{hint or "..."}]</span>'

    current = text
    for _ in range(10):  # lacunas aninhadas saem de dentro para fora
        swapped = _CLOZE.sub(swap, current)
        if swapped == current:
            break
        current = swapped
    return current


def _cloze_only(ord_: int, value: str, *, back: bool) -> str:
    """``cloze-only:``: só o conteúdo das lacunas do cartão ativo (``[...]``/``[dica]`` na frente, resposta no verso)."""
    items = []
    for part in cloze_parts(value):
        if part["n"] != ord_:
            continue
        shown = part["answer"] if back else f'[{part["hint"] or "..."}]'
        items.append(f'<span class="cloze">{shown}</span>')
    return ", ".join(items)


def _cloze_answers(ord_: int, value: str) -> str:
    """Respostas (texto puro) das lacunas do cartão ativo, coladas: é o que ``type:cloze:`` compara."""
    return "".join(_plain(p["answer"]) for p in cloze_parts(value) if p["n"] == ord_)


def _type_diff(expected: str, typed: str) -> str:
    """HTML do verso de ``type:``: acertos (``typeGood``), erros (``typeBad``) e faltas (``typeMissed``) letra a letra."""
    def esc(text: str) -> str:
        return html.escape(text, quote=False)

    def span(kind: str, text: str) -> str:
        return f'<span class="{kind}">{esc(text)}</span>' if text else ""

    if typed == expected:
        return f'<code class="typeans">{span("typeGood", expected)}</code>'
    matcher = difflib.SequenceMatcher(None, typed, expected, autojunk=False)
    got: list[str] = []
    want: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            got.append(span("typeGood", typed[i1:i2]))
            want.append(span("typeGood", expected[j1:j2]))
        else:
            got.append(span("typeBad", typed[i1:i2]))
            want.append(span("typeMissed", expected[j1:j2]))
    expected_line = "".join(want)
    if not typed:  # nada digitado: só a resposta esperada, toda "faltando"
        return f'<code class="typeans">{expected_line}</code>'
    return (f'<code class="typeans">{"".join(got)}<br><span class="typearrow">&darr;</span><br>{expected_line}</code>')


def _furigana_html(value: str) -> str:
    """``食[た]べる`` → ``<ruby>食<rt>た</rt></ruby>べる`` (``<ruby>`` que já existe fica como está)."""
    return _BRACKET_PAIR.sub(lambda m: f"<ruby>{m.group(1)}<rt>{m.group(2)}</rt></ruby>", value)


def _kana_only(value: str) -> str:
    """``kana:`` — só as leituras (``食[た]べる`` e ``<ruby>`` viram ``たべる``)."""
    def ruby(match: re.Match) -> str:
        return "".join(_TAG.sub("", r) for r in _RT.findall(_RP.sub("", match.group(1))))

    return _BRACKET_PAIR.sub(lambda m: m.group(2), _RUBY.sub(ruby, value))


def _kanji_only(value: str) -> str:
    """``kanji:`` — só as bases (``食[た]べる`` e ``<ruby>`` viram ``食べる``)."""
    def ruby(match: re.Match) -> str:
        return _TAG.sub("", _RT.sub("", _RP.sub("", match.group(1))))

    return _BRACKET_PAIR.sub(lambda m: m.group(1), _RUBY.sub(ruby, value))


class _Context:
    """Dados de uma renderização (um lado do card)."""

    def __init__(self, fields: Mapping[str, Any], cloze_ord: int, typed: str | None, back: bool, front_side: str) -> None:
        """Guarda campos, cloze ativo, resposta digitada, lado e a frente já renderizada (para ``{{FrontSide}}``)."""
        self.fields = {str(k): "" if v is None else str(v) for k, v in fields.items()}
        self.cloze_ord = cloze_ord
        self.typed = typed
        self.back = back
        self.front_side = front_side


def _apply_filters(ctx: _Context, name: str) -> str:
    """Resolve ``{{filtro:filtro:Campo}}``: o campo é o último pedaço e os filtros valem do mais próximo ao mais distante."""
    if name == "FrontSide":
        return ctx.front_side
    *filters, field = [p.strip() for p in name.split(":")]
    value = ctx.fields.get(field, "")
    chain = list(reversed(filters))
    index = 0
    while index < len(chain):
        kind = chain[index]
        if kind == "type":
            expected = _plain(value)
            if index > 0 and chain[index - 1] == "cloze":  # type:cloze:Campo → compara com as respostas do cloze
                expected = _cloze_answers(ctx.cloze_ord, ctx.fields.get(field, ""))
            value = _type_diff(expected, ctx.typed or "") if ctx.back else (
                f'<input type="text" class="typeans" autocomplete="off" data-anki-type="{html.escape(field, quote=True)}">')
        elif kind == "text":
            value = html.escape(_plain(value), quote=False)
        elif kind == "cloze":
            value = _span_cloze(ctx.cloze_ord, value, back=ctx.back)
        elif kind == "cloze-only":
            value = _cloze_only(ctx.cloze_ord, value, back=ctx.back)
        elif kind == "hint":
            value = (f'<details class="hint"><summary>{html.escape(field, quote=False)}</summary>'
                     f'<div class="hint-body">{value}</div></details>') if _non_empty(value) else ""
        elif kind == "furigana":
            value = _furigana_html(value)
        elif kind == "kana":
            value = _kana_only(value)
        elif kind == "kanji":
            value = _kanji_only(value)
        # Filtro desconhecido (add-on do Anki): o valor passa sem mudança, em vez de quebrar o card inteiro.
        index += 1
    return value


def _render_nodes(nodes: Sequence[tuple], ctx: _Context) -> str:
    """Renderiza a árvore: texto literal, variáveis com filtros e seções ``#``/``^`` (por campo preenchido ou vazio)."""
    out: list[str] = []
    for node in nodes:
        if node[0] == "text":
            out.append(node[1])
        elif node[0] == "var":
            out.append(_apply_filters(ctx, node[1]))
        else:
            _, name, inverted, children = node
            filled = _non_empty(ctx.front_side if name == "FrontSide" else ctx.fields.get(name, ""))
            if filled != inverted:
                out.append(_render_nodes(children, ctx))
    return "".join(out)


def _safe_local(name: str) -> bool:
    """Referência de mídia segura: nome de arquivo local (sem URL externa, ``/``, ``\\`` nem ``..``)."""
    return (_is_local(name) and "/" not in name and "\\" not in name and ".." not in name
            and not any(ord(ch) < 32 or ord(ch) == 127 for ch in name))


def _extract_sounds(rendered: str) -> tuple[str, list[str]]:
    """Tira as tags ``[sound:...]`` do HTML e devolve ``(html_sem_tags, nomes_na_ordem)``."""
    # Só tira espaços nas pontas; caracteres de controle (\n, \r, \t, NUL) precisam continuar visíveis p/ _safe_local recusar.
    names = [html.unescape(n).strip(" ") for n in _SOUND.findall(rendered)]
    return _SOUND.sub("", rendered), _unique([n for n in names if _safe_local(n)])


def _unique(items: Sequence[str]) -> list[str]:
    """Remove repetidos preservando a ordem."""
    return list(dict.fromkeys(items))


def _valid_font_name(name: str) -> bool:
    """Nome de arquivo de fonte local válido (``.woff2``/``.woff``/``.ttf``/``.otf``; sem URL, ``/``, ``\\`` ou ``..``)."""
    return name.lower().endswith(FONT_EXTENSIONS) and _safe_local(name) and len(name) <= 255


def _font_files(css: str, media_fonts: Mapping[str, str] | None) -> list[str]:
    """Fontes usadas: as citadas em ``url(...)`` do CSS e as informadas em ``media_fonts`` (só nomes válidos, em ordem)."""
    found = []
    for double, single, bare in _CSS_URL.findall(css or ""):
        name = unquote(double or single or bare).strip()
        if _valid_font_name(name):
            found.append(name)
    found.extend(n for n in (media_fonts or {}) if _valid_font_name(n))
    return _unique(found)


def _css_url(url: str) -> str:
    """Escapa o que quebraria uma string CSS entre aspas."""
    return url.replace("\\", "%5C").replace('"', "%22").replace("\n", "").replace("\r", "")


def _canonical_url(name: str) -> str:
    """Única URL interna aceita para uma fonte: ``/api/kurisu/cards/media/<nome codificado>`` (sem extras)."""
    from urllib.parse import quote  # noqa: PLC0415

    return _MEDIA_URL_PREFIX + quote(name, safe="")


def _css_string(text: str) -> str:
    """Serializa ``text`` como string CSS entre aspas (escapa ``\\`` e ``"``); recusa caracteres de controle."""
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError("Caractere de controle em string CSS.")
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _trusted_url(name: str, given: str | None) -> str:
    """URL da fonte: a de ``media_fonts`` só vale se for ``blob:``, ``data:`` ou EXATAMENTE a URL interna canônica."""
    url = (given or "").strip()
    if url == _canonical_url(name) or url.lower().startswith(("blob:", "data:")):
        return _css_url(url)
    return _canonical_url(name)


def _declarations(body: str) -> list[tuple[str, str]]:
    """Separa ``prop: valor`` de um bloco CSS respeitando aspas e parênteses (``;`` dentro de ``url(data:..;base64,..)``)."""
    out: list[tuple[str, str]] = []
    depth, quote_char, start = 0, "", 0
    for i, ch in enumerate(body + ";"):
        if quote_char:
            quote_char = "" if ch == quote_char else quote_char
        elif ch in "\"'":
            quote_char = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == ";" and depth == 0:
            prop, _, value = body[start:i].partition(":")
            if prop.strip() and value.strip():
                out.append((prop.strip().lower(), value.strip()))
            start = i + 1
    return out


_FAMILY_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_FAMILY_QUOTED = re.compile(r"""^(?:"([^"\\;{}()<>]+)"|'([^'\\;{}()<>]+)')$""")
_FONT_PROPS = {"font-weight": re.compile(r"^(?:normal|bold|[1-9]00(?:\s+[1-9]00)?)$", re.I),
               "font-style": re.compile(r"^(?:normal|italic|oblique)$", re.I),
               "font-display": re.compile(r"^(?:auto|block|swap|fallback|optional)$", re.I)}


def _valid_family(family: str) -> bool:
    """Família CSS segura e não vazia: string entre aspas sem controles/quebras, ou identificadores CSS válidos."""
    if not family or any(ord(ch) < 32 or ord(ch) == 127 for ch in family):
        return False
    m = _FAMILY_QUOTED.match(family)
    if m:
        return bool((m.group(1) or m.group(2) or "").strip())
    tokens = family.split()
    return bool(tokens) and all(_FAMILY_IDENT.match(tok) for tok in tokens)


def font_face_css(css: str = "", media_fonts: Mapping[str, str] | None = None) -> str:
    """Gera o CSS ``@font-face`` das fontes de mídia (``_fonte.woff2``/``.woff``/``.ttf``/``.otf``), sem recursos externos.

    Um ``@font-face`` que o CSS do tipo de nota já declara é RECONSTRUÍDO só com ``font-family``, ``src`` (sempre a URL
    confiável do arquivo), ``font-weight``, ``font-style`` e ``font-display``; qualquer ``url()`` externo é descartado.
    Fonte citada sem declaração ganha uma, com ``font-family`` igual ao nome sem ``_`` inicial e sem extensão.

    Args:
        css: CSS do tipo de nota.
        media_fonts: ``{nome_do_arquivo: url}``; só ``blob:``, ``data:`` ou ``/api/kurisu/cards/media/...`` valem —
            outra URL (http, ``//``) é trocada pela rota autenticada de mídia.

    Returns:
        Blocos ``@font-face`` separados por ``\\n`` (``""`` se não há fontes).

    Example:
        >>> font_face_css("", {"_font.woff2": "blob:x"})
        '@font-face{font-family:"font";src:url("blob:x") format("woff2");}'
    """
    urls = dict(media_fonts or {})
    blocks: list[str] = []
    declared = [(m.group(0), _declarations(m.group(0)[m.group(0).index("{") + 1:-1])) for m in _FONT_FACE.finditer(css or "")]
    for name in _font_files(css, media_fonts):
        url = _trusted_url(name, urls.get(name))
        found = next((decls for _, decls in declared if any(
            p == "src" and any(unquote(a or b or c).strip() == name for a, b, c in _CSS_URL.findall(v)) for p, v in decls)), None)
        if found is not None:
            props = dict(found)
            parts = []
            family = props.get("font-family", "")
            if _valid_family(family):
                parts.append(f"font-family: {family}")
            else:
                parts.append(f"font-family: {_css_string(name.rsplit('.', 1)[0].lstrip('_') or 'fonte')}")
            parts.append(f'src: url("{url}")')
            parts.extend(f"{k}: {props[k]}" for k, rx in _FONT_PROPS.items() if k in props and rx.match(props[k]))
            blocks.append("@font-face { " + "; ".join(parts) + "; }")
        else:
            stem = name.rsplit(".", 1)[0].lstrip("_") or "fonte"
            fmt = _FONT_FORMATS[name[name.rfind("."):].lower()]
            blocks.append(f'@font-face{{font-family:{_css_string(stem)};src:url("{url}") format("{fmt}");}}')
    return "\n".join(blocks)


def detect_lang(fields: Mapping[str, Any]) -> str | None:
    """``"ja"`` se algum campo tem kana ou kanji; senão ``None``."""
    return "ja" if any(_JAPANESE.search(_plain(str(v or ""))) for v in fields.values()) else None


def render_card(qfmt: str, afmt: str, fields: Mapping[str, Any], *, cloze_ord: int = 1, typed_answer: str | None = None,
                css: str = "", media_fonts: Mapping[str, str] | None = None, lang: str | None = None) -> dict[str, Any]:
    """Renderizar frente e verso de um card (motor de templates do Anki, sem banco).

    A frente é renderizada primeiro e entra no verso por ``{{FrontSide}}`` já sem as tags ``[sound:]`` (e sem o campo
    de digitação do ``type:``), então o áudio da frente NÃO se repete em ``sounds_back``.

    Args:
        qfmt: Template da frente.
        afmt: Template do verso.
        fields: ``{campo: HTML}`` da nota.
        cloze_ord: Número do cloze ativo (``cN``) para ``cloze:``/``cloze-only:``.
        typed_answer: O que a pessoa digitou (usado no verso por ``type:``; ``None`` equivale a vazio).
        css: CSS do tipo de nota (só para achar fontes).
        media_fonts: ``{arquivo_de_fonte: url}`` para o ``@font-face``.
        lang: Idioma explícito.

    Returns:
        ``{"front_html", "back_html", "sounds_front", "sounds_back", "sounds" (união sem repetir, frente→verso),
        "images" (frente→verso, sem repetir), "lang" ("ja" se ``lang == "ja"`` ou se há kana/kanji; senão ``lang`` ou
        ``None``), "font_face_css"}``.

    Raises:
        TemplateError: Seção ``{{#X}}`` sem ``{{/X}}`` (ou o contrário).

    Example:
        >>> render_card("{{A}}", "{{FrontSide}}<hr>{{B}}", {"A": "oi", "B": "[sound:x.mp3]tchau"})["sounds_back"]
        ['x.mp3']
    """
    front_tree, back_tree = _parse(qfmt, list(fields)), _parse(afmt, list(fields))
    front_html, sounds_front = _extract_sounds(_render_nodes(front_tree, _Context(fields, cloze_ord, typed_answer, False, "")))
    answer_front = _TYPE_INPUT.sub("", front_html)
    back_html, sounds_back = _extract_sounds(
        _render_nodes(back_tree, _Context(fields, cloze_ord, typed_answer, True, answer_front)))
    images = _unique(list_media(front_html)["images"] + list_media(back_html)["images"])
    resolved = "ja" if (lang == "ja" or detect_lang(fields)) else (lang or None)
    return {"front_html": front_html, "back_html": back_html, "sounds_front": sounds_front,
            "sounds_back": sounds_back, "sounds": _unique(sounds_front + sounds_back), "images": images,
            "lang": resolved, "font_face_css": font_face_css(css, media_fonts)}
