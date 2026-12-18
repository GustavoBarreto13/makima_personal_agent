"""Provedor da Futaba para a Komi (vínculos de Co-op e indicações — spec 083)."""

from __future__ import annotations

from typing import Any

from agents.db import run_select
from agents.futaba.schema import ensure_schema

LINK_TYPES: tuple[str, ...] = ("game", "game_play_log")


def resolve_entity_summary(entity_type: str, entity_id: str) -> dict[str, Any] | None:
    """Resolve título e rota de um vínculo ``game`` ou ``game_play_log`` para a tela da Komi."""
    ensure_schema()
    if entity_type == "game":
        rows = run_select("SELECT id, title, status FROM games WHERE id = %s AND deleted = FALSE", (entity_id,))
        if not rows:
            return None
        g = rows[0]
        return {
            "entity_type": "game",
            "entity_id": g["id"],
            "title": g["title"],
            "subtitle": f"Jogo ({g['status']})",
            "href": f"/games#jogo/{g['id']}",
        }
    if entity_type == "game_play_log":
        rows = run_select(
            "SELECT id, game_id, game_title, played_date FROM play_logs WHERE id = %s AND deleted = FALSE",
            (entity_id,),
        )
        if not rows:
            return None
        l = rows[0]
        return {
            "entity_type": "game_play_log",
            "entity_id": l["id"],
            "title": f"Co-op: {l['game_title']}",
            "subtitle": str(l["played_date"]),
            "href": f"/games#jogo/{l['game_id']}",
        }
    return None
