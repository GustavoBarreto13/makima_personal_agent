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
from agents.futaba.metadata import enrich_game_metadata, fetch_igdb_by_id, search_igdb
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


def _resolve_komi_ids(person_ids: list[str] | None, person_names: list[str] | None = None) -> tuple[list[str], dict | None]:
    """Resolve nomes antes de gravar. Dúvidas nunca viram vínculos silenciosos."""
    from agents.komi.integration import resolve_person
    ids = list(person_ids or [])
    for name in person_names or []:
        result = resolve_person(name)
        match = result.get("match")
        if result.get("status") != "ok" or match != "one":
            if match == "none":
                msg = f"Não achei '{name}' na Komi. Cadastre a pessoa antes de vincular."
            else:
                msg = f"Mais de uma pessoa parece '{name}'. Escolha quem é antes de continuar."
            return ids, {"status": "error", "message": msg, "resolution": result}
        pid = str(result["person"]["id"])
        if pid not in ids:
            ids.append(pid)
    return ids, None


def _write_with_people(sql: str, params: tuple, entity_type: str, entity_id: str, person_ids: list[str] | None) -> None:
    """Persiste o item e os vínculos na mesma transação."""
    if person_ids is None:
        run_dml(sql, params)
        return
    from agents.komi.integration import sync_people
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            sync_people(cur, entity_type, entity_id, person_ids)


def _sync_komi_people(entity_type: str, entity_id: str, person_ids: list[str] | None = None) -> None:
    if person_ids is None:
        return
    from agents.komi.integration import sync_people
    with get_conn() as conn:
        with conn.cursor() as cur:
            sync_people(cur, entity_type, entity_id, person_ids)


def _get_komi_people(entity_type: str, entity_id: str) -> list[dict[str, Any]]:
    return run_select("""SELECT p.id, p.name FROM person_links l JOIN people p ON p.id = l.person_id
        WHERE l.entity_type = %s AND l.entity_id = %s AND NOT p.deleted ORDER BY p.name""", (entity_type, str(entity_id)))


def _attach_people(rows: list[dict[str, Any]], entity_type: str) -> list[dict[str, Any]]:
    """Anexa a cada linha (que tem ``id``) a lista ``people`` vinda da Komi, numa só consulta.

    Se a Komi estiver indisponível, devolve as linhas com ``people`` vazio (nunca quebra a tela).
    """
    for row in rows:
        row["people"] = []
    ids = [str(r["id"]) for r in rows if r.get("id")]
    if not ids:
        return rows
    try:
        found = run_select(
            """SELECT l.entity_id, p.id, p.name FROM person_links l JOIN people p ON p.id = l.person_id
               WHERE l.entity_type = %s AND l.entity_id = ANY(%s) AND NOT p.deleted ORDER BY p.name""",
            (entity_type, ids),
        )
    except Exception:  # noqa: BLE001
        logger.warning("Futaba: não foi possível consultar pessoas da Komi", exc_info=True)
        return rows
    by_id: dict[str, list[dict[str, Any]]] = {}
    for f in found:
        by_id.setdefault(str(f["entity_id"]), []).append({"id": str(f["id"]), "name": f["name"]})
    for row in rows:
        row["people"] = by_id.get(str(row["id"]), [])
    return rows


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


# Origens de sessão que contam em ``manual_minutes``. Sessão de loja (Steam/Xbox) fica de fora: o tempo
# dela já chega pronto em ``steam_minutes``/``xbox_minutes``.
_MANUAL_SOURCES = ("manual", "csv")


def _add_manual_minutes(cur: Any, game_id: str, delta: int) -> int:
    """Somar (ou tirar) minutos de ``manual_minutes`` sem apagar o que foi digitado à mão.

    Mexe só na DIFERENÇA: os 2.700 min escritos em "Editar jogo" viram 2.730 depois de uma sessão de 30,
    em vez de virarem 30. O total nunca fica negativo.

    Args:
        cur: Cursor da transação que também grava a sessão (ou os dois entram, ou nenhum).
        game_id: ID do jogo.
        delta: Minutos a somar; negativo para tirar.

    Returns:
        Quantos minutos mudaram de verdade (menos que ``delta`` quando a conta bateria abaixo de zero).
    """
    if not delta:
        return 0
    # Trava a linha do jogo até o fim da transação, para duas sessões simultâneas não se atropelarem.
    # "NO KEY" porque a sessão recém-gravada já segura a chave do jogo; a trava total poderia dar impasse.
    cur.execute("SELECT manual_minutes FROM games WHERE id = %s FOR NO KEY UPDATE", (game_id,))
    row = cur.fetchone()
    if not row:
        return 0
    applied = max(-int(row[0] or 0), delta)  # só dá para tirar o que existe
    cur.execute("UPDATE games SET manual_minutes = manual_minutes + %s WHERE id = %s", (applied, game_id))
    return applied


