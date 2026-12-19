"""Pontes da Maomao com outros agentes (spec 084).

Regra: a Maomao nunca escreve nas tabelas de outro agente. Aqui só existem leituras
(Violet) e, nas próximas fatias, chamadas às tools públicas da Nami e da Kaguya.

Usage:
    >>> from agents.maomao.bridges import get_violet_day_context
    >>> get_violet_day_context("2026-12-18")  # doctest: +SKIP
    {'available': False, 'emotions': []}
"""

from __future__ import annotations

import logging
from datetime import date

from agents.db import run_select

logger = logging.getLogger(__name__)


def get_violet_day_context(day: date) -> dict:
    """Ler (somente leitura) o que a Violet registrou no dia: emoções e intensidade.

    A Violet não guarda sono nem estresse como números; ela guarda registros emocionais
    (emoção + intensidade 0–10). Devolvemos isso como contexto; sono, estresse e cansaço
    continuam vindo do fallback opcional da própria Maomao.

    Args:
        day: Dia local consultado.

    Returns:
        ``{"available": bool, "emotions": [{"name", "intensity"}]}``. Se a Violet não tem
        nada no dia (ou o banco dela não responde), ``available`` é ``False`` e a lista vem
        vazia — a Maomao nunca insiste nem trava por causa disso.
    """
    try:
        # Junta registro emocional -> página do dia -> nome da emoção.
        rows = run_select(
            """
            SELECT e.name AS name, l.intensity AS intensity
              FROM journal_emotion_logs l
              JOIN journal_pages p ON p.id = l.page_id
              LEFT JOIN journal_emotions e ON e.id = l.emotion_id
             WHERE p.date = %(day)s
             ORDER BY l.created_at
            """,
            {"day": day},
        )
    except Exception:  # noqa: BLE001 — a ponte é opcional: qualquer falha vira "sem dados"
        logger.info("Maomao: contexto da Violet indisponível.", exc_info=True)
        return {"available": False, "emotions": []}

    emotions = [{"name": r.get("name") or "", "intensity": r.get("intensity")} for r in rows]
    return {"available": bool(emotions), "emotions": emotions}
