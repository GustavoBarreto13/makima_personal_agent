"""Leitura de foto de prato pela Maomao via Gemini Vision (spec 084, US2).

Uma chamada única com ``response_schema``: o modelo devolve JSON com os alimentos, a
textura/preparo visível e os grupos nutritivos. É só uma leitura — o usuário corrige com
1 toque, e a falha da IA nunca impede de salvar a refeição.

O tom é descritivo e neutro: a IA não julga o prato, não conta calorias e não diz o que "deveria" ter.

Usage:
    >>> from agents.maomao.vision import analyze_photo
    >>> analyze_photo(b"...", "image/jpeg")  # doctest: +SKIP
    {'foods': ['arroz', 'frango'], ...}
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Modelo de visão (a Constitution fixa gemini-2.5-flash); pode ser trocado por env sem mexer no código.
VISION_MODEL = os.environ.get("MAOMAO_VISION_MODEL", "gemini-2.5-flash")
GROUPS = ("proteina", "carboidrato_energia", "vegetal_cozido_hidratacao", "gordura", "liquido", "outro")

# Formato de resposta forçado no Gemini (subset de OpenAPI aceito pelo google-genai).
_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "foods": {"type": "ARRAY", "items": {"type": "STRING"}},
        "texture_prep": {"type": "STRING"},
        "nutrient_groups": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(GROUPS)}},
        "confidence": {"type": "STRING", "enum": ["alta", "media", "baixa"]},
        "summary": {"type": "STRING"},
    },
    "required": ["foods", "texture_prep", "nutrient_groups", "confidence", "summary"],
}

_PROMPT = (
    "Olhe a foto de um prato e descreva em português, de forma neutra e curta: "
    "os alimentos que você identifica (foods), a textura/preparo visível, como cozido e macio, cru, "
    "frito, pastoso ou líquido (texture_prep), os grupos nutritivos presentes (nutrient_groups) e um resumo "
    "de uma frase (summary). Marque confidence 'baixa' se a foto estiver escura, borrada ou parcial. "
    "Não julgue o prato, não conte calorias e não diga o que deveria ter."
)


class VisionError(Exception):
    """A leitura da foto não funcionou (a refeição ainda pode ser salva sem ela)."""


def normalize(raw: dict[str, Any]) -> dict[str, Any]:
    """Limpar a resposta do modelo: tipos certos, grupos conhecidos e confiança válida.

    Args:
        raw: JSON devolvido pelo Gemini.

    Returns:
        ``{"foods": [...], "texture_prep": str, "nutrient_groups": [...], "confidence": str, "summary": str}``.

    Example:
        >>> normalize({"foods": ["Arroz", " "], "nutrient_groups": ["x", "proteina"]})["foods"]
        ['Arroz']
    """
    foods = [str(f).strip() for f in raw.get("foods") or [] if str(f).strip()]
    groups = [g for g in raw.get("nutrient_groups") or [] if g in GROUPS]
    confidence = raw.get("confidence") if raw.get("confidence") in ("alta", "media", "baixa") else "baixa"
    return {
        "foods": foods,
        "texture_prep": str(raw.get("texture_prep") or "").strip(),
        "nutrient_groups": groups,
        "confidence": confidence,
        "summary": str(raw.get("summary") or "").strip(),
    }


def analyze_photo(data: bytes, mime: str) -> dict[str, Any]:
    """Pedir ao Gemini Vision a leitura estruturada do prato.

    Args:
        data: Bytes da imagem.
        mime: Tipo da imagem (``image/jpeg``...).

    Returns:
        A leitura já normalizada (ver ``normalize``).

    Raises:
        VisionError: Chave ausente, rede/quota ou JSON inválido.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise VisionError("GEMINI_API_KEY não configurada")
    try:
        from google import genai  # noqa: PLC0415 — import lazy
        from google.genai import types  # noqa: PLC0415

        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=VISION_MODEL,
            contents=[types.Part.from_bytes(data=data, mime_type=mime), _PROMPT],
            config={"response_mime_type": "application/json", "response_schema": _SCHEMA},
        )
        return normalize(json.loads(resp.text))
    except Exception as exc:  # noqa: BLE001 — rede, quota, JSON malformado
        logger.warning("Maomao: falha no Gemini Vision: %s", exc)
        raise VisionError("Não consegui ler a foto agora.") from exc