def _recalc_play_dates(cur: Any, game_id: str) -> None:
    """Recalcular ``date_started`` e ``last_played_date`` a partir das sessões que não foram excluídas.

    Args:
        cur: Cursor da transação que mudou a sessão.
        game_id: ID do jogo.
    """
    cur.execute(
        """
        UPDATE games g
        SET date_started = LEAST(g.date_started, s.first_played),   -- LEAST ignora o lado vazio (NULL)
            last_played_date = s.last_played,
            updated_at = NOW()
        FROM (
            SELECT MIN(played_date) AS first_played, MAX(played_date) AS last_played
            FROM play_logs WHERE game_id = %s AND deleted = FALSE
        ) s
        WHERE g.id = %s
        """,
        (game_id, game_id),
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
    recommender_person_names: list[str] | None = None,
) -> dict[str, Any]:
    """Adiciona um jogo ao catálogo com dedup multi-loja e enriquecimento IGDB + HLTB.

    ``recommender_person_names`` são resolvidos na Komi; se algum nome tiver 0 ou várias
    correspondências, nada é gravado e o erro traz a lista para desambiguar.
    """
    ensure_schema()
    if recommender_person_names:
        recommender_person_ids, resolution_error = _resolve_komi_ids(recommender_person_ids, recommender_person_names)
        if resolution_error:
            return resolution_error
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

    _write_with_people(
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
        ), "game", game_id, recommender_person_ids,
    )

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
        "SELECT * FROM game_vault_items WHERE game_id = %s AND deleted = FALSE ORDER BY created_at DESC",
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
    try:
        recommenders = _get_komi_people("game", gid)
    except Exception:
        logger.warning("Futaba: não foi possível consultar a Komi", exc_info=True)
        recommenders = []

    return _ok(
        game=_serialize_game(game),
        game_runs=[_serialize_row(r) for r in runs],
        play_logs=_attach_people([_serialize_row(l) for l in logs], "game_play_log"),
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
    offset: int = 0,
) -> dict[str, Any]:
    """Lista jogos do catálogo com filtros combináveis e paginação (``limit``/``offset``).

    Devolve também ``total`` (quantos jogos existem com esses filtros, ignorando a página),
    para a tela saber se ainda há páginas a buscar.
    """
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
    # `id` desempata a ordem: sem isso, páginas seguidas podem repetir ou pular jogos com a mesma chave.
    order_sql = order_map.get((sort or "updated").lower(), "updated_at DESC") + ", id ASC"
    lim = max(1, min(int(limit), 500))
    off = max(0, int(offset))
    where_sql = " AND ".join(where)
    total = run_select(f"SELECT COUNT(*) AS n FROM games WHERE {where_sql}", tuple(params))[0]["n"]
    rows = run_select(
        f"SELECT * FROM games WHERE {where_sql} ORDER BY {order_sql} LIMIT %s OFFSET %s",
        (*params, lim, off),
    )
    items = [_serialize_game(r) for r in rows]
    return _ok(games=items, count=len(items), total=int(total), offset=off)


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


# Tipos de imagem aceitos no envio e o tamanho máximo (o front já reduz a foto antes de mandar).
IMAGE_KINDS = ("cover", "backdrop")
IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}
IMAGE_MAX_BYTES = 2 * 1024 * 1024


