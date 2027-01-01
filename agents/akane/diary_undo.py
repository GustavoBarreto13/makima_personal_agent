"""Desfazer do diário da Akane e memória do que você apagou ou mudou de dia.

O Letterboxd manda as mesmas sessões a cada sincronização. Sem lembrar do que foi apagado ou corrigido aqui, ele
trazia tudo de volta. Este módulo guarda essas sessões numa tabela (`movie_diary_removed`), que serve para duas coisas:

- a sincronização olha ali antes de gravar e respeita a sua escolha;
- o Desfazer de "Excluir sessão" devolve a sessão inteira, com a mesma origem e na mesma ordem do dia.

Também desfaz o registro de uma sessão, devolvendo o filme a como estava (Quero ver, nota e coração), e a edição de uma
sessão, devolvendo também o "visto por último" e tirando a anotação do dia antigo.

Usage:
    from agents.akane.diary_undo import restore_diary_entry, undo_diary_edit, undo_log_watch, with_edit_undo
    restore_diary_entry(diary_id)
    undo_log_watch(diary_id, previous)   # `previous` é o que log_watch devolveu
    feito = with_edit_undo(diary_id, lambda: update_diary_entry(diary_id, rating=4))
    undo_diary_edit(diary_id, feito["previous"])
"""

from __future__ import annotations

import json
import os
import threading
from datetime import date
from typing import Any, Callable

from agents.db import get_conn, run_dml

