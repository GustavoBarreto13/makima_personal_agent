"""Tools principais da Futaba — Agente Tracker de Games (spec 083).

Todas as funções aqui usam queries parametrizadas (zero concatenação de valores em SQL),
datas no fuso ``America/Sao_Paulo`` e retornam dicionários padronizados
``{"status": "ok", ...}`` ou ``{"status": "error", "message": ..., "hint": ...}``.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from agents.db import get_conn, run_dml, run_select
from agents.futaba.metadata import enrich_game_metadata, search_igdb
from agents.futaba.models_pure import (
    VALID_MILESTONES,
    VALID_VAULT_KINDS,
    _norm,
    _norm_tag,
    compute_cost_per_hour,
    compute_status_transition,
    compute_total_minutes,
    now_local,
    parse_local_date,
    pick_random_backlog,
    today_local,
    validate_platform,
    validate_rating,
    validate_status,
)
from agents.futaba.schema import ensure_schema

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS INTERNOS
# ─────────────────────────────────────────────────────────────────────────────


def _ok(**kwargs: Any) -> dict[str, Any]:
    return {"status": "ok", **kwargs}


def _err(message: str, hint: str | None = None) -> dict[str, Any]:
    res: dict[str, Any] = {"status": "error", "message": message}
    if hint:
        res["hint"] = hint
    return res


def _serialize_value(v: Any) -> Any:
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, list):
        return [_serialize_value(x) for x in v]
    return v


def _serialize_game(row: dict[str, Any]) -> dict[str, Any]:
    out = {k: _serialize_value(v) for k, v in row.items()}
    total_min = compute_total_minutes(
        row.get("steam_minutes"),
        row.get("xbox_minutes"),
        row.get("manual_minutes"),
    )
    out["total_minutes"] = total_min
    out["total_hours"] = round(total_min / 60.0, 1)
    out["cost_per_hour"] = compute_cost_per_hour(
        row.get("price_paid"),
        total_min,
        bool(row.get("via_gamepass")),
    )
    for arr_col in (
        "developers",
        "publishers",
        "genres",
        "platforms_available",
        "game_modes",
        "tags",
        "replay_dates",
    ):
        if out.get(arr_col) is None:
            out[arr_col] = []
    return out


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    return {k: _serialize_value(v) for k, v in row.items()}


def _touch_calendar() -> None:
    """Marca a fonte ``futaba`` como dirty para o espelho do Google Calendar (best-effort)."""
    try:
        from agents.kaguya import gcal_mirror

        gcal_mirror.mark_dirty("futaba")
    except Exception:  # noqa: BLE001
        logger.debug("Futaba: gcal_mirror.mark_dirty indisponível", exc_info=True)


def _push_note(game_id: str) -> None:
    """Empurra atualização da nota canônica para a Kurisu em best-effort."""
    try:
        from agents.futaba.notes_bridge import push_game_note

        push_game_note(game_id)
    except Exception:  # noqa: BLE001
        logger.debug("Futaba: push_game_note indisponível para %s", game_id, exc_info=True)


def _sync_komi_people(
    entity_type: str,
    entity_id: str,
    person_ids: list[str] | None = None,
    person_names: list[str] | None = None,
) -> None:
    """Sincroniza vínculos com a Komi em best-effort (lazy import)."""
    if person_ids is None and not person_names:
        return
    try:
        from agents.komi import links as komi_links

        ids: list[str] = list(person_ids or [])
        if person_names:
            for name in person_names:
                resolved = komi_links.resolve_person_id(name) if hasattr(komi_links, "resolve_person_id") else None
                if resolved and resolved not in ids:
                    ids.append(resolved)
        if hasattr(komi_links, "sync_people"):
            komi_links.sync_people(entity_type, entity_id, ids)
        elif hasattr(komi_links, "link_people") and ids:
            komi_links.link_people(entity_type, entity_id, ids)
    except Exception:  # noqa: BLE001
        logger.debug("Futaba: vínculo Komi indisponível para %s:%s", entity_type, entity_id, exc_info=True)


def _get_komi_people(entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    try:
        from agents.komi import links as komi_links

        if hasattr(komi_links, "get_linked_people"):
            return komi_links.get_linked_people(entity_type, entity_id)
    except Exception:  # noqa: BLE001
        pass
    return []


def _resolve_game_identity(
    title: str | None = None,
    igdb_id: int | None = None,
    steam_appid: int | None = None,
    xbox_title_id: str | None = None,
    include_deleted: bool = False,
) -> dict[str, Any] | None:
    """Resolve identidade única de um jogo por IDs externos ou título normalizado."""
    ensure_schema()
    del_clause = "" if include_deleted else "AND deleted = FALSE"

    if igdb_id is not None:
        rows = run_select(
            f"SELECT * FROM games WHERE igdb_id = %s {del_clause} LIMIT 1",
            (int(igdb_id),),
        )
        if rows:
            return rows[0]

    if steam_appid is not None:
        rows = run_select(
            f"SELECT * FROM games WHERE steam_appid = %s {del_clause} LIMIT 1",
            (int(steam_appid),),
        )
        if rows:
            return rows[0]

    if xbox_title_id:
        rows = run_select(
            f"SELECT * FROM games WHERE xbox_title_id = %s {del_clause} LIMIT 1",
            (str(xbox_title_id).strip(),),
        )
        if rows:
            return rows[0]

    if title:
        norm = _norm(title)
        if norm:
            rows = run_select(
                f"SELECT * FROM games WHERE normalizado = %s {del_clause} LIMIT 1",
                (norm,),
            )
            if rows:
                return rows[0]

    return None


def _find_game(query: str, include_deleted: bool = False) -> dict[str, Any] | None:
    """Localiza um jogo por UUID, ID externo (igdb/steam/xbox) ou busca por título."""
    ensure_schema()
    q = (query or "").strip()
    if not q:
        return None
    del_clause = "" if include_deleted else "AND deleted = FALSE"

    # 1. Match exato por ID
    rows = run_select(f"SELECT * FROM games WHERE id = %s {del_clause} LIMIT 1", (q,))
    if rows:
        return rows[0]

    # 2. Match por ID externo numérico se for dígito puro
    if q.isdigit():
        num = int(q)
        rows = run_select(
            f"SELECT * FROM games WHERE (igdb_id = %s OR steam_appid = %s OR xbox_title_id = %s) {del_clause} LIMIT 1",
            (num, num, q),
        )
        if rows:
            return rows[0]

    # 3. Match exato por título normalizado
    norm = _norm(q)
    if norm:
        rows = run_select(
            f"SELECT * FROM games WHERE normalizado = %s {del_clause} LIMIT 1",
            (norm,),
        )
        if rows:
            return rows[0]

        # 4. Match parcial (ILIKE / normalizado LIKE)
        rows = run_select(
            f"""
            SELECT * FROM games
            WHERE (normalizado LIKE %s OR title ILIKE %s) {del_clause}
            ORDER BY LENGTH(normalizado) ASC
            LIMIT 1
            """,
            (f"%{norm}%", f"%{q}%"),
        )
        if rows:
            return rows[0]

    return None


def _recalc_game_play_aggregates(game_id: str) -> None:
    """Recalcula ``manual_minutes``, ``date_started`` e ``last_played_date`` a partir de ``play_logs``."""
    rows = run_select(
        """
        SELECT
            COALESCE(SUM(CASE WHEN source IN ('manual', 'csv') THEN duration_minutes ELSE 0 END), 0) AS manual_min,
            MIN(played_date) AS first_played,
            MAX(played_date) AS last_played
        FROM play_logs
        WHERE game_id = %s AND deleted = FALSE
        """,
        (game_id,),
    )
    if not rows:
        return
    agg = rows[0]
    run_dml(
        """
        UPDATE games
        SET manual_minutes = %s,
            date_started = COALESCE(LEAST(date_started, %s), %s, date_started),
            last_played_date = %s,
            updated_at = NOW()
        WHERE id = %s
        """,
        (
            int(agg["manual_min"] or 0),
            agg["first_played"],
            agg["first_played"],
            agg["last_played"],
            game_id,
        ),
    )


# ─────────────────────────────────────────────────────────────────────────────
# CATÁLOGO & CRUD (T012)
# ─────────────────────────────────────────────────────────────────────────────


def search_game(query: str, limit: int = 5) -> dict[str, Any]:
    """Busca jogos na IGDB sem gravar, marcando se já existem no catálogo local."""
    ensure_schema()
    q = (query or "").strip()
    if not q:
        return _err("Informe o nome do jogo para buscar.")

    results = search_igdb(q, limit=limit)
    enriched: list[dict[str, Any]] = []
    for item in results:
        existing = _resolve_game_identity(
            title=item.get("title"),
            igdb_id=item.get("igdb_id"),
        )
        enriched.append(
            {
                **item,
                "in_catalog": existing is not None,
                "local_id": existing["id"] if existing else None,
            }
        )
    return _ok(query=q, results=enriched, count=len(enriched))


def add_game(
    title: str | None = None,
    igdb_id: int | None = None,
    status: str = "backlog",
    platform_played: str = "pc",
    via_gamepass: bool = False,
    price_paid: float | None = None,
    rating: float | None = None,
    completed_100: bool = False,
    release_date: str | None = None,
    enrich_metadata: bool = True,
    steam_appid: int | None = None,
    xbox_title_id: str | None = None,
    xbox_scid: str | None = None,
    recommender_person_ids: list[str] | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    """Adiciona um jogo ao catálogo com dedup multi-loja e enriquecimento IGDB + HLTB."""
    ensure_schema()
    try:
        st = validate_status(status)
        plat = validate_platform(platform_played)
        rat = validate_rating(rating)
        rel_date = parse_local_date(release_date)
    except ValueError as exc:
        return _err(str(exc))

    if price_paid is not None and float(price_paid) < 0:
        return _err("O valor pago não pode ser negativo.")

    if not title and igdb_id is None and steam_appid is None and not xbox_title_id:
        return _err("Informe ao menos o título ou um identificador externo (IGDB, Steam ou Xbox).")

    # Verifica duplicata (incluindo soft-deleted para não ressuscitar em syncs)
    existing = _resolve_game_identity(
        title=title,
        igdb_id=igdb_id,
        steam_appid=steam_appid,
        xbox_title_id=xbox_title_id,
        include_deleted=True,
    )
    if existing:
        if existing.get("deleted"):
            if source in ("steam_sync", "xbox_sync"):
                return _ok(game=_serialize_game(existing), created=False, skipped_deleted=True)
            # Reativa se o usuário adicionou manualmente de novo
            run_dml(
                "UPDATE games SET deleted = FALSE, status = %s, updated_at = NOW() WHERE id = %s",
                (st, existing["id"]),
            )
            refreshed = _find_game(existing["id"])
            return _ok(game=_serialize_game(refreshed or existing), created=False, restored=True)

        # Mescla IDs externos ausentes no registro existente
        updates: list[str] = []
        params: list[Any] = []
        if igdb_id is not None and existing.get("igdb_id") is None:
            updates.append("igdb_id = %s")
            params.append(int(igdb_id))
        if steam_appid is not None and existing.get("steam_appid") is None:
            updates.append("steam_appid = %s")
            params.append(int(steam_appid))
        if xbox_title_id and not existing.get("xbox_title_id"):
            updates.append("xbox_title_id = %s")
            params.append(str(xbox_title_id).strip())
        if xbox_scid and not existing.get("xbox_scid"):
            updates.append("xbox_scid = %s")
            params.append(str(xbox_scid).strip())
        if updates:
            updates.append("updated_at = NOW()")
            params.append(existing["id"])
            run_dml(f"UPDATE games SET {', '.join(updates)} WHERE id = %s", tuple(params))
            existing = _find_game(existing["id"]) or existing

        if recommender_person_ids:
            _sync_komi_people("game", existing["id"], person_ids=recommender_person_ids)
        return _ok(game=_serialize_game(existing), created=False)

    meta: dict[str, Any] = {}
    if enrich_metadata:
        meta = enrich_game_metadata(title=title, igdb_id=igdb_id, steam_appid=steam_appid)

    final_title = (title or meta.get("title") or "").strip()
    if not final_title:
        return _err("Não foi possível determinar o título do jogo.")

    final_igdb = igdb_id if igdb_id is not None else meta.get("igdb_id")
    # Re-checa dedup caso o IGDB tenha resolvido para um jogo já existente
    if final_igdb is not None:
        dup = _resolve_game_identity(igdb_id=final_igdb, include_deleted=False)
        if dup:
            return _ok(game=_serialize_game(dup), created=False)

    final_rel_date = rel_date or parse_local_date(meta.get("release_date"))
    final_rel_year = (
        final_rel_date.year
        if final_rel_date
        else (meta.get("release_year") if meta.get("release_year") is not None else None)
    )

    hoje = today_local()
    agora = now_local()
    game_id = str(uuid.uuid4())
    backlog_added_at = agora if st == "backlog" else None
    date_started = hoje if st in ("jogando", "zerado") else None
    date_finished = hoje if st == "zerado" else None
    date_abandoned = hoje if st == "abandonado" else None
    date_completed_100 = hoje if completed_100 else None

    run_dml(
        """
        INSERT INTO games (
            id, igdb_id, steam_appid, xbox_title_id, xbox_scid, hltb_id,
            title, normalizado, release_date, release_year,
            developers, publishers, franchise, genres, platforms_available, game_modes,
            cover_url, backdrop_url, overview,
            hltb_main_hours, hltb_extra_hours, hltb_completionist_hours,
            status, completed_100, date_completed_100,
            platform_played, via_gamepass, price_paid, rating,
            backlog_added_at, date_started, date_finished, date_abandoned,
            source
        ) VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s,
            %s, %s, %s, %s,
            %s, %s, %s, %s,
            %s
        )
        """,
        (
            game_id,
            final_igdb,
            int(steam_appid) if steam_appid is not None else None,
            str(xbox_title_id).strip() if xbox_title_id else None,
            str(xbox_scid).strip() if xbox_scid else None,
            meta.get("hltb_id"),
            final_title,
            _norm(final_title),
            final_rel_date,
            final_rel_year,
            meta.get("developers") or [],
            meta.get("publishers") or [],
            meta.get("franchise"),
            meta.get("genres") or [],
            meta.get("platforms_available") or [],
            meta.get("game_modes") or [],
            meta.get("cover_url"),
            meta.get("backdrop_url"),
            meta.get("overview"),
            meta.get("hltb_main_hours"),
            meta.get("hltb_extra_hours"),
            meta.get("hltb_completionist_hours"),
            st,
            bool(completed_100),
            date_completed_100,
            plat,
            bool(via_gamepass),
            price_paid,
            rat,
            backlog_added_at,
            date_started,
            date_finished,
            date_abandoned,
            source,
        ),
    )

    if recommender_person_ids:
        _sync_komi_people("game", game_id, person_ids=recommender_person_ids)

    _touch_calendar()
    created = _find_game(game_id)
    return _ok(game=_serialize_game(created), created=True)


def get_game_detail(query: str) -> dict[str, Any]:
    """Retorna ficha completa do jogo com horas, HLTB, R$/h, Runs, logs, Cofre e listas."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.", hint="Use list_games ou search_game para conferir o título.")

    gid = game["id"]
    runs = run_select(
        "SELECT * FROM game_runs WHERE game_id = %s ORDER BY cycle ASC",
        (gid,),
    )
    logs = run_select(
        """
        SELECT * FROM play_logs
        WHERE game_id = %s AND deleted = FALSE
        ORDER BY played_date DESC, created_at DESC
        """,
        (gid,),
    )
    vault = run_select(
        "SELECT * FROM game_vault_items WHERE game_id = %s ORDER BY created_at DESC",
        (gid,),
    )
    lists = run_select(
        """
        SELECT gl.id, gl.name, gl.accent, gl.ranked, gli.position
        FROM game_lists gl
        JOIN game_list_items gli ON gli.list_id = gl.id
        WHERE gli.game_id = %s
        ORDER BY gl.name ASC
        """,
        (gid,),
    )
    recommenders = _get_komi_people("game", gid)

    return _ok(
        game=_serialize_game(game),
        game_runs=[_serialize_row(r) for r in runs],
        play_logs=[_serialize_row(l) for l in logs],
        vault_items=[_serialize_row(v) for v in vault],
        lists=[_serialize_row(li) for li in lists],
        recommenders=recommenders,
    )


