"""Sanitização e resumo do texto dos avisos (a central renderiza HTML — nada pode passar cru).

Dois formatos:
- `telegram_html`: o HTML simples que os jobs já montam (`<b>`, `<i>`, `<code>`, `<pre>`, `<a>`), com
  quebras de linha em `\\n` (a tela usa `white-space: pre-wrap`).
- `html`: HTML de newsletter vindo de fora. Fica só o HTML semântico; sem `style`, `class`, scripts,
  formulários nem iframes. Links abrem em outra aba com `rel="noopener noreferrer"`; as imagens vão
  para `data-src` (o front só carrega quando o usuário deixa) e os pixels de rastreio somem.
"""

import html as _html
import re

import nh3

# Lista branca de tags: só o que o nh3 deixar nesta lista sobrevive; todo o resto é removido.
_SIMPLE_TAGS = {"b", "strong", "i", "em", "u", "s", "code", "pre", "a"}
_RICH_TAGS = _SIMPLE_TAGS | {
    "p", "br", "hr", "h1", "h2", "h3", "h4", "ul", "ol", "li", "blockquote",
    "img", "table", "thead", "tbody", "tr", "td", "th", "span", "div", "figure", "figcaption",
}
# Atributos permitidos por tag (style, class e on* nunca entram: são vetor de ataque e de layout quebrado).
_RICH_ATTRS = {
    "a": {"href", "title"},
    "img": {"src", "alt", "width", "height", "title"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
}
# Só links http(s) e mailto: javascript: e data: são descartados.
_SCHEMES = {"http", "https", "mailto"}

# Padrões: achar <img>, achar imagem 0/1 px (pixel de rastreio) e linhas só de enfeite (traços, setas, bolinhas).
_IMG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_TINY_RE = re.compile(r'\b(?:width|height)="(?:0|1)(?:px)?"', re.IGNORECASE)
_DECOR_LINE_RE = re.compile(r"^[\s━─—\-=_*•·.]+$")

# Tamanho máximo do resumo mostrado na lista de avisos (caracteres).
SUMMARY_MAX = 280


def _harden_images(cleaned: str) -> str:
    """Troca `src` por `data-src` e remove pixels de rastreio (largura/altura 0 ou 1)."""

    def fix(match: re.Match) -> str:
        """Remove imagens de rastreio (1×1) e deixa passar as demais tags."""
        tag = match.group(0)
        if _TINY_RE.search(tag):
            return ""
        return re.sub(r'\ssrc="', ' data-src="', tag, count=1)

    return _IMG_RE.sub(fix, cleaned)


def sanitize(body: str, body_format: str = "telegram_html") -> str:
    """Devolve o corpo seguro para guardar e exibir.

    Args:
        body: texto/HTML bruto.
        body_format: `"telegram_html"` (padrão) ou `"html"` (newsletter).
    """
    if not body:
        return ""
    # Newsletter de fora: lista rica, e as imagens só carregam depois que o usuário deixar (privacidade).
    if body_format == "html":
        cleaned = nh3.clean(
            body,
            tags=_RICH_TAGS,
            attributes=_RICH_ATTRS,
            url_schemes=_SCHEMES,
            link_rel="noopener noreferrer",
            set_tag_attribute_values={"a": {"target": "_blank"}},
            strip_comments=True,
        )
        return _harden_images(cleaned)
    # Formato Telegram: poucas tags e só href nos links — é o que os jobs montam.
    return nh3.clean(
        body,
        tags=_SIMPLE_TAGS,
        attributes={"a": {"href"}},
        url_schemes=_SCHEMES,
        link_rel="noopener noreferrer",
        set_tag_attribute_values={"a": {"target": "_blank"}},
        strip_comments=True,
    )


def to_plain(body: str) -> str:
    """Texto puro (sem tags, entidades resolvidas) mantendo as quebras de linha."""
    text = nh3.clean(body or "", tags=set())
    return _html.unescape(text)


def to_summary(body: str, limit: int = SUMMARY_MAX) -> str:
    """Resumo curto em texto puro: pula linhas só de enfeite e corta em fim de palavra."""
    # Separa em linhas, tira espaços e descarta as de enfeite para o resumo começar pelo texto de verdade.
    linhas = [ln.strip() for ln in to_plain(body).splitlines()]
    linhas = [ln for ln in linhas if ln and not _DECOR_LINE_RE.match(ln)]
    texto = " ".join(linhas)
    texto = re.sub(r"\s+", " ", texto).strip()
    if len(texto) <= limit:
        return texto
    # Corta no último espaço antes do limite (não no meio da palavra) e tira pontuação solta do fim.
    corte = texto[:limit].rsplit(" ", 1)[0].rstrip(",.;:- ")
    return (corte or texto[:limit]) + "…"
