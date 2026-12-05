"""Ponte Akane ↔ Caderno da Kurisu (spec 080, fatia 3b).

A nota ``Filmes/<Título>.md`` é a fonte do texto do filme; ``movies.notes`` e ``diary_entries.review`` são o espelho que
a Akane (e o Hermes) continuam lendo. Quem faz as duas direções é ``agents/kurisu/notes/entities.py``; este módulo só
sabe ler e gravar o lado da Akane, recebendo o cursor da transação da nota (mesmo banco).

| Na nota                          | Na Akane                                      |
|----------------------------------|-----------------------------------------------|
| ``## Anotações``                 | ``movies.notes`` (anotações soltas do filme)  |
| ``### <data>`` em ``## Sessões`` | ``diary_entries.review`` (por ``watched_date``) |

O filme **não tem resenha própria** (a review é da sessão): a nota nasce sem ``## Resenha`` (``WITH_REVIEW_SECTION``) e
com ``## Anotações`` (``WITH_NOTES_SECTION``). Regras: **nunca apaga** (FR-022); sessão só é atualizada se a data JÁ tem
sessão no diário; duas sessões com texto no mesmo dia não são mexidas pela nota. Importar o diário do Letterboxd sem
review não cria nota por filme (a nota só nasce quando há texto).

Usage:
    >>> from agents.akane import notes_bridge
    >>> notes_bridge.push_movie(movie_id)       # depois de gravar anotação/review no agente
"""

from __future__ import annotations

import logging

from agents.kurisu.notes.sections import ParsedItemNote
from agents.kurisu.notes.session_sync import SessionTable, apply_sessions, group_sessions_by_day

logger = logging.getLogger(__name__)

AGENT = "akane"
TYPE = "movie"
FOLDER = "Filmes"
WITH_REVIEW_SECTION = False   # a review é da sessão, não do filme
WITH_NOTES_SECTION = True     # as anotações soltas do filme

_SESSIONS = SessionTable("diary_entries", "movie_id", "watched_date", "review")


def snapshot(cur, movie_id: str) -> dict | None:
    """O que a Akane guarda do filme: título, anotações e a review de cada sessão (junta por data)."""
    cur.execute("SELECT id, title, notes FROM movies WHERE id = %s AND COALESCE(deleted, FALSE) = FALSE", (movie_id,))
    movie = cur.fetchone()
    if not movie:
        return None
    cur.execute(
        """SELECT watched_date::text AS date, review FROM diary_entries
            WHERE movie_id = %s AND review IS NOT NULL AND btrim(review) <> ''
            ORDER BY watched_date, created_at""",
        (movie_id,),
    )
    return {
        "title": movie["title"] or "Sem título",
        "review": "",
        "sessions": group_sessions_by_day((r["date"], r["review"]) for r in cur.fetchall()),
        "quotes": None,
        "notes": (movie["notes"] or "").strip(),
    }


def apply(cur, movie_id: str, parsed: ParsedItemNote, explicit: set[str]) -> list[str]:
    """Gravar na Akane o que a nota diz. Só grava o que mudou; devolve avisos do que foi pulado."""
    cur.execute("SELECT notes FROM movies WHERE id = %s AND COALESCE(deleted, FALSE) = FALSE", (movie_id,))
    movie = cur.fetchone()
    if not movie:
        return ["O filme não existe mais na Akane."]

    # ## Anotações → movies.notes (seção vazia só limpa quando o pedido é explícito)
    if parsed.notes is not None:
        new = parsed.notes.strip()
        old = (movie["notes"] or "").strip()
        if new != old and (new or "anotacoes" in explicit):
            cur.execute("UPDATE movies SET notes = %s, updated_at = NOW() WHERE id = %s", (new or None, movie_id))

    # ### data → diary_entries.review (regra compartilhada: agents/kurisu/notes/session_sync.py)
    return apply_sessions(cur, _SESSIONS, movie_id, parsed.sessions, explicit, noun="sessão", page="do filme")


def push_movie(movie_id: str) -> None:
    """Refletir o filme na nota depois de uma gravação feita pela Akane (webapp, Hermes, Telegram, Letterboxd). Best-effort."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415 — a Kurisu é opcional; evita ciclo

        entities.push(AGENT, TYPE, str(movie_id))
    except Exception:  # noqa: BLE001 — a nota se acerta no próximo push
        logger.warning("Akane: não consegui refletir o filme %s na nota do Caderno.", movie_id, exc_info=True)


def candidates(cur) -> list[str]:
    """Filmes que já têm texto na Akane (anotação ou review de sessão) — o que a migração leva para o Caderno."""
    cur.execute(
        """SELECT m.id FROM movies m
            WHERE COALESCE(m.deleted, FALSE) = FALSE AND (
                  btrim(COALESCE(m.notes, '')) <> ''
               OR EXISTS (SELECT 1 FROM diary_entries d WHERE d.movie_id = m.id AND btrim(COALESCE(d.review, '')) <> ''))
            ORDER BY m.created_at, m.id"""
    )
    return [r["id"] for r in cur.fetchall()]