def list_games(
    status: str | None = None,
    platform: str | None = None,
    tag: str | None = None,
    via_gamepass: bool | None = None,
    limit: int = 30,
    genre: str | None = None,
    q: str | None = None,
    completed_100: bool | None = None,
    max_hltb_hours: float | None = None,
    sort: str | None = None,
) -> dict[str, Any]:
    """Lista jogos do catálogo com filtros combináveis."""
    ensure_schema()
    where = ["deleted = FALSE"]
    params: list[Any] = []

    if status:
        try:
            where.append("status = %s")
            params.append(validate_status(status))
        except ValueError as exc:
            return _err(str(exc))

    if platform:
        try:
            where.append("platform_played = %s")
            params.append(validate_platform(platform))
        except ValueError as exc:
            return _err(str(exc))

    if tag:
        nt = _norm_tag(tag)
        if nt:
            where.append("%s = ANY(tags)")
            params.append(nt)

    if genre:
        where.append("%s = ANY(genres)")
        params.append(genre.strip())

    if via_gamepass is not None:
        where.append("via_gamepass = %s")
        params.append(bool(via_gamepass))

    if completed_100 is not None:
        where.append("completed_100 = %s")
        params.append(bool(completed_100))

    if max_hltb_hours is not None:
        where.append("hltb_main_hours IS NOT NULL AND hltb_main_hours <= %s")
        params.append(float(max_hltb_hours))

    if q:
        nq = _norm(q)
        where.append("(normalizado LIKE %s OR title ILIKE %s)")
        params.extend([f"%{nq}%", f"%{q.strip()}%"])

    order_map = {
        "updated": "updated_at DESC",
        "title": "title ASC",
        "rating": "rating DESC NULLS LAST, title ASC",
        "hours": "GREATEST(steam_minutes + xbox_minutes, manual_minutes) DESC",
        "hltb": "hltb_main_hours ASC NULLS LAST, title ASC",
        "release": "release_date ASC NULLS LAST, title ASC",
        "recent": "last_played_date DESC NULLS LAST, updated_at DESC",
    }
    order_sql = order_map.get((sort or "updated").lower(), "updated_at DESC")
    lim = max(1, min(int(limit), 500))
    params.append(lim)

    rows = run_select(
        f"SELECT * FROM games WHERE {' AND '.join(where)} ORDER BY {order_sql} LIMIT %s",
        tuple(params),
    )
    items = [_serialize_game(r) for r in rows]
    return _ok(games=items, count=len(items))


