"""Ponte da Futaba com o Caderno da Kurisu (``Jogos/<Título>.md`` — spec 083).

Regras:
- Alterar ``games.review``, ``games.notes`` ou ``play_logs`` **com texto** chama ``push_game_note``.
- Sessões de sync automático sem texto nunca criam nota vazia.
- Edições na nota voltam para ``games.review`` / ``games.notes`` dentro de ``SAVEPOINT``.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from agents.db import run_select
from agents.futaba.schema import ensure_schema

logger = logging.getLogger(__name__)


def _safe_filename(title: str) -> str:
    clean = re.sub(r'[<>:"/\\|?*]+', "", (title or "").strip())
    return clean or "Sem Título"


def render_game_markdown(
    game: dict[str, Any],
    logs: list[dict[str, Any]],
) -> str:
    """Renderiza o markdown canônico ``Jogos/<Título>.md`` conforme ``contracts/note-and-capture.md``."""
    lines = [
        "---",
        "agente: futaba",
        "tipo: game",
        f"id: {game['id']}",
        f"status: {game.get('status') or 'backlog'}",
    ]
    if game.get("rating") is not None:
        lines.append(f"nota: {float(game['rating']):.1f}")
    lines.extend(["---", "", f"# {game['title']}", ""])

    if game.get("review"):
        lines.extend(["## Resenha", str(game["review"]).strip(), ""])

    if game.get("notes"):
        lines.extend(["## Anotações", str(game["notes"]).strip(), ""])

    text_logs = [l for l in logs if (l.get("notes") or "").strip()]
    if text_logs:
        lines.append("## Sessões")
        for l in text_logs:
            mins = int(l.get("duration_minutes") or 0)
            dur = f"{mins // 60}h{mins % 60:02d}" if mins >= 60 else f"{mins}min"
            cycle = int(l.get("cycle") or 1)
            run_part = f" · Run {cycle}" if cycle > 1 else ""
            lines.append(f"### {l['played_date']} · {l.get('platform') or 'pc'} · {dur}{run_part}")
            lines.append(str(l["notes"]).strip())
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def push_game_note(game_id: str) -> bool:
    """Sincroniza a nota canônica ``Jogos/<Título>.md`` na Kurisu em best-effort."""
    ensure_schema()
    games = run_select("SELECT * FROM games WHERE id = %s AND deleted = FALSE", (game_id,))
    if not games:
        return False
    game = games[0]
    logs = run_select(
        """
        SELECT * FROM play_logs
        WHERE game_id = %s AND deleted = FALSE AND notes IS NOT NULL AND TRIM(notes) <> ''
        ORDER BY played_date DESC, created_at DESC
        """,
        (game_id,),
    )
    if not (game.get("review") or game.get("notes") or logs):
        return False

    path = f"Jogos/{_safe_filename(game['title'])}.md"
    content = render_game_markdown(game, logs)
    try:
        from agents.kurisu.notes import service as notes_service

        if hasattr(notes_service, "upsert_entity_note"):
            notes_service.upsert_entity_note(
                agent="futaba",
                entity_type="game",
                entity_id=game_id,
                path=path,
                content=content,
            )
            return True
    except Exception:  # noqa: BLE001
        logger.debug("Futaba notes_bridge: serviço de notas indisponível", exc_info=True)
    return False
