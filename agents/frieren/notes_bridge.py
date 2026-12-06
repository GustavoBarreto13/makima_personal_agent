"""Ponte Frieren ↔ Caderno da Kurisu (spec 080, fatia 3).

A nota ``Livros/<Título>.md`` é a fonte do texto do livro; ``books.notes``, ``reading_logs.session_notes`` e
``book_bullets`` são o espelho que a Frieren (e o Hermes) continuam lendo. Quem faz as duas direções é
``agents/kurisu/notes/entities.py``; este módulo só sabe ler e gravar o lado da Frieren, recebendo o cursor da
transação da nota (mesmo banco).

Mapeamento (``specs/080-kurisu-caderno/contracts/note-format.md``):

| Na nota                          | Na Frieren                                   |
|----------------------------------|----------------------------------------------|
| ``## Resenha``                   | ``books.notes``                              |
| ``### <data>`` em ``## Sessões`` | ``reading_logs.session_notes`` (por ``date``) |
| ``## Marcações`` (``> [!QUOTE]``)| ``book_bullets`` (cor, página, texto)        |

Regras: **nunca apaga** (FR-022) — sessão ou marcação que sumiu da nota continua no agente; sessão só é atualizada
se a data JÁ existe no diário; duas sessões com texto no mesmo dia não são mexidas pela nota (o aviso diz para
editar na página do livro).

Usage:
    >>> from agents.frieren import notes_bridge
    >>> notes_bridge.push_book(book_id)       # depois de gravar resenha/sessão/marcação no agente
"""

from __future__ import annotations

import logging
import re
import uuid

from agents.kurisu.notes.sections import DEFAULT_COLOR, ParsedItemNote, Quote
from agents.kurisu.notes.session_sync import SessionTable, apply_sessions, format_range, group_sessions_by_day

logger = logging.getLogger(__name__)

AGENT = "frieren"
TYPE = "book"
FOLDER = "Livros"
GENERATED_CARDS = {"estantes": "shelves"}   # cartão só de IDA: estantes do livro na Frieren

_UNIT_PREFIX = {"pages": ("pág.", "págs."), "chapters": ("cap.", "caps."), "volumes": ("vol.", "vols.")}


def _stamp(cur, book_id: str) -> None:
    """O texto da sessão mudou pela nota: o livro conta como alterado localmente (vence o MyAnimeList nos conflitos)."""
    cur.execute("UPDATE books SET local_updated_at = NOW() WHERE id = %s", (book_id,))


_SESSIONS = SessionTable("reading_logs", "book_id", "date", "session_notes", on_write=_stamp)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def render_shelves(names: list[str]) -> str:
    """Lista de estantes do livro para o cartão gerado ``Estantes``."""
    return "\n".join(f"- {name.strip()}" for name in names if (name or "").strip())


def snapshot(cur, book_id: str) -> dict | None:
    """O que a Frieren guarda do livro: título, resenha, sessões com texto (juntas por data), marcações e estantes."""
    cur.execute("SELECT id, title, notes, progress_unit FROM books WHERE id = %s AND deleted = FALSE", (book_id,))
    book = cur.fetchone()
    if not book:
        return None
    unit_s, unit_p = _UNIT_PREFIX.get(book.get("progress_unit") or "pages", ("pág.", "págs."))
    cur.execute(
        """SELECT date::text AS date, session_notes, page_start, page_end, pages_read FROM reading_logs
            WHERE book_id = %s AND session_notes IS NOT NULL AND btrim(session_notes) <> ''
            ORDER BY date, created_at""",
        (book_id,),
    )
    sessions = group_sessions_by_day(
        (r["date"], r["session_notes"], format_range(r.get("page_start"), r.get("page_end"), r.get("pages_read"), unit_s, unit_p))
        for r in cur.fetchall()
    )
    cur.execute("SELECT id, content, color, page_number FROM book_bullets WHERE book_id = %s ORDER BY position, created_at", (book_id,))
    quotes = [Quote(r["color"], r["page_number"], r["content"].strip(), r["id"]) for r in cur.fetchall() if (r["content"] or "").strip()]
    cur.execute(
        """SELECT s.name FROM book_shelves bs JOIN shelves s ON s.id = bs.shelf_id
            WHERE bs.book_id = %s ORDER BY s.name""",
        (book_id,),
    )
    shelves = render_shelves([r["name"] for r in cur.fetchall()])
    return {
        "title": book["title"] or "Sem título",
        "review": (book["notes"] or "").strip(),
        "sessions": sessions,
        "quotes": quotes,
        "notes": None,
        "shelves": shelves,
    }


