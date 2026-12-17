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

from agents.kurisu.notes import vault_layout
from agents.kurisu.notes.sections import ParsedItemNote
from agents.kurisu.notes.session_sync import SessionTable, apply_sessions, snapshot_sessions

logger = logging.getLogger(__name__)

AGENT = "akane"
TYPE = "movie"
FOLDER = vault_layout.folder("filmes")   # KURISU_FOLDER_FILMES (padrão "Filmes")
WITH_REVIEW_SECTION = False   # a review é da sessão, não do filme
WITH_NOTES_SECTION = True     # as anotações soltas do filme
GENERATED_CARDS = {"cofre": "vault"}   # cartão só de IDA: itens do Cofre na Akane

_VAULT_TYPE_LABEL = {"video": "vídeo", "article": "artigo", "essay": "ensaio", "review": "crítica"}


def render_vault(rows: list[dict]) -> str:
    """Lista de itens do Cofre para o cartão gerado ``Cofre``."""
    lines = []
    for r in rows:
        title = (r.get("title") or "").strip()
        if not title:
            continue
        # Só transforma em link Markdown quando a URL é http(s) válida (evita links quebrados/javascript:)
        url = (r.get("url") or "").strip()
        label = f"[{title}]({url})" if url and url.startswith(("http://", "https://")) else title
        kind = _VAULT_TYPE_LABEL.get(r.get("type") or "", r.get("type") or "")
        lines.append(f"- {label}" + (f" · {kind}" if kind else ""))
    return "\n".join(lines)


def _labels(cur, ids: list) -> dict:
    """Rótulo de cada sessão: ``Cinema · com @[Ana](komi:id)`` (local + acompanhantes da Komi). O título da sessão na nota
    vira ``### 2 de dez. de 2026 · Cinema · com @[Ana](komi:id)`` e é isso que separa duas sessões do mesmo dia."""
    if not ids:
        return {}
    cur.execute(
        """SELECT d.id, l.name AS place FROM diary_entries d
            LEFT JOIN movie_watch_locations l ON l.id = d.watch_location_id WHERE d.id = ANY(%s)""",
        (ids,),
    )
    places = {r["id"]: (r["place"] or "").strip() for r in cur.fetchall()}
    companions: dict[str, list[str]] = {}
    cur.execute("SELECT to_regclass('person_links') IS NOT NULL AND to_regclass('people') IS NOT NULL AS ok")
    if cur.fetchone()["ok"]:                           # a Komi pode não estar instalada (bancos de teste, ambiente novo)
        cur.execute(
            """SELECT pl.entity_id AS entry, p.id AS pid, p.name FROM person_links pl
                JOIN people p ON p.id = pl.person_id
                WHERE pl.entity_type = 'movie_diary_entry' AND pl.entity_id = ANY(%s) AND COALESCE(p.deleted, FALSE) = FALSE
                ORDER BY p.name, p.id""",
            ([str(i) for i in ids],),
        )
        for r in cur.fetchall():
            companions.setdefault(str(r["entry"]), []).append(f"@[{r['name']}](komi:{r['pid']})")
    # Junta local e acompanhantes em uma linha só para diferenciar sessões no mesmo dia
    out = {}
    for i in ids:
        parts = [places.get(i, "")] if places.get(i) else []
        if companions.get(str(i)):
            parts.append("com " + ", ".join(companions[str(i)]))
        out[i] = " · ".join(parts)
    return out


# Configuração da tabela de sessões compartilhada com o motor genérico session_sync
_SESSIONS = SessionTable("diary_entries", "movie_id", "watched_date", "review", labels=_labels)


def snapshot(cur, movie_id: str) -> dict | None:
    """O que a Akane guarda do filme: título, anotações, reviews das sessões (com local/acompanhantes) e Cofre."""
    cur.execute("SELECT id, title, notes FROM movies WHERE id = %s AND COALESCE(deleted, FALSE) = FALSE", (movie_id,))
    movie = cur.fetchone()
    if not movie:
        return None
    cur.execute(
        "SELECT type, title, url FROM movie_vault_items WHERE movie_id = %s ORDER BY created_at, id",
        (movie_id,),
    )
    vault = render_vault([dict(r) for r in cur.fetchall()])
    return {
        "title": movie["title"] or "Sem título",
        # Filme não tem resenha própria nem citações (reviews vivem nas sessões)
        "review": "",
        "sessions": snapshot_sessions(cur, _SESSIONS, movie_id),
        "quotes": None,
        "notes": (movie["notes"] or "").strip(),
        "vault": vault,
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
