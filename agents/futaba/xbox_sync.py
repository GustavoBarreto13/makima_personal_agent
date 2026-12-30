"""Sincronização automática e manual com a Xbox Network (spec 083 — Fatia 2).

Regras principais:
- Consulta TitleHub filtrando estritamente ``type == 'Game'`` (ignora apps como Netflix/YouTube/Edge).
- Consulta ``UserStats`` (``MinutesPlayed``) com fallback seguro para jogos de Xbox 360 sem minutos.
- Sincroniza conquistas e Gamerscore; ativa ``completed_100`` ao atingir 100% sem alterar ``status='continuo'``.
- Fusão multi-loja via ``_resolve_game_identity``; nunca ressuscita jogos com ``deleted = TRUE``.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import requests

from agents.db import run_dml, run_select
from agents.futaba.metadata import enrich_game_metadata
from agents.futaba.models_pure import _norm, initial_import_status, last_played_date, session_day, today_local
from agents.futaba.schema import ensure_schema
from agents.futaba.tools import _resolve_game_identity
from agents.futaba.xbox_auth import XboxAuth

logger = logging.getLogger(__name__)

TITLEHUB_URL = "https://titlehub.xboxlive.com/users/xuid({xuid})/titles/titlehistory/decoration/achievement,detail,scid"
USERSTATS_URL = "https://userstats.xboxlive.com/batch"
MIN_DELTA_MINUTES = 5


def get_xbox_sync_status() -> dict[str, Any]:
    """Retorna status de autorização e última sincronização da Xbox Network."""
    ensure_schema()
    rows = run_select("SELECT * FROM xbox_sync_state WHERE id = 1")
    state = rows[0] if rows else {}
    return {
        "authorized": bool(state.get("refresh_token")),
        "gamertag": state.get("gamertag"),
        "last_sync_at": state["last_sync_at"].isoformat() if state.get("last_sync_at") else None,
        "last_error": state.get("last_error"),
    }


def _fetch_title_history(headers: dict[str, str], xuid: str) -> list[dict[str, Any]]:
    h = {**headers, "x-xbl-contract-version": "2"}
    resp = requests.get(TITLEHUB_URL.format(xuid=xuid), headers=h, timeout=20)
    resp.raise_for_status()
    return resp.json().get("titles") or []


def _fetch_minutes_played(headers: dict[str, str], xuid: str, scids: list[str]) -> dict[str, int]:
    """Busca ``MinutesPlayed`` em lote na API ``UserStats``; retorna ``{scid: minutes}``."""
    clean_scids = [s for s in scids if s]
    if not clean_scids:
        return {}
    h = {**headers, "x-xbl-contract-version": "2"}
    body = {
        "arrangebyfield": "xuid",
        "xuids": [xuid],
        "stats": [{"name": "MinutesPlayed", "scid": s} for s in clean_scids[:100]],
    }
    try:
        resp = requests.post(USERSTATS_URL, json=body, headers=h, timeout=20)
        if resp.status_code != 200:
            return {}
        data = resp.json()
        result: dict[str, int] = {}
        for stat_list in data.get("statlistscollection") or []:
            for stat in stat_list.get("stats") or []:
                scid = stat.get("scid")
                val = stat.get("value")
                if scid and val is not None:
                    try:
                        result[str(scid)] = max(0, int(float(val)))
                    except (ValueError, TypeError):
                        pass
        return result
    except Exception as exc:  # noqa: BLE001
        logger.debug("Futaba Xbox: falha best-effort em UserStats: %s", exc)
        return {}


def _detect_xbox_platform(title: dict[str, Any]) -> tuple[str, bool]:
    """Infere ``(platform_played, via_gamepass)`` a partir dos metadados do TitleHub."""
    devices = [str(d).lower() for d in (title.get("devices") or [])]
    detail = title.get("detail") or {}
    via_gp = bool(detail.get("isGamePass") or title.get("isGamePass"))
    is_pc = any(d in ("pc", "win32") for d in devices)
    is_console = any("xbox" in d for d in devices)
    if is_pc and not is_console and via_gp:
        return "pc_gamepass", True
    if is_pc and not is_console:
        return "pc", via_gp
    return "xbox", via_gp


def sync_xbox(full: bool = False) -> dict[str, Any]:
    """Executa sincronização da Xbox Network (console + PC Game Pass)."""
    ensure_schema()
    auth = XboxAuth()
    if not auth.is_authorized:
        return {
            "status": "error",
            "message": "Xbox Network não autorizada. Execute scripts/authorize_xbox.py para conectar.",
        }

    try:
        headers = auth.get_xsts_header()
        xuid = auth.xuid or ""
        titles = _fetch_title_history(headers, xuid)
    except Exception as exc:  # noqa: BLE001
        err_msg = f"Falha ao consultar Xbox Live: {exc}"
        logger.warning("Futaba Xbox: %s", err_msg)
        run_dml(
            "UPDATE xbox_sync_state SET last_error = %s, updated_at = NOW() WHERE id = 1",
            (err_msg,),
        )
        return {"status": "error", "message": err_msg}

    # Filtra estritamente type == 'Game' (ignora apps de mídia)
    game_titles = [t for t in titles if (t.get("type") or "").strip() == "Game"]
    scids = [str(t.get("serviceConfigId")) for t in game_titles if t.get("serviceConfigId")]
    minutes_by_scid = _fetch_minutes_played(headers, xuid, scids)

    hoje = today_local()
    created = 0
    updated = 0
    skipped_apps = len(titles) - len(game_titles)
    skipped_deleted = 0
    logs_recorded = 0

    for item in game_titles:
        title_id = str(item.get("titleId") or "").strip()
        name = (item.get("name") or "").strip()
        if not title_id or not name:
            continue

        scid = str(item.get("serviceConfigId") or "").strip() or None
        xbox_min = minutes_by_scid.get(scid, 0) if scid else 0

        ach = item.get("achievement") or {}
        ach_unlocked = int(ach.get("currentAchievements") or 0)
        ach_total = int(ach.get("totalAchievements") or 0)
        gs_unlocked = int(ach.get("currentGamerscore") or 0)
        gs_total = int(ach.get("totalGamerscore") or 0)
        progress_pct = float(ach.get("progressPercentage") or 0)
        reached_100 = (progress_pct >= 100.0) or (ach_total > 0 and ach_unlocked >= ach_total)

        plat, via_gp = _detect_xbox_platform(item)

        # A Xbox informa o COMEÇO da última partida: esse é o dia da sessão, mesmo que a
        # sincronização só rode de madrugada, já no dia seguinte.
        last_played_raw = (item.get("titleHistory") or {}).get("lastTimePlayed")
        dia_sessao = session_day(last_played_raw, hoje)

        existing = _resolve_game_identity(
            title=name,
            xbox_title_id=title_id,
            include_deleted=True,
        )
        # Jogo novo para a Xbox: enriquece antes e tenta de novo pelo ID do IGDB. Sem isso, o mesmo
        # jogo vindo da Steam com outro nome ("Game" × "Game: Edition") seria criado em duplicata
        # e o banco recusaria (índice único do IGDB).
        meta: dict[str, Any] = {}
        if existing is None and full:
            meta = enrich_game_metadata(title=name)
            if meta.get("igdb_id"):
                existing = _resolve_game_identity(igdb_id=meta["igdb_id"], include_deleted=True)

        if existing and existing.get("deleted"):
            skipped_deleted += 1
            continue

        if existing:
            gid = existing["id"]
            prev_xbox_min = int(existing.get("xbox_minutes") or 0)
            # Um jogo ligado pela primeira vez pode já ter horas históricas.
            # Só compara horas do MESMO título Xbox. Dois títulos diferentes fundidos no mesmo jogo
            # (ex.: edição Xbox One e edição PC) têm contadores separados; a diferença entre eles
            # não é "jogou hoje" e gerava sessões de centenas de horas.
            delta = xbox_min - prev_xbox_min if str(existing.get("xbox_title_id") or "") == title_id else 0
            new_plat = existing.get("platform_played") or plat
            if new_plat == "steam":
                new_plat = "ambos"

            completed_100 = bool(existing.get("completed_100")) or reached_100
            date_100 = existing.get("date_completed_100") or (dia_sessao if reached_100 else None)

            run_dml(
                """
                UPDATE games SET
                    xbox_title_id = COALESCE(xbox_title_id, %s),
                    xbox_scid = COALESCE(xbox_scid, %s),
                    xbox_minutes = GREATEST(xbox_minutes, %s),
                    platform_played = %s,
                    via_gamepass = (via_gamepass OR %s),
                    achievements_unlocked = GREATEST(achievements_unlocked, %s),
                    achievements_total = GREATEST(achievements_total, %s),
                    gamerscore_unlocked = GREATEST(gamerscore_unlocked, %s),
                    gamerscore_total = GREATEST(gamerscore_total, %s),
                    completed_100 = %s,
                    date_completed_100 = %s,
                    last_played_date = GREATEST(last_played_date, %s::date),
                    updated_at = NOW()
                WHERE id = %s
                """,
                (
                    title_id,
                    scid,
                    xbox_min,
                    new_plat,
                    via_gp,
                    ach_unlocked,
                    ach_total,
                    gs_unlocked,
                    gs_total,
                    completed_100,
                    date_100,
                    # Sem sessão nova vai vazio, e o banco mantém a data que já existe.
                    dia_sessao if delta >= MIN_DELTA_MINUTES else None,
                    gid,
                ),
            )
            updated += 1
        else:
            gid = str(uuid.uuid4())
            delta = 0
            # O TitleHub traz a última jogada em ``titleHistory.lastTimePlayed``. Sem essa data
            # (ou fora de 14 dias) o jogo entra em "biblioteca", para não encher a tela "Jogando".
            status_inicial = initial_import_status(
                xbox_min > 0 or ach_unlocked > 0,
                last_played_date(last_played_raw),
                hoje,
            )
            run_dml(
                """
                INSERT INTO games (
                    id, igdb_id, xbox_title_id, xbox_scid, title, normalizado,
                    release_year, developers, publishers, genres,
                    cover_url, backdrop_url, overview, hltb_main_hours,
                    status, completed_100, date_completed_100,
                    platform_played, via_gamepass, xbox_minutes,
                    achievements_unlocked, achievements_total,
                    gamerscore_unlocked, gamerscore_total,
                    date_started, last_played_date, source
                ) VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s,
                    %s, %s,
                    %s, %s,
                    %s, %s, 'xbox_sync'
                )
                """,
                (
                    gid,
                    meta.get("igdb_id"),
                    title_id,
                    scid,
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
                    plat,
                    via_gp,
                    xbox_min,
                    ach_unlocked,
                    ach_total,
                    gs_unlocked,
                    gs_total,
                    hoje if xbox_min > 0 else None,
                    dia_sessao if xbox_min > 0 else None,
                ),
            )
            created += 1

        if delta >= MIN_DELTA_MINUTES:
            run_dml(
                """
                INSERT INTO play_logs (
                    id, game_id, game_title, played_date, duration_minutes,
                    platform, cycle, is_replay, source
                ) VALUES (%s, %s, %s, %s, %s, %s, 1, FALSE, 'xbox_sync')
                ON CONFLICT (game_id, played_date, source)
                WHERE source IN ('steam_sync', 'xbox_sync') AND deleted = FALSE
                DO UPDATE SET duration_minutes = play_logs.duration_minutes + EXCLUDED.duration_minutes
                """,
                (str(uuid.uuid4()), gid, name, dia_sessao, delta, plat),
            )
            logs_recorded += 1

    run_dml(
        "UPDATE xbox_sync_state SET last_sync_at = NOW(), last_error = NULL, updated_at = NOW() WHERE id = 1"
    )
    return {
        "status": "ok",
        "source": "xbox",
        "full": full,
        "created": created,
        "updated": updated,
        "skipped_apps": skipped_apps,
        "skipped_deleted": skipped_deleted,
        "logs_recorded": logs_recorded,
    }
