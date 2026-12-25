"""A regra de "Recomeçar de hoje", num lugar só (spec 092, FR-022).

Vencimento anterior ao recomeço não é cobrado: não entra em "A pagar", em aviso, em boleto nem no livre, em mês nenhum.
A dívida continua inteira em "Minhas dívidas", e o dono pode pagar uma parcela antiga quando quiser.

Quem lista, quem escolhe a parcela e quem paga usam estas funções.

Usage:
    from agents.nami.recomeco import antes_do_recomeco, ler_recomeco
    if not antes_do_recomeco(vencimento, ler_recomeco(cur)): ...
"""

from __future__ import annotations

from datetime import date
from typing import Any


def antes_do_recomeco(due: date, desde: date | str | None) -> bool:
    """Dizer se um vencimento é anterior ao "Recomeçar de hoje" e, por isso, não é mais cobrado

    Args:
        due: Vencimento.
        desde: Data do recomeço (``nami_settings.tracking_since``), ou None se nunca houve.

    Example:
        >>> [antes_do_recomeco(date(2026, 12, 30), d) for d in (None, "2026-12-30", date(2027, 1, 1))]
        [False, False, True]
    """
    return desde is not None and due.isoformat() < str(desde)


def ler_recomeco(cur: Any) -> date | None:
    """Ler a data do recomeço no cursor aberto (que devolve dicionários); None se nunca houve"""
    cur.execute("SELECT tracking_since FROM nami_settings WHERE id = 1")
    linha = cur.fetchone()
    return linha["tracking_since"] if linha else None
