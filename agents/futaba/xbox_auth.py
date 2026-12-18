"""Autenticação OAuth2 Microsoft + troca XBL/XSTS da Futaba (spec 083 — Fatia 2).

Tokens OAuth vivem **exclusivamente** na tabela singleton ``xbox_sync_state`` no PostgreSQL
(nunca em ``.env``), seguindo o molde consolidado de ``agents/marin/mal_auth.py``.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from agents.db import run_dml, run_select
from agents.futaba.schema import ensure_schema

logger = logging.getLogger(__name__)

MS_TOKEN_URL = "https://login.live.com/oauth20_token.srf"
XBL_AUTH_URL = "https://user.auth.xboxlive.com/user/authenticate"
XSTS_AUTH_URL = "https://xsts.auth.xboxlive.com/xsts/authorize"
EXPIRY_BUFFER_SECONDS = 300


class XboxAuth:
    """Gerencia tokens OAuth2 Microsoft + XBL/XSTS persistidos em ``xbox_sync_state``."""

    def __init__(self) -> None:
        ensure_schema()
        self._state: dict[str, Any] = self._load_state()

    def _load_state(self) -> dict[str, Any]:
        rows = run_select("SELECT * FROM xbox_sync_state WHERE id = 1")
        if rows:
            return dict(rows[0])
        run_dml("INSERT INTO xbox_sync_state (id) VALUES (1) ON CONFLICT (id) DO NOTHING")
        return {"id": 1}

    @property
    def is_authorized(self) -> bool:
        return bool(self._state.get("refresh_token"))

    @property
    def xuid(self) -> str | None:
        return self._state.get("xuid")

    @property
    def gamertag(self) -> str | None:
        return self._state.get("gamertag")

    def _is_expired(self) -> bool:
        exp = self._state.get("expires_at")
        if not exp or not self._state.get("xsts_token") or not self._state.get("uhs"):
            return True
        if isinstance(exp, str):
            exp = datetime.fromisoformat(exp)
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) >= (exp - timedelta(seconds=EXPIRY_BUFFER_SECONDS))

    def save_tokens(
        self,
        access_token: str,
        refresh_token: str,
        uhs: str,
        xsts_token: str,
        xuid: str,
        gamertag: str | None,
        expires_at: datetime,
    ) -> None:
        run_dml(
            """
            INSERT INTO xbox_sync_state (
                id, xuid, gamertag, access_token, refresh_token,
                uhs, xsts_token, expires_at, last_error, updated_at
            ) VALUES (1, %s, %s, %s, %s, %s, %s, %s, NULL, NOW())
            ON CONFLICT (id) DO UPDATE SET
                xuid = EXCLUDED.xuid,
                gamertag = COALESCE(EXCLUDED.gamertag, xbox_sync_state.gamertag),
                access_token = EXCLUDED.access_token,
                refresh_token = EXCLUDED.refresh_token,
                uhs = EXCLUDED.uhs,
                xsts_token = EXCLUDED.xsts_token,
                expires_at = EXCLUDED.expires_at,
                last_error = NULL,
                updated_at = NOW()
            """,
            (xuid, gamertag, access_token, refresh_token, uhs, xsts_token, expires_at),
        )
        self._state = self._load_state()

    def exchange_ms_to_xsts(self, ms_access_token: str) -> tuple[str, str, str, str | None, datetime]:
        """Troca access_token Microsoft por ``(uhs, xsts_token, xuid, gamertag, expires_at)``."""
        xbl_resp = requests.post(
            XBL_AUTH_URL,
            json={
                "RelyingParty": "http://auth.xboxlive.com",
                "TokenType": "JWT",
                "Properties": {
                    "AuthMethod": "RPS",
                    "SiteName": "user.auth.xboxlive.com",
                    "RpsTicket": f"d={ms_access_token}",
                },
            },
            headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
            timeout=15,
        )
        xbl_resp.raise_for_status()
        xbl_data = xbl_resp.json()
        xbl_token = xbl_data["Token"]
        uhs = xbl_data["DisplayClaims"]["xui"][0]["uhs"]

        xsts_resp = requests.post(
            XSTS_AUTH_URL,
            json={
                "RelyingParty": "http://xboxlive.com",
                "TokenType": "JWT",
                "Properties": {
                    "SandboxId": "RETAIL",
                    "UserTokens": [xbl_token],
                },
            },
            headers={"Accept": "application/json", "x-xbl-contract-version": "1"},
            timeout=15,
        )
        xsts_resp.raise_for_status()
        xsts_data = xsts_resp.json()
        xsts_token = xsts_data["Token"]
        claim = xsts_data["DisplayClaims"]["xui"][0]
        xuid = str(claim.get("xid") or "")
        gamertag = claim.get("gtg")
        not_after = xsts_data.get("NotAfter")
        if not_after:
            expires_at = datetime.fromisoformat(not_after.replace("Z", "+00:00"))
        else:
            expires_at = datetime.now(timezone.utc) + timedelta(hours=12)
        return uhs, xsts_token, xuid, gamertag, expires_at

    def refresh(self) -> None:
        """Renova o token Microsoft usando ``refresh_token`` e atualiza XBL/XSTS no banco."""
        refresh_token = self._state.get("refresh_token")
        if not refresh_token:
            raise RuntimeError(
                "Xbox Network não autorizada. Execute scripts/authorize_xbox.py primeiro."
            )
        client_id = (os.getenv("XBOX_CLIENT_ID") or "").strip()
        client_secret = (os.getenv("XBOX_CLIENT_SECRET") or "").strip()
        if not client_id:
            raise RuntimeError("XBOX_CLIENT_ID não configurado.")

        data: dict[str, str] = {
            "client_id": client_id,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "scope": "Xboxlive.signin Xboxlive.offline_access",
        }
        if client_secret:
            data["client_secret"] = client_secret

        resp = requests.post(MS_TOKEN_URL, data=data, timeout=15)
        resp.raise_for_status()
        ms = resp.json()
        new_access = ms["access_token"]
        new_refresh = ms.get("refresh_token") or refresh_token

        uhs, xsts_token, xuid, gamertag, expires_at = self.exchange_ms_to_xsts(new_access)
        self.save_tokens(new_access, new_refresh, uhs, xsts_token, xuid, gamertag, expires_at)

    def get_xsts_header(self) -> dict[str, str]:
        """Retorna header ``Authorization: XBL3.0 x=<uhs>;<xsts_token>`` válido."""
        if self._is_expired():
            self.refresh()
        return {
            "Authorization": f"XBL3.0 x={self._state['uhs']};{self._state['xsts_token']}",
            "Accept": "application/json",
            "Accept-Language": "pt-BR",
        }