def update_game_catalog(
    game_id: str,
    title: str | None = None,
    release_date: str | None = None,
    developers: list[str] | None = None,
    publishers: list[str] | None = None,
    franchise: str | None = None,
    genres: list[str] | None = None,
    cover_url: str | None = None,
    backdrop_url: str | None = None,
    overview: str | None = None,
    hltb_main_hours: float | None = None,
    hltb_extra_hours: float | None = None,
    hltb_completionist_hours: float | None = None,
) -> dict[str, Any]:
    """Atualiza manualmente campos de catálogo de um jogo."""
    ensure_schema()
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")

    fields: list[str] = []
    params: list[Any] = []

    if title is not None and title.strip():
        fields.extend(["title = %s", "normalizado = %s"])
        params.extend([title.strip(), _norm(title.strip())])
    if release_date is not None:
        rd = parse_local_date(release_date)
        fields.extend(["release_date = %s", "release_year = %s"])
        params.extend([rd, rd.year if rd else None])
    if developers is not None:
        fields.append("developers = %s")
        params.append(developers)
    if publishers is not None:
        fields.append("publishers = %s")
        params.append(publishers)
    if franchise is not None:
        fields.append("franchise = %s")
        params.append(franchise.strip() or None)
    if genres is not None:
        fields.append("genres = %s")
        params.append(genres)
    if cover_url is not None:
        fields.append("cover_url = %s")
        params.append(cover_url.strip() or None)
    if backdrop_url is not None:
        fields.append("backdrop_url = %s")
        params.append(backdrop_url.strip() or None)
    if overview is not None:
        fields.append("overview = %s")
        params.append(overview.strip() or None)
    if hltb_main_hours is not None:
        fields.append("hltb_main_hours = %s")
        params.append(hltb_main_hours)
    if hltb_extra_hours is not None:
        fields.append("hltb_extra_hours = %s")
        params.append(hltb_extra_hours)
    if hltb_completionist_hours is not None:
        fields.append("hltb_completionist_hours = %s")
        params.append(hltb_completionist_hours)

    if not fields:
        return _ok(game=_serialize_game(game))

    fields.append("updated_at = NOW()")
    params.append(game["id"])
    run_dml(f"UPDATE games SET {', '.join(fields)} WHERE id = %s", tuple(params))
    _touch_calendar()
    return _ok(game=_serialize_game(_find_game(game["id"])))


