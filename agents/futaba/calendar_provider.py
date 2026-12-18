"""Provedor da Futaba para o Calendar Hub da Kaguya e espelho Google Calendar (spec 083).

Expõe:
- Sessões registradas em ``play_logs``;
- Marcos de conclusão (``date_finished``, ``date_completed_100``);
- Datas de lançamento da wishlist/backlog (``release_date``).
Com guarda ``_MAX_EVENTS_PER_SOURCE = 500``.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from agents.db import run_select
from agents.futaba.schema import ensure_schema

SOURCE_ID = "futaba"
CALENDAR_NAME = "Futaba — Games"
_MAX_EVENTS_PER_SOURCE = 500


def get_calendar_events(start_date: date, end_date: date) -> list[dict[str, Any]]:
    """Retorna eventos da Futaba no intervalo ``[start_date, end_date]`` para o Calendar Hub."""
    ensure_schema()
    events: list[dict[str, Any]] = []

    # 1. Sessões de jogo
    logs = run_select(
        """
        SELECT id, game_id, game_title, played_date, duration_minutes, platform, milestone
        FROM play_logs
        WHERE deleted = FALSE AND played_date BETWEEN %s AND %s
        ORDER BY played_date ASC
        LIMIT %s
        """,
        (start_date, end_date, _MAX_EVENTS_PER_SOURCE),
    )
    for l in logs:
        mins = int(l.get("duration_minutes") or 0)
        dur = f" ({mins}min)" if mins > 0 else ""
        events.append(
            {
                "id": f"futaba:log:{l['id']}",
                "source": SOURCE_ID,
                "date": l["played_date"].isoformat(),
                "title": f"Jogou {l['game_title']}{dur}",
                "kind": "session",
                "href": f"/games#jogo/{l['game_id']}",
            }
        )

    # 2. Lançamentos futuros da wishlist/backlog
    remaining = max(0, _MAX_EVENTS_PER_SOURCE - len(events))
    if remaining > 0:
        releases = run_select(
            """
            SELECT id, title, release_date, status
            FROM games
            WHERE deleted = FALSE
              AND status IN ('wishlist', 'backlog')
              AND release_date BETWEEN %s AND %s
            ORDER BY release_date ASC
            LIMIT %s
            """,
            (start_date, end_date, remaining),
        )
        for r in releases:
            events.append(
                {
                    "id": f"futaba:release:{r['id']}",
                    "source": SOURCE_ID,
                    "date": r["release_date"].isoformat(),
                    "title": f"Lançamento: {r['title']}",
                    "kind": "release",
                    "href": f"/games#jogo/{r['id']}",
                }
            )

    # 3. Marcos de 100% / zerado
    remaining = max(0, _MAX_EVENTS_PER_SOURCE - len(events))
    if remaining > 0:
        milestones = run_select(
            """
            SELECT id, title, date_finished, date_completed_100
            FROM games
            WHERE deleted = FALSE
              AND (
                  date_finished BETWEEN %s AND %s
                  OR date_completed_100 BETWEEN %s AND %s
              )
            LIMIT %s
            """,
            (start_date, end_date, start_date, end_date, remaining),
        )
        for m in milestones:
            if m.get("date_finished") and start_date <= m["date_finished"] <= end_date:
                events.append(
                    {
                        "id": f"futaba:beaten:{m['id']}",
                        "source": SOURCE_ID,
                        "date": m["date_finished"].isoformat(),
                        "title": f"Zerou: {m['title']}",
                        "kind": "milestone",
                        "href": f"/games#jogo/{m['id']}",
                    }
                )
            if m.get("date_completed_100") and start_date <= m["date_completed_100"] <= end_date:
                events.append(
                    {
                        "id": f"futaba:100:{m['id']}",
                        "source": SOURCE_ID,
                        "date": m["date_completed_100"].isoformat(),
                        "title": f"100%: {m['title']}",
                        "kind": "milestone",
                        "href": f"/games#jogo/{m['id']}",
                    }
                )

    return events[:_MAX_EVENTS_PER_SOURCE]


def list_calendar_events(start_date: str | date, end_date: str | date) -> list[dict[str, Any]]:
    """Adaptador no contrato do Calendar Hub (``agents/kaguya/calendar_hub.py``)."""
    from agents.futaba.models_pure import parse_local_date

    s = parse_local_date(start_date)
    e = parse_local_date(end_date)
    if not s or not e:
        return []
    raw = get_calendar_events(s, e)
    return [
        {
            "cal": SOURCE_ID,
            "date": item["date"],
            "start": None,
            "end": None,
            "all_day": True,
            "title": item["title"],
            "kind": f"game-{item['kind']}",
            "ref_id": item["id"],
            "deep_link": item["href"],
        }
        for item in raw
    ]
