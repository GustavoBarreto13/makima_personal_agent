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
]
