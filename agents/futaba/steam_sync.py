"""Sincronização automática e manual com a Steam Web API (spec 083 — Fatia 2).

Regras principais:
- Credenciais vêm exclusivamente de ``STEAM_API_KEY`` e ``STEAM_ID64``.
- Jogos com ``0 min`` jogados são isolados em ``status='biblioteca'`` (nunca poluem o Backlog).
- Jogos novos só entram como ``jogando`` se foram jogados nos últimos 14 dias; os demais vão para ``biblioteca``.
- Deltas ``>= 5 min`` geram/acumulam entrada diária única em ``play_logs`` (``source='steam_sync'``).
- Fusão multi-loja via ``_resolve_game_identity``; jogos com ``deleted = TRUE`` nunca são ressuscitados.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from typing import Any

import requests

from agents.db import run_dml, run_select
from agents.futaba.metadata import enrich_game_metadata
from agents.futaba.models_pure import _norm, initial_import_status, last_played_date, session_day, today_local
from agents.futaba.schema import ensure_schema
from agents.futaba.tools import _resolve_game_identity

logger = logging.getLogger(__name__)

STEAM_API_BASE = "https://api.steampowered.com"
MIN_DELTA_MINUTES = 5


def _get_steam_creds() -> tuple[str, str] | None:
    key = (os.getenv("STEAM_API_KEY") or "").strip()
    sid = (os.getenv("STEAM_ID64") or "").strip()
    if not key or not sid:
        return None
    return key, sid


def _load_steam_state() -> dict[str, Any]:
    ensure_schema()
    rows = run_select("SELECT * FROM steam_sync_state WHERE id = 1")
    if rows:
        return rows[0]
    run_dml(
        "INSERT INTO steam_sync_state (id, playtime_snapshot) VALUES (1, '{}'::jsonb) ON CONFLICT (id) DO NOTHING"
    )
    return {"id": 1, "steam_id64": None, "playtime_snapshot": {}, "last_sync_at": None, "last_error": None}


def _save_steam_state(
    steam_id64: str,
    snapshot: dict[str, int],
    error: str | None = None,
) -> None:
    run_dml(
        """
        INSERT INTO steam_sync_state (id, steam_id64, playtime_snapshot, last_sync_at, last_error, updated_at)
        VALUES (1, %s, %s::jsonb, NOW(), %s, NOW())
        ON CONFLICT (id) DO UPDATE SET
            steam_id64 = EXCLUDED.steam_id64,
            playtime_snapshot = EXCLUDED.playtime_snapshot,
            last_sync_at = NOW(),
            last_error = EXCLUDED.last_error,
            updated_at = NOW()
        """,
        (steam_id64, json.dumps(snapshot), error),
    )


def _fetch_owned_games(api_key: str, steam_id64: str) -> list[dict[str, Any]]:
    resp = requests.get(
        f"{STEAM_API_BASE}/IPlayerService/GetOwnedGames/v1/",
        params={
            "key": api_key,
            "steamid": steam_id64,
            "include_appinfo": 1,
            "include_played_free_games": 1,
            "format": "json",
        },
        timeout=20,
    )
    resp.raise_for_status()
    return (resp.json().get("response") or {}).get("games") or []


def _fetch_recent_games(api_key: str, steam_id64: str) -> list[dict[str, Any]]:
    resp = requests.get(
        f"{STEAM_API_BASE}/IPlayerService/GetRecentlyPlayedGames/v1/",
        params={"key": api_key, "steamid": steam_id64, "count": 50, "format": "json"},
        timeout=15,
    )
    resp.raise_for_status()
    return (resp.json().get("response") or {}).get("games") or []


def _fetch_achievements(api_key: str, steam_id64: str, appid: int) -> tuple[int, int]:
    try:
        resp = requests.get(
            f"{STEAM_API_BASE}/ISteamUserStats/GetPlayerAchievements/v1/",
            params={"key": api_key, "steamid": steam_id64, "appid": appid},
            timeout=10,
        )
        if resp.status_code != 200:
            return 0, 0
        stats = resp.json().get("playerstats") or {}
        achs = stats.get("achievements") or []
        total = len(achs)
        unlocked = sum(1 for a in achs if int(a.get("achieved") or 0) == 1)
        return unlocked, total
    except Exception:  # noqa: BLE001
        return 0, 0


def get_steam_sync_status() -> dict[str, Any]:
    """Retorna status de configuração e última sincronização da Steam."""
    creds = _get_steam_creds()
    state = _load_steam_state()
    return {
        "configured": creds is not None,
        "last_sync_at": state["last_sync_at"].isoformat() if state.get("last_sync_at") else None,
        "last_error": state.get("last_error"),
    }


def sync_steam(full: bool = False, include_unplayed: bool = True) -> dict[str, Any]:
    """Executa sincronização delta (ou completa) da biblioteca e conquistas da Steam."""
    ensure_schema()
    creds = _get_steam_creds()
    if not creds:
        return {
            "status": "error",
            "message": "Steam não configurada (defina STEAM_API_KEY e STEAM_ID64).",
        }

    api_key, steam_id64 = creds
    state = _load_steam_state()
    prev_snapshot: dict[str, int] = dict(state.get("playtime_snapshot") or {})
    new_snapshot: dict[str, int] = dict(prev_snapshot)

    try:
        # A biblioteca completa é a única consulta que diz QUANDO cada jogo foi jogado pela última vez.
        owned = _fetch_owned_games(api_key, steam_id64)
        games_raw = owned if full else _fetch_recent_games(api_key, steam_id64)
        # Guarda o horário por jogo, para a sessão cair no dia certo também na consulta de "recentes".
        # Se esta busca falhar, nada é gravado e as horas entram na próxima sincronização.
        last_played_by_app = {int(g["appid"]): g.get("rtime_last_played") for g in owned if g.get("appid")}
    except Exception as exc:  # noqa: BLE001
        err_msg = f"Falha ao consultar Steam Web API: {exc}"
        logger.warning("Futaba Steam: %s", err_msg)
        _save_steam_state(steam_id64, prev_snapshot, error=err_msg)
        return {"status": "error", "message": err_msg}

    hoje = today_local()
    created = 0
    updated = 0
    skipped_deleted = 0
    logs_recorded = 0

    for item in games_raw:
        appid = item.get("appid")
        name = (item.get("name") or "").strip()
        if not appid or not name:
            continue
        appid_int = int(appid)
        playtime = max(0, int(item.get("playtime_forever") or 0))

        if playtime == 0 and not include_unplayed:
            continue

        # A primeira observação estabelece uma base histórica. Não há evidência
        # de que as horas acumuladas tenham sido jogadas hoje.
        previous = prev_snapshot.get(str(appid_int))
        delta = playtime - int(previous) if previous is not None else 0
        new_snapshot[str(appid_int)] = playtime
        # A Steam informa o FIM da última partida: volta a duração para achar o dia em que ela começou.
        last_played_raw = last_played_by_app.get(appid_int)
        dia_sessao = session_day(last_played_raw, hoje, minutes_before=delta)

        existing = _resolve_game_identity(
            title=name,
            steam_appid=appid_int,
            include_deleted=True,
        )
        # Jogo novo para a Steam: enriquece antes e tenta de novo pelo ID do IGDB, para fundir com o
        # mesmo jogo vindo da Xbox com outro nome (senão o índice único do IGDB recusaria a duplicata).
        meta: dict[str, Any] = {}
        if existing is None and playtime > 0:
            meta = enrich_game_metadata(title=name, steam_appid=appid_int)
            if meta.get("igdb_id"):
                existing = _resolve_game_identity(igdb_id=meta["igdb_id"], include_deleted=True)

        if existing and existing.get("deleted"):
            skipped_deleted += 1
            continue

        ach_unlocked, ach_total = (0, 0)
        if playtime > 0 and (full or delta >= MIN_DELTA_MINUTES or existing is None):
            ach_unlocked, ach_total = _fetch_achievements(api_key, steam_id64, appid_int)

        reached_100 = ach_total > 0 and ach_unlocked >= ach_total

        if existing:
            gid = existing["id"]
            new_plat = existing.get("platform_played") or "steam"
            if new_plat in ("xbox", "pc_gamepass"):
                new_plat = "ambos"
            completed_100 = bool(existing.get("completed_100")) or reached_100
            date_100 = existing.get("date_completed_100") or (dia_sessao if reached_100 else None)

            run_dml(
                """
                UPDATE games SET
                    steam_appid = COALESCE(steam_appid, %s),
                    steam_minutes = GREATEST(steam_minutes, %s),
                    platform_played = %s,
                    achievements_unlocked = GREATEST(achievements_unlocked, %s),
                    achievements_total = GREATEST(achievements_total, %s),
                    completed_100 = %s,
                    date_completed_100 = %s,
                    last_played_date = CASE WHEN %s >= %s THEN GREATEST(COALESCE(last_played_date, %s), %s) ELSE last_played_date END,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (
                    appid_int,
                    playtime,
                    new_plat,
                    ach_unlocked,
                    ach_total,
                    completed_100,
                    date_100,
                    delta,
                    MIN_DELTA_MINUTES,
                    dia_sessao,
                    dia_sessao,
                    gid,
                ),
            )
            updated += 1
        else:
            gid = str(uuid.uuid4())
            # Só entra como "jogando" o que foi jogado nos últimos 14 dias. A consulta de deltas
            # (``not full``) só devolve jogos recentes, então ali a data pode faltar e ainda vale.
            status_inicial = initial_import_status(
                playtime > 0,
                last_played_date(last_played_raw),
                hoje,
                assume_recent=not full,
            )
            run_dml(
                """
                INSERT INTO games (
                    id, igdb_id, steam_appid, title, normalizado,
                    release_year, developers, publishers, genres,
                    cover_url, backdrop_url, overview,
                    hltb_main_hours, status, completed_100, date_completed_100,
                    platform_played, steam_minutes,
                    achievements_unlocked, achievements_total,
                    date_started, last_played_date, source
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s,
                    'steam', %s,
                    %s, %s,
                    %s, %s, 'steam_sync'
                )
                """,
                (
                    gid,
                    meta.get("igdb_id"),
                    appid_int,
                    meta.get("title") or name,
                    _norm(meta.get("title") or name),
                    meta.get("release_year"),
                    meta.get("developers") or [],
                    meta.get("publishers") or [],
                    meta.get("genres") or [],
                    meta.get("cover_url"),
                    meta.get("backdrop_url"),
                    meta.get("overview"),
                    meta.get("hltb_main_hours"),
                    status_inicial,
                    reached_100,
                    hoje if reached_100 else None,
                    playtime,
                    ach_unlocked,
                    ach_total,
                    hoje if playtime > 0 else None,
                    dia_sessao if playtime > 0 else None,
                ),
            )
            created += 1

        if delta >= MIN_DELTA_MINUTES:
            run_dml(
                """
                INSERT INTO play_logs (
                    id, game_id, game_title, played_date, duration_minutes,
                    platform, cycle, is_replay, source
                ) VALUES (%s, %s, %s, %s, %s, 'steam', 1, FALSE, 'steam_sync')
                ON CONFLICT (game_id, played_date, source)
                WHERE source IN ('steam_sync', 'xbox_sync') AND deleted = FALSE
                DO UPDATE SET duration_minutes = play_logs.duration_minutes + EXCLUDED.duration_minutes
                """,
                (str(uuid.uuid4()), gid, name, dia_sessao, delta),
            )
            logs_recorded += 1

    _save_steam_state(steam_id64, new_snapshot, error=None)
    return {
        "status": "ok",
        "source": "steam",
        "full": full,
        "created": created,
        "updated": updated,
        "skipped_deleted": skipped_deleted,
        "logs_recorded": logs_recorded,
    }
