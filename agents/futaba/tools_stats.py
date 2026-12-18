"""Estatísticas e Rewind da Futaba (spec 083 — Fatia 3).

Implementa:
- ``build_stats_payload(...)``: função PURA que gera o ``StatsPayload`` no contrato do Design System;
- ``get_stats_payload(year=0, month=None)``: consulta PostgreSQL e delega para ``build_stats_payload``;
- ``get_game_stats(year=None)``: resumo conciso para o chat / MCP ``/mcp/futaba``.
"""

from __future__ import annotations

from calendar import monthrange
from collections import Counter
from datetime import date
from typing import Any

from agents.db import run_select
from agents.futaba.models_pure import (
    compute_cost_per_hour,
    compute_total_minutes,
    parse_local_date,
    today_local,
)
from agents.futaba.schema import ensure_schema


MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto",
         "Setembro", "Outubro", "Novembro", "Dezembro"]
PLATAFORMAS = {"pc": "PC", "steam": "Steam", "xbox": "Xbox", "pc_gamepass": "PC Game Pass",
               "ambos": "PC e console", "outro": "Outra"}


def period_bounds(year: int, month: int | None, today: date) -> tuple[date, date, date, date]:
    """Devolve ``(início, fim, início_anterior, fim_anterior)`` do período e do mesmo trecho do ano anterior.

    Mês: o mês inteiro. Ano em andamento sem mês: de 1º/jan até hoje (o ano anterior é cortado no
    mesmo dia/mês, senão o ano atual sempre pareceria pior). Ano fechado: o ano todo. ``year=0`` é
    "todo o período" (sem comparação).

    Args:
        year: Ano pedido (0 = histórico inteiro).
        month: Mês 1–12 ou ``None``.
        today: Hoje no fuso local.

    Returns:
        Quatro datas; o par anterior é ``(date.min, date.min)`` quando não há comparação.
    """
    if not year:
        return date(1970, 1, 1), today, date.min, date.min
    if month:
        return (date(year, month, 1), date(year, month, monthrange(year, month)[1]),
                date(year - 1, month, 1), date(year - 1, month, monthrange(year - 1, month)[1]))
    if year == today.year:
        end = today
        # min() trata 29/fev quando o ano anterior não é bissexto.
        prev_end = date(year - 1, today.month, min(today.day, monthrange(year - 1, today.month)[1]))
    else:
        end, prev_end = date(year, 12, 31), date(year - 1, 12, 31)
    return date(year, 1, 1), end, date(year - 1, 1, 1), prev_end


def _between(d: date | None, start: date, end: date) -> bool:
    """Diz se a data existe e está dentro do intervalo (inclusive)."""
    return d is not None and start <= d <= end


def _fmt_min(minutes: int) -> str:
    """Formata minutos como ``2h 05min`` ou ``45min``."""
    return f"{minutes // 60}h {minutes % 60:02d}min" if minutes >= 60 else f"{minutes}min"


def _game_minutes(g: dict[str, Any]) -> int:
    """Total híbrido de minutos do jogo (``GREATEST(steam + xbox, manual)``)."""
    return compute_total_minutes(g.get("steam_minutes"), g.get("xbox_minutes"), g.get("manual_minutes"))


def _period_numbers(games: list[dict[str, Any]], logs: list[dict[str, Any]], start: date, end: date) -> dict[str, Any]:
    """Calcula os números de um período: jogos distintos, horas, zerados, 100%, nota média e R$/h médio."""
    in_logs = [l for l in logs if _between(parse_local_date(l.get("played_date")), start, end)]
    played_ids = {l.get("game_id") for l in in_logs if l.get("game_id")}
    by_id = {g["id"]: g for g in games}
    played = [by_id[i] for i in played_ids if i in by_id]
    beaten = [g for g in games if _between(parse_local_date(g.get("date_finished")), start, end)]
    done100 = [g for g in games if g.get("completed_100") and _between(parse_local_date(g.get("date_completed_100")), start, end)]
    rated = [float(g["rating"]) for g in {g["id"]: g for g in played + beaten}.values() if g.get("rating") is not None]
    costs = []
    for g in played:
        cph = compute_cost_per_hour(g.get("price_paid"), _game_minutes(g), bool(g.get("via_gamepass")))
        if cph is not None:
            costs.append(cph)
    return {
        "logs": in_logs, "played_ids": played_ids, "played": played, "beaten": beaten, "done100": done100,
        "minutes": sum(int(l.get("duration_minutes") or 0) for l in in_logs),
        "sessions": len(in_logs),
        "avg_rating": round(sum(rated) / len(rated), 2) if rated else 0.0,
        "avg_cost": round(sum(costs) / len(costs), 2) if costs else 0.0,
        "ratings": rated,
    }


