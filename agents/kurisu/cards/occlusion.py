"""Motor puro (sem banco) das máscaras de oclusão de imagem, no mesmo formato do Anki.

No Anki, cada máscara é uma lacuna dentro de um campo de texto:
``{{c1::image-occlusion:rect:left=.1:top=.2:width=.3:height=.1:oi=1}}``.
O número ``cN`` diz a qual card a máscara pertence (máscaras com o mesmo número formam um grupo) e ``oi=1``
liga o modo "esconder todas, adivinhar uma". Coordenadas são frações da imagem (0 = borda esquerda/topo).

Uso: ``parse(texto)`` devolve ``{"mode", "masks"}`` e ``build(masks, mode)`` gera o texto de volta.
"""

from __future__ import annotations

import html
import math
import re
from typing import Any, Iterable, Mapping, Sequence

MODES = ("hide_all", "hide_one")
MAX_ORD = 500  # mesmo teto das lacunas de texto
MAX_MASKS = 500
MAX_POINTS = 200

# Uma lacuna de oclusão inteira: número do card, forma e a lista de propriedades.
MASK_RE = re.compile(r"\{\{c(\d+)::image-occlusion:([a-z]+):((?:(?!\}\}).)*?)\}\}", re.DOTALL)
# Separa propriedades em ":" — menos o "\:" que o Anki usa para escrever dois-pontos dentro de um texto.
_SPLIT = re.compile(r"(?<!\\):")
# Qualquer lacuna do campo, inclusive as que não conseguimos desenhar.
_ANY_CLOZE = re.compile(r"\{\{c\d+::(?:(?!\}\}).)*\}\}", re.DOTALL)
# Sinais que quebrariam a lacuna ou o HTML viram entidades; a leitura desfaz a troca.
_ENTITIES = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", "{": "&#123;", "}": "&#125;", "\\": "&#92;"})

# Propriedades obrigatórias de cada forma e os limites aceitos (máscara arrastada pode passar um pouco da borda).
_NUMBERS = {"rect": ("left", "top", "width", "height"), "ellipse": ("left", "top", "rx", "ry"),
            "polygon": (), "text": ("left", "top")}
_SIZES = ("width", "height", "rx", "ry")
_EXTRA_KEY = re.compile(r"^[A-Za-z]{1,20}$")  # o Anki usa camelCase (occludeInactive)


def _number(value: Any, name: str) -> float:
    """Converter para número finito dentro da faixa, arredondado em 4 casas (a precisão do Anki)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"A máscara precisa de '{name}' numérico.") from None
    low, high = (0.0, 2.0) if name in _SIZES else (-1.0, 2.0)
    if not math.isfinite(number) or not low <= number <= high or (name in _SIZES and round(number, 4) == 0):
        raise ValueError(f"Valor de '{name}' fora da faixa (use frações da imagem, de 0 a 1).")
    return round(number, 4)


def _fmt(number: float) -> str:
    """Escrever o número curto, como o Anki (``.25``)."""
    text = f"{number:.4f}".rstrip("0").rstrip(".") or "0"
    return text.replace("0.", ".", 1) if text.startswith(("0.", "-0.")) else text


def _safe_text(value: Any) -> str:
    """Escrever um texto dentro da lacuna sem quebrar a sintaxe (entidades HTML e ``\\:``)."""
    text = str(value)
    if len(text) > 2000:
        raise ValueError("Texto da máscara grande demais.")
    return text.translate(_ENTITIES).replace(":", "\\:")


def _plain_text(value: str) -> str:
    """Caminho de volta de :func:`_safe_text` (também lê o texto cru vindo do Anki)."""
    return html.unescape(value.replace("\\:", ":"))


def _read(number: str, shape: str, props: dict[str, str]) -> dict[str, Any] | None:
    """Montar a máscara de uma lacuna; ``None`` se ela não puder ser salva de volta."""
    mask: dict[str, Any] = {"ord": int(number[:4]), "shape": shape}
    try:
        for name in _NUMBERS[shape]:
            if name in props:
                mask[name] = float(props.pop(name))
        if shape == "polygon":
            pairs = props.pop("points", "").split()
            mask["points"] = [[float(v) for v in pair.split(",", 1)] for pair in pairs]
        if shape == "text":
            mask["text"] = _plain_text(props.pop("text", ""))
        mask["extra"] = {key: _plain_text(value) for key, value in props.items()}
        _body(mask, shape)  # a mesma validação da gravação
    except (KeyError, ValueError):
        return None
    if shape != "text" and not 1 <= mask["ord"] <= MAX_ORD:
        return None
    return mask


def _scan(text: str) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Separar o campo em máscaras legíveis, lacunas ilegíveis (cruas) e o modo."""
    masks: list[dict[str, Any]] = []
    unreadable: list[str] = []
    hide_all = False
    for cloze in _ANY_CLOZE.findall(text or ""):
        found = MASK_RE.fullmatch(cloze)
        mask = None
        if found:
            number, shape, body = found.groups()
            props = dict(part.split("=", 1) for part in _SPLIT.split(body) if "=" in part)
            hide_all = props.pop("oi", None) == "1" or hide_all
            mask = _read(number, shape, props)
        if mask:
            masks.append(mask)
        else:
            unreadable.append(cloze)
    return masks, unreadable, hide_all


def keep_unreadable(text: str, mode: str) -> str:
    """Devolver as lacunas que o editor não enxerga, para o salvamento não apagar os cards delas.

    Args:
        text: Conteúdo atual do campo de máscaras.
        mode: Modo que a nota vai ter (acerta o ``oi=1`` das máscaras preservadas).

    Returns:
        As lacunas ilegíveis, sem mudança além do modo, prontas para juntar ao resultado de :func:`build`.
    """
    lines = []
    for cloze in _scan(text)[1]:
        if "::image-occlusion:" in cloze:
            cloze = cloze[:-2].replace(":oi=1", "") + (":oi=1" if mode == "hide_all" else "") + "}}"
        lines.append(f"{cloze}<br>")
    return "".join(lines)


def parse(text: str) -> dict[str, Any]:
    """Ler as máscaras de um campo de oclusão.

    Args:
        text: Conteúdo do campo (o que não é máscara, como ``<br>``, é ignorado).

    Returns:
        ``{"mode": "hide_all" | "hide_one", "masks": [{"ord", "shape", ..., "extra": {}}]}``.

    Example:
        >>> parse("{{c1::image-occlusion:rect:left=.1:top=0:width=.5:height=.5}}")["masks"][0]["width"]
        0.5
    """
    masks, _, hide_all = _scan(text)
    return {"mode": "hide_all" if hide_all else "hide_one", "masks": masks}


def _body(mask: Mapping[str, Any], shape: str) -> list[str]:
    """Validar uma máscara e devolver as propriedades no formato ``chave=valor``."""
    parts = [f"{name}={_fmt(_number(mask.get(name), name))}" for name in _NUMBERS[shape]]
    if shape == "polygon":
        points = mask.get("points")
        if not isinstance(points, (list, tuple)) or not 3 <= len(points) <= MAX_POINTS \
                or any(not isinstance(p, (list, tuple)) or len(p) != 2 for p in points):
            raise ValueError(f"O polígono precisa de 3 a {MAX_POINTS} pontos [x, y].")
        parts.append("points=" + " ".join(",".join(_fmt(_number(v, "points")) for v in p) for p in points))
    if shape == "text":
        parts.append(f"text={_safe_text(mask.get('text', ''))}")
    for key, value in (mask.get("extra") or {}).items():
        if not _EXTRA_KEY.match(str(key)) or key in (*_NUMBERS[shape], "oi", "points", "text"):
            raise ValueError("Propriedade extra inválida na máscara.")
        parts.append(f"{key}={_safe_text(value)}")
    return parts


def build(masks: Sequence[Mapping[str, Any]], mode: str, used: Iterable[int] = ()) -> str:
    """Gerar o texto do campo de oclusão, numerando as máscaras novas.

    Máscara sem ``ord`` ganha um número acima de todos os já usados, para nunca herdar o card (e o histórico)
    de uma máscara apagada. Rótulos de texto ficam sempre no número 0, que não gera card.

    Args:
        masks: Máscaras no formato de :func:`parse`.
        mode: ``hide_all`` (esconde todas, adivinha uma) ou ``hide_one``.
        used: Números de card que a nota já usou, inclusive apagados.

    Returns:
        O conteúdo do campo, uma lacuna por máscara.

    Raises:
        ValueError: Modo, forma, número ou coordenada inválidos, ou nenhuma máscara que gere card.
    """
    if mode not in MODES:
        raise ValueError("Modo inválido: use hide_all ou hide_one.")
    if not masks or len(masks) > MAX_MASKS or not any(m.get("shape") != "text" for m in masks):
        raise ValueError(f"Desenhe de 1 a {MAX_MASKS} máscaras.")
    next_ord = max([0, *used, *(int(m.get("ord") or 0) for m in masks)])
    lines = []
    for mask in masks:
        shape = mask.get("shape")
        if shape not in _NUMBERS:
            raise ValueError("Forma inválida: use rect, ellipse, polygon ou text.")
        number = mask.get("ord")
        if shape == "text":
            number = 0
        elif number is None:
            next_ord += 1
            number = next_ord
        if shape != "text" and not (isinstance(number, int) and 1 <= number <= MAX_ORD):
            raise ValueError(f"O número da máscara vai de 1 a {MAX_ORD}.")
        parts = _body(mask, shape) + (["oi=1"] if mode == "hide_all" else [])
        lines.append(f"{{{{c{number}::image-occlusion:{shape}:{':'.join(parts)}}}}}<br>")
    return "".join(lines)
