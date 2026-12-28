"""Estatísticas de séries da Mai no contrato `StatsPayload` do Design System (spec 106).

Regras de contagem:
  - séries apagadas ficam fora;
  - "episódios" é a soma de `episodes_count` das sessões, nunca o número de sessões;
  - concluídas e largadas são do PERÍODO (`date_finished`, `date_abandoned` e reassistidas), não do acervo todo;
  - gêneros contam séries distintas; canais contam episódios;
  - nada de sequência de dias: a página mostra o que foi visto, sem cobrar constância.

A função antiga `tools.get_stats` continua para o Hermes.

Usage:
    from agents.mai.tools_stats import get_stats_payload
"""

from datetime import date

from agents.db import run_select
from agents.mai.tools import _today_sp
from agents.stats_common import MESES, kpi, period_bounds

# Duração média de um episódio, a mesma conta de `tools.get_stats`.
_EP_MINUTES = 50

_FROM = """
    FROM series_watch_logs w JOIN series s ON s.id = w.series_id
    WHERE s.deleted = FALSE AND w.watched_date BETWEEN %(a)s AND %(b)s
"""


def _totals(start: date, end: date) -> dict:
    """Somar os números do topo em um período."""
    return run_select(
        f"""
        SELECT COALESCE(SUM(w.episodes_count), 0)::int AS episodes, COUNT(DISTINCT s.id)::int AS series,
               (SELECT COUNT(*) FROM series WHERE NOT deleted AND date_finished BETWEEN %(a)s AND %(b)s AND status = 'concluida')::int
             + (SELECT COUNT(*) FROM series, UNNEST(rewatch_dates) d WHERE NOT deleted AND d BETWEEN %(a)s AND %(b)s)::int AS finished,
               (SELECT COUNT(*) FROM series WHERE NOT deleted AND status = 'abandonada' AND date_abandoned BETWEEN %(a)s AND %(b)s)::int AS dropped,
               (SELECT AVG(rating) FROM (SELECT DISTINCT s.id, s.rating {_FROM} AND s.rating IS NOT NULL) r)::float AS rating
        {_FROM}
        """, {"a": start, "b": end})[0]


