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

logger = logging.getLogger(__name__)

AGENT = "frieren"
TYPE = "book"
FOLDER = "Livros"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def snapshot(cur, book_id: str) -> dict | None:
    """O que a Frieren guarda do livro: título, resenha, sessões com texto (juntas por data) e marcações."""
    cur.execute("SELECT id, title, notes FROM books WHERE id = %s AND deleted = FALSE", (book_id,))
    book = cur.fetchone()
    if not book:
        return None
    cur.execute(
        """SELECT date::text AS date, session_notes FROM reading_logs
            WHERE book_id = %s AND session_notes IS NOT NULL AND btrim(session_notes) <> ''
            ORDER BY date, created_at""",
        (book_id,),
    )
    by_day: dict[str, list[str]] = {}
    for r in cur.fetchall():
        by_day.setdefault(r["date"], []).append(r["session_notes"].strip())
    cur.execute("SELECT content, color, page_number FROM book_bullets WHERE book_id = %s ORDER BY position, created_at", (book_id,))
    quotes = [Quote(r["color"], r["page_number"], r["content"].strip()) for r in cur.fetchall() if (r["content"] or "").strip()]
    return {
        "title": book["title"] or "Sem título",
        "review": (book["notes"] or "").strip(),
        "sessions": [(d, "\n\n".join(parts)) for d, parts in by_day.items()],
        "quotes": quotes,
        "notes": None,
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

    # ### data → reading_logs.session_notes
    for s in parsed.sessions:
        cur.execute(
            "SELECT id, session_notes FROM reading_logs WHERE book_id = %s AND date = %s ORDER BY created_at, id",
            (book_id, s.date),
        )
        logs = cur.fetchall()
        if not logs:
            if s.text:
                warnings.append(f"Não há leitura registrada em {s.date}: o texto fica só na nota.")
            continue
        with_notes = [l for l in logs if (l["session_notes"] or "").strip()]
        if len(with_notes) > 1:
            warnings.append(f"Há mais de uma leitura com texto em {s.date}: edite pela página do livro.")
            continue
        target = with_notes[0] if with_notes else logs[0]
        old = (target["session_notes"] or "").strip()
        if s.text == old or (not s.text and "sessao" not in explicit):
            continue
        cur.execute("UPDATE books SET local_updated_at = NOW() WHERE id = %s", (book_id,))
        cur.execute("UPDATE reading_logs SET session_notes = %s WHERE id = %s", (s.text or None, target["id"]))

    # ## Marcações → book_bullets (acrescenta e atualiza; nunca remove)
    if parsed.quotes:
        cur.execute("SELECT id, content, color, page_number, position FROM book_bullets WHERE book_id = %s", (book_id,))
        existing = {_norm(b["content"]): b for b in cur.fetchall()}
        next_pos = max([b["position"] for b in existing.values()] + [-1]) + 1
        for q in parsed.quotes:
            key = _norm(q.text)
            if not key:
                continue
            found = existing.get(key)
            if found:
                if found["color"] != q.color or found["page_number"] != q.page:
                    cur.execute("UPDATE book_bullets SET color = %s, page_number = %s, updated_at = NOW() WHERE id = %s",
                                (q.color or DEFAULT_COLOR, q.page, found["id"]))
            else:
                cur.execute(
                    "INSERT INTO book_bullets (id, book_id, content, color, page_number, position) VALUES (%s, %s, %s, %s, %s, %s)",
                    (str(uuid.uuid4()), book_id, q.text.strip(), q.color or DEFAULT_COLOR, q.page, next_pos),
                )
                next_pos += 1
    return warnings


def push_book(book_id: str) -> None:
    """Refletir o livro na nota depois de uma gravação feita pela Frieren (webapp, Hermes, Telegram). Best-effort."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415 — a Kurisu é opcional; evita ciclo

        entities.push(AGENT, TYPE, str(book_id))
    except Exception:  # noqa: BLE001 — a nota se acerta no próximo push
        logger.warning("Frieren: não consegui refletir o livro %s na nota do Caderno.", book_id, exc_info=True)


def forget_quote(book_id: str, content: str) -> None:
    """A marcação foi apagada na Frieren: tira a citação da nota (senão a próxima gravação da nota a recriaria)."""
    try:
        from agents.kurisu.notes import entities  # noqa: PLC0415

        entities.drop_quote(AGENT, TYPE, str(book_id), content)
    except Exception:  # noqa: BLE001
        logger.warning("Frieren: não consegui tirar a marcação do livro %s da nota.", book_id, exc_info=True)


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
