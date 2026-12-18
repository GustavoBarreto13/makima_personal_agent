"""Estatísticas e Rewind da Futaba (spec 083 — Fatia 3).

Implementa:
- ``build_stats_payload(...)``: função PURA que gera o ``StatsPayload`` no contrato do Design System;
- ``get_stats_payload(year=0, month=None)``: consulta PostgreSQL e delega para ``build_stats_payload``;
- ``get_game_stats(year=None)``: resumo conciso para o chat / MCP ``/mcp/futaba``.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from typing import Any

from agents.db import run_select
from agents.futaba.models_pure import (
    compute_cost_per_hour,
    compute_total_minutes,
    parse_local_date,
    today_local,
)
from agents.futaba.schema import ensure_schema


def _in_period(d: date | None, year: int, month: int | None) -> bool:
    if d is None:
        return False
    if year and d.year != year:
        return False
    if month and d.month != month:
        return False
    return True


def build_stats_payload(
    games: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    year: int = 0,
    month: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Função PURA que constrói o ``StatsPayload`` completo da Futaba."""
    hoje = today or today_local()
    target_year = int(year or 0)
    target_month = int(month) if month else None

    active_games = [g for g in games if not g.get("deleted")]
    active_logs = [l for l in logs if not l.get("deleted")]

    # Filtra logs do período
    period_logs = [
        l for l in active_logs if _in_period(parse_local_date(l.get("played_date")), target_year, target_month)
    ]

    # Logs do mesmo período no ano anterior (para delta)
    prev_logs: list[dict[str, Any]] = []
    if target_year:
        prev_logs = [
            l for l in active_logs if _in_period(parse_local_date(l.get("played_date")), target_year - 1, target_month)
        ]

    # Jogos zerados e 100% no período (contagem distinta por game_id)
    beaten_games = [
        g for g in active_games if _in_period(parse_local_date(g.get("date_finished")), target_year, target_month)
    ]
    prev_beaten_games = (
        [g for g in active_games if _in_period(parse_local_date(g.get("date_finished")), target_year - 1, target_month)]
        if target_year
        else []
    )
    completed_100_games = [
        g
        for g in active_games
        if g.get("completed_100")
        and (
            not target_year
            or _in_period(parse_local_date(g.get("date_completed_100")), target_year, target_month)
        )
    ]

    # Minutos no período
    if target_year:
        total_minutes = sum(int(l.get("duration_minutes") or 0) for l in period_logs)
        prev_minutes = sum(int(l.get("duration_minutes") or 0) for l in prev_logs)
    else:
        total_minutes = sum(
            compute_total_minutes(g.get("steam_minutes"), g.get("xbox_minutes"), g.get("manual_minutes"))
            for g in active_games
        )
        prev_minutes = 0

    total_hours = round(total_minutes / 60.0, 1)
    prev_hours = round(prev_minutes / 60.0, 1)
    distinct_played_ids = {l.get("game_id") for l in period_logs if l.get("game_id")}

    # Heatmap 12 meses (do ano selecionado ou do ano atual)
    heatmap_year = target_year or hoje.year
    monthly_minutes = [0] * 12
    monthly_sessions = [0] * 12
    for l in active_logs:
        d = parse_local_date(l.get("played_date"))
        if d and d.year == heatmap_year:
            monthly_minutes[d.month - 1] += int(l.get("duration_minutes") or 0)
            monthly_sessions[d.month - 1] += 1

    heatmap = [
        {
            "month": idx + 1,
            "hours": round(monthly_minutes[idx] / 60.0, 1),
            "sessions": monthly_sessions[idx],
        }
        for idx in range(12)
    ]

    # Rankings por jogo distinto
    genre_counter: Counter[str] = Counter()
    platform_counter: Counter[str] = Counter()
    for g in active_games:
        if target_year and g["id"] not in distinct_played_ids and g not in beaten_games:
            continue
        platform_counter[g.get("platform_played") or "pc"] += 1
        for genre in g.get("genres") or []:
            if genre:
                genre_counter[genre] += 1

    # R$/h médio e Melhor Custo-Benefício
    cost_entries: list[tuple[float, dict[str, Any]]] = []
    for g in active_games:
        mins = compute_total_minutes(g.get("steam_minutes"), g.get("xbox_minutes"), g.get("manual_minutes"))
        cph = compute_cost_per_hour(g.get("price_paid"), mins, bool(g.get("via_gamepass")))
        if cph is not None:
            cost_entries.append((cph, g))

    avg_cost_per_hour = (
        round(sum(c for c, _ in cost_entries) / len(cost_entries), 2) if cost_entries else None
    )
    best_value = None
    if cost_entries:
        best_cph, best_g = min(cost_entries, key=lambda x: x[0])
        best_value = {
            "id": best_g["id"],
            "title": best_g["title"],
            "cost_per_hour": best_cph,
            "price_paid": float(best_g["price_paid"]),
        }

    # Relíquia do Backlog (jogo há mais tempo em status='backlog')
    backlog_relic = None
    backlog_with_ts = [g for g in active_games if g.get("status") == "backlog" and g.get("backlog_added_at")]
    if backlog_with_ts:
        def _ts_key(g: dict[str, Any]) -> str:
            v = g["backlog_added_at"]
            return v.isoformat() if isinstance(v, datetime) else str(v)

        oldest = min(backlog_with_ts, key=_ts_key)
        backlog_relic = {
            "id": oldest["id"],
            "title": oldest["title"],
            "backlog_added_at": _ts_key(oldest),
        }

    kpis = [
        {
            "key": "hours",
            "label": "Horas jogadas",
            "value": total_hours,
            "delta": round(total_hours - prev_hours, 1) if target_year else None,
        },
        {
            "key": "beaten",
            "label": "Zerados",
            "value": len(beaten_games),
            "delta": (len(beaten_games) - len(prev_beaten_games)) if target_year else None,
        },
        {
            "key": "completed_100",
            "label": "100% / 1000G",
            "value": len(completed_100_games),
            "delta": None,
        },
        {
            "key": "cost_per_hour",
            "label": "R$/h médio",
            "value": avg_cost_per_hour,
            "delta": None,
        },
    ]

    return {
        "year": target_year,
        "month": target_month,
        "kpis": kpis,
        "heatmap": heatmap,
        "distinct_games_played": len(distinct_played_ids),
        "total_games": len(active_games),
        "rankings": {
            "genres": [{"label": k, "count": v} for k, v in genre_counter.most_common(8)],
            "platforms": [{"label": k, "count": v} for k, v in platform_counter.most_common(8)],
        },
        "highlights": {
            "best_value": best_value,
            "backlog_relic": backlog_relic,
        },
    }


def get_stats_payload(year: int = 0, month: int | None = None) -> dict[str, Any]:
    """Carrega dados do Postgres e gera ``StatsPayload`` completo."""
    ensure_schema()
    games = run_select("SELECT * FROM games WHERE deleted = FALSE")
    logs = run_select("SELECT * FROM play_logs WHERE deleted = FALSE")
    return build_stats_payload(games, logs, year=year, month=month, today=today_local())


def get_game_stats(year: int | None = None) -> dict[str, Any]:
    """Resumo anual de horas, zerados, 100%, plataformas e ``R$/h`` para o chat/MCP."""
    payload = get_stats_payload(year=year or 0)
    return {"status": "ok", "stats": payload}
