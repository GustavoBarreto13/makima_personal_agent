"""Testes do login do Makima Desktop (webapp/backend/desktop_auth.py + rotas /auth/desktop/*).

Sem banco e sem rede: o Google e as funções `_db_*` são simulados em memória.

Execute com:
    pytest tests/test_auth_desktop.py -v
"""

from unittest.mock import AsyncMock, patch
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient

from tests.test_auth_mobile import EMAIL, client, db, login  # noqa: F401 — reaproveita as fixtures
from webapp.backend import desktop_auth
from webapp.backend.routers import auth as auth_router

VERIFIER = "v" * 43
STATE = "s" * 32
START = {"challenge": desktop_auth.challenge_for(VERIFIER), "state": STATE, "port": 50123, "device_name": "PC"}


@pytest.fixture
def codes():
    """Tabela de códigos em memória, com a mesma regra do banco: cada código sai uma vez só."""
    rows: dict[str, dict] = {}

    def insert(code_hash, challenge, email, name, device_name):
        rows[code_hash] = {"challenge": challenge, "email": email, "name": name, "device_name": device_name}

    with patch.object(desktop_auth, "_db_insert_code", insert), \
         patch.object(desktop_auth, "_db_take_code", lambda h: rows.pop(h, None)):
        yield rows


@pytest.fixture
def google():
    """Google simulado: redireciona e confirma `EMAIL` (o teste pode trocar a resposta)."""
    g = auth_router.oauth.google
    answer = AsyncMock(return_value={"userinfo": {"email": EMAIL, "name": "Dono"}})
    with patch.object(g, "authorize_redirect", AsyncMock(side_effect=lambda *_: RedirectResponse("https://google/"))), \
         patch.object(g, "authorize_access_token", answer):
        yield answer


def browser_login(client: TestClient) -> dict:
    """Passa pelo navegador e devolve o que chegou ao programa em 127.0.0.1."""
    assert client.get("/auth/desktop/start", params=START, follow_redirects=False).status_code == 307
    r = client.get("/auth/callback", follow_redirects=False)
    url = urlsplit(r.headers["location"])
    assert (url.scheme, url.netloc, url.path) == ("http", "127.0.0.1:50123", "/callback")
    assert "makima_session" not in r.headers.get("set-cookie", "")  # o navegador não entra junto
    return {k: v[0] for k, v in parse_qs(url.query).items()}


def redeem(client: TestClient, code: str, verifier: str = VERIFIER):
    """Troca o código pelos tokens, como o programa faz."""
    return client.post("/auth/desktop/token", json={"code": code, "verifier": verifier})


def program_cookie(client: TestClient) -> tuple[dict, dict]:
    """Faz o login completo e devolve (tokens, cookie do programa)."""
    tokens = redeem(client, browser_login(client)["code"]).json()
    r = client.post("/auth/desktop/session", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert r.status_code == 200
    return tokens, r.json()["cookie"]


def test_login_completo_da_acesso_e_aparece_nos_aparelhos(client, db, codes, google):
    _, cookie = program_cookie(client)
    client.cookies.set(cookie["name"], cookie["value"])
    assert client.get("/auth/me").json()["email"] == EMAIL
    [device] = client.get("/api/devices").json()["devices"]
    assert (device["name"], device["platform"], device["current"]) == ("PC", "windows", True)


def test_codigo_vale_uma_vez_e_segredo_errado_o_gasta(client, db, codes, google):
    code = browser_login(client)["code"]
    assert redeem(client, code).status_code == 200
    assert redeem(client, code).status_code == 401  # repetido
    code = browser_login(client)["code"]
    assert redeem(client, code, "x" * 43).status_code == 401  # segredo errado
    assert redeem(client, code).status_code == 401  # e não dá para tentar de novo


@pytest.mark.parametrize("bad", [
    {"port": 80}, {"port": 70000}, {"challenge": "curto"}, {"challenge": "a" * 42 + "\n"},
    {"state": "curto"}, {"state": "s" * 32 + "&x=1"},
])
def test_pedido_fora_do_formato_e_recusado(client, google, bad):
    assert client.get("/auth/desktop/start", params={**START, **bad}, follow_redirects=False).status_code == 400


def test_falhas_voltam_ao_programa_com_o_motivo(client, db, codes, google):
    google.return_value = {"userinfo": {"email": "outra@example.com"}}
    assert browser_login(client) == {"error": "denied", "state": STATE}
    google.side_effect = RuntimeError("cancelado")
    assert browser_login(client) == {"error": "cancelled", "state": STATE}
    with patch.object(desktop_auth, "ATTEMPT_MAX_AGE", -1):
        assert browser_login(client) == {"error": "expired", "state": STATE}
    assert codes == {}


def test_login_do_site_nao_vira_login_do_programa(client, db, codes, google):
    client.get("/auth/desktop/start", params=START, follow_redirects=False)  # tentativa abandonada
    client.get("/auth/login", follow_redirects=False)
    r = client.get("/auth/callback", follow_redirects=False)
    assert r.headers["location"] == "/"
    assert "makima_session" in r.headers["set-cookie"]


def test_aparelho_desconectado_ou_saida_derrubam_o_cookie(client, db, codes, google):
    tokens, cookie = program_cookie(client)
    client.cookies.set(cookie["name"], cookie["value"])
    client.get("/auth/logout", follow_redirects=False)
    assert db.rows[tokens["device_id"]]["revoked_at"] is not None
    # Mesmo que alguém tenha guardado o cookie antigo, ele não vale mais
    client.cookies.clear()
    client.cookies.set(cookie["name"], cookie["value"])
    assert client.get("/auth/me").status_code == 401
    assert client.get("/api/devices").status_code == 401


def test_android_nao_pega_cookie_do_programa(client, db):
    token = login(client).json()["access_token"]
    r = client.post("/auth/desktop/session", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403
    assert client.post("/auth/desktop/session").status_code == 401
