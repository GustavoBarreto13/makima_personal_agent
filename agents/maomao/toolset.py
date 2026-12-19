"""Toolset MCP da Maomao (`/mcp/maomao` — spec 084).

REGRA OBRIGATÓRIA (`tests/test_mcp_makima_robustez.py::test_nenhuma_tool_usa_kwargs`):
nenhuma função em ``TOOLS`` pode usar ``*args`` ou ``**kwargs``.

No endpoint agregado ``/mcp/makima`` cada nome ganha o prefixo ``maomao_``
(ex.: ``maomao_log_meal``), então aqui os nomes ficam simples.
"""

from __future__ import annotations

from typing import Any, Callable

from agents.maomao import tools as T


def set_bottle(volume_ml: int, name: str = "") -> dict[str, Any]:
    """Cadastrar uma garrafa (ex.: "minha garrafa tem 600ml").

    Args:
        volume_ml: Tamanho em ml.
        name: Nome opcional (ex.: "Grande").
    """
    return T.create_bottle(volume_ml=volume_ml, name=name)


def log_supplement(name: str, day: str = "") -> dict[str, Any]:
    """Marcar suplemento como tomado, pelo nome ou começo do nome.

    Args:
        name: Nome ou prefixo (ex.: "vit d").
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
    """
    return T.log_supplement_by_name(name=name, day=day)


def unlog_supplement(name: str, day: str = "") -> dict[str, Any]:
    """Desfazer o "tomei" de um suplemento (toque errado).

    Args:
        name: Nome ou prefixo.
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
    """
    return T.unlog_supplement_by_name(name=name, day=day)


def list_supplements() -> dict[str, Any]:
    """Listar suplementos ativos e se já foram tomados hoje."""
    return T.list_supplements()


def suggest_safe_meal(gut_state: str = "", from_freezer_only: bool = False) -> dict[str, Any]:
    """Sugerir opções seguras (ou do freezer) para o momento, respeitando a fase do intestino.

    Args:
        gut_state: ``estavel``, ``sensivel`` ou ``crise`` (vazio = a fase de hoje).
        from_freezer_only: ``True`` sugere só o que já tem porção no freezer.
    """
    return T.suggest_safe_meal(gut_state=gut_state, from_freezer_only=from_freezer_only)


def update_freezer_stock(recipe_name: str, delta: int) -> dict[str, Any]:
    """Somar ou tirar porções congeladas (ex.: "congelei 4 porções de carne de panela").

    Args:
        recipe_name: Nome ou começo do nome da receita.
        delta: Quantas porções somar (positivo) ou tirar (negativo).
    """
    return T.update_freezer_stock(recipe_name=recipe_name, delta=delta)


def send_shopping_to_nami(items: list[str], list_name: str = "Mercado") -> dict[str, Any]:
    """Enviar itens de compra para a lista da Nami.

    Args:
        items: Itens em texto (ex.: ["arroz 2kg", "brócolis"]).
        list_name: Nome da lista na Nami (padrão "Mercado").
    """
    return T.send_shopping_to_nami(items=items, list_name=list_name)


TOOLS: list[Callable] = [
    T.get_today_summary,
    T.set_daily_state,
    T.log_meal,
    T.log_meal_from_photo,
    T.set_meal_digestive_feedback,
    T.log_symptom,
    list_supplements,
    log_supplement,
    unlog_supplement,
    T.create_supplement,
    set_bottle,
    T.list_bottles,
    T.log_hydration,
    T.log_weight,
    suggest_safe_meal,
    update_freezer_stock,
    send_shopping_to_nami,
]