def refresh_game_metadata(query: str, igdb_id: int | None = None) -> dict[str, Any]:
    """Rebusca metadados no IGDB + HLTB sem tocar em dados pessoais do jogo."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")

    target_igdb = igdb_id if igdb_id is not None else game.get("igdb_id")
    meta = enrich_game_metadata(
        title=game["title"],
        igdb_id=target_igdb,
        steam_appid=game.get("steam_appid"),
    )
    if not meta:
        return _err("Não foi possível obter metadados externos agora (IGDB/HLTB indisponíveis ou sem match).")

    rel_date = parse_local_date(meta.get("release_date"))
    run_dml(
        """
        UPDATE games SET
            igdb_id = COALESCE(%s, igdb_id),
            hltb_id = COALESCE(%s, hltb_id),
            release_date = COALESCE(%s, release_date),
            release_year = COALESCE(%s, release_year),
            developers = CASE WHEN %s::text[] <> '{}' THEN %s ELSE developers END,
            publishers = CASE WHEN %s::text[] <> '{}' THEN %s ELSE publishers END,
            franchise = COALESCE(%s, franchise),
            genres = CASE WHEN %s::text[] <> '{}' THEN %s ELSE genres END,
            platforms_available = CASE WHEN %s::text[] <> '{}' THEN %s ELSE platforms_available END,
            game_modes = CASE WHEN %s::text[] <> '{}' THEN %s ELSE game_modes END,
            cover_url = COALESCE(%s, cover_url),
            backdrop_url = COALESCE(%s, backdrop_url),
            overview = COALESCE(%s, overview),
            hltb_main_hours = COALESCE(%s, hltb_main_hours),
            hltb_extra_hours = COALESCE(%s, hltb_extra_hours),
            hltb_completionist_hours = COALESCE(%s, hltb_completionist_hours),
            updated_at = NOW()
        WHERE id = %s
        """,
        (
            meta.get("igdb_id"),
            meta.get("hltb_id"),
            rel_date,
            meta.get("release_year"),
            meta.get("developers") or [],
            meta.get("developers") or [],
            meta.get("publishers") or [],
            meta.get("publishers") or [],
            meta.get("franchise"),
            meta.get("genres") or [],
            meta.get("genres") or [],
            meta.get("platforms_available") or [],
            meta.get("platforms_available") or [],
            meta.get("game_modes") or [],
            meta.get("game_modes") or [],
            meta.get("cover_url"),
            meta.get("backdrop_url"),
            meta.get("overview"),
            meta.get("hltb_main_hours"),
            meta.get("hltb_extra_hours"),
            meta.get("hltb_completionist_hours"),
            game["id"],
        ),
    )
    return _ok(game=_serialize_game(_find_game(game["id"])))


def delete_game(query: str, confirm: bool = False) -> dict[str, Any]:
    """Soft delete seguro do jogo (exige ``confirm=True``). Syncs nunca ressuscitam."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    if not confirm:
        return _err(
            f"Confirme a exclusão de '{game['title']}' passando confirm=True.",
            hint="Soft delete preserva o histórico para Desfazer e impede ressurreição nos syncs.",
        )

    run_dml("UPDATE games SET deleted = TRUE, updated_at = NOW() WHERE id = %s", (game["id"],))
    _touch_calendar()
    return _ok(id=game["id"], title=game["title"], deleted=True)


def restore_game(game_id: str) -> dict[str, Any]:
    """Restaura um jogo excluído via soft delete."""
    ensure_schema()
    game = _find_game(game_id, include_deleted=True)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    run_dml("UPDATE games SET deleted = FALSE, updated_at = NOW() WHERE id = %s", (game["id"],))
    _touch_calendar()
    return _ok(game=_serialize_game(_find_game(game["id"])))


# ─────────────────────────────────────────────────────────────────────────────
# STATUS, SELO 100%, AVALIAÇÃO, PREÇO E TEXTO (T013)
# ─────────────────────────────────────────────────────────────────────────────


def update_game_status(
    query: str,
    status: str,
    abandon_reason: str | None = None,
) -> dict[str, Any]:
    """Altera status do jogo gerenciando datas locais e ``is_replaying``."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")

    try:
        updates = compute_status_transition(
            game,
            status,
            today=today_local(),
            abandon_reason=abandon_reason,
            now_ts=now_local(),
        )
    except ValueError as exc:
        return _err(str(exc))

    cols = [f"{k} = %s" for k in updates]
    cols.append("updated_at = NOW()")
    params = list(updates.values()) + [game["id"]]
    run_dml(f"UPDATE games SET {', '.join(cols)} WHERE id = %s", tuple(params))

    # Se concluiu uma Run em replay, fecha finished_at da Run atual
    if status == "zerado" and game.get("is_replaying"):
        run_dml(
            "UPDATE game_runs SET finished_at = %s WHERE game_id = %s AND cycle = %s",
            (today_local(), game["id"], int(game.get("current_cycle") or 1)),
        )

    _touch_calendar()
    return _ok(game=_serialize_game(_find_game(game["id"])))


def set_game_100(
    query: str,
    completed_100: bool = True,
    achieved_date: str | None = None,
) -> dict[str, Any]:
    """Marca ou desmarca o selo ortogonal ``100% / 1000G``."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")

    dt = parse_local_date(achieved_date) if achieved_date else (today_local() if completed_100 else None)
    run_dml(
        """
        UPDATE games
        SET completed_100 = %s,
            date_completed_100 = %s,
            updated_at = NOW()
        WHERE id = %s
        """,
        (bool(completed_100), dt if completed_100 else None, game["id"]),
    )
    _touch_calendar()
    return _ok(game=_serialize_game(_find_game(game["id"])))


def rate_game(query: str, rating: float) -> dict[str, Any]:
    """Define nota ``0.5–5.0`` (passo ``0.5``) ou ``0`` para remover."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    try:
        val = validate_rating(rating)
    except ValueError as exc:
        return _err(str(exc))

    run_dml("UPDATE games SET rating = %s, updated_at = NOW() WHERE id = %s", (val, game["id"]))
    return _ok(game=_serialize_game(_find_game(game["id"])))


def set_game_like(query: str, liked: bool = True) -> dict[str, Any]:
    """Marca ou desmarca favorito (coração)."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    run_dml("UPDATE games SET liked = %s, updated_at = NOW() WHERE id = %s", (bool(liked), game["id"]))
    return _ok(game=_serialize_game(_find_game(game["id"])))


def set_game_price(
    query: str,
    price_paid: float | None = None,
    via_gamepass: bool = False,
) -> dict[str, Any]:
    """Atualiza valor pago e/ou flag Game Pass."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    if price_paid is not None and float(price_paid) < 0:
        return _err("O valor pago não pode ser negativo.")

    run_dml(
        """
        UPDATE games
        SET price_paid = %s, via_gamepass = %s, updated_at = NOW()
        WHERE id = %s
        """,
        (price_paid, bool(via_gamepass), game["id"]),
    )
    return _ok(game=_serialize_game(_find_game(game["id"])))


def set_game_notes(query: str, notes: str) -> dict[str, Any]:
    """Atualiza anotações de builds/dicas e espelha no Caderno da Kurisu."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    txt = (notes or "").strip() or None
    run_dml("UPDATE games SET notes = %s, updated_at = NOW() WHERE id = %s", (txt, game["id"]))
    if txt:
        _push_note(game["id"])
    return _ok(game=_serialize_game(_find_game(game["id"])))


