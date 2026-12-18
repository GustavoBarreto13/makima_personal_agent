"""Cliente de metadados da Futaba: IGDB v4 (Twitch OAuth), com o tempo para zerar (``game_time_to_beats``).

- Credenciais IGDB vêm exclusivamente de ``TWITCH_CLIENT_ID`` e ``TWITCH_CLIENT_SECRET``.
- Token OAuth ``client_credentials`` fica cacheado em memória com renovação automática.
- O tempo para zerar também vem do IGDB e nunca lança exceção que bloqueie o catálogo.
"""

from __future__ import annotations

import difflib
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any

import requests

from agents.futaba.models_pure import _norm

logger = logging.getLogger(__name__)

TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
IGDB_BASE_URL = "https://api.igdb.com/v4"


# Marcas e sufixos que as lojas (Steam/Xbox) colocam no nome e que o IGDB não conhece.
_MARKS = re.compile(r"[®™©℠]")
_STORE_SUFFIX = re.compile(
    r"\s*(\((?:xbox|windows|pc|win)[^)]*\)|\s-\s(?:pc edition|beta[\w\s]*|multiplayer)|\bpara\s+xbox[\w\s]*|-\s*windows\s+edition|\bwindows\s+edition)\s*$",
    re.IGNORECASE,
)


def clean_store_title(title: str | None) -> str:
    """Tira ®, ™ e etiquetas de plataforma do nome vindo da loja, para o IGDB achar o jogo.

    Example:
        >>> clean_store_title("Mafia: Definitive Edition (Windows PC)")
        'Mafia: Definitive Edition'
        >>> clean_store_title("LEGO® Batman™ 2")
        'LEGO Batman 2'
    """
    # aspas curvas viram retas ("Assassin’s" não casa com "Assassin's"); "EA SPORTS FIFA 23" é só "FIFA 23" no IGDB.
    text = _MARKS.sub("", (title or "").replace("’", "'"))
    text = re.sub(r"^EA SPORTS\s+", "", text, flags=re.IGNORECASE)
    # repete: "X (XBOX Series X|S)" e "X para Xbox One" podem vir empilhados.
    for _ in range(2):
        text = _STORE_SUFFIX.sub("", text)
    return re.sub(r"\s+", " ", text).strip()


def _similar(a: str | None, b: str | None) -> float:
    """Semelhança de 0 a 1 entre dois títulos já normalizados (evita aceitar um resultado qualquer)."""
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


_TOKEN_LOCK = threading.Lock()
_CACHED_TOKEN: str | None = None
_TOKEN_EXPIRES_AT: float = 0.0

_IGDB_FIELDS = (
    "id,name,first_release_date,summary,"
    "cover.image_id,artworks.image_id,screenshots.image_id,"
    "genres.name,platforms.name,game_modes.name,"
    "involved_companies.developer,involved_companies.publisher,involved_companies.company.name,"
    "franchises.name,collection.name"
)


def reset_token_cache() -> None:
    """Limpa o cache de token Twitch em memória (usado em testes)."""
    global _CACHED_TOKEN, _TOKEN_EXPIRES_AT
    with _TOKEN_LOCK:
        _CACHED_TOKEN = None
        _TOKEN_EXPIRES_AT = 0.0