def get_stats_payload(year: int = 0, month: int | None = None) -> dict:
    """Montar as estatísticas de um ano, ou de um mês dele

    Args:
        year: Ano; 0 é o ano corrente em São Paulo.
        month: Mês de 1 a 12, ou None para o ano inteiro.

    Returns:
        `{"status": "ok", ...StatsPayload}` ou `{"status": "error", "message"}`.
    """
    today = _today_sp()
    year = year or today.year
    if month is not None and not 1 <= month <= 12:
        return {"status": "error", "message": "O mês vai de 1 a 12"}
    start, end, prev_start, prev_end = period_bounds(year, month, today)
    args = {"a": start, "b": end}
    now, before = _totals(start, end), _totals(prev_start, prev_end)
    # Sem nada no ano passado não existe comparação honesta.
    has_prev = before["episodes"] + before["finished"] + before["dropped"] > 0

    def number(key: str, label: str, value: float, old: float, **extra) -> dict:
        """Um número do topo, com o anterior só quando dá para comparar."""
        return kpi(key, label, value, old if has_prev else None, **extra)

    daily = [{"date": r["d"], "value": int(r["n"])} for r in run_select(
        f"SELECT w.watched_date::text AS d, COALESCE(SUM(w.episodes_count), 0) AS n {_FROM} GROUP BY w.watched_date ORDER BY 1",
        {"a": date(year, 1, 1), "b": date(year, 12, 31)})]
    monthly = [{"month": m, "value": sum(d["value"] for d in daily if int(d["date"][5:7]) == m)} for m in range(1, 13)]
    ratings = run_select(f"SELECT rating, COUNT(*) AS n FROM (SELECT DISTINCT s.id, s.rating {_FROM} AND s.rating IS NOT NULL) r GROUP BY 1", args)
    by_rating = {float(r["rating"]): int(r["n"]) for r in ratings}
    networks = run_select(
        f"SELECT s.network AS label, COALESCE(SUM(w.episodes_count), 0)::int AS count {_FROM} AND COALESCE(s.network, '') <> '' "
        "GROUP BY 1 HAVING SUM(w.episodes_count) > 0 ORDER BY 2 DESC, 1 LIMIT 8", args)
    genres = run_select(
        f"SELECT g AS label, COUNT(DISTINCT id)::int AS count FROM (SELECT UNNEST(s.genres) AS g, s.id {_FROM}) t GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 8", args)
    binge = run_select(
        f"SELECT w.watched_date::text AS d, s.title, SUM(w.episodes_count)::int AS n {_FROM} GROUP BY 1, s.id, s.title "
        "HAVING SUM(w.episodes_count) > 1 ORDER BY 3 DESC, 1 DESC LIMIT 1", args)
    top = run_select(
        f"SELECT s.title, SUM(w.episodes_count)::int AS n {_FROM} GROUP BY s.id, s.title HAVING SUM(w.episodes_count) > 0 ORDER BY 2 DESC, 1 LIMIT 1", args)
    done = run_select(
        "SELECT id, title, network, poster_url, rating::float AS rating FROM series "
        "WHERE NOT deleted AND status = 'concluida' AND date_finished BETWEEN %(a)s AND %(b)s ORDER BY date_finished DESC, title LIMIT 12", args)
    first = run_select("SELECT MIN(EXTRACT(YEAR FROM w.watched_date))::int AS y FROM series_watch_logs w JOIN series s ON s.id = w.series_id WHERE NOT s.deleted")[0]["y"]

    records = []
    if binge:
        d = binge[0]["d"]
        records.append({"label": "Maior maratona", "value": f"{binge[0]['n']} episódios", "detail": f"{binge[0]['title']}, {d[8:]}/{d[5:7]}/{d[:4]}"})
    if top:
        n = top[0]["n"]
        records.append({"label": "Mais vista", "value": f"{n} episódio{'' if n == 1 else 's'}", "detail": top[0]["title"]})
    rankings = {
        key: {"title": title, "items": items}
        for key, title, items in (("networks", "Canais, por episódios", networks), ("genres", "Gêneros", genres)) if items
    }
    name = f"{MESES[month - 1]} de " if month else ""
    return {
        "status": "ok",
        "period": {"year": year, "month": month, "label": f"{name}{year}"},
        "previous": {"label": f"{name}{year - 1}"} if has_prev else None,
        "kpis": [
            number("episodes", "Episódios", now["episodes"], before["episodes"], decimals=0),
            number("series", "Séries", now["series"], before["series"], decimals=0),
            number("finished", "Concluídas", now["finished"], before["finished"], decimals=0),
            number("dropped", "Largadas", now["dropped"], before["dropped"], decimals=0),
            number("hours", "Horas", round(now["episodes"] * _EP_MINUTES / 60), round(before["episodes"] * _EP_MINUTES / 60), unit="h", decimals=0),
            # Sem nenhuma nota no período, "0,0" pareceria nota ruim: o número simplesmente não aparece.
            *([number("avg_rating", "Nota média", round(now["rating"], 2), round(before["rating"] or 0, 2), unit="/5", decimals=1, absoluteDelta=True)] if now["rating"] else []),
        ],
        "daily": daily,
        "monthly": monthly,
        "monthlyUnit": "episódios",
        "distribution": [{"bucket": str(v / 2), "count": by_rating.get(v / 2, 0)} for v in range(10, 0, -1)],
        "rankings": rankings,
        "records": records,
        "moments": [{"id": s["id"], "title": s["title"], "subtitle": s["network"], "image": s["poster_url"], "rating": s["rating"]} for s in done],
        "first_year": min(first or year, year),
    }
