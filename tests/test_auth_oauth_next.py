"""Testes do destino pós-login (`/auth/login?next=`) em webapp/backend/routers/auth.py.

Sem rede: o cliente OAuth do Google (`oauth.google`) é simulado.

Execute com:
    pytest tests/test_auth_oauth_next.py -v
"""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient

from webapp.backend.main import app
from webapp.backend.routers import auth as auth_router
from webapp.backend.routers.auth import _sanitize_next_path

EMAIL = "dono@example.com"


@pytest.mark.parametrize(
    "raw",
    ["/", "/books", "/books?q=dune#livro/12", "/a/b?x=1&y=2", "/#frag"],
)
def test_sanitize_aceita_caminhos_internos(raw: str) -> None:
    """Caminhos internos (com query/hash) passam intactos."""
    assert _sanitize_next_path(raw) == raw


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "books",  # sem barra inicial
        "//evil.com",
        "///evil.com",
        "https://evil.com",
        "http://evil.com/x",
        "/\\evil.com",
        "\\evil.com",
        "javascript:alert(1)",
        "/ok\r\nSet-Cookie: x=1",
        "/ok\nx",
        "/ok\x00",
        "/nami\u0085",  # controle C1
        "/nami\u009f",
    ],
)
def test_sanitize_rejeita_open_redirect(raw: str | None) -> None:
    """Vetores de open redirect e entradas vazias caem em '/'."""
    assert _sanitize_next_path(raw) == "/"


@pytest.fixture
def client():
    """Cliente de teste com o Google simulado e e-mail autorizado fixo."""

    async def fake_authorize_redirect(request, redirect_uri):
        return RedirectResponse(url="https://accounts.google.com/fake", status_code=302)

    fake_google = type("G", (), {})()
    fake_google.authorize_redirect = fake_authorize_redirect
    fake_google.authorize_access_token = AsyncMock(
        return_value={"userinfo": {"email": EMAIL, "name": "Dono"}}
    )
    with patch.object(auth_router.oauth, "google", fake_google, create=True), patch.object(
        auth_router, "ALLOWED_EMAIL", EMAIL
    ):
        yield TestClient(app, follow_redirects=False)


def test_fluxo_login_callback_volta_ao_destino(client: TestClient) -> None:
    """O `next` salvo no login é o destino do redirect do callback."""
    assert client.get("/auth/login", params={"next": "/books?q=dune#livro/12"}).status_code == 302
    resp = client.get("/auth/callback")
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/books?q=dune#livro/12"
    assert auth_router._COOKIE_NAME in resp.cookies


def test_next_malicioso_vira_raiz(client: TestClient) -> None:
    """Destino externo é descartado e o callback volta para '/'."""
    client.get("/auth/login", params={"next": "//evil.com"})
    assert client.get("/auth/callback").headers["location"] == "/"


def test_oauth_next_nao_vaza_entre_logins(client: TestClient) -> None:
    """Login sem `next` apaga o destino de uma tentativa anterior; e ele é consumido uma vez."""
    client.get("/auth/login", params={"next": "/books"})
    client.get("/auth/login")  # novo login sem destino
    assert client.get("/auth/callback").headers["location"] == "/"

    client.get("/auth/login", params={"next": "/nami"})
    assert client.get("/auth/callback").headers["location"] == "/nami"
    # Segundo callback: o valor já foi consumido (pop)
    assert client.get("/auth/callback").headers["location"] == "/"


def test_next_invalido_limpa_destino_anterior(client: TestClient) -> None:
    """Um segundo login com `next` inválido (não só ausente) apaga o destino válido anterior."""
    client.get("/auth/login", params={"next": "/books"})
    client.get("/auth/login", params={"next": "//evil.com"})
    assert client.get("/auth/callback").headers["location"] == "/"