def set_game_review(query: str, review: str) -> dict[str, Any]:
    """Atualiza resenha do jogo e espelha no Caderno da Kurisu."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    txt = (review or "").strip() or None
    run_dml("UPDATE games SET review = %s, updated_at = NOW() WHERE id = %s", (txt, game["id"]))
    if txt:
        _push_note(game["id"])
    return _ok(game=_serialize_game(_find_game(game["id"])))


def patch_game(game_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Aplica atualização parcial de campos pessoais ou de catálogo (``PATCH /api/games/{id}``)."""
    ensure_schema()
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")

    gid = game["id"]
    if "status" in payload and payload["status"] is not None:
        res = update_game_status(gid, payload["status"], payload.get("abandon_reason"))
        if res["status"] != "ok":
            return res
    if "completed_100" in payload and payload["completed_100"] is not None:
        res = set_game_100(gid, bool(payload["completed_100"]), payload.get("date_completed_100"))
        if res["status"] != "ok":
            return res
    if "rating" in payload:
        res = rate_game(gid, 0 if payload["rating"] is None else payload["rating"])
        if res["status"] != "ok":
            return res
    if "liked" in payload and payload["liked"] is not None:
        set_game_like(gid, bool(payload["liked"]))
    if "price_paid" in payload or "via_gamepass" in payload:
        curr = _find_game(gid)
        set_game_price(
            gid,
            payload["price_paid"] if "price_paid" in payload else curr.get("price_paid"),
            payload["via_gamepass"] if "via_gamepass" in payload else bool(curr.get("via_gamepass")),
        )
    if "platform_played" in payload and payload["platform_played"] is not None:
        try:
            plat = validate_platform(payload["platform_played"])
        except ValueError as exc:
            return _err(str(exc))
        run_dml("UPDATE games SET platform_played = %s, updated_at = NOW() WHERE id = %s", (plat, gid))
    if "manual_minutes" in payload and payload["manual_minutes"] is not None:
        mm = max(0, int(payload["manual_minutes"]))
        run_dml("UPDATE games SET manual_minutes = %s, updated_at = NOW() WHERE id = %s", (mm, gid))
    if "tags" in payload and payload["tags"] is not None:
        norm_tags = sorted({_norm_tag(t) for t in payload["tags"] if _norm_tag(t)})
        run_dml("UPDATE games SET tags = %s, updated_at = NOW() WHERE id = %s", (norm_tags, gid))
    if "review" in payload:
        set_game_review(gid, payload["review"] or "")
    if "notes" in payload:
        set_game_notes(gid, payload["notes"] or "")
    if "recommender_person_ids" in payload and payload["recommender_person_ids"] is not None:
        _sync_komi_people("game", gid, person_ids=payload["recommender_person_ids"])

    catalog_keys = (
        "title",
        "release_date",
        "developers",
        "publishers",
        "franchise",
        "genres",
        "cover_url",
        "backdrop_url",
        "overview",
        "hltb_main_hours",
        "hltb_extra_hours",
        "hltb_completionist_hours",
    )
    cat_kwargs = {k: payload[k] for k in catalog_keys if k in payload}
    if cat_kwargs:
        res = update_game_catalog(gid, **cat_kwargs)
        if res["status"] != "ok":
            return res

    return _ok(game=_serialize_game(_find_game(gid)))


# ─────────────────────────────────────────────────────────────────────────────
# SESSÕES (play_logs) & RUNS / NG+ (T014)
# ─────────────────────────────────────────────────────────────────────────────


