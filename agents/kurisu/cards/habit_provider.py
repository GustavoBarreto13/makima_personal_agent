"""Fonte automática de hábito dos flashcards — ponte Kurisu → Kaguya (spec 089, T056).

Publica o contrato do registry ``agents.kaguya.habit_source_providers``: quantas respostas de
cards houve em cada dia. O dia aqui é o **civil** (vira à meia-noite de São Paulo), como nos
demais hábitos, e não o dia de estudo dos cards (que vira às 04:00).

Usage:
    >>> from agents.kurisu.cards.habit_provider import get_activity
    >>> get_activity("2026-12-01", "2026-12-31")
    {'2026-12-21': 12.0}
"""

from agents.db import run_select


def get_activity(start_date: str, end_date: str) -> dict[str, float]:
    """Contar as respostas de cards por dia num intervalo, somando todos os baralhos

    Args:
        start_date: Início do intervalo, ``"AAAA-MM-DD"`` (inclusivo, dia local).
        end_date: Fim do intervalo, ``"AAAA-MM-DD"`` (inclusivo, dia local).

    Returns:
        Mapa esparso ``{"AAAA-MM-DD": respostas}``; dia sem estudo fica ausente.
    """
    rows = run_select(
        """
        SELECT (reviewed_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia, COUNT(*) AS total
        FROM anki_revlog
        -- resposta desfeita não aconteceu; 'manual' é ajuste de agenda, não estudo
        WHERE undone_at IS NULL AND review_type <> 'manual'
          AND (reviewed_at AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %(start)s AND %(end)s
        GROUP BY dia
        """,
        {"start": start_date, "end": end_date},
    )
    return {r["dia"].isoformat(): float(r["total"]) for r in rows}