def _rank(counter: Counter, limit: int = 8) -> list[dict[str, Any]]:
    """Transforma um ``Counter`` em lista ``[{label, count}]`` ordenada (desempate alfabético)."""
    items = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [{"label": k, "count": v} for k, v in items]


def build_stats_payload(
    games: list[dict[str, Any]],
    logs: list[dict[str, Any]],
    year: int = 0,
    month: int | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Monta o ``StatsPayload`` do Design System a partir de jogos e sessões (função PURA, sem banco).

    Segue as regras do contrato: itens apagados fora da conta; rankings contam JOGOS distintos
    (jogar o mesmo jogo muitas vezes não infla); datas locais; ano em andamento é comparado
    com o MESMO trecho do ano anterior. Sem sequências ("streaks") nem comparação com ideal
    (acessibilidade cognitiva do projeto).

    Args:
        games: Linhas de ``games``.
        logs: Linhas de ``play_logs``; se tiverem ``people`` (lista de ``{id, name}``) alimentam o
            ranking de parceiros de co-op.
        year: Ano (0 = todo o período).
        month: Mês 1–12 ou ``None``.
        today: Hoje no fuso local (injetável nos testes).

    Returns:
        Dicionário no formato ``StatsPayload`` (+ ``first_year``, extensão do domínio).
    """
    hoje = today or today_local()
    target_year = int(year or 0)
    target_month = int(month) if month and target_year else None
    games = [g for g in games if not g.get("deleted")]
    logs = [l for l in logs if not l.get("deleted")]
    start, end, p_start, p_end = period_bounds(target_year, target_month, hoje)
    cur = _period_numbers(games, logs, start, end)
    prev = _period_numbers(games, logs, p_start, p_end) if target_year else None
    # Sem nada no período anterior o delta seria "infinito": melhor não comparar.
    has_prev = bool(prev and (prev["sessions"] or prev["beaten"]))

    label = "Todo o período" if not target_year else (f"{MESES[target_month - 1]} de {target_year}" if target_month else str(target_year))
    prev_label = (f"{MESES[target_month - 1]} de {target_year - 1}" if target_month else str(target_year - 1)) if target_year else ""

    def kpi(key: str, text: str, value: float, prev_value: float | None, **extra: Any) -> dict[str, Any]:
        return {"key": key, "label": text, "value": value, "prev": prev_value if has_prev else None, **extra}

    pv = prev or {}
    kpis = [
        kpi("games", "Jogos jogados", len(cur["played_ids"]), len(pv.get("played_ids", ())), decimals=0),
        kpi("hours", "Horas", round(cur["minutes"] / 60, 1), round(pv.get("minutes", 0) / 60, 1), unit="h", decimals=1),
        kpi("sessions", "Sessões", cur["sessions"], pv.get("sessions", 0), decimals=0),
        kpi("beaten", "Zerados", len(cur["beaten"]), len(pv.get("beaten", ())), decimals=0),
        kpi("completed_100", "100% / 1000G", len(cur["done100"]), len(pv.get("done100", ())), decimals=0),
        kpi("avg_rating", "Nota média", cur["avg_rating"], pv.get("avg_rating", 0.0), unit="/5", decimals=1, absoluteDelta=True),
        kpi("cost_per_hour", "R$/h médio", cur["avg_cost"], pv.get("avg_cost", 0.0), prefix="R$ ", decimals=2, absoluteDelta=True),
    ]

    # Minutos por dia do ANO inteiro (mapa de calor) e horas por mês.
    heat_year = target_year or hoje.year
    per_day: Counter[str] = Counter()
    per_month = [0] * 12
    for l in logs:
        d = parse_local_date(l.get("played_date"))
        if d and d.year == heat_year:
            minutes = int(l.get("duration_minutes") or 0)
            per_day[d.isoformat()] += minutes
            per_month[d.month - 1] += minutes
    daily = [{"date": k, "value": v} for k, v in sorted(per_day.items()) if v > 0]
    monthly = [{"month": i + 1, "value": round(m / 60, 1)} for i, m in enumerate(per_month)]

    # Distribuição de notas: um jogo conta uma vez, com a nota do próprio jogo.
    buckets = {v / 2: 0 for v in range(10, 0, -1)}
    for r in cur["ratings"]:
        buckets[max(0.5, min(5.0, round(float(r) * 2) / 2))] += 1
    distribution = [{"bucket": str(k), "count": c} for k, c in buckets.items()]

    # Rankings por jogo distinto (parceiros de co-op contam sessões).
    genres: Counter[str] = Counter()
    studios: Counter[str] = Counter()
    franchises: Counter[str] = Counter()
    platforms: Counter[str] = Counter()
    for g in cur["played"]:
        genres.update({x for x in (g.get("genres") or []) if x})
        studios.update({x for x in (g.get("developers") or []) if x})
        if g.get("franchise"):
            franchises[g["franchise"]] += 1
        platforms[PLATAFORMAS.get(g.get("platform_played") or "pc", "Outra")] += 1
    partners: Counter[str] = Counter()
    for l in cur["logs"]:
        for person in l.get("people") or []:
            partners[person["name"]] += 1
    wanted = {"genres": ("Gêneros", genres), "developers": ("Estúdios", studios), "franchises": ("Franquias", franchises),
              "platforms": ("Plataformas", platforms), "partners": ("Jogou com", partners)}
    rankings = {k: {"title": t, "items": _rank(c)} for k, (t, c) in wanted.items() if c}

    # Recordes (só os notáveis).
    records: list[dict[str, Any]] = []
    in_period_days = Counter()
    for l in cur["logs"]:
        in_period_days[parse_local_date(l.get("played_date")).isoformat()] += int(l.get("duration_minutes") or 0)
    if in_period_days:
        # Empate: vale o dia mais recente.
        day, minutes = max(in_period_days.items(), key=lambda kv: (kv[1], kv[0]))
        if minutes > 0:
            records.append({"label": "Maior maratona", "value": _fmt_min(minutes), "detail": f"{day[8:]}/{day[5:7]}/{day[:4]}"})
    per_game: Counter[str] = Counter()
    for l in cur["logs"]:
        per_game[l.get("game_id")] += int(l.get("duration_minutes") or 0)
    if per_game:
        top_id, top_min = max(per_game.items(), key=lambda kv: (kv[1], str(kv[0])))
        title = next((g["title"] for g in games if g["id"] == top_id), None)
        if title and top_min > 0:
            records.append({"label": "Jogo mais jogado", "value": _fmt_min(top_min), "detail": title})
    best = None
    for g in cur["played"]:
        cph = compute_cost_per_hour(g.get("price_paid"), _game_minutes(g), bool(g.get("via_gamepass")))
        if cph is not None and (best is None or cph < best[0]):
            best = (cph, g)
    if best:
        records.append({"label": "Melhor custo-benefício", "value": f"R$ {best[0]:.2f}/h".replace(".", ","), "detail": best[1]["title"]})

    # Momentos: o que foi zerado no período (com capa e nota).
    moments = [
        {"id": g["id"], "title": g["title"], "subtitle": str(g["date_finished"])[:4] if g.get("date_finished") else None,
         "image": g.get("cover_url"), "rating": float(g["rating"]) if g.get("rating") is not None else None}
        for g in sorted(cur["beaten"], key=lambda g: str(g.get("date_finished")), reverse=True)[:12]
    ]
    # Primeiro ano com registro (limite do seletor de ano da tela).
    years = [d.year for d in (parse_local_date(l.get("played_date")) for l in logs) if d]
    first_year = min(years + [target_year or hoje.year])

    return {
        "period": {"year": target_year, "month": target_month, "label": label},
        "previous": {"label": prev_label} if has_prev else None,
        "kpis": kpis,
        "daily": daily,
        "monthly": monthly,
        "monthlyUnit": "horas",
        "distribution": distribution,
        "rankings": rankings,
        "records": records,
        "moments": moments,
        "first_year": first_year,
    }


def get_stats_payload(year: int = 0, month: int | None = None) -> dict[str, Any]:
    """Carrega dados do Postgres e gera ``StatsPayload`` completo."""
    ensure_schema()
    games = run_select("SELECT * FROM games WHERE deleted = FALSE")
    logs = run_select("SELECT * FROM play_logs WHERE deleted = FALSE")
    # Parceiros de co-op vêm da Komi; sem ela as estatísticas funcionam do mesmo jeito, só sem esse ranking.
    from agents.futaba.tools import _attach_people

    _attach_people([l for l in logs if l.get("id")], "game_play_log")
    return build_stats_payload(games, logs, year=year, month=month, today=today_local())


def get_game_stats(year: int | None = None) -> dict[str, Any]:
    """Resumo anual de horas, zerados, 100%, plataformas e ``R$/h`` para o chat/MCP."""
    payload = get_stats_payload(year=year or 0)
    return {"status": "ok", "stats": payload}