def log_play(
    game_query: str,
    duration_minutes: int = 0,
    played_date: str | None = None,
    platform: str | None = None,
    milestone: str | None = None,
    rating: float | None = None,
    notes: str | None = None,
    person_names: list[str] | None = None,
    person_ids: list[str] | None = None,
    cycle: int | None = None,
    source: str = "manual",
) -> dict[str, Any]:
    """Registra sessão de jogo na Run ativa, atualiza ``manual_minutes`` e aplica marcos."""
    ensure_schema()
    game = _find_game(game_query)
    if not game:
        return _err(f"Jogo não encontrado: '{game_query}'.", hint="Adicione o jogo primeiro com add_game.")

    if duration_minutes < 0:
        return _err("Duração da sessão não pode ser negativa.")
    if milestone is not None and milestone not in VALID_MILESTONES:
        return _err(f"Marco inválido '{milestone}'. Use: {', '.join(VALID_MILESTONES)}.")
    try:
        plat = validate_platform(platform or game.get("platform_played") or "pc")
        rat = validate_rating(rating) if rating is not None else None
        pdate = parse_local_date(played_date) or today_local()
    except ValueError as exc:
        return _err(str(exc))

    gid = game["id"]
    active_cycle = int(cycle if cycle is not None else (game.get("current_cycle") or 1))
    is_replay = active_cycle > 1
    log_id = str(uuid.uuid4())
    txt_notes = (notes or "").strip() or None

    run_dml(
        """
        INSERT INTO play_logs (
            id, game_id, game_title, played_date, duration_minutes,
            platform, cycle, is_replay, milestone, rating, notes, source
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            log_id,
            gid,
            game["title"],
            pdate,
            int(duration_minutes),
            plat,
            active_cycle,
            is_replay,
            milestone,
            rat,
            txt_notes,
            source,
        ),
    )

    _recalc_game_play_aggregates(gid)

    # Atualiza status/marcos conforme milestone
    if milestone == "started" and game["status"] in ("backlog", "wishlist", "biblioteca", "pausado"):
        update_game_status(gid, "jogando")
    elif milestone == "beaten":
        update_game_status(gid, "zerado")
    elif milestone == "100_percent":
        set_game_100(gid, True, pdate.isoformat())
    elif milestone == "abandoned":
        update_game_status(gid, "abandonado")
    elif game["status"] in ("backlog", "biblioteca") and duration_minutes > 0:
        update_game_status(gid, "jogando")

    if rat is not None:
        rate_game(gid, rat)

    if person_ids or person_names:
        _sync_komi_people("game_play_log", log_id, person_ids=person_ids, person_names=person_names)

    # Regra: sessões de sync automático sem texto não criam nota na Kurisu
    if txt_notes:
        _push_note(gid)

    _touch_calendar()
    log_row = run_select("SELECT * FROM play_logs WHERE id = %s", (log_id,))[0]
    return _ok(log=_serialize_row(log_row), game=_serialize_game(_find_game(gid)))


def list_play_logs(
    game_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    cycle: int | None = None,
) -> dict[str, Any]:
    """Lista sessões cronológicas de ``play_logs``."""
    ensure_schema()
    where = ["deleted = FALSE"]
    params: list[Any] = []
    if game_id:
        where.append("game_id = %s")
        params.append(game_id)
    if cycle is not None:
        where.append("cycle = %s")
        params.append(int(cycle))

    lim = max(1, min(int(limit), 200))
    off = max(0, int(offset))
    params.extend([lim, off])

    rows = run_select(
        f"""
        SELECT * FROM play_logs
        WHERE {' AND '.join(where)}
        ORDER BY played_date DESC, created_at DESC
        LIMIT %s OFFSET %s
        """,
        tuple(params),
    )
    return _ok(logs=[_serialize_row(r) for r in rows], count=len(rows))


def update_play_log(
    log_id: str,
    duration_minutes: int | None = None,
    played_date: str | None = None,
    platform: str | None = None,
    milestone: str | None = None,
    rating: float | None = None,
    notes: str | None = None,
    person_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Edita uma sessão e recalcula agregados do jogo."""
    ensure_schema()
    rows = run_select("SELECT * FROM play_logs WHERE id = %s AND deleted = FALSE", (log_id,))
    if not rows:
        return _err(f"Sessão não encontrada: '{log_id}'.")
    current = rows[0]

    fields: list[str] = []
    params: list[Any] = []
    if duration_minutes is not None:
        if duration_minutes < 0:
            return _err("Duração não pode ser negativa.")
        fields.append("duration_minutes = %s")
        params.append(int(duration_minutes))
    if played_date is not None:
        fields.append("played_date = %s")
        params.append(parse_local_date(played_date))
    if platform is not None:
        try:
            fields.append("platform = %s")
            params.append(validate_platform(platform))
        except ValueError as exc:
            return _err(str(exc))
    if milestone is not None:
        if milestone != "" and milestone not in VALID_MILESTONES:
            return _err(f"Marco inválido '{milestone}'.")
        fields.append("milestone = %s")
        params.append(milestone or None)
    if rating is not None:
        try:
            fields.append("rating = %s")
            params.append(validate_rating(rating))
        except ValueError as exc:
            return _err(str(exc))
    if notes is not None:
        fields.append("notes = %s")
        params.append(notes.strip() or None)

    if fields:
        params.append(log_id)
        run_dml(f"UPDATE play_logs SET {', '.join(fields)} WHERE id = %s", tuple(params))

    _recalc_game_play_aggregates(current["game_id"])
    if person_ids is not None:
        _sync_komi_people("game_play_log", log_id, person_ids=person_ids)
    if notes:
        _push_note(current["game_id"])
    _touch_calendar()

    updated = run_select("SELECT * FROM play_logs WHERE id = %s", (log_id,))[0]
    return _ok(log=_serialize_row(updated))


def delete_play_log(log_id: str) -> dict[str, Any]:
    """Soft delete de uma sessão e recálculo de agregados."""
    ensure_schema()
    rows = run_select("SELECT * FROM play_logs WHERE id = %s AND deleted = FALSE", (log_id,))
    if not rows:
        return _err(f"Sessão não encontrada: '{log_id}'.")
    current = rows[0]
    run_dml("UPDATE play_logs SET deleted = TRUE WHERE id = %s", (log_id,))
    _recalc_game_play_aggregates(current["game_id"])
    _touch_calendar()
    return _ok(id=log_id, deleted=True)


def restore_play_log(log_id: str) -> dict[str, Any]:
    """Desfaz o soft delete de uma sessão e recalcula agregados."""
    ensure_schema()
    rows = run_select("SELECT * FROM play_logs WHERE id = %s", (log_id,))
    if not rows:
        return _err(f"Sessão não encontrada: '{log_id}'.")
    current = rows[0]
    run_dml("UPDATE play_logs SET deleted = FALSE WHERE id = %s", (log_id,))
    _recalc_game_play_aggregates(current["game_id"])
    _touch_calendar()
    restored = run_select("SELECT * FROM play_logs WHERE id = %s", (log_id,))[0]
    return _ok(log=_serialize_row(restored))


def start_new_run(
    query: str,
    label: str | None = None,
    build_notes: str | None = None,
) -> dict[str, Any]:
    """Inicia nova Run / NG+ preservando ``date_finished`` original."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")

    gid = game["id"]
    hoje = today_local()
    new_cycle = int(game.get("current_cycle") or 1) + 1
    run_label = (label or "").strip() or f"Run {new_cycle} — NG+"
    bnotes = (build_notes or "").strip() or None

    # Garante que Run 1 exista em game_runs caso ainda não tenha registro
    run_dml(
        """
        INSERT INTO game_runs (game_id, cycle, label, started_at, finished_at)
        VALUES (%s, 1, 'Run 1', %s, %s)
        ON CONFLICT (game_id, cycle) DO NOTHING
        """,
        (gid, game.get("date_started"), game.get("date_finished")),
    )
    run_dml(
        """
        INSERT INTO game_runs (game_id, cycle, label, build_notes, started_at)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (game_id, cycle) DO UPDATE
            SET label = EXCLUDED.label, build_notes = EXCLUDED.build_notes, started_at = EXCLUDED.started_at
        """,
        (gid, new_cycle, run_label, bnotes, hoje),
    )
    run_dml(
        """
        UPDATE games
        SET current_cycle = %s,
            is_replaying = TRUE,
            status = 'jogando',
            updated_at = NOW()
        WHERE id = %s
        """,
        (new_cycle, gid),
    )
    run_row = run_select("SELECT * FROM game_runs WHERE game_id = %s AND cycle = %s", (gid, new_cycle))[0]
    return _ok(run=_serialize_row(run_row), game=_serialize_game(_find_game(gid)))


def cancel_current_run(query: str) -> dict[str, Any]:
    """Cancela a Run NG+ ativa e retorna ao ciclo anterior."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    if not game.get("is_replaying") or int(game.get("current_cycle") or 1) <= 1:
        return _err("Este jogo não possui uma Run NG+ ativa para cancelar.")

    gid = game["id"]
    curr_cycle = int(game["current_cycle"])
    run_dml("DELETE FROM game_runs WHERE game_id = %s AND cycle = %s", (gid, curr_cycle))
    prev_cycle = max(1, curr_cycle - 1)
    restored_status = "zerado" if game.get("date_finished") else "jogando"
    run_dml(
        """
        UPDATE games
        SET current_cycle = %s,
            is_replaying = FALSE,
            status = %s,
            updated_at = NOW()
        WHERE id = %s
        """,
        (prev_cycle, restored_status, gid),
    )
    return _ok(game=_serialize_game(_find_game(gid)))


def update_run(
    query: str,
    cycle: int,
    label: str | None = None,
    build_notes: str | None = None,
) -> dict[str, Any]:
    """Atualiza ``label`` e/ou ``build_notes`` de uma Run."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    gid = game["id"]
    rows = run_select("SELECT * FROM game_runs WHERE game_id = %s AND cycle = %s", (gid, int(cycle)))
    if not rows:
        return _err(f"Run {cycle} não encontrada para '{game['title']}'.")

    fields: list[str] = []
    params: list[Any] = []
    if label is not None and label.strip():
        fields.append("label = %s")
        params.append(label.strip())
    if build_notes is not None:
        fields.append("build_notes = %s")
        params.append(build_notes.strip() or None)
    if fields:
        params.extend([gid, int(cycle)])
        run_dml(
            f"UPDATE game_runs SET {', '.join(fields)} WHERE game_id = %s AND cycle = %s",
            tuple(params),
        )
    updated = run_select("SELECT * FROM game_runs WHERE game_id = %s AND cycle = %s", (gid, int(cycle)))[0]
    return _ok(run=_serialize_row(updated))


# ─────────────────────────────────────────────────────────────────────────────
# COFRE, LISTAS, TAGS E FAVORITOS (T015)
# ─────────────────────────────────────────────────────────────────────────────


def get_vault(game_id: str) -> dict[str, Any]:
    """Lista itens do Cofre de builds/guias de um jogo."""
    ensure_schema()
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    rows = run_select(
        "SELECT * FROM game_vault_items WHERE game_id = %s ORDER BY created_at DESC",
        (game["id"],),
    )
    return _ok(items=[_serialize_row(r) for r in rows], count=len(rows))


def add_vault_item(
    query: str,
    kind: str,
    title: str,
    url: str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Salva link de build/guia/wiki/vídeo/mod no Cofre do jogo."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    k = (kind or "").strip().lower()
    if k not in VALID_VAULT_KINDS:
        return _err(f"Tipo inválido '{kind}'. Use: {', '.join(VALID_VAULT_KINDS)}.")
    if not (title or "").strip() or not (url or "").strip():
        return _err("Título e URL são obrigatórios para salvar no Cofre.")

    vid = str(uuid.uuid4())
    run_dml(
        """
        INSERT INTO game_vault_items (id, game_id, kind, title, url, notes)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (vid, game["id"], k, title.strip(), url.strip(), (notes or "").strip() or None),
    )
    row = run_select("SELECT * FROM game_vault_items WHERE id = %s", (vid,))[0]
    return _ok(item=_serialize_row(row))


