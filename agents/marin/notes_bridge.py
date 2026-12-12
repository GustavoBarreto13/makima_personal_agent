"""Ponte Marin ↔ Caderno da Kurisu (spec 080, fatia 3b).

A nota ``Animes/<Título>.md`` é a fonte do texto do anime; ``anime.notes`` e ``watch_logs.notes`` são o espelho que a
Marin (e o Hermes) continuam lendo. Quem faz as duas direções é ``agents/kurisu/notes/entities.py``; este módulo só
sabe ler e gravar o lado da Marin, recebendo o cursor da transação da nota (mesmo banco).

| Na nota                          | Na Marin                                  |
|----------------------------------|-------------------------------------------|
| ``## Resenha``                   | ``anime.notes`` (o "Caderno da Marin")    |
| ``### <data>`` em ``## Sessões`` | ``watch_logs.notes`` (por ``watched_date``) |

Regras: **nunca apaga** (FR-022); sessão só é atualizada se a data JÁ tem sessão no diário; duas sessões com texto no
mesmo dia não são mexidas pela nota. Sessões vindas do MyAnimeList (``source = 'mal_sync'``) nunca têm texto e só
são usadas por último. **Não carimba ``local_updated_at``**: escrever texto não é mudança de status/nota e não pode
fazer o anime vencer o MyAnimeList num conflito (``mal_sync.py``).

Usage:
    >>> from agents.marin import notes_bridge
    >>> notes_bridge.push_anime(anime_id)      # depois de gravar resenha/sessão no agente
"""

from __future__ import annotations

import logging

from agents.kurisu.notes import vault_layout
from agents.kurisu.notes.sections import ParsedItemNote
from agents.kurisu.notes.session_sync import SessionTable, apply_sessions, format_range, snapshot_sessions

logger = logging.getLogger(__name__)

AGENT = "marin"
TYPE = "anime"
FOLDER = vault_layout.folder("animes")   # KURISU_FOLDER_ANIMES (padrão "Animes")

def _labels(cur, ids: list) -> dict:
    """Rótulo de cada sessão: os episódios (``ep. 11–12``). O título da sessão na nota vira ``### data · ep. 11–12``."""
    if not ids:
        return {}
    cur.execute("SELECT id, ep_start, ep_end, episodes_count FROM watch_logs WHERE id = ANY(%s)", (ids,))
    return {r["id"]: format_range(r["ep_start"], r["ep_end"], r["episodes_count"], "ep.", "eps.") for r in cur.fetchall()}


_SESSIONS = SessionTable("watch_logs", "anime_id", "watched_date", "notes", prefer="(source = 'mal_sync'),", labels=_labels)


def snapshot(cur, anime_id: str) -> dict | None:
    """O que a Marin guarda do anime: título, anotações e o texto de cada sessão (junto por data)."""
    cur.execute("SELECT id, title, notes FROM anime WHERE id = %s AND deleted = FALSE", (anime_id,))
    anime = cur.fetchone()
    if not anime:
        return None
    return {
        "title": anime["title"] or "Sem título",
        "review": (anime["notes"] or "").strip(),
        "sessions": snapshot_sessions(cur, _SESSIONS, anime_id),
        "quotes": None,
        "notes": None,
    }


def apply(cur, anime_id: str, parsed: ParsedItemNote, explicit: set[str]) -> list[str]:
    """Gravar na Marin o que a nota diz. Só grava o que mudou; devolve avisos do que foi pulado."""
    cur.execute("SELECT notes FROM anime WHERE id = %s AND deleted = FALSE", (anime_id,))
    anime = cur.fetchone()
    if not anime:
        return ["O anime não existe mais na Marin."]

    # ## Resenha → anime.notes (seção vazia só limpa quando o pedido é explícito)
    if parsed.review is not None:
        new = parsed.review.strip()
        old = (anime["notes"] or "").strip()
        if new != old and (new or "resenha" in explicit):
            cur.execute("UPDATE anime SET notes = %s, updated_at = NOW() WHERE id = %s", (new or None, anime_id))

    # ### data → watch_logs.notes (regra compartilhada: agents/kurisu/notes/session_sync.py)
    return apply_sessions(cur, _SESSIONS, anime_id, parsed.sessions, explicit, noun="sessão", page="do anime")


def push_anime(anime_id: str) -> None:
    """Refletir o anime na nota depois de uma gravação feita pela Marin (webapp, Hermes, Telegram). Best-effort."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415 — a Kurisu é opcional; evita ciclo

        entities.push(AGENT, TYPE, str(anime_id))
    except Exception:  # noqa: BLE001 — a nota se acerta no próximo push
        logger.warning("Marin: não consegui refletir o anime %s na nota do Caderno.", anime_id, exc_info=True)


def candidates(cur) -> list[str]:
    """Animes que já têm texto na Marin (anotação ou sessão com texto) — o que a migração leva para o Caderno."""
    cur.execute(
        """SELECT a.id FROM anime a
            WHERE a.deleted = FALSE AND (
                  btrim(COALESCE(a.notes, '')) <> ''
               OR EXISTS (SELECT 1 FROM watch_logs w WHERE w.anime_id = a.id AND btrim(COALESCE(w.notes, '')) <> ''))
            ORDER BY a.created_at, a.id"""
    )
    return [r["id"] for r in cur.fetchall()]