def _sniff_image_mime(data: bytes) -> str | None:
    """Descobre o tipo da imagem pelos primeiros bytes (não confia no que o navegador diz)."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _set_aside_image(cur: Any, game_id: str, kind: str) -> None:
    """Tirar a foto atual do lugar e guardá-la por um dia em ``game_images_old``, para o Desfazer.

    Aproveita para apagar as fotos guardadas há mais de um dia: assim o banco não cresce sem limite.

    Args:
        cur: Cursor da transação que troca ou remove a foto.
        game_id: ID do jogo.
        kind: ``cover`` ou ``backdrop``.
    """
    cur.execute("DELETE FROM game_images_old WHERE saved_at < NOW() - INTERVAL '1 day'")
    cur.execute(
        """
        WITH taken AS (DELETE FROM game_images WHERE game_id = %s AND kind = %s RETURNING game_id, kind, mime, data, updated_at)
        INSERT INTO game_images_old (game_id, kind, mime, data, updated_at) SELECT * FROM taken
        """,
        (game_id, kind),
    )


def set_game_image(game_id: str, kind: str, data: bytes) -> dict[str, Any]:
    """Guarda a foto enviada (capa ou fundo) no banco e aponta ``cover_url``/``backdrop_url`` para ela."""
    ensure_schema()
    if kind not in IMAGE_KINDS:
        return _err("Tipo de imagem inválido (use 'cover' ou 'backdrop').")
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    if not data or len(data) > IMAGE_MAX_BYTES:
        return _err("A imagem precisa ter até 2 MB.")
    mime = _sniff_image_mime(data)
    if mime not in IMAGE_MIMES:
        return _err("Formato não aceito. Envie JPEG, PNG ou WebP.")
    # ``?v=`` muda a cada envio para o navegador não mostrar a imagem antiga em cache. Em milésimos de segundo, para
    # dois envios seguidos nunca ficarem com o mesmo endereço.
    url = f"/media/games/{game['id']}/{kind}?v={int(now_local().timestamp() * 1000)}"
    column = "cover_url" if kind == "cover" else "backdrop_url"
    # Foto antiga, foto nova e endereço mudam juntos: ou tudo entra, ou nada entra.
    with get_conn() as conn:
        with conn.cursor() as cur:
            _set_aside_image(cur, game["id"], kind)
            cur.execute("INSERT INTO game_images (game_id, kind, mime, data) VALUES (%s, %s, %s, %s)", (game["id"], kind, mime, data))
            cur.execute(f"UPDATE games SET {column} = %s, updated_at = NOW() WHERE id = %s", (url, game["id"]))
    return _ok(game=_serialize_game(_find_game(game["id"])))


def get_game_image(game_id: str, kind: str) -> dict[str, Any] | None:
    """Lê a imagem enviada (``{"mime", "data"}``) ou ``None`` se não existe."""
    ensure_schema()
    if kind not in IMAGE_KINDS:
        return None
    rows = run_select("SELECT mime, data FROM game_images WHERE game_id = %s AND kind = %s", (game_id, kind))
    if not rows:
        return None
    return {"mime": rows[0]["mime"], "data": bytes(rows[0]["data"])}


def clear_game_image(game_id: str, kind: str) -> dict[str, Any]:
    """Remove a imagem do jogo (a enviada e o endereço salvo), deixando o jogo sem capa/fundo."""
    ensure_schema()
    if kind not in IMAGE_KINDS:
        return _err("Tipo de imagem inválido (use 'cover' ou 'backdrop').")
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    column = "cover_url" if kind == "cover" else "backdrop_url"
    with get_conn() as conn:
        with conn.cursor() as cur:
            _set_aside_image(cur, game["id"], kind)
            cur.execute(f"UPDATE games SET {column} = NULL, updated_at = NOW() WHERE id = %s", (game["id"],))
    return _ok(game=_serialize_game(_find_game(game["id"])))


def match_game_to_igdb(game_id: str, igdb_id: int) -> dict[str, Any]:
    """Liga o jogo a outro título do IGDB ("Trocar jogo") e reescreve só os dados de catálogo.

    Nota, status, sessões, resenha, anotações e tags não mudam. Se outro jogo do catálogo já usa esse
    título do IGDB, recusa e diz qual é (o índice único não permite dois).
    """
    ensure_schema()
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    other = run_select(
        "SELECT id, title FROM games WHERE igdb_id = %s AND id <> %s AND deleted = FALSE LIMIT 1", (int(igdb_id), game["id"])
    )
    if other:
        return _err(
            f"'{other[0]['title']}' já está no catálogo com esse título do IGDB.",
            hint="Abra esse jogo, ou exclua o duplicado antes de trocar.",
        )
    # Libera o IGDB anterior primeiro: o refresh só preenche o que veio, e o ID novo tem de valer.
    meta = fetch_igdb_by_id(int(igdb_id))
    if not meta:
        return _err("Não foi possível buscar esse título no IGDB agora.")
    run_dml("UPDATE games SET igdb_id = NULL WHERE id = %s", (game["id"],))
    result = refresh_game_metadata(game["id"], igdb_id=int(igdb_id))
    if result.get("status") != "ok":
        # Falhou no meio: devolve o IGDB anterior para não deixar o jogo "solto".
        run_dml("UPDATE games SET igdb_id = %s WHERE id = %s", (game.get("igdb_id"), game["id"]))
    return result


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
    """Desfazer a exclusão de um jogo, que volta com sessões, notas, Runs e Cofre.

    Args:
        game_id: O ``id`` que ``delete_game`` devolveu (o título exato também serve).

    Returns:
        ``{"status": "ok", "game": ...}`` ou erro se o jogo não existe.
    """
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
    """Aplica atualização parcial de um jogo numa ÚNICA transação (``PATCH /api/games/{id}``).

    Primeiro valida tudo na memória (nada é gravado se algum campo for inválido ou se um
    nome de pessoa for ambíguo). Depois grava todos os campos e os vínculos da Komi juntos:
    ou tudo entra, ou nada entra.

    Args:
        game_id: ID ou título do jogo.
        payload: Campos a mudar. Aceita também ``recommender_person_ids`` e
            ``recommender_person_names`` (nomes resolvidos na Komi; 0 ou várias
            correspondências devolvem erro com a lista para desambiguar).

    Returns:
        ``{"status": "ok", "game": ...}`` ou ``{"status": "error", ...}``.
    """
    ensure_schema()
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    gid = game["id"]

    sets: dict[str, Any] = {}  # coluna -> valor novo (montado só em memória)
    close_run = False  # se a Run em replay deve ser encerrada junto
    try:
        # 1) Status (o motor puro devolve as datas/flags que precisam mudar junto).
        if payload.get("status") is not None:
            sets.update(compute_status_transition(
                game, payload["status"], today=today_local(),
                abandon_reason=payload.get("abandon_reason"), now_ts=now_local()))
            close_run = payload["status"] == "zerado" and bool(game.get("is_replaying"))
        # 2) Selo 100%.
        if payload.get("completed_100") is not None:
            done = bool(payload["completed_100"])
            when = parse_local_date(payload.get("date_completed_100")) if payload.get("date_completed_100") else today_local()
            sets["completed_100"] = done
            sets["date_completed_100"] = when if done else None
        # 3) Nota (None ou 0 remove).
        if "rating" in payload:
            sets["rating"] = validate_rating(0 if payload["rating"] is None else payload["rating"])
        if payload.get("liked") is not None:
            sets["liked"] = bool(payload["liked"])
        # 4) Valor pago / Game Pass.
        if "price_paid" in payload:
            price = payload["price_paid"]
            if price is not None and float(price) < 0:
                return _err("O valor pago não pode ser negativo.")
            sets["price_paid"] = price
        if "via_gamepass" in payload:
            sets["via_gamepass"] = bool(payload["via_gamepass"])
        if payload.get("platform_played") is not None:
            sets["platform_played"] = validate_platform(payload["platform_played"])
        if payload.get("manual_minutes") is not None:
            sets["manual_minutes"] = max(0, int(payload["manual_minutes"]))
        if payload.get("tags") is not None:
            sets["tags"] = sorted({_norm_tag(t) for t in payload["tags"] if _norm_tag(t)})
        if "review" in payload:
            sets["review"] = (payload["review"] or "").strip() or None
        if "notes" in payload:
            sets["notes"] = (payload["notes"] or "").strip() or None
        # 5) Campos de catálogo.
        if payload.get("title") is not None and str(payload["title"]).strip():
            sets["title"] = str(payload["title"]).strip()
            sets["normalizado"] = _norm(sets["title"])
        if "release_date" in payload:
            rd = parse_local_date(payload["release_date"]) if payload["release_date"] else None
            sets["release_date"] = rd
            sets["release_year"] = rd.year if rd else None
        # Datas de início/fim são editáveis à mão (vazio = limpar). Vêm depois do status, então vencem a transição.
        for key in ("date_started", "date_finished"):
            if key in payload:
                sets[key] = parse_local_date(payload[key]) if payload[key] else None
        for key in ("developers", "publishers", "genres", "hltb_main_hours", "hltb_extra_hours", "hltb_completionist_hours"):
            if payload.get(key) is not None:
                sets[key] = payload[key]
        for key in ("franchise", "cover_url", "backdrop_url", "overview"):
            if payload.get(key) is not None:
                sets[key] = str(payload[key]).strip() or None
    except (ValueError, TypeError) as exc:
        return _err(str(exc))

    # 6) Pessoas da Komi (indicação): ids diretos + nomes que precisam de desambiguação.
    people: list[str] | None = None
    if payload.get("recommender_person_ids") is not None or payload.get("recommender_person_names"):
        people, resolution_error = _resolve_komi_ids(
            payload.get("recommender_person_ids"), payload.get("recommender_person_names"))
        if resolution_error:
            return resolution_error

    # 7) Grava tudo junto; qualquer falha desfaz a transação inteira.
    if sets or people is not None:
        with get_conn() as conn:
            with conn.cursor() as cur:
                if sets:
                    cols = [f"{k} = %s" for k in sets] + ["updated_at = NOW()"]
                    cur.execute(f"UPDATE games SET {', '.join(cols)} WHERE id = %s", (*sets.values(), gid))
                if close_run:
                    cur.execute("UPDATE game_runs SET finished_at = %s WHERE game_id = %s AND cycle = %s",
                                (today_local(), gid, int(game.get("current_cycle") or 1)))
                if people is not None:
                    from agents.komi.integration import sync_people
                    sync_people(cur, "game", gid, people)
        _touch_calendar()
        if sets.get("review") or sets.get("notes"):
            _push_note(gid)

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
    """Registra sessão de jogo na Run ativa, soma a duração em ``manual_minutes`` e aplica marcos."""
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

    resolved_ids, resolution_error = _resolve_komi_ids(person_ids, person_names) if person_names else (person_ids, None)
    if resolution_error:
        return resolution_error
    run_ids = resolved_ids if person_ids is not None or person_names else None
    # Sessão, pessoas, minutos e datas entram na mesma transação: ou tudo é gravado, ou nada é.
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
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
            if run_ids is not None:
                from agents.komi.integration import sync_people
                sync_people(cur, "game_play_log", log_id, run_ids)
            if source in _MANUAL_SOURCES:
                _add_manual_minutes(cur, gid, int(duration_minutes))
            _recalc_play_dates(cur, gid)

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
    return _ok(logs=_attach_people([_serialize_row(r) for r in rows], "game_play_log"), count=len(rows))


def game_of_log(log_id: str) -> str | None:
    """Descobrir de qual jogo é uma sessão.

    Args:
        log_id: ID da sessão.

    Returns:
        O ID do jogo, ou ``None`` se a sessão não existe.
    """
    ensure_schema()
    rows = run_select("SELECT game_id FROM play_logs WHERE id = %s", (log_id,))
    return rows[0]["game_id"] if rows else None


def update_play_log(
    log_id: str,
    duration_minutes: int | None = None,
    played_date: str | None = None,
    platform: str | None = None,
    milestone: str | None = None,
    rating: float | None = None,
    notes: str | None = None,
    person_ids: list[str] | None = None,
    person_names: list[str] | None = None,
) -> dict[str, Any]:
    """Edita uma sessão e ajusta os minutos e datas do jogo (co-op via ``person_ids``/``person_names``)."""
    ensure_schema()
    if person_names:
        person_ids, resolution_error = _resolve_komi_ids(person_ids, person_names)
        if resolution_error:
            return resolution_error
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

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Relê a duração já com a linha travada: a diferença tem de sair do valor que está valendo agora.
            cur.execute("SELECT duration_minutes, source FROM play_logs WHERE id = %s AND deleted = FALSE FOR UPDATE", (log_id,))
            live = cur.fetchone()
            if not live:
                return _err(f"Sessão não encontrada: '{log_id}'.")
            if fields:
                cur.execute(f"UPDATE play_logs SET {', '.join(fields)} WHERE id = %s", (*params, log_id))
            if person_ids is not None:
                from agents.komi.integration import sync_people
                sync_people(cur, "game_play_log", log_id, person_ids)
            if duration_minutes is not None and live[1] in _MANUAL_SOURCES:
                _add_manual_minutes(cur, current["game_id"], int(duration_minutes) - live[0])
            _recalc_play_dates(cur, current["game_id"])
    if notes:
        _push_note(current["game_id"])
    _touch_calendar()

    updated = run_select("SELECT * FROM play_logs WHERE id = %s", (log_id,))[0]
    return _ok(log=_serialize_row(updated))


def delete_play_log(log_id: str) -> dict[str, Any]:
    """Excluir uma sessão (reversível) e tirar os minutos dela do total manual.

    Args:
        log_id: ID da sessão.

    Returns:
        ``{"status": "ok", "id": ..., "deleted": True}`` ou erro se a sessão não existe.
    """
    ensure_schema()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE play_logs SET deleted = TRUE WHERE id = %s AND deleted = FALSE RETURNING game_id, duration_minutes, source",
                (log_id,),
            )
            row = cur.fetchone()
            if not row:
                return _err(f"Sessão não encontrada: '{log_id}'.")
            game_id, minutes, source = row
            if source in _MANUAL_SOURCES:
                # Guarda quanto saiu DE VERDADE. Com 10 min digitados e uma sessão de 50, só dá para tirar 10;
                # o Desfazer devolve esses 10, e não 50.
                taken = -_add_manual_minutes(cur, game_id, -minutes)
                cur.execute("UPDATE play_logs SET minutes_taken = %s WHERE id = %s", (taken, log_id))
            _recalc_play_dates(cur, game_id)
    _touch_calendar()
    return _ok(id=log_id, deleted=True)


def restore_play_log(log_id: str) -> dict[str, Any]:
    """Desfazer a exclusão de uma sessão, devolvendo os mesmos minutos que ela tirou.

    Args:
        log_id: ID da sessão.

    Returns:
        ``{"status": "ok", "log": ...}`` ou erro se a sessão não existe. Repetir não soma de novo.
    """
    ensure_schema()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT game_id, duration_minutes, source, deleted, minutes_taken FROM play_logs WHERE id = %s FOR UPDATE",
                (log_id,),
            )
            row = cur.fetchone()
            if not row:
                return _err(f"Sessão não encontrada: '{log_id}'.")
            game_id, minutes, source, deleted, taken = row
            if deleted:
                cur.execute("UPDATE play_logs SET deleted = FALSE, minutes_taken = NULL WHERE id = %s", (log_id,))
                if source in _MANUAL_SOURCES:
                    # Sessão excluída antes de ``minutes_taken`` existir: devolve a duração inteira.
                    _add_manual_minutes(cur, game_id, minutes if taken is None else taken)
                _recalc_play_dates(cur, game_id)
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
        "SELECT * FROM game_vault_items WHERE game_id = %s AND deleted = FALSE ORDER BY created_at DESC",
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
    """Excluir um link do Cofre de forma reversível (só marca; ver ``restore_vault_item``).

    Args:
        vault_id: ID do link.

    Returns:
        ``{"status": "ok", "id": ..., "deleted": True}`` ou erro se o link não existe.
    """
    ensure_schema()
    if not run_dml("UPDATE game_vault_items SET deleted = TRUE WHERE id = %s AND deleted = FALSE", (vault_id,)):
        return _err(f"Item do Cofre não encontrado: '{vault_id}'.")
    return _ok(id=vault_id, deleted=True)


def restore_vault_item(vault_id: str) -> dict[str, Any]:
    """Desfazer a exclusão de um link do Cofre.

    Args:
        vault_id: ID do link.

    Returns:
        ``{"status": "ok", "item": ...}`` ou erro se o link não existe.
    """
    ensure_schema()
    if not run_dml("UPDATE game_vault_items SET deleted = FALSE WHERE id = %s", (vault_id,)):
        return _err(f"Item do Cofre não encontrado: '{vault_id}'.")
    row = run_select("SELECT * FROM game_vault_items WHERE id = %s", (vault_id,))[0]
    return _ok(item=_serialize_row(row))


def _bad_list_id(list_id: str) -> dict[str, Any] | None:
    """Devolve um erro amigável quando ``list_id`` não é um UUID (evita 500 do PostgreSQL)."""
    try:
        uuid.UUID(str(list_id))
    except ValueError:
        return _err(f"Lista não encontrada: '{list_id}'.")
    return None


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
    if (bad := _bad_list_id(list_id)):
        return bad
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
    if (bad := _bad_list_id(list_id)):
        return bad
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
    if (bad := _bad_list_id(list_id)):
        return bad
    rows = run_select("SELECT id FROM game_lists WHERE id = %s::uuid", (list_id,))
    if not rows:
        return _err(f"Lista não encontrada: '{list_id}'.")
    run_dml("DELETE FROM game_lists WHERE id = %s::uuid", (list_id,))
    return _ok(id=list_id, deleted=True)


def add_to_list(list_id: str, game_id: str, position: int = 0) -> dict[str, Any]:
    """Adiciona um jogo a uma coleção (ou muda a posição dele, se já estiver)."""
    ensure_schema()
    if (bad := _bad_list_id(list_id)):
        return bad
    if not run_select("SELECT 1 FROM game_lists WHERE id = %s::uuid", (list_id,)):
        return _err(f"Lista não encontrada: '{list_id}'.")
    game = _find_game(game_id)
    if not game:
        return _err(f"Jogo não encontrado: '{game_id}'.")
    run_dml(
        """
        INSERT INTO game_list_items (game_id, list_id, position)
        VALUES (%s, %s::uuid, %s)
        ON CONFLICT (game_id, list_id) DO UPDATE SET position = EXCLUDED.position
        """,
        (game["id"], list_id, int(position)),
    )
    run_dml("UPDATE game_lists SET updated_at = NOW() WHERE id = %s::uuid", (list_id,))
    return _ok(list_id=list_id, game_id=game["id"], position=int(position))


def reorder_list(list_id: str, game_ids: list[str]) -> dict[str, Any]:
    """Reordena a coleção inteira numa só transação (posições 1..N na ordem recebida).

    Os jogos da lista que não vierem em ``game_ids`` vão para o fim, mantendo a ordem atual.
    IDs que não pertencem à lista são ignorados.

    Args:
        list_id: UUID da coleção.
        game_ids: IDs dos jogos na nova ordem.

    Returns:
        ``{"status": "ok", "order": [ids na ordem final]}`` ou erro.
    """
    ensure_schema()
    if (bad := _bad_list_id(list_id)):
        return bad
    if not run_select("SELECT 1 FROM game_lists WHERE id = %s::uuid", (list_id,)):
        return _err(f"Lista não encontrada: '{list_id}'.")
    atuais = [r["game_id"] for r in run_select(
        "SELECT game_id FROM game_list_items WHERE list_id = %s::uuid ORDER BY position ASC, game_id ASC", (list_id,))]
    pedidos = [g for g in dict.fromkeys(game_ids) if g in atuais]
    ordem = pedidos + [g for g in atuais if g not in pedidos]
    with get_conn() as conn:
        with conn.cursor() as cur:
            for pos, gid in enumerate(ordem, start=1):
                cur.execute("UPDATE game_list_items SET position = %s WHERE list_id = %s::uuid AND game_id = %s", (pos, list_id, gid))
            cur.execute("UPDATE game_lists SET updated_at = NOW() WHERE id = %s::uuid", (list_id,))
    return _ok(list_id=list_id, order=ordem)


def remove_from_list(list_id: str, game_id: str) -> dict[str, Any]:
    """Remove um jogo de uma coleção."""
    ensure_schema()
    if (bad := _bad_list_id(list_id)):
        return bad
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
    if clean_ids:
        existentes = {r["id"] for r in run_select("SELECT id FROM games WHERE id = ANY(%s) AND deleted = FALSE", (clean_ids,))}
        faltando = [g for g in clean_ids if g not in existentes]
        if faltando:
            return _err(f"Jogo não encontrado: '{faltando[0]}'.")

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
    """Retorna bloco completo da tela Início (/futaba)."""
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

        res = create_task(title=task_title, due_date=when, description=note or f"Lembrete criado pela Futaba para {title_label}.")
        # A Kaguya avisa problema pelo ``status``, sem exceção: repassa o motivo em vez de dizer que deu certo.
        if res.get("status") != "ok":
            return _err(res.get("message") or "Não foi possível criar o lembrete na Kaguya agora.")
        return _ok(reminder=res, game_title=title_label, when=when)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Futaba: falha ao criar lembrete na Kaguya: %s", exc)
        return _err("Não foi possível criar o lembrete na Kaguya agora.", hint=str(exc))
