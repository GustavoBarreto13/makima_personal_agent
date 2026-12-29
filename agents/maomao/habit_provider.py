"""Fonte automática do hábito "Fechar o dia na Maomao" — ponte Maomao → Kaguya.

Publica o contrato do registry ``agents.kaguya.habit_source_providers``: quais dias já foram
fechados na Maomao. Só sai a data; nenhum dado de saúde (o que comeu, como se sentiu) vai junto.

Usage:
    >>> from agents.maomao.habit_provider import get_activity
    >>> get_activity("2026-12-01", "2026-12-31")  # doctest: +SKIP
    {'2026-12-28': 1.0}
"""

from agents.db import run_select


def get_activity(start_date: str, end_date: str) -> dict[str, float]:
    """Marcar com ``1.0`` cada dia fechado na Maomao

    Um dia está fechado quando tem as duas coisas, em qualquer ordem:

    * pelo menos uma refeição registrada. "Não comi" (``pulado``) também vale: contar como foi já
      é cuidado, e dia difícil não pode virar falha. Refeição só ``planejado`` ainda não aconteceu;
    * estresse ou cansaço respondido, que são as perguntas de fim de dia. O sono sozinho não basta:
      ele costuma ser respondido de manhã e fecharia o dia cedo demais.

    Preencher um dia passado depois também conta, para aquele dia.

    Args:
        start_date: Início do intervalo, ``"AAAA-MM-DD"`` (inclusivo, dia local).
        end_date: Fim do intervalo, ``"AAAA-MM-DD"`` (inclusivo, dia local).

    Returns:
        Mapa esparso ``{"AAAA-MM-DD": 1.0}``; dia ainda aberto fica ausente.
    """
    rows = run_select(
        """
        SELECT s.day
        FROM maomao_daily_state s
        WHERE s.day BETWEEN %(start)s AND %(end)s
          -- respondeu pelo menos uma das perguntas de fim de dia
          AND (s.stress_level IS NOT NULL OR s.fatigue_level IS NOT NULL)
          -- e existe alguma refeição daquele dia que não foi apagada nem é só um plano
          AND EXISTS (
              SELECT 1 FROM maomao_meals m
              WHERE m.day = s.day AND NOT m.deleted AND m.status <> 'planejado'
          )
        """,
        {"start": start_date, "end": end_date},
    )
    return {r["day"].isoformat(): 1.0 for r in rows}