def delete_vault_item(vault_id: str) -> dict[str, Any]:
    """Remove item do Cofre."""
    ensure_schema()
    rows = run_select("SELECT id FROM game_vault_items WHERE id = %s", (vault_id,))
    if not rows:
        return _err(f"Item do Cofre não encontrado: '{vault_id}'.")
    run_dml("DELETE FROM game_vault_items WHERE id = %s", (vault_id,))
    return _ok(id=vault_id, deleted=True)


def get_lists() -> dict[str, Any]:
    """Lista todas as coleções personalizadas com contagem de jogos."""
    ensure_schema()
    rows = run_select(
        """
        SELECT gl.*, COUNT(gli.game_id) AS item_count
        FROM game_lists gl
        LEFT JOIN game_list_items gli ON gli.list_id = gl.id
        GROUP BY gl.id
        ORDER BY gl.updated_at DESC
        """
    )
    return _ok(lists=[_serialize_row(r) for r in rows], count=len(rows))


def get_list(list_id: str) -> dict[str, Any]:
    """Retorna detalhe de uma coleção com seus jogos ordenados por posição."""
    ensure_schema()
    rows = run_select("SELECT * FROM game_lists WHERE id = %s::uuid", (list_id,))
    if not rows:
        return _err(f"Lista não encontrada: '{list_id}'.")
    items = run_select(
        """
        SELECT g.*, gli.position
        FROM game_list_items gli
        JOIN games g ON g.id = gli.game_id
        WHERE gli.list_id = %s::uuid AND g.deleted = FALSE
        ORDER BY gli.position ASC, g.title ASC
        """,
        (list_id,),
    )
    return _ok(list=_serialize_row(rows[0]), games=[_serialize_game(i) for i in items])


def create_list(
    name: str,
    description: str | None = None,
    accent: str | None = None,
    ranked: bool = False,
) -> dict[str, Any]:
    """Cria uma nova coleção personalizada."""
    ensure_schema()
    if not (name or "").strip():
        return _err("Nome da lista é obrigatório.")
    rows = run_select(
        """
        INSERT INTO game_lists (name, description, accent, ranked)
        VALUES (%s, %s, %s, %s)
        RETURNING *
        """,
        (name.strip(), (description or "").strip() or None, (accent or "").strip() or None, bool(ranked)),
    )
    return _ok(list=_serialize_row(rows[0]))


def update_list(
    list_id: str,
    name: str | None = None,
    description: str | None = None,
    accent: str | None = None,
    ranked: bool | None = None,
) -> dict[str, Any]:
    """Atualiza metadados de uma coleção."""
    ensure_schema()
    rows = run_select("SELECT * FROM game_lists WHERE id = %s::uuid", (list_id,))
    if not rows:
        return _err(f"Lista não encontrada: '{list_id}'.")

    fields: list[str] = []
    params: list[Any] = []
    if name is not None and name.strip():
        fields.append("name = %s")
        params.append(name.strip())
    if description is not None:
        fields.append("description = %s")
        params.append(description.strip() or None)
    if accent is not None:
        fields.append("accent = %s")
        params.append(accent.strip() or None)
    if ranked is not None:
        fields.append("ranked = %s")
        params.append(bool(ranked))
    if fields:
        fields.append("updated_at = NOW()")
        params.append(list_id)
        run_dml(f"UPDATE game_lists SET {', '.join(fields)} WHERE id = %s::uuid", tuple(params))

    updated = run_select("SELECT * FROM game_lists WHERE id = %s::uuid", (list_id,))[0]
    return _ok(list=_serialize_row(updated))


def delete_list(list_id: str) -> dict[str, Any]:
    """Remove uma coleção personalizada."""
    ensure_schema()
    rows = run_select("SELECT id FROM game_lists WHERE id = %s::uuid", (list_id,))
    if not rows:
        return _err(f"Lista não encontrada: '{list_id}'.")
    run_dml("DELETE FROM game_lists WHERE id = %s::uuid", (list_id,))
    return _ok(id=list_id, deleted=True)


def add_to_list(list_id: str, game_id: str, position: int = 0) -> dict[str, Any]:
    """Adiciona um jogo a uma coleção."""
    ensure_schema()
    run_dml(
        """
        INSERT INTO game_list_items (game_id, list_id, position)
        VALUES (%s, %s::uuid, %s)
        ON CONFLICT (game_id, list_id) DO UPDATE SET position = EXCLUDED.position
        """,
        (game_id, list_id, int(position)),
    )
    run_dml("UPDATE game_lists SET updated_at = NOW() WHERE id = %s::uuid", (list_id,))
    return _ok(list_id=list_id, game_id=game_id, position=int(position))


def remove_from_list(list_id: str, game_id: str) -> dict[str, Any]:
    """Remove um jogo de uma coleção."""
    ensure_schema()
    run_dml(
        "DELETE FROM game_list_items WHERE list_id = %s::uuid AND game_id = %s",
        (list_id, game_id),
    )
    run_dml("UPDATE game_lists SET updated_at = NOW() WHERE id = %s::uuid", (list_id,))
    return _ok(list_id=list_id, game_id=game_id, removed=True)