def apply(cur, book_id: str, parsed: ParsedItemNote, explicit: set[str]) -> list[str]:
    """Gravar na Frieren o que a nota diz. Só grava o que mudou; devolve avisos do que foi pulado."""
    warnings: list[str] = []
    cur.execute("SELECT notes FROM books WHERE id = %s AND deleted = FALSE", (book_id,))
    book = cur.fetchone()
    if not book:
        return ["O livro não existe mais na Frieren."]

    # ## Resenha → books.notes (seção vazia só limpa a resenha quando o pedido é explícito)
    if parsed.review is not None:
        new = parsed.review.strip()
        old = (book["notes"] or "").strip()
        if new != old and (new or "resenha" in explicit):
            cur.execute("UPDATE books SET notes = %s, updated_at = NOW(), local_updated_at = NOW() WHERE id = %s", (new or None, book_id))

    # ### data → reading_logs.session_notes (regra compartilhada: agents/kurisu/notes/session_sync.py)
    warnings += apply_sessions(cur, _SESSIONS, book_id, parsed.sessions, explicit, noun="leitura", page="do livro")

    # ## Marcações → book_bullets (casa por id <!--q:ID--> primeiro, depois por texto; nunca remove)
    if parsed.quotes:
        cur.execute("SELECT id, content, color, page_number, position FROM book_bullets WHERE book_id = %s", (book_id,))
        rows = cur.fetchall()
        by_id = {b["id"]: b for b in rows}
        by_text = {_norm(b["content"]): b for b in rows}
        next_pos = max([b["position"] for b in rows] + [-1]) + 1
        for q in parsed.quotes:
            text = q.text.strip()
            key = _norm(text)
            if not key:
                continue
            found = by_id.get(q.id) if q.id else None
            if found is None:
                found = by_text.get(key)
            if found:
                new_color = q.color or DEFAULT_COLOR
                if found["content"] != text or found["color"] != new_color or found["page_number"] != q.page:
                    cur.execute(
                        "UPDATE book_bullets SET content = %s, color = %s, page_number = %s, updated_at = NOW() WHERE id = %s",
                        (text, new_color, q.page, found["id"]),
                    )
                    found["content"] = text
                    found["color"] = new_color
                    found["page_number"] = q.page
                    by_text[key] = found
            else:
                new_id = str(uuid.uuid4())
                cur.execute(
                    "INSERT INTO book_bullets (id, book_id, content, color, page_number, position) VALUES (%s, %s, %s, %s, %s, %s)",
                    (new_id, book_id, text, q.color or DEFAULT_COLOR, q.page, next_pos),
                )
                row = {"id": new_id, "content": text, "color": q.color or DEFAULT_COLOR, "page_number": q.page, "position": next_pos}
                by_id[new_id] = row
                by_text[key] = row
                next_pos += 1
    return warnings


def push_book(book_id: str) -> None:
    """Refletir o livro na nota depois de uma gravação feita pela Frieren (webapp, Hermes, Telegram). Best-effort."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415 — a Kurisu é opcional; evita ciclo

        entities.push(AGENT, TYPE, str(book_id))
    except Exception:  # noqa: BLE001 — a nota se acerta no próximo push
        logger.warning("Frieren: não consegui refletir o livro %s na nota do Caderno.", book_id, exc_info=True)


def forget_quote(book_id: str, content: str, quote_id: str | None = None) -> None:
    """A marcação foi apagada na Frieren: tira a citação da nota (senão a próxima gravação da nota a recriaria)."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415

        entities.drop_quote(AGENT, TYPE, str(book_id), content, quote_id=quote_id)
    except Exception:  # noqa: BLE001
        logger.warning("Frieren: não consegui tirar a marcação do livro %s da nota.", book_id, exc_info=True)


def forget_session(book_id: str, iso: str) -> None:
    """A sessão mudou de dia na Frieren: tira da nota o texto da data antiga (o push põe o da data nova)."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415

        entities.drop_session(AGENT, TYPE, str(book_id), iso)
    except Exception:  # noqa: BLE001
        logger.warning("Frieren: não consegui tirar a sessão de %s do livro %s da nota.", iso, book_id, exc_info=True)


def candidates(cur) -> list[str]:
    """Livros que já têm texto na Frieren (resenha, sessão com texto ou marcação) — o que a migração leva para o Caderno."""
    cur.execute(
        """SELECT b.id FROM books b
            WHERE b.deleted = FALSE AND (
                  btrim(COALESCE(b.notes, '')) <> ''
               OR EXISTS (SELECT 1 FROM reading_logs r WHERE r.book_id = b.id AND btrim(COALESCE(r.session_notes, '')) <> '')
               OR EXISTS (SELECT 1 FROM book_bullets k WHERE k.book_id = b.id))
            ORDER BY b.created_at, b.id"""
    )
    return [r["id"] for r in cur.fetchall()]
