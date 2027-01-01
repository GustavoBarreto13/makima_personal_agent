"""Desfazer das ações da tela da Akane que mexem no filme, nas listas e no Cofre.

Duas ideias, conforme a ação:

- **Mudança** (situação, editar dados, trocar pelo TMDB): `with_undo` compara o filme antes e depois e devolve só as
  colunas que mudaram, em `previous`. O app guarda isso e manda de volta em `undo_change` se a pessoa tocar em Desfazer.
  Se uma dessas colunas mudou de novo nesse meio-tempo, nada é desfeito (apagaria a mudança mais nova).
- **Exclusão** (filme, lista, item do Cofre): o filme só é escondido, então basta mostrá-lo de novo. A lista e o item do
  Cofre são apagados de verdade: quem apaga devolve a cópia em `kept`, e a restauração recria com o mesmo ID e data.

O Desfazer das sessões do diário fica em `agents/akane/diary_undo.py`.

Usage:
    from agents.akane.undo import undo_change, with_undo
    feito = with_undo(movie_id, lambda: update_movie_status(movie_id, "watched"))
    undo_change(movie_id, feito["previous"])
"""

from __future__ import annotations

import json
from typing import Any, Callable

from psycopg2.extras import RealDictCursor

from agents.db import get_conn, run_select

# Colunas que as ações com `with_undo` podem mudar. Nota, coração, sessões e anotações ficam de fora: mexer nelas
# depois não atrapalha o Desfazer, e o Desfazer não as toca.
_FILM_COLUMNS = (
    "status", "watchlist_added_at", "tmdb_id", "imdb_id", "title", "normalizado", "year", "director", "genres", "runtime",
    "overview", "original_language", "countries", "poster_url", "backdrop_url", "poster_palette",
)


def _film(movie_id: str) -> dict[str, Any] | None:
    """Ler o filme como ele está agora, com datas e listas em formato que viaja até o app e volta igual"""
    rows = run_select("SELECT to_jsonb(m) AS film FROM movies m WHERE id = %(id)s AND deleted = FALSE", {"id": movie_id})
    return rows[0]["film"] if rows else None


def with_undo(movie_id: str, action: Callable[[], dict]) -> dict:
    """Mudar o filme e anotar como desfazer

    Args:
        movie_id: ID do filme que vai mudar.
        action: A mudança, já com os argumentos.

    Returns:
        A resposta da ação com `previous` a mais (`before` e `after`, só com o que mudou), ou o erro como veio.
    """
    before = _film(movie_id)
    result = action()
    if before is None or result.get("status") != "ok":
        return result
    after = _film(movie_id) or before
    changed = [k for k in _FILM_COLUMNS if before[k] != after[k]]
    return {**result, "previous": {"before": {k: before[k] for k in changed}, "after": {k: after[k] for k in changed}}}


def undo_change(movie_id: str, previous: dict[str, Any]) -> dict:
    """Devolver ao filme os valores de antes de uma mudança

    Args:
        movie_id: ID do filme.
        previous: O que `with_undo` devolveu.

    Returns:
        Dict com status "ok", ou "error" com `conflict: True` se o filme mudou de novo depois.
    """
    # Os nomes das colunas vêm da lista fixa acima, nunca do pedido do app.
    fields = [k for k in _FILM_COLUMNS if k in previous["before"] and k in previous["after"]]
    if fields:
        with get_conn() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                # FOR UPDATE segura o filme até o fim, para dois toques em Desfazer não se misturarem.
                # jsonb_populate_record põe `after` no tipo de cada coluna, para a comparação ser justa (ex.: fuso da data).
                cur.execute(
                    """
                    SELECT to_jsonb(m) AS now, to_jsonb(jsonb_populate_record(NULL::movies, %(after)s::jsonb)) AS after
                    FROM movies m WHERE id = %(id)s AND deleted = FALSE FOR UPDATE
                    """,
                    {"id": movie_id, "after": json.dumps(previous["after"])},
                )
                row = cur.fetchone()
                if not row:
                    return {"status": "error", "message": "Esse filme não está mais no catálogo."}
                if any(row["now"][k] != row["after"][k] for k in fields):
                    return {"status": "error", "conflict": True, "message": "O filme mudou depois disso. Nada foi desfeito."}
                cur.execute(
                    f"""
                    UPDATE movies m SET {", ".join(f"{k} = p.{k}" for k in fields)}, updated_at = NOW()
                    FROM jsonb_populate_record(NULL::movies, %(before)s::jsonb) p WHERE m.id = %(id)s
                    """,
                    {"id": movie_id, "before": json.dumps(previous["before"])},
                )
        _touch()
    return {"status": "ok", "message": "Mudança desfeita."}


