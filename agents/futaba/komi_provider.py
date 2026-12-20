"""Vínculos de jogos e sessões na Memória da Komi."""

from agents.db import run_select


def _games(ids: list[str]) -> list[dict]:
    rows = run_select("SELECT id, title FROM games WHERE id = ANY(%s) AND NOT deleted", (ids,))
    return [{"entity_id": r["id"], "title": r["title"], "deep_link": f"/futaba/jogo/{r['id']}",
             "context": "personal"} for r in rows]


def _sessions(ids: list[str]) -> list[dict]:
    rows = run_select("""SELECT id, game_id, game_title, played_date::text AS day FROM play_logs
                       WHERE id = ANY(%s) AND NOT deleted""", (ids,))
    return [{"entity_id": r["id"], "title": r["game_title"], "date": r["day"],
             "deep_link": f"/futaba/jogo/{r['game_id']}", "context": "personal"} for r in rows]


LINK_TYPES = [
    {"entity_type": "game", "agent": "futaba", "label": "Jogos", "icon": "game", "resolve": _games},
    {"entity_type": "game_play_log", "agent": "futaba", "label": "Sessões de jogos", "icon": "game", "resolve": _sessions},
]