# Cópia exata do que está em schema_pg.sql. A Akane não aplica o schema sozinha em produção, então a tabela nova é
# criada aqui, no primeiro uso. "IF NOT EXISTS" faz o comando não ter efeito quando ela já existe.
_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS movie_diary_removed (
    diary_id       TEXT        PRIMARY KEY,
    movie_id       TEXT        NOT NULL,
    watched_date   DATE        NOT NULL,
    letterboxd_uri TEXT,
    entry          JSONB,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_diary_removed_movie ON movie_diary_removed (movie_id);
"""
_lock = threading.Lock()
_ready_for: set[str] = set()

# Colunas da sessão que voltam no Desfazer.
_ENTRY_COLUMNS = (
    "id, movie_id, movie_title, watched_date, rating, rewatch, review, tags, letterboxd_uri, source, "
    "watch_location_id, created_at"
)

# Colunas da sessão que a edição pode mudar.
_EDIT_COLUMNS = ("watched_date", "rating", "rewatch", "review", "tags", "watch_location_id")


def ensure_removed_table() -> None:
    """Criar a tabela das sessões apagadas, uma vez por processo"""
    # A chave é o endereço do banco: os testes trocam de banco no meio do processo.
    key = os.environ.get("DATABASE_URL", "")
    if key in _ready_for:
        return
    with _lock:
        if key not in _ready_for:
            run_dml(_TABLE_SQL)
            _ready_for.add(key)


def _value(row: Any, key: str) -> Any:
    """Ler uma coluna, seja a linha um dicionário ou uma lista de um só valor"""
    return row[key] if isinstance(row, dict) else row[0]


def remember_removed(cur: Any, diary_id: str) -> None:
    """Guardar uma sessão inteira antes de ela ser apagada

    Args:
        cur: Cursor da transação de quem apaga (as duas coisas acontecem juntas ou nenhuma).
        diary_id: Sessão que vai ser apagada.
    """
    cur.execute(
        """
        INSERT INTO movie_diary_removed (diary_id, movie_id, watched_date, letterboxd_uri, entry)
        SELECT d.id, d.movie_id, d.watched_date, d.letterboxd_uri,
               jsonb_build_object(
                   'session', to_jsonb(d),
                   -- Contagem e "visto por último" do filme antes de apagar, para voltarem iguais.
                   'film', jsonb_build_object('times_watched', m.times_watched, 'last_watched_date', m.last_watched_date),
                   'people', COALESCE((SELECT jsonb_agg(pl.person_id) FROM person_links pl
                                        WHERE pl.entity_type = 'movie_diary_entry' AND pl.entity_id = d.id), '[]'::jsonb))
        FROM diary_entries d JOIN movies m ON m.id = d.movie_id
        WHERE d.id = %(id)s
        ON CONFLICT (diary_id) DO UPDATE
           SET entry = EXCLUDED.entry, watched_date = EXCLUDED.watched_date, letterboxd_uri = EXCLUDED.letterboxd_uri
        """,
        {"id": diary_id},
    )


def remember_moved(cur: Any, movie_id: str, old_date: date, letterboxd_uri: str | None) -> None:
    """Anotar que uma sessão saiu deste dia, para o Letterboxd não a trazer de volta

    Args:
        cur: Cursor da transação que muda a data.
        movie_id: Filme da sessão.
        old_date: Dia em que ela estava.
        letterboxd_uri: Endereço dela no Letterboxd, se houver.
    """
    # Sem `entry`: a sessão continua viva em outro dia, não há o que restaurar.
    cur.execute(
        """
        INSERT INTO movie_diary_removed (diary_id, movie_id, watched_date, letterboxd_uri)
        VALUES ('moved-' || gen_random_uuid()::text, %s, %s, %s)
        """,
        (movie_id, old_date, letterboxd_uri),
    )


def was_removed(cur: Any, movie_id: str, watched_date: date, letterboxd_uri: str) -> bool:
    """Dizer se você apagou esta sessão aqui, ou a mudou de dia

    Args:
        cur: Cursor da transação da sincronização.
        movie_id: Filme da sessão que o Letterboxd mandou.
        watched_date: Dia que ele mandou.
        letterboxd_uri: Endereço da sessão.

    Returns:
        True quando a sessão não deve ser gravada nem mudada de dia.
    """
    # Mesmo endereço, ou mesmo filme no mesmo dia: o feed e o export usam endereços diferentes para a mesma sessão.
    cur.execute(
        "SELECT 1 FROM movie_diary_removed WHERE movie_id = %s AND (letterboxd_uri = %s OR watched_date = %s) LIMIT 1",
        (movie_id, letterboxd_uri, watched_date),
    )
    return cur.fetchone() is not None


def restore_diary_entry(diary_id: str) -> dict:
    """Devolver uma sessão apagada, com a mesma origem, pessoas e ordem do dia

    Args:
        diary_id: ID da sessão apagada.

    Returns:
        Dict com status "ok", ou "error" se ela não está guardada.
    """
    from agents.akane.tools import _push_note, _touch_calendar  # noqa: PLC0415 — evita import em círculo
    from agents.komi.integration import link_people  # noqa: PLC0415 — contrato da Komi (spec 077)

    ensure_removed_table()
    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura a linha: dois toques em Desfazer não gravam a sessão duas vezes.
            cur.execute(
                "SELECT entry FROM movie_diary_removed WHERE diary_id = %s AND entry IS NOT NULL FOR UPDATE", (diary_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Essa sessão não está mais guardada para desfazer."}
            kept = _value(row, "entry")
            kept = json.loads(kept) if isinstance(kept, str) else kept
            session = kept["session"]

            # O local pode ter sido apagado nesse meio-tempo; a sessão volta sem ele em vez de falhar. O endereço do
            # Letterboxd também fica de fora se outra sessão já o usa neste dia.
            cur.execute(
                f"""
                INSERT INTO diary_entries ({_ENTRY_COLUMNS})
                SELECT r.id, r.movie_id, r.movie_title, r.watched_date, r.rating, r.rewatch, r.review, r.tags,
                       CASE WHEN EXISTS (SELECT 1 FROM diary_entries x WHERE x.letterboxd_uri = r.letterboxd_uri
                                                                         AND x.watched_date = r.watched_date)
                            THEN NULL ELSE r.letterboxd_uri END,
                       r.source,
                       (SELECT l.id FROM movie_watch_locations l WHERE l.id = r.watch_location_id),
                       r.created_at
                FROM jsonb_populate_record(NULL::diary_entries, %s::jsonb) r
                """,
                (json.dumps(session),),
            )
            if kept.get("people"):
                link_people(cur, "movie_diary_entry", diary_id, kept["people"])
            film = kept["film"]
            cur.execute(
                """
                UPDATE movies
                SET times_watched = COALESCE(times_watched, 0) + 1,
                    -- A maior data entre a atual, a da sessão e a que o filme tinha antes de ela ser apagada.
                    last_watched_date = GREATEST(last_watched_date, %(day)s::date, %(last)s::date),
                    updated_at = NOW()
                WHERE id = %(movie)s
                """,
                {"movie": session["movie_id"], "day": session["watched_date"], "last": film.get("last_watched_date")},
            )
            cur.execute("DELETE FROM movie_diary_removed WHERE diary_id = %s", (diary_id,))

    if session.get("review"):
        _push_note(session["movie_id"])
    _touch_calendar()
    return {"status": "ok", "diary_id": diary_id, "message": "Sessão de volta ao diário."}


def undo_log_watch(diary_id: str, previous: dict) -> dict:
    """Desfazer o registro de uma sessão e devolver o filme a como estava

    Cada campo só volta se ainda tem o valor que o registro deixou: o que você mudou depois fica.

    Args:
        diary_id: Sessão que acabou de ser registrada.
        previous: O que `log_watch` devolveu em `previous`: estado do filme antes do registro.

    Returns:
        Dict com status "ok", ou "error" se a sessão não existe mais.
    """
    from agents.akane.tools import _push_note, _touch_calendar  # noqa: PLC0415 — evita import em círculo
    from agents.komi.integration import unlink_all  # noqa: PLC0415 — contrato da Komi (spec 077)
    from agents.kurisu.notes import entities  # noqa: PLC0415 — evita import em círculo

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT movie_id, watched_date, rating, review FROM diary_entries WHERE id = %s FOR UPDATE", (diary_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Essa sessão não está mais no diário."}
            movie_id, day, rating, review = (
                (row["movie_id"], row["watched_date"], row["rating"], row["review"]) if isinstance(row, dict) else row)

            unlink_all(cur, "movie_diary_entry", diary_id)
            cur.execute("DELETE FROM diary_entries WHERE id = %s", (diary_id,))
            cur.execute(
                """
                UPDATE movies
                SET status = CASE WHEN status = 'watched' THEN %(status)s ELSE status END,
                    rating_source = CASE WHEN rating IS NOT DISTINCT FROM %(session_rating)s THEN %(rating_source)s
                                         ELSE rating_source END,
                    rating = CASE WHEN rating IS NOT DISTINCT FROM %(session_rating)s THEN %(rating)s ELSE rating END,
                    -- O registro só liga o coração, nunca desliga: desfazer é voltar ao que era.
                    liked = CASE WHEN liked THEN %(liked)s ELSE liked END,
                    times_watched = GREATEST(0, COALESCE(times_watched, 0) - 1),
                    last_watched_date = CASE WHEN last_watched_date = %(day)s THEN %(last)s::date ELSE last_watched_date END,
                    watchlist_added_at = %(added)s::timestamptz,
                    updated_at = NOW()
                WHERE id = %(movie)s
                """,
                {
                    "movie": movie_id, "day": day, "session_rating": rating,
                    "status": previous.get("status") if previous.get("status") in ("watchlist", "watched") else "watched",
                    "rating": previous.get("rating"), "rating_source": previous.get("rating_source"),
                    "liked": bool(previous.get("liked")), "last": previous.get("last_watched_date"),
                    "added": previous.get("watchlist_added_at"),
                },
            )
    if review:
        # O push só escreve, nunca apaga. Sem tirar este dia da nota, a resenha desfeita voltaria ao filme quando a nota
        # fosse salva. O push seguinte repõe o texto de outra sessão do mesmo dia, se houver.
        entities.drop_session("akane", "movie", movie_id, str(day))
        _push_note(movie_id)
    _touch_calendar()
    return {"status": "ok", "message": "Registro desfeito."}


def _edit_photo(cur: Any, diary_id: str) -> dict[str, Any] | None:
    """Ler tudo o que editar uma sessão pode mudar: ela, as pessoas e a contagem do filme"""
    cur.execute(
        f"""
        SELECT jsonb_build_object(
            'session', jsonb_build_object({", ".join(f"'{c}', d.{c}" for c in _EDIT_COLUMNS)}),
            'people', COALESCE((SELECT jsonb_agg(pl.person_id ORDER BY pl.person_id) FROM person_links pl
                                 WHERE pl.entity_type = 'movie_diary_entry' AND pl.entity_id = d.id), '[]'::jsonb),
            'film', jsonb_build_object('times_watched', COALESCE(m.times_watched, 0), 'last_watched_date', m.last_watched_date))
        FROM diary_entries d JOIN movies m ON m.id = d.movie_id WHERE d.id = %s
        """,
        (diary_id,),
    )
    row = cur.fetchone()
    return row[0] if row else None


def with_edit_undo(diary_id: str, action: Callable[[], dict]) -> dict:
    """Editar uma sessão e anotar como desfazer

    Args:
        diary_id: Sessão que vai mudar.
        action: A edição (`update_diary_entry` já com os argumentos).

    Returns:
        A resposta da edição com `previous` a mais (`before` e `after`), ou o erro como veio.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            before = _edit_photo(cur, diary_id)
    result = action()
    if before is None or result.get("status") != "ok":
        return result
    with get_conn() as conn:
        with conn.cursor() as cur:
            after = _edit_photo(cur, diary_id)
    return {**result, "previous": {"before": before, "after": after}} if after else result


def undo_diary_edit(diary_id: str, previous: dict[str, Any]) -> dict:
    """Devolver uma sessão editada a como estava

    Args:
        diary_id: Sessão editada.
        previous: O que `with_edit_undo` devolveu.

    Returns:
        Dict com status "ok", ou "error" (`conflict: True` se a sessão mudou de novo depois).
    """
    from agents.akane.tools import _push_note, _touch_calendar  # noqa: PLC0415 — evita import em círculo
    from agents.komi.integration import sync_people  # noqa: PLC0415 — contrato da Komi (spec 077)
    from agents.kurisu.notes import entities  # noqa: PLC0415 — evita import em círculo

    before, after = previous["before"], previous["after"]
    old, new = before["session"], after["session"]
    ensure_removed_table()
    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura a sessão: dois toques em Desfazer não se misturam.
            cur.execute("SELECT movie_id FROM diary_entries WHERE id = %s FOR UPDATE", (diary_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Essa sessão não está mais no diário."}
            movie_id = row[0]
            now = _edit_photo(cur, diary_id)
            # O banco não aceita duas sessões com o mesmo endereço do Letterboxd no mesmo dia: se o dia antigo já foi
            # ocupado por outra, também é um conflito.
            cur.execute(
                "SELECT 1 FROM diary_entries d JOIN diary_entries x ON x.letterboxd_uri = d.letterboxd_uri AND x.id <> d.id "
                "WHERE d.id = %s AND x.watched_date = %s",
                (diary_id, old["watched_date"]),
            )
            if cur.fetchone() or now["session"] != new or now["people"] != after["people"]:
                return {"status": "error", "conflict": True, "message": "A sessão mudou depois disso. Nada foi desfeito."}

            # O local pode ter sido apagado nesse meio-tempo; a sessão volta sem ele em vez de falhar.
            sets = ", ".join(f"{c} = p.{c}" for c in _EDIT_COLUMNS if c != "watch_location_id")
            cur.execute(
                f"""
                UPDATE diary_entries d
                SET {sets},
                    watch_location_id = (SELECT l.id FROM movie_watch_locations l WHERE l.id = p.watch_location_id)
                FROM jsonb_populate_record(NULL::diary_entries, %(old)s::jsonb) p WHERE d.id = %(id)s
                """,
                {"id": diary_id, "old": json.dumps(old)},
            )
            sync_people(cur, "movie_diary_entry", diary_id, before["people"])

            # A sessão voltou ao dia antigo: sai a anotação que esta edição criou ("saiu deste dia"). Só a mais nova,
            # porque uma edição anterior pode ter deixado outra igual.
            if old["watched_date"] != new["watched_date"]:
                cur.execute(
                    """
                    DELETE FROM movie_diary_removed WHERE diary_id = (
                        SELECT diary_id FROM movie_diary_removed
                        WHERE movie_id = %s AND watched_date = %s AND diary_id LIKE 'moved-%%'
                        ORDER BY created_at DESC LIMIT 1)
                    """,
                    (movie_id, old["watched_date"]),
                )

            # A contagem volta pela diferença, para não perder uma sessão registrada depois da edição. "Visto por último"
            # é a maior data das sessões; a data antiga do filme só entra na conta se ninguém a mudou desde então.
            cur.execute(
                """
                UPDATE movies
                SET times_watched = GREATEST(0, COALESCE(times_watched, 0) + %(delta)s),
                    last_watched_date = GREATEST(
                        (SELECT MAX(watched_date) FROM diary_entries WHERE movie_id = %(movie)s),
                        CASE WHEN last_watched_date IS NOT DISTINCT FROM %(after)s::date THEN %(before)s::date END),
                    updated_at = NOW()
                WHERE id = %(movie)s
                """,
                {
                    "movie": movie_id, "delta": before["film"]["times_watched"] - after["film"]["times_watched"],
                    "before": before["film"]["last_watched_date"], "after": after["film"]["last_watched_date"],
                },
            )
    # A resenha saiu deste dia (ou nem existia): tira da nota, pelo mesmo motivo de `undo_log_watch`.
    if new["review"] and (not old["review"] or old["watched_date"] != new["watched_date"]):
        entities.drop_session("akane", "movie", movie_id, new["watched_date"])
    if old["review"] or new["review"]:
        _push_note(movie_id)
    _touch_calendar()
    return {"status": "ok", "message": "Edição desfeita."}
