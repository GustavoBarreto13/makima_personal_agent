"""Estatísticas neutras dos flashcards (spec 089 T055): motor puro, sem banco.

Recebe linhas do histórico e dos cards e devolve números prontos para a tela. Não existe
sequência de dias, contagem de dias parados nem categoria de "atraso" (acessibilidade cognitiva):
o que venceu antes simplesmente aparece como carga de hoje.

Usage:
    from agents.kurisu.cards import stats
    stats.summarize(reviews, cards, now=agora, rollover_hour=4, desired_retention=0.9)
"""

from collections import Counter
from datetime import datetime, timedelta
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

from agents.kurisu.cards import scheduler as sch

_SP = ZoneInfo("America/Sao_Paulo")
MATURE_DAYS = 21  # mesmo corte do Anki entre card "jovem" e "maduro"
MIN_HOUR_SAMPLE = 20  # menos que isso não sustenta recomendar um horário
FUTURE_DAYS = 90
CALENDAR_DAYS = 365
_PERIODS = {"today": 1, "week": 7, "month": 30, "year": 365}
_SCHEDULED = ("learn", "day_learn", "review")
_STABILITY = ((1, "< 1 dia"), (7, "1–7 dias"), (30, "7–30 dias"), (90, "30–90 dias"), (365, "90–365 dias"),
              (float("inf"), "1 ano ou mais"))


def _rate(passed: int, total: int) -> float | None:
    """Fração de acertos, ou ``None`` quando não há resposta."""
    return round(passed / total, 4) if total else None


def _queue_of(card: Mapping[str, Any]) -> str:
    """Fila do card; enterrado conta pela fila de origem (``prev_queue``, às vezes ``tipo:fila``)."""
    if card["queue"].endswith("_buried"):
        return (card.get("prev_queue") or "new").split(":")[-1]
    return card["queue"]


def true_retention(reviews: Sequence[Mapping[str, Any]], now: datetime, rollover_hour: int) -> dict:
    """Retenção real: só revisões (não aprendizado), primeira resposta de cada card no dia de estudo.

    Args:
        reviews: Linhas com ``card_id``, ``rating``, ``reviewed_at``, ``last_interval_days``, ``review_type``.
        now: Instante de referência.
        rollover_hour: Hora da virada do dia de estudo.

    Returns:
        ``{periodo: {"young"|"mature"|"all": {"total", "passed", "rate"}}}``.
    """
    first: dict[tuple, Mapping[str, Any]] = {}
    for row in sorted(reviews, key=lambda r: r["reviewed_at"]):
        if row["review_type"] == "review":
            first.setdefault((row["card_id"], sch.study_day(row["reviewed_at"], rollover_hour)), row)
    today = sch.study_day(now, rollover_hour)
    out = {}
    for name, days in _PERIODS.items():
        rows = [(r["last_interval_days"] >= MATURE_DAYS, r["rating"] > 1)
                for (_, day), r in first.items() if 0 <= (today - day).days < days]
        groups = {"young": [ok for mature, ok in rows if not mature], "mature": [ok for mature, ok in rows if mature],
                  "all": [ok for _, ok in rows]}
        out[name] = {k: {"total": len(v), "passed": sum(v), "rate": _rate(sum(v), len(v))} for k, v in groups.items()}
    return out


def future_due(cards: Sequence[Mapping[str, Any]], now: datetime, rollover_hour: int) -> dict:
    """Carga prevista por dia de estudo; o que já venceu entra em hoje (posição 0)."""
    today = sch.study_day(now, rollover_hour)
    daily = [0] * FUTURE_DAYS
    for card in cards:
        if card["queue"] == "suspended" or _queue_of(card) not in _SCHEDULED or card["due_at"] is None:
            continue
        offset = max(0, (sch.study_day(card["due_at"], rollover_hour) - today).days)
        if offset < FUTURE_DAYS:
            daily[offset] += 1
    return {"daily": daily, "next_7": sum(daily[:7]), "next_30": sum(daily[:30]), "next_90": sum(daily)}


def maturity(cards: Sequence[Mapping[str, Any]]) -> dict:
    """Quantos cards há em cada estágio (cada card conta uma vez)."""
    out = {"new": 0, "learning": 0, "young": 0, "mature": 0, "suspended": 0}
    for card in cards:
        queue = _queue_of(card)
        if queue in ("new", "suspended"):
            out[queue] += 1
        elif queue == "review":
            out["mature" if card["interval_days"] >= MATURE_DAYS else "young"] += 1
        else:
            out["learning"] += 1
    return out


def distributions(cards: Sequence[Mapping[str, Any]]) -> dict:
    """Histogramas de estabilidade (faixas em dias) e dificuldade (1 a 10) do FSRS."""
    stability = Counter(next(label for limit, label in _STABILITY if c["stability"] < limit)
                        for c in cards if c["stability"] is not None)
    difficulty = Counter(min(10, max(1, round(c["difficulty"]))) for c in cards if c["difficulty"] is not None)
    return {"stability": [{"label": label, "count": stability[label]} for _, label in _STABILITY],
            "difficulty": [{"label": str(n), "count": difficulty[n]} for n in range(1, 11)]}


def hours(reviews: Sequence[Mapping[str, Any]]) -> dict:
    """Acertos por hora do relógio de São Paulo e a melhor hora (só com amostra suficiente)."""
    total, passed = Counter(), Counter()
    for row in reviews:
        hour = row["reviewed_at"].astimezone(_SP).hour
        total[hour] += 1
        passed[hour] += row["rating"] > 1
    by_hour = [{"hour": h, "total": total[h], "rate": _rate(passed[h], total[h])} for h in range(24)]
    enough = [h for h in by_hour if h["total"] >= MIN_HOUR_SAMPLE]
    best = max(enough, key=lambda h: (h["rate"], h["total"]))["hour"] if enough else None
    return {"by_hour": by_hour, "best_hour": best}


def summarize(reviews: Sequence[Mapping[str, Any]], cards: Sequence[Mapping[str, Any]], *, now: datetime,
              rollover_hour: int, desired_retention: float) -> dict:
    """Montar o pacote completo da tela de estatísticas.

    Args:
        reviews: Histórico ativo (sem revisões desfeitas).
        cards: Cards existentes (sem apagados).
        now: Instante de referência.
        rollover_hour: Hora da virada do dia de estudo.
        desired_retention: Meta de retenção para comparar.

    Returns:
        ``true_retention``, ``desired_retention``, ``future_due``, ``maturity``, ``distributions``,
        ``hours`` e ``calendar`` (só os dias em que houve estudo, sem dias zerados).
    """
    since = sch.study_day(now, rollover_hour) - timedelta(days=CALENDAR_DAYS - 1)
    days = Counter(sch.study_day(r["reviewed_at"], rollover_hour) for r in reviews)
    return {
        "true_retention": true_retention(reviews, now, rollover_hour),
        "desired_retention": desired_retention,
        "future_due": future_due(cards, now, rollover_hour),
        "maturity": maturity(cards),
        "distributions": distributions(cards),
        "hours": hours(reviews),
        "calendar": [{"date": d.isoformat(), "count": n} for d, n in sorted(days.items()) if d >= since],
    }
