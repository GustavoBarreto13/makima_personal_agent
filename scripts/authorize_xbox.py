#!/usr/bin/env python3
"""Bootstrap one-time de autenticação OAuth2 da Xbox Network para a Futaba.

Persiste os tokens exclusivamente na tabela ``xbox_sync_state`` do PostgreSQL
(nunca em ``.env``).

Uso:
    python scripts/authorize_xbox.py
"""

from __future__ import annotations

import os
import sys
import urllib.parse

import requests

from agents.futaba.xbox_auth import MS_TOKEN_URL, XboxAuth

MS_AUTH_URL = "https://login.live.com/oauth20_authorize.srf"
DEFAULT_REDIRECT = "https://login.live.com/oauth20_desktop.srf"


def main() -> int:
    client_id = (os.getenv("XBOX_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("XBOX_CLIENT_SECRET") or "").strip()
    redirect_uri = (os.getenv("XBOX_REDIRECT_URI") or DEFAULT_REDIRECT).strip()

    if not client_id:
        print("Erro: defina XBOX_CLIENT_ID no ambiente antes de rodar este script.")
        return 1

    params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": "Xboxlive.signin Xboxlive.offline_access",
        }
    )
    print("\n1. Abra esta URL no navegador e faça login na sua conta Microsoft:\n")
    print(f"   {MS_AUTH_URL}?{params}\n")
    code_or_url = input("2. Cole aqui a URL final (ou apenas o parâmetro 'code'): ").strip()
    if not code_or_url:
        print("Cancelado.")
        return 1

    if "code=" in code_or_url:
        parsed = urllib.parse.urlparse(code_or_url)
        qs = urllib.parse.parse_qs(parsed.query)
        code = (qs.get("code") or [""])[0]
    else:
        code = code_or_url

    if not code:
        print("Erro: parâmetro 'code' não encontrado.")
        return 1

    data = {
        "client_id": client_id,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "scope": "Xboxlive.signin Xboxlive.offline_access",
    }
    if client_secret:
        data["client_secret"] = client_secret

    resp = requests.post(MS_TOKEN_URL, data=data, timeout=15)
    resp.raise_for_status()
    ms = resp.json()

    auth = XboxAuth()
    uhs, xsts_token, xuid, gamertag, expires_at = auth.exchange_ms_to_xsts(ms["access_token"])
    auth.save_tokens(
        access_token=ms["access_token"],
        refresh_token=ms["refresh_token"],
        uhs=uhs,
        xsts_token=xsts_token,
        xuid=xuid,
        gamertag=gamertag,
        expires_at=expires_at,
    )
    print(f"\nXbox Network conectada com sucesso! Gamertag: {gamertag or xuid}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
