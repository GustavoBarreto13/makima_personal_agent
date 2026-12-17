"""Ponte Mai ↔ Caderno da Kurisu (spec 080, fatia 3b).

A nota ``Séries/<Título>.md`` é a fonte do texto da série; ``series.notes`` e ``series_watch_logs.review`` são o
espelho que a Mai (e o Hermes) continuam lendo. Quem faz as duas direções é ``agents/kurisu/notes/entities.py``; este
módulo só sabe ler e gravar o lado da Mai, recebendo o cursor da transação da nota (mesmo banco).

| Na nota                          | Na Mai                                          |
|----------------------------------|-------------------------------------------------|
| ``## Resenha``                   | ``series.notes``                                |
| ``### <data>`` em ``## Sessões`` | ``series_watch_logs.review`` (por ``watched_date``) |

Regras: **nunca apaga** (FR-022); sessão só é atualizada se a data JÁ tem sessão no diário; duas sessões com texto no
mesmo dia não são mexidas pela nota.

Usage:
    >>> from agents.mai import notes_bridge
    >>> notes_bridge.push_series(series_id)     # depois de gravar anotação/sessão no agente
"""

from __future__ import annotations

import logging

from agents.kurisu.notes import vault_layout
from agents.kurisu.notes.sections import ParsedItemNote
from agents.kurisu.notes.session_sync import SessionTable, apply_sessions, format_range, snapshot_sessions

logger = logging.getLogger(__name__)

# Metadados usados por `agents/kurisu/notes/entities.py` para rotear esta ponte no Caderno.
AGENT = "mai"
TYPE = "series"
FOLDER = vault_layout.folder("series")   # KURISU_FOLDER_SERIES (padrão "Séries")

def _session_ctx(season: int | None, ep_start: int | None, ep_end: int | None, count: int | None) -> str:
    """Rótulo da sessão a partir de temporada e episódios (``T2 · ep. 3–5``)."""
    parts = []
    if season is not None:
        parts.append(f"T{season}")
    ep = format_range(ep_start, ep_end, count, "ep.", "eps.")
    if ep:
        parts.append(ep)
    return " · ".join(parts)


def _labels(cur, ids: list) -> dict:
    """Rótulo de cada sessão: temporada e episódios (``T2 · ep. 3–5``). O título na nota vira ``### data · T2 · ep. 3–5``."""
    if not ids:
        return {}
    cur.execute("SELECT id, season_number, ep_start, ep_end, episodes_count FROM series_watch_logs WHERE id = ANY(%s)", (ids,))
    return {r["id"]: _session_ctx(r["season_number"], r["ep_start"], r["ep_end"], r["episodes_count"]) for r in cur.fetchall()}


# Descritor da tabela de sessões usado pelas rotinas genéricas de snapshot e sync.
_SESSIONS = SessionTable("series_watch_logs", "series_id", "watched_date", "review", labels=_labels)


def snapshot(cur, series_id: str) -> dict | None:
    """O que a Mai guarda da série: título, anotações e o texto de cada sessão (junto por data)."""
    # Ignora séries marcadas como excluídas (soft-delete) para não recriar notas apagadas.
    cur.execute("SELECT id, title, notes FROM series WHERE id = %s AND deleted = FALSE", (series_id,))
    series = cur.fetchone()
    if not series:
        return None
    # Campos `quotes` e `notes` ficam None porque séries só sincronizam resenha e sessões.
    return {
        "title": series["title"] or "Sem título",
        "review": (series["notes"] or "").strip(),
        "sessions": snapshot_sessions(cur, _SESSIONS, series_id),
        "quotes": None,
        "notes": None,
    }


def apply(cur, series_id: str, parsed: ParsedItemNote, explicit: set[str]) -> list[str]:
    """Gravar na Mai o que a nota diz. Só grava o que mudou; devolve avisos do que foi pulado."""
    cur.execute("SELECT notes FROM series WHERE id = %s AND deleted = FALSE", (series_id,))
    series = cur.fetchone()
    if not series:
        return ["A série não existe mais na Mai."]

    # ## Resenha → series.notes (seção vazia só limpa quando o pedido é explícito)
    if parsed.review is not None:
        new = parsed.review.strip()
        old = (series["notes"] or "").strip()
        if new != old and (new or "resenha" in explicit):
            cur.execute("UPDATE series SET notes = %s, updated_at = NOW() WHERE id = %s", (new or None, series_id))

    # ### data → series_watch_logs.review (regra compartilhada: agents/kurisu/notes/session_sync.py)
    return apply_sessions(cur, _SESSIONS, series_id, parsed.sessions, explicit, noun="sessão", page="da série")


def push_series(series_id: str) -> None:
    """Refletir a série na nota depois de uma gravação feita pela Mai (webapp, Hermes, Telegram). Best-effort."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415 — a Kurisu é opcional; evita ciclo

        entities.push(AGENT, TYPE, str(series_id))
    except Exception:  # noqa: BLE001 — a nota se acerta no próximo push
        logger.warning("Mai: não consegui refletir a série %s na nota do Caderno.", series_id, exc_info=True)


def candidates(cur) -> list[str]:
    """Séries que já têm texto na Mai (anotação ou sessão com review) — o que a migração leva para o Caderno."""
    # Filtra no SQL apenas séries com algum texto útil para evitar criar notas vazias na migração.
    cur.execute(
        """SELECT s.id FROM series s
            WHERE s.deleted = FALSE AND (
                  btrim(COALESCE(s.notes, '')) <> ''
               OR EXISTS (SELECT 1 FROM series_watch_logs w WHERE w.series_id = s.id AND btrim(COALESCE(w.review, '')) <> ''))
            ORDER BY s.created_at, s.id"""
    )
    return [r["id"] for r in cur.fetchall()]
