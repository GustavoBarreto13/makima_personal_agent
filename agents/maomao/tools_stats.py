"""Estatísticas gentis e relatório de consulta da Maomao (Fatia 3, US8 — spec 084).

Lê os registros do período e entrega: Top Safe Foods, Termômetro Gentil, janelas de apetite,
linha do tempo multifatorial, suplementação descritiva, hidratação e peso neutros. Nada aqui
calcula sequência, percentual punitivo ou liga sintoma a um alimento isolado.

Usage:
    >>> from agents.maomao.tools_stats import get_stats
    >>> get_stats(days=30)  # doctest: +SKIP
    {'status': 'ok', 'top_safe_foods': [...], ...}
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from agents.maomao import bridges
from agents.maomao import models_pure as M
from agents.maomao import tools as T  # import circular seguro: só usado em tempo de chamada

# Limites do período (1 dia a ~3 meses), para a consulta nunca ficar pesada.
_MAX_DAYS = 90


def _clamp_days(days: int | None) -> int:
    """Manter o período entre 1 e 90 dias (valor inválido vira 30)."""
    try:
        return max(1, min(int(days), _MAX_DAYS))
    except (TypeError, ValueError):
        return 30


def _group_by_day(rows: list[dict]) -> dict[str, list[dict]]:
    """Agrupar linhas por ``day`` (texto ISO)."""
    out: dict[str, list[dict]] = {}
    for row in rows:
        out.setdefault(str(row["day"])[:10], []).append(row)
    return out


def get_stats(days: int = 30) -> dict[str, Any]:
    """Montar as estatísticas do período (padrão: 30 dias, terminando hoje em São Paulo).

    Args:
        days: Quantos dias olhar (1 a 90).

    Returns:
        ``{"status": "ok", "start", "end", "days", "top_safe_foods", "gentle_thermometer",
        "appetite_windows", "multifactor_timeline", "supplement_summary", "hydration_daily_ml",
        "weight_series", "gut_phases", "symptom_summary"}``.
    """
    days = _clamp_days(days)
    end = M.today_local()
    start = end - timedelta(days=days - 1)
    span = [start + timedelta(days=i) for i in range(days)]
    window = {"start": start, "end": end}

    # Tudo parametrizado: as datas entram só como parâmetros, nunca dentro do texto do SQL.
    states = _group_by_day(T._fetch(
        "SELECT day, gut_state, sleep_quality, stress_level, fatigue_level "
        "FROM maomao_daily_state WHERE day BETWEEN %(start)s AND %(end)s", window))
    meals = T._fetch(
        "SELECT day, block, status, title, portion_eaten, digestive_feedback, eaten_at "
        "FROM maomao_meals WHERE day BETWEEN %(start)s AND %(end)s AND NOT deleted", window)
    symptoms = T._fetch(
        "SELECT day, gases, distensao, dor, frequencia, consistencia FROM maomao_symptoms "
        "WHERE day BETWEEN %(start)s AND %(end)s AND NOT deleted", window)
    hydration = T._fetch(
        "SELECT day, SUM(volume_ml)::int AS total_ml FROM maomao_hydration_logs "
        "WHERE day BETWEEN %(start)s AND %(end)s AND NOT deleted GROUP BY day ORDER BY day", window)
    weights = T._fetch(
        "SELECT day, weight_kg FROM maomao_weight_logs "
        "WHERE day BETWEEN %(start)s AND %(end)s AND NOT deleted ORDER BY day, id", window)
    supp = T._fetch(
        "SELECT (SELECT COUNT(*) FROM maomao_supplements WHERE active)::int AS active_count, "
        "(SELECT COUNT(DISTINCT l.day) FROM maomao_supplement_logs l "
        "   JOIN maomao_supplements s ON s.id = l.supplement_id "
        "  WHERE s.active AND l.day BETWEEN %(start)s AND %(end)s)::int AS taken_days", window)[0]

    meals_by_day = _group_by_day(meals)
    symptoms_by_day = _group_by_day(symptoms)
    # Um estado por dia (a chave primária garante); pega o primeiro de cada lista.
    state_by_day = {k: v[0] for k, v in states.items()}
    violet = bridges.get_violet_range_context(start, end)

    timeline = M.build_multifactor_timeline(span, state_by_day, meals_by_day, symptoms_by_day, violet)
    thermometer = M.compute_gentle_thermometer(
        [{"day": t["day"], "blocks_nourished": t["blocks_nourished"]} for t in timeline])

    phases = {"estavel": 0, "sensivel": 0, "crise": 0, "sem_registro": 0}
    for day in span:
        row = state_by_day.get(day.isoformat())
        phases[row["gut_state"] if row else "sem_registro"] += 1

    symptom_days = [t for t in timeline if t["has_symptoms"]]
    symptom_summary = {
        "records": len(symptoms),
        "days_with_symptoms": len(symptom_days),
        "confounded_days": sum(1 for t in symptom_days if t["confounded"]),
        "peaks": {f: max([int(s.get(f) or 0) for s in symptoms], default=0)
                  for f in ("gases", "distensao", "dor")},
    }
    return T._ok(
        start=start.isoformat(), end=end.isoformat(), days=days,
        top_safe_foods=M.compute_top_safe_foods(meals),
        gentle_thermometer=thermometer,
        appetite_windows=M.compute_appetite_windows(meals),
        multifactor_timeline=timeline,
        supplement_summary=M.format_supplement_summary(supp["taken_days"], days, supp["active_count"]),
        hydration_daily_ml=[{"day": str(h["day"])[:10], "total_ml": h["total_ml"]} for h in hydration],
        weight_series=[{"day": str(w["day"])[:10], "weight_kg": w["weight_kg"]} for w in weights],
        gut_phases=phases,
        symptom_summary=symptom_summary,
    )


def get_consultation_report(days: int = 30, fmt: str = "markdown") -> dict[str, Any]:
    """Gerar o relatório limpo de consulta (gastro/nutricionista).

    Args:
        days: Período em dias (1 a 90, padrão 30).
        fmt: ``markdown`` (texto pronto) ou ``json`` (dados estruturados).

    Returns:
        ``{"status": "ok", "format": "markdown", "days", "markdown"}`` ou, em JSON,
        ``{"status": "ok", "format": "json", "days", "data"}``.
    """
    fmt = (fmt or "markdown").strip().lower()
    if fmt not in ("markdown", "json"):
        return T._err("Formato inválido: use markdown ou json.")
    stats = get_stats(days=days)
    if stats.get("status") == "error":
        return stats
    data = {k: v for k, v in stats.items() if k != "status"}
    # Leitura pura (sem o fechamento preguiçoso da Kaguya) e só o que toca a janela do relatório.
    data["experiments"] = [
        e for e in bridges.list_nutrition_experiments(read_only=True)
        if str(e["start_date"]) <= data["end"] and str(e["end_date"]) >= data["start"]
    ]
    if fmt == "json":
        return T._ok(format="json", days=data["days"], data=data)
    return T._ok(format="markdown", days=data["days"], markdown=M.render_consultation_report_markdown(data))
