"""Estatísticas de viagens do Yato no contrato `StatsPayload` do Design System (spec 107).

Regras de contagem:
  - só contam viagens que já começaram; canceladas e removidas ficam fora;
  - uma viagem pertence ao período em que começou; os dias viajados contam no dia em que aconteceram;
  - viagem em andamento conta até hoje;
  - gasto é o que está lançado na Nami; "planejado por dia" é o orçamento dividido por todos os dias da viagem.

Usage:
    from agents.yato.tools_stats import get_stats_payload
"""

from datetime import date, timedelta

from agents.db import run_select
from agents.stats_common import MESES, kpi, period_bounds
from agents.yato import tools

_LABELS = {
    "transporte_ida": "Ida", "transporte_volta": "Volta", "hospedagem": "Hospedagem", "alimentacao": "Alimentação",
    "mobilidade_local": "Mobilidade local", "passeios": "Passeios", "outros": "Outros",
}


def _name(trip: dict) -> str:
    """Nome que a pessoa lê: o título, ou a cidade."""
    return trip["title"] or f"{trip['city']}/{trip['state_uf']}"


def _days(trip: dict, today: date) -> int:
    """Dias já vividos da viagem, contando o de ida e o de volta."""
    return (min(trip["end_date"], today) - trip["start_date"]).days + 1


def _totals(trips: list[dict], start: date, end: date, today: date) -> dict:
    """Somar os números do topo das viagens que começaram no período."""
    mine = [t for t in trips if start <= t["start_date"] <= end]
    lived = sum(_days(t, today) for t in mine)
    planned_days = sum((t["end_date"] - t["start_date"]).days + 1 for t in mine if t["estimated"])
    spent = sum(e["amount"] for t in mine for e in t["expenses"])
    return {
        "mine": mine,
        "days": sum(1 for d in _travelled(trips, today) if start <= d <= end),
        "cities": len({(t["city"], t["state_uf"]) for t in mine}),
        "states": len({t["state_uf"] for t in mine}),
        "spent": spent,
        "per_day": spent / lived if lived else 0.0,
        "planned_per_day": sum(t["estimated"] for t in mine) / planned_days if planned_days else 0.0,
    }


def _travelled(trips: list[dict], today: date) -> set[date]:
    """Dias em que a pessoa estava viajando (dois roteiros no mesmo dia contam uma vez)."""
    return {t["start_date"] + timedelta(days=i) for t in trips for i in range(_days(t, today))}


def get_stats_payload(year: int = 0, month: int | None = None) -> dict:
    """Montar as estatísticas de um ano, ou de um mês dele

    Args:
        year: Ano; 0 é o ano corrente em São Paulo.
        month: Mês de 1 a 12, ou None para o ano inteiro.

    Returns:
        `{"status": "ok", ...StatsPayload}` ou `{"status": "error", "message"}`.
    """
    today = date.fromisoformat(tools._today())
    year = year or today.year
    if month is not None and not 1 <= month <= 12:
        return {"status": "error", "message": "O mês vai de 1 a 12"}
    start, end, prev_start, prev_end = period_bounds(year, month, today)
    trips = run_select(
        """
        SELECT t.id, t.title, t.city, t.state_uf, t.start_date, t.end_date,
               COALESCE((SELECT SUM(b.estimated) FROM trip_budget_items b WHERE b.trip_id = t.id), 0)::float AS estimated
        FROM trips t WHERE NOT t.deleted AND t.status <> 'cancelada' AND t.start_date <= %s ORDER BY t.start_date DESC
        """, (today,))
    for t in trips:
        t["expenses"] = tools._live_expenses(t["id"])
    now, before = _totals(trips, start, end, today), _totals(trips, prev_start, prev_end, today)
    # Sem viagem no ano passado não existe comparação honesta.
    has_prev = bool(before["days"] or before["mine"])

    def number(key: str, label: str, field: str, **extra) -> dict:
        """Um número do topo, com o anterior só quando dá para comparar."""
        return kpi(key, label, round(now[field], 2), round(before[field], 2) if has_prev else None, **extra)

    travelled = sorted(d for d in _travelled(trips, today) if d.year == year)
    by_category: dict[str, float] = {}
    for t in now["mine"]:
        for e in t["expenses"]:
            by_category[e["category"]] = by_category.get(e["category"], 0.0) + e["amount"]
    by_state: dict[str, int] = {}
    for t in now["mine"]:
        by_state[t["state_uf"]] = by_state.get(t["state_uf"], 0) + 1

    def ranking(counts: dict, labels: dict | None = None) -> list[dict]:
        """Do maior para o menor; empate em ordem alfabética."""
        return [{"label": (labels or {}).get(k, k), "count": round(v, 2)} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    rankings = {
        key: {"title": title, "items": items[:8]}
        for key, title, items in (("categories", "Onde foi o dinheiro (R$)", ranking(by_category, _LABELS)), ("states", "Estados", ranking(by_state))) if items
    }
    records = []
    if now["mine"]:
        longest = max(now["mine"], key=lambda t: _days(t, today))
        n = _days(longest, today)
        records.append({"label": "Viagem mais longa", "value": f"{n} dia{'' if n == 1 else 's'}", "detail": _name(longest)})
    name = f"{MESES[month - 1]} de " if month else ""
    return {
        "status": "ok",
        "period": {"year": year, "month": month, "label": f"{name}{year}"},
        "previous": {"label": f"{name}{year - 1}"} if has_prev else None,
        "kpis": [
            kpi("trips", "Viagens", len(now["mine"]), len(before["mine"]) if has_prev else None, decimals=0),
            number("days", "Dias viajando", "days", decimals=0),
            number("cities", "Cidades", "cities", decimals=0),
            number("states", "Estados", "states", decimals=0),
            # Número sem base não aparece: "R$ 0 por dia" pareceria viagem de graça.
            *([number("per_day", "Gasto por dia", "per_day", unit="R$", decimals=0)] if now["spent"] else []),
            *([number("planned_per_day", "Planejado por dia", "planned_per_day", unit="R$", decimals=0)] if now["planned_per_day"] else []),
        ],
        "daily": [{"date": d.isoformat(), "value": 1} for d in travelled],
        "monthly": [{"month": m, "value": sum(1 for d in travelled if d.month == m)} for m in range(1, 13)],
        "monthlyUnit": "dias viajando",
        "distribution": [],
        "rankings": rankings,
        "records": records,
        "moments": [{"id": t["id"], "title": _name(t), "subtitle": f"{t['start_date']:%d/%m} a {t['end_date']:%d/%m}", "image": None, "rating": None}
                    for t in now["mine"][:12]],
        "first_year": min((t["start_date"].year for t in trips), default=year) if trips else year,
    }