def get_tags() -> dict[str, Any]:
    """Retorna nuvem de tags normalizadas com contagem de jogos."""
    ensure_schema()
    rows = run_select(
        """
        SELECT t AS tag, COUNT(*) AS count
        FROM games, UNNEST(tags) AS t
        WHERE deleted = FALSE
        GROUP BY t
        ORDER BY count DESC, t ASC
        """
    )
    return _ok(tags=[{"tag": r["tag"], "count": int(r["count"])} for r in rows])


def add_tag(query: str, tag: str) -> dict[str, Any]:
    """Adiciona uma tag normalizada ao jogo."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    nt = _norm_tag(tag)
    if not nt:
        return _err("Tag inválida.")
    tags = sorted(set(game.get("tags") or []) | {nt})
    run_dml("UPDATE games SET tags = %s, updated_at = NOW() WHERE id = %s", (tags, game["id"]))
    return _ok(game=_serialize_game(_find_game(game["id"])), tag=nt)


def remove_tag(query: str, tag: str) -> dict[str, Any]:
    """Remove uma tag normalizada do jogo."""
    ensure_schema()
    game = _find_game(query)
    if not game:
        return _err(f"Jogo não encontrado: '{query}'.")
    nt = _norm_tag(tag)
    tags = [t for t in (game.get("tags") or []) if t != nt]
    run_dml("UPDATE games SET tags = %s, updated_at = NOW() WHERE id = %s", (tags, game["id"]))
    return _ok(game=_serialize_game(_find_game(game["id"])), tag=nt)


def get_favorites() -> dict[str, Any]:
    """Retorna a vitrine de até 4 jogos favoritos ordenados por posição."""
    ensure_schema()
    rows = run_select(
        """
        SELECT g.*, gf.position
        FROM game_favorites gf
        JOIN games g ON g.id = gf.game_id
        WHERE g.deleted = FALSE
        ORDER BY gf.position ASC
        """
    )
    return _ok(favorites=[_serialize_game(r) for r in rows])


def set_favorites(ids: list[str]) -> dict[str, Any]:
    """Substitui atomicamente os até 4 jogos favoritos."""
    ensure_schema()
    clean_ids: list[str] = []
    for gid in ids:
        if gid and gid not in clean_ids:
            clean_ids.append(gid)
    if len(clean_ids) > 4:
        return _err("A vitrine de favoritos aceita no máximo 4 jogos.")

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM game_favorites")
            for idx, gid in enumerate(clean_ids, start=1):
                cur.execute(
                    "INSERT INTO game_favorites (game_id, position) VALUES (%s, %s)",
                    (gid, idx),
                )
    return get_favorites()


# ─────────────────────────────────────────────────────────────────────────────
# AGREGADORES DE FLUXO DIÁRIO (T016) & LEMBRETE CROSS-AGENT (T050)
# ─────────────────────────────────────────────────────────────────────────────


def get_home() -> dict[str, Any]:
    """Retorna bloco completo da tela Início (/games)."""
    ensure_schema()
    jogando = run_select(
        "SELECT * FROM games WHERE deleted = FALSE AND status = 'jogando' ORDER BY last_played_date DESC NULLS LAST, updated_at DESC"
    )
    continuo = run_select(
        "SELECT * FROM games WHERE deleted = FALSE AND status = 'continuo' ORDER BY last_played_date DESC NULLS LAST, updated_at DESC"
    )
    recent_logs = run_select(
        "SELECT * FROM play_logs WHERE deleted = FALSE ORDER BY played_date DESC, created_at DESC LIMIT 8"
    )
    counts_rows = run_select(
        "SELECT status, COUNT(*) AS cnt FROM games WHERE deleted = FALSE GROUP BY status"
    )
    counts = {r["status"]: int(r["cnt"]) for r in counts_rows}
    favorites = get_favorites().get("favorites", [])
    upcoming = get_upcoming_releases(days=90).get("releases", [])[:6]
    hero = _serialize_game(jogando[0]) if jogando else (_serialize_game(continuo[0]) if continuo else None)

    return _ok(
        hero=hero,
        jogando=[_serialize_game(g) for g in jogando],
        continuo=[_serialize_game(g) for g in continuo],
        recent_logs=[_serialize_row(l) for l in recent_logs],
        upcoming_releases=upcoming,
        favorites=favorites,
        counts=counts,
    )


def pick_backlog_game(
    max_hours: float | None = None,
    platform: str | None = None,
    via_gamepass: bool | None = None,
    min_hours: float | None = None,
    exclude_id: str | None = None,
) -> dict[str, Any]:
    """Sorteia uma sugestão do Backlog respeitando filtros de duração HLTB / plataforma."""
    ensure_schema()
    rows = run_select("SELECT * FROM games WHERE deleted = FALSE AND status = 'backlog'")
    try:
        chosen, total = pick_random_backlog(
            rows,
            max_hours=max_hours,
            min_hours=min_hours,
            platform=platform,
            via_gamepass=via_gamepass,
            exclude_id=exclude_id,
        )
    except ValueError as exc:
        return _err(str(exc))

    if not chosen:
        return _ok(game=None, eligible_count=0, message="Nenhum jogo no Backlog combina com esses filtros.")
    return _ok(game=_serialize_game(chosen), eligible_count=total)


def get_upcoming_releases(days: int = 90) -> dict[str, Any]:
    """Lista lançamentos futuros da wishlist (e backlog ainda não lançados) em UTC-3."""
    ensure_schema()
    hoje = today_local()
    rows = run_select(
        """
        SELECT * FROM games
        WHERE deleted = FALSE
          AND status IN ('wishlist', 'backlog')
          AND release_date IS NOT NULL
          AND release_date >= %s
          AND release_date <= (%s::date + (%s || ' days')::interval)::date
        ORDER BY release_date ASC, title ASC
        """,
        (hoje, hoje, max(1, int(days))),
    )
    releases = []
    for r in rows:
        item = _serialize_game(r)
        rd = r["release_date"]
        item["days_until"] = (rd - hoje).days if isinstance(rd, date) else None
        releases.append(item)
    return _ok(releases=releases, count=len(releases))


def create_game_reminder(
    game_query: str,
    when: str,
    note: str | None = None,
) -> dict[str, Any]:
    """Cross-agent: cria tarefa de lembrete de lançamento/jogatina na Kaguya."""
    ensure_schema()
    game = _find_game(game_query)
    title_label = game["title"] if game else game_query.strip()
    if not title_label:
        return _err("Informe o jogo para criar o lembrete.")

    task_title = f"Jogar / Lançamento: {title_label}"
    if note and note.strip():
        task_title = f"{title_label} — {note.strip()}"

    try:
        from agents.kaguya.tools import create_task

        res = create_task(title=task_title, due_date=when, notes=note or f"Lembrete criado pela Futaba para {title_label}.")
        return _ok(reminder=res, game_title=title_label, when=when)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Futaba: falha ao criar lembrete na Kaguya: %s", exc)
        return _err("Não foi possível criar o lembrete na Kaguya agora.", hint=str(exc))
