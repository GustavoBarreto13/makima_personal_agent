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

logger = logging.getLogger(__name__)

from agents.kurisu.notes.sections import ParsedItemNote
from agents.kurisu.notes.session_sync import SessionTable, apply_sessions, snapshot_sessions

AGENT = "futaba"
TYPE = "game"
FOLDER = "Jogos"
WITH_REVIEW_SECTION = True
WITH_NOTES_SECTION = True
_SESSIONS = SessionTable("play_logs", "game_id", "played_date", "notes", active_filter="AND deleted = FALSE")


def snapshot(cur, game_id: str) -> dict | None:
    cur.execute("SELECT title, review, notes FROM games WHERE id = %s AND deleted = FALSE", (game_id,))
    game = cur.fetchone()
    if not game:
        return None
    return {"title": game["title"], "review": game["review"] or "", "notes": game["notes"] or "",
            "sessions": snapshot_sessions(cur, _SESSIONS, game_id), "quotes": None}


def apply(cur, game_id: str, parsed: ParsedItemNote, explicit: set[str]) -> list[str]:
    cur.execute("SELECT review, notes FROM games WHERE id = %s AND deleted = FALSE", (game_id,))
    game = cur.fetchone()
    if not game:
        return ["O jogo não existe mais na Futaba."]
    for field, value, section in (("review", parsed.review, "resenha"), ("notes", parsed.notes, "anotacoes")):
        if value is not None and (value.strip() or section in explicit) and value.strip() != (game[field] or "").strip():
            cur.execute(f"UPDATE games SET {field} = %s, updated_at = NOW() WHERE id = %s", (value.strip() or None, game_id))
    return apply_sessions(cur, _SESSIONS, game_id, parsed.sessions, explicit, noun="sessão", page="do jogo")


def candidates(cur) -> list[str]:
    cur.execute("""SELECT id FROM games g WHERE NOT deleted AND
        (btrim(COALESCE(review, '')) <> '' OR btrim(COALESCE(notes, '')) <> '' OR
         EXISTS (SELECT 1 FROM play_logs l WHERE l.game_id = g.id AND NOT l.deleted AND btrim(COALESCE(l.notes, '')) <> ''))
        ORDER BY created_at, id""")
    return [row["id"] for row in cur.fetchall()]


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
    try:
        from agents.kurisu.notes import entities
        result = entities.push(AGENT, TYPE, str(game_id))
        return result.get("status") == "ok" and not result.get("skipped", False)
    except Exception:  # noqa: BLE001
        logger.debug("Futaba notes_bridge: serviço de notas indisponível", exc_info=True)
    return False


def forget_section(game_id: str, section: str) -> None:
    """Desfazer deixou a resenha ou as anotações vazias: esvazia a seção na nota (o push só escreve, nunca apaga)."""
    try:
        from agents.kurisu.notes import entities
        entities.rewrite_section(AGENT, TYPE, str(game_id), section, lambda _text: "")
    except Exception:  # noqa: BLE001
        logger.warning("Futaba: não consegui esvaziar a seção %s da nota do jogo %s.", section, game_id, exc_info=True)


def forget_session(game_id: str, iso: str) -> None:
    """Desfazer tirou o texto da sessão do dia ``iso``: tira também da nota (o push repõe o que outra sessão tiver)."""
    try:
        from agents.kurisu.notes import entities
        entities.drop_session(AGENT, TYPE, str(game_id), iso)
    except Exception:  # noqa: BLE001
        logger.warning("Futaba: não consegui tirar a sessão de %s da nota do jogo %s.", iso, game_id, exc_info=True)
