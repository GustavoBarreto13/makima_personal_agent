"""Motor puro da semana da meta (spec 113): o que foi feito, semana cuidada e pergunta do mês.

"Puro" quer dizer que aqui não há banco nem rede: entram dados, sai a resposta. Nada do que é calculado
aqui é gravado, e nada aqui conta falhas, sequência de dias ou dívida de uma semana para outra.

Usage:
    from agents.kaguya import goal_week as GW
    GW.week_summary({date(2027, 1, 5): "minimum"}, week_start=date(2027, 1, 4), target=3, hard=True)
"""

from datetime import date, timedelta
from typing import Mapping, Optional

from agents.kaguya.experiment_adherence import monday_of


def week_summary(logs: Mapping[date, str], *, week_start: date, target: Optional[int], hard: bool) -> dict:
    """Resumir uma semana da meta (segunda a domingo).

    A semana está "cuidada" quando a pessoa fez o mínimo, quando fez qualquer coisa numa semana difícil
    ou quando alcançou o ritmo. Meta sem ritmo fica cuidada com qualquer registro.

    Args:
        logs: Dia → tipo do registro (``"normal"`` ou ``"minimum"``).
        week_start: A segunda-feira da semana.
        target: Quantos dias por semana (``None`` = sem ritmo).
        hard: Se a pessoa marcou a semana como difícil.

    Returns:
        ``{"start", "done", "target", "hard", "cared"}``.

    Example:
        >>> week_summary({date(2027, 1, 5): "minimum"}, week_start=date(2027, 1, 4), target=3, hard=False)["cared"]
        True
    """
    end = week_start + timedelta(days=6)
    kinds = [kind for day, kind in logs.items() if week_start <= day <= end]
    done = len(kinds)
    cared = "minimum" in kinds or (done > 0 and (hard or not target)) or bool(target and done >= target)
    return {"start": week_start.isoformat(), "done": done, "target": target, "hard": hard, "cared": cared}


def ask_about_last_week(summary: dict, *, created_on: date, note: Optional[str]) -> bool:
    """Dizer se vale perguntar o que atrapalhou na semana passada.

    Só pergunta quando a meta tem ritmo, já existia a semana inteira, nada foi feito, a semana não foi
    marcada como difícil e a pessoa ainda não respondeu (nem dispensou, que grava um texto vazio).

    Args:
        summary: Resumo da semana passada (ver :func:`week_summary`).
        created_on: Dia em que a meta foi criada.
        note: Resposta já dada (``None`` = ainda não perguntado).

    Returns:
        ``True`` se a pergunta deve aparecer.
    """
    return bool(summary["target"] and not summary["done"] and not summary["hard"] and note is None
                and created_on <= date.fromisoformat(summary["start"]))


def _next_month(day: date) -> date:
    """Achar o mesmo dia no mês seguinte (31 vira o último dia quando o mês é mais curto)."""
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    first_after = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return date(year, month, min(day.day, (first_after - timedelta(days=1)).day))


def review_invite(*, status: str, created_on: date, deadline: date, last_review: Optional[date],
                  today: date) -> Optional[str]:
    """Decidir se a pergunta leve sobre a meta aparece hoje.

    Args:
        status: Situação da meta (só ``"active"`` recebe convite).
        created_on: Dia da criação.
        deadline: Prazo da meta.
        last_review: Dia da última resposta ou dispensa (``None`` = nunca).
        today: Hoje, em São Paulo.

    Returns:
        ``"deadline"`` quando o prazo chegou, ``"month"`` depois de um mês, ou ``None``.

    Example:
        >>> review_invite(status="active", created_on=date(2027, 1, 1), deadline=date(2027, 6, 1),
        ...               last_review=None, today=date(2027, 2, 1))
        'month'
    """
    if status != "active":
        return None
    if today >= deadline and (last_review is None or last_review < deadline):
        return "deadline"
    return "month" if today >= _next_month(last_review or created_on) else None


__all__ = ["week_summary", "ask_about_last_week", "review_invite", "monday_of"]
