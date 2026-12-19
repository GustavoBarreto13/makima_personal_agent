"""Importar uma receita colada em texto para um rascunho estruturado (spec 084, US6).

Uma chamada ao Gemini Flash com ``response_schema``. O resultado é só um **rascunho**: nada é
gravado até a pessoa revisar e salvar. Links não são abertos aqui (evita buscar páginas
arbitrárias pelo servidor); a pessoa cola o texto da receita.

Usage:
    >>> from agents.maomao.recipe_import import import_recipe_text
    >>> import_recipe_text("Arroz: 1 xícara de arroz...")  # doctest: +SKIP
    {'name': 'Arroz', ...}
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from agents.maomao import models_pure as M

logger = logging.getLogger(__name__)

# Mesma regra do modelo de visão: padrão da Constitution, trocável por env.
IMPORT_MODEL = os.environ.get("MAOMAO_IMPORT_MODEL", "gemini-2.5-flash")

_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "name": {"type": "STRING"},
        "category": {"type": "STRING", "enum": list(M.RECIPE_CATEGORIES)},
        "servings_base": {"type": "NUMBER"},
        "ingredients": {
            "type": "ARRAY",
            "items": {"type": "OBJECT", "properties": {
                "name": {"type": "STRING"}, "qty": {"type": "NUMBER"}, "unit": {"type": "STRING"}},
                "required": ["name"]},
        },
        "steps": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": ["name", "category", "ingredients", "steps"],
}

_PROMPT = (
    "Extraia esta receita em português. Não invente ingredientes nem quantidades que não "
    "estejam no texto. Escolha a categoria que melhor descreve o papel dela na marmita. "
    "Se não houver número de porções, use 1."
)


class RecipeImportError(Exception):
    """A leitura da receita falhou (chave ausente, rede, texto vazio ou JSON inválido)."""


def normalize_draft(raw: dict[str, Any]) -> dict[str, Any]:
    """Transformar a resposta da IA em rascunho válido (campos de revisão ficam vazios)."""
    category = raw.get("category") if raw.get("category") in M.RECIPE_CATEGORIES else "prato_completo"
    try:
        servings = float(raw.get("servings_base") or 1)
    except (TypeError, ValueError):
        servings = 1.0
    return {
        "name": str(raw.get("name", "")).strip(),
        "category": category,
        "servings_base": servings if servings > 0 else 1.0,
        "ingredients": M.clean_ingredients(raw.get("ingredients")),
        "steps": [str(s).strip() for s in raw.get("steps", []) if str(s).strip()],
        # Campos sensoriais/digestivos são da pessoa: a IA não os decide.
        "digestibility_tags": [], "flavor_pref": "", "texture_note": "", "thaw_acceptance": "nao_testado",
    }


def import_recipe_text(text: str) -> dict[str, Any]:
    """Pedir ao Gemini o rascunho estruturado de uma receita colada.

    Args:
        text: Texto da receita (não é aberto como link).

    Returns:
        O rascunho normalizado (ver ``normalize_draft``).

    Raises:
        RecipeImportError: Texto vazio, chave ausente, rede/quota ou resposta inválida.
    """
    if not text or not text.strip():
        raise RecipeImportError("Cole o texto da receita.")
    if text.strip().lower().startswith(("http://", "https://")):
        raise RecipeImportError("Ainda não abro links: cole o texto da receita aqui.")
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RecipeImportError("Importação por IA indisponível no momento.")
    try:
        from google import genai  # noqa: PLC0415 — import lazy

        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=IMPORT_MODEL,
            contents=[_PROMPT, text[:20000]],
            config={"response_mime_type": "application/json", "response_schema": _SCHEMA},
        )
        return normalize_draft(json.loads(resp.text))
    except Exception as exc:  # noqa: BLE001 — rede, quota, JSON malformado
        logger.warning("Maomao: falha ao importar receita (%s).", type(exc).__name__)
        raise RecipeImportError("Não consegui ler a receita agora.") from exc