def _get_twitch_token() -> tuple[str, str] | None:
    """Obtém ``(client_id, access_token)`` para IGDB via Twitch OAuth ``client_credentials``."""
    global _CACHED_TOKEN, _TOKEN_EXPIRES_AT
    client_id = (os.getenv("TWITCH_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("TWITCH_CLIENT_SECRET") or "").strip()
    if not client_id or not client_secret:
        return None

    now = time.monotonic()
    with _TOKEN_LOCK:
        if _CACHED_TOKEN and now < _TOKEN_EXPIRES_AT - 60:
            return client_id, _CACHED_TOKEN

        try:
            resp = requests.post(
                TWITCH_TOKEN_URL,
                params={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "grant_type": "client_credentials",
                },
                timeout=10,
            )
            resp.raise_for_status()
            data = resp.json()
            token = data.get("access_token")
            expires_in = int(data.get("expires_in") or 3600)
            if not token:
                return None
            _CACHED_TOKEN = str(token)
            _TOKEN_EXPIRES_AT = time.monotonic() + expires_in
            return client_id, _CACHED_TOKEN
        except Exception as exc:  # noqa: BLE001
            logger.warning("Futaba IGDB: falha ao obter token Twitch: %s", exc)
            return None


def _igdb_post(endpoint: str, body: str, retries: int = 2) -> list[dict[str, Any]]:
    """Executa POST na API IGDB v4 com retry exponencial e fallback gracioso."""
    auth = _get_twitch_token()
    if not auth:
        return []
    client_id, token = auth
    url = f"{IGDB_BASE_URL}/{endpoint.lstrip('/')}"
    headers = {
        "Client-ID": client_id,
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    for attempt in range(retries + 1):
        try:
            resp = requests.post(url, data=body.encode("utf-8"), headers=headers, timeout=10)
            if resp.status_code == 401 and attempt == 0:
                reset_token_cache()
                auth = _get_twitch_token()
                if not auth:
                    return []
                headers["Authorization"] = f"Bearer {auth[1]}"
                continue
            if resp.status_code == 429 and attempt < retries:
                time.sleep(0.5 * (2**attempt))
                continue
            resp.raise_for_status()
            payload = resp.json()
            return payload if isinstance(payload, list) else []
        except Exception as exc:  # noqa: BLE001
            if attempt < retries:
                time.sleep(0.3 * (2**attempt))
                continue
            logger.warning("Futaba IGDB: falha em %s: %s", endpoint, exc)
            return []
    return []


def _igdb_image_url(image_id: str | None, size: str) -> str | None:
    if not image_id:
        return None
    return f"https://images.igdb.com/igdb/image/upload/t_{size}/{image_id}.jpg"


def parse_igdb_game(raw: dict[str, Any]) -> dict[str, Any]:
    """Normaliza um registro retornado pela IGDB v4 para o formato interno da Futaba."""
    release_date: str | None = None
    release_year: int | None = None
    ts = raw.get("first_release_date")
    if isinstance(ts, (int, float)):
        dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        release_date = dt.strftime("%Y-%m-%d")
        release_year = dt.year

    cover_id = (raw.get("cover") or {}).get("image_id") if isinstance(raw.get("cover"), dict) else None
    artworks = raw.get("artworks") or []
    screenshots = raw.get("screenshots") or []
    backdrop_id = None
    if artworks and isinstance(artworks[0], dict):
        backdrop_id = artworks[0].get("image_id")
    elif screenshots and isinstance(screenshots[0], dict):
        backdrop_id = screenshots[0].get("image_id")

    developers: list[str] = []
    publishers: list[str] = []
    for inv in raw.get("involved_companies") or []:
        if not isinstance(inv, dict):
            continue
        comp = (inv.get("company") or {}).get("name") if isinstance(inv.get("company"), dict) else None
        if not comp:
            continue
        if inv.get("developer") and comp not in developers:
            developers.append(comp)
        if inv.get("publisher") and comp not in publishers:
            publishers.append(comp)

    franchise = None
    franchises = raw.get("franchises") or []
    if franchises and isinstance(franchises[0], dict):
        franchise = franchises[0].get("name")
    elif isinstance(raw.get("collection"), dict):
        franchise = raw["collection"].get("name")

    genres = [g["name"] for g in (raw.get("genres") or []) if isinstance(g, dict) and g.get("name")]
    platforms = [p["name"] for p in (raw.get("platforms") or []) if isinstance(p, dict) and p.get("name")]
    modes = [m["name"] for m in (raw.get("game_modes") or []) if isinstance(m, dict) and m.get("name")]

    return {
        "igdb_id": int(raw["id"]) if raw.get("id") is not None else None,
        "title": raw.get("name") or "",
        "release_date": release_date,
        "release_year": release_year,
        "developers": developers,
        "publishers": publishers,
        "franchise": franchise,
        "genres": genres,
        "platforms_available": platforms,
        "game_modes": modes,
        "cover_url": _igdb_image_url(cover_id, "cover_big"),
        "backdrop_url": _igdb_image_url(backdrop_id, "1080p"),
        "overview": raw.get("summary") or None,
    }


def _escape_igdb_str(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def search_igdb(query: str, limit: int = 8) -> list[dict[str, Any]]:
    """Busca jogos na IGDB v4 por texto."""
    q = (query or "").strip()
    if not q:
        return []
    lim = max(1, min(int(limit), 25))
    body = f'search "{_escape_igdb_str(q)}"; fields {_IGDB_FIELDS}; limit {lim};'
    rows = _igdb_post("games", body)
    return [parse_igdb_game(r) for r in rows]


def fetch_igdb_by_id(igdb_id: int) -> dict[str, Any] | None:
    """Busca um jogo específico na IGDB v4 pelo ``igdb_id``."""
    body = f"fields {_IGDB_FIELDS}; where id = {int(igdb_id)}; limit 1;"
    rows = _igdb_post("games", body)
    return parse_igdb_game(rows[0]) if rows else None


def fetch_igdb_by_steam_appid(steam_appid: int) -> dict[str, Any] | None:
    """Resolve um jogo na IGDB a partir do ``steam_appid`` via ``external_games`` (category=1)."""
    ext_body = f'fields game; where category = 1 & uid = "{int(steam_appid)}"; limit 1;'
    ext_rows = _igdb_post("external_games", ext_body)
    if not ext_rows:
        return None
    game_id = ext_rows[0].get("game")
    if not game_id:
        return None
    return fetch_igdb_by_id(int(game_id))


def _seconds_to_hours(value: Any) -> float | None:
    """Converte segundos em horas com 1 casa; vazio, zero, lixo ou tempo absurdo viram ``None``.

    O teto de 5000 h protege a coluna (NUMERIC(6,1)): o IGDB tem registros de jogos "infinitos"
    com milhares de horas enviados por usuários, que só estragariam as estatísticas.

    Example:
        >>> _seconds_to_hours(3600), _seconds_to_hours(0), _seconds_to_hours(10**9)
        (1.0, None, None)
    """
    try:
        hours = float(value) / 3600.0 if value else 0.0
    except (TypeError, ValueError):
        return None
    return round(hours, 1) if 0 < hours <= 5000 else None


def fetch_time_to_beat(igdb_id: int | None) -> dict[str, Any] | None:
    """Busca o tempo de jogo no próprio IGDB (``game_time_to_beats``), em horas.

    Substitui o HowLongToBeat, que passou a exigir um desafio de JavaScript anti-robô. As colunas
    continuam com os nomes ``hltb_*`` por compatibilidade: ``hltb_main_hours`` = só a história
    (``hastily``), ``hltb_extra_hours`` = jogada normal (``normally``) e ``hltb_completionist_hours``
    = completar tudo (``completely``). Nunca lança exceção: sem dado, devolve ``None``.

    Example:
        >>> fetch_time_to_beat(None) is None
        True
    """
    if not igdb_id:
        return None
    rows = _igdb_post("game_time_to_beats", f"fields hastily,normally,completely,count; where game_id = {int(igdb_id)}; limit 1;")
    if not rows:
        return None
    row = rows[0]
    result = {
        "hltb_main_hours": _seconds_to_hours(row.get("hastily")),
        "hltb_extra_hours": _seconds_to_hours(row.get("normally")),
        "hltb_completionist_hours": _seconds_to_hours(row.get("completely")),
    }
    return result if any(v is not None for v in result.values()) else None


def enrich_game_metadata(
    title: str | None = None,
    igdb_id: int | None = None,
    steam_appid: int | None = None,
) -> dict[str, Any]:
    """Combina IGDB + HLTB em best-effort sem jamais falhar."""
    meta: dict[str, Any] = {}
    igdb_data: dict[str, Any] | None = None

    if igdb_id is not None:
        igdb_data = fetch_igdb_by_id(igdb_id)
    elif steam_appid is not None:
        igdb_data = fetch_igdb_by_steam_appid(steam_appid)

    if igdb_data is None and title:
        # Tenta o nome limpo primeiro (sem ®/™/plataforma) e, se nada servir, o original.
        for consulta in dict.fromkeys([clean_store_title(title), title]):
            if not consulta:
                continue
            results = search_igdb(consulta, limit=5)
            alvo = _norm(consulta)
            exato = next((r for r in results if _norm(r.get("title")) == alvo), None)
            # Sem título idêntico, só aceita um bem parecido: o 1º resultado "qualquer" já trouxe jogo errado.
            parecido = max(results, key=lambda r: _similar(r.get("title"), consulta), default=None)
            if exato or (parecido and _similar(parecido.get("title"), consulta) >= 0.85):
                igdb_data = exato or parecido
                break

    if igdb_data:
        meta.update(igdb_data)

    # Tempo para zerar vem do IGDB, pelo id do jogo (o HowLongToBeat saiu do ar para robôs).
    tempo = fetch_time_to_beat(meta.get("igdb_id"))
    if tempo:
        meta.update({k: v for k, v in tempo.items() if v is not None})

    return meta