def restore_movie(movie_id: str) -> dict:
    """Devolver ao catálogo um filme excluído

    A exclusão só esconde o filme: diário, listas, Cofre e vitrine continuam ligados a ele e voltam junto.

    Args:
        movie_id: ID do filme excluído.

    Returns:
        Dict com status "ok", ou "error" (`conflict: True` se o mesmo filme foi adicionado de novo nesse meio-tempo).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT deleted FROM movies WHERE id = %s FOR UPDATE", (movie_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Filme não encontrado."}
            if row[0]:
                # `updated_at` guarda a hora da exclusão. Um filme igual criado depois dela deixaria o catálogo com dois.
                cur.execute(
                    """
                    SELECT 1 FROM movies gone JOIN movies other
                      ON other.id <> gone.id AND other.deleted = FALSE AND other.created_at >= gone.updated_at
                     AND (other.tmdb_id = gone.tmdb_id
                          OR (other.normalizado = gone.normalizado AND other.year IS NOT DISTINCT FROM gone.year))
                    WHERE gone.id = %s LIMIT 1
                    """,
                    (movie_id,),
                )
                if cur.fetchone():
                    return {"status": "error", "conflict": True,
                            "message": "Esse filme já foi adicionado de novo. Nada foi desfeito."}
                cur.execute("UPDATE movies SET deleted = FALSE, updated_at = NOW() WHERE id = %s", (movie_id,))
    _touch()
    return {"status": "ok", "id": movie_id, "message": "Filme de volta ao catálogo."}


def restore_list(list_id: str, kept: dict[str, Any]) -> dict:
    """Recriar uma lista excluída, com o mesmo ID, data, cor e ordem dos filmes

    Args:
        list_id: ID da lista excluída.
        kept: O que `delete_list` devolveu: `list` (os campos) e `items` (filmes e posições).

    Returns:
        Dict com status "ok".
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            # ON CONFLICT DO NOTHING: um segundo toque em Desfazer não duplica nem dá erro.
            cur.execute(
                """
                INSERT INTO movie_lists (id, name, description, accent, ranked, created_at)
                SELECT %(id)s, r.name, r.description, r.accent, r.ranked, r.created_at
                FROM jsonb_populate_record(NULL::movie_lists, %(list)s::jsonb) r
                ON CONFLICT (id) DO NOTHING
                """,
                {"id": list_id, "list": json.dumps(kept["list"])},
            )
            cur.execute(
                """
                INSERT INTO movie_list_items (movie_id, list_id, position)
                SELECT r.movie_id, %(id)s, r.position
                FROM jsonb_populate_recordset(NULL::movie_list_items, %(items)s::jsonb) r
                JOIN movies m ON m.id = r.movie_id
                ON CONFLICT (movie_id, list_id) DO NOTHING
                """,
                {"id": list_id, "items": json.dumps(kept["items"])},
            )
    return {"status": "ok", "id": list_id, "message": "Lista de volta."}


def restore_vault_item(vault_id: str, kept: dict[str, Any]) -> dict:
    """Recriar um item removido do Cofre, com o mesmo ID e no mesmo lugar da lista

    Args:
        vault_id: ID do item removido.
        kept: O que `delete_vault_item` devolveu.

    Returns:
        Dict com status "ok", ou "error" se o filme não existe mais.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM movies WHERE id = %s AND deleted = FALSE", (kept["movie_id"],))
            if not cur.fetchone():
                return {"status": "error", "message": "Esse filme não está mais no catálogo."}
            # created_at decide a ordem no Cofre, por isso volta junto.
            cur.execute(
                """
                INSERT INTO movie_vault_items (id, movie_id, type, title, url, source, created_at)
                SELECT %(id)s, r.movie_id, r.type, r.title, r.url, r.source, r.created_at
                FROM jsonb_populate_record(NULL::movie_vault_items, %(item)s::jsonb) r
                ON CONFLICT (id) DO NOTHING
                """,
                {"id": vault_id, "item": json.dumps(kept)},
            )
    from agents.akane.tools import _push_note  # noqa: PLC0415 — evita import em círculo
    _push_note(kept["movie_id"])
    return {"status": "ok", "id": vault_id, "message": "Item de volta ao Cofre."}


def delete_unused_location(location_id: str) -> dict:
    """Desfazer o cadastro de um local de sessão, só se nenhuma sessão o usa

    Args:
        location_id: ID do local recém-cadastrado.

    Returns:
        Dict com status "ok", ou "error" com `conflict: True` se alguma sessão já usa o local.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM diary_entries WHERE watch_location_id = %s LIMIT 1", (location_id,))
            if cur.fetchone():
                return {"status": "error", "conflict": True, "message": "Uma sessão já usa esse local. Nada foi desfeito."}
            cur.execute("DELETE FROM movie_watch_locations WHERE id = %s", (location_id,))
    return {"status": "ok", "message": "Local descadastrado."}


def _touch() -> None:
    """Avisar o calendário-espelho de que a situação de um filme mudou"""
    from agents.akane.tools import _touch_calendar  # noqa: PLC0415 — evita import em círculo
    _touch_calendar()
