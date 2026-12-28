"""Peças comuns das páginas de Estatísticas (contrato `StatsPayload` do Design System).

Só contas de calendário, sem banco. Cada agente faz as próprias consultas em `agents/<nome>/tools_stats.py`.

Usage:
    from agents.stats_common import MESES, period_bounds
"""

from calendar import monthrange
from datetime import date

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
         "Setembro", "Outubro", "Novembro", "Dezembro"]


def period_bounds(year: int, month: int | None, today: date) -> tuple[date, date, date, date]:
    """Calcular início e fim do período e do mesmo trecho do ano anterior

    O ano em andamento vai até hoje, e é comparado com o mesmo trecho do ano passado: comparar com o ano
    fechado faria todo janeiro parecer ruim.

    Args:
        year: Ano escolhido.
        month: Mês de 1 a 12, ou None para o ano.
        today: Hoje, em São Paulo.

    Returns:
        `(início, fim, início_anterior, fim_anterior)`.

    Example:
        >>> period_bounds(2024, None, date(2024, 2, 29))[3]
        datetime.date(2023, 2, 28)
    """
    def last(y: int, m: int) -> date:
        """Último dia do mês (já sabe de anos bissextos)."""
        return date(y, m, monthrange(y, m)[1])

    if month:
        return date(year, month, 1), last(year, month), date(year - 1, month, 1), last(year - 1, month)
    if year == today.year:
        # 29/fev não existe no ano anterior: vira 28/fev.
        end = today
        prev_end = date(year - 1, today.month, min(today.day, monthrange(year - 1, today.month)[1]))
    else:
        end, prev_end = date(year, 12, 31), date(year - 1, 12, 31)
    return date(year, 1, 1), end, date(year - 1, 1, 1), prev_end


def kpi(key: str, label: str, value: float, prev: float | None, **extra) -> dict:
    """Montar um número do topo da página

    Args:
        key: Nome interno.
        label: Nome que a pessoa lê.
        value: Valor do período.
        prev: Valor do período anterior, ou None quando não há com o que comparar.
        **extra: `unit`, `decimals` e outros campos do contrato.

    Returns:
        O item de `kpis` do `StatsPayload`.
    """
    return {"key": key, "label": label, "value": value, "prev": prev, **extra}
