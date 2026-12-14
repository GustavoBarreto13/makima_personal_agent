"""Testes do proxy público de webhooks (webapp/backend/routers/hooks.py): falha fechada, token, tamanho e limite."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from webapp.backend.routers import hooks


@pytest.fixture
def client(monkeypatch):
    """App mínimo só com o router de hooks e um Hermes falso."""
    hooks._acessos.clear()
    monkeypatch.setenv("HOOK_TOKENS", "banco=segredo-banco")
    monkeypatch.setenv("HOOK_SECRET_BANCO", "seg-hermes")
    chamadas = []

    class _Resp:
        status_code = 200

    class _Cli:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, content, headers):
            chamadas.append((url, headers))
            return _Resp()

    monkeypatch.setattr(hooks.httpx, "AsyncClient", _Cli)
    app = FastAPI()
    app.include_router(hooks.router, prefix="/api/hooks")
    c = TestClient(app)
    c.chamadas = chamadas
    return c


def test_sem_token_configurado_a_rota_nao_existe(client):
    assert client.post("/api/hooks/leitura", json={}, headers={"X-Hook-Token": "x"}).status_code == 404


def test_rota_fora_da_allowlist_nao_existe(client, monkeypatch):
    monkeypatch.setenv("HOOK_TOKENS", "infra-alerta=abc")
    assert client.post("/api/hooks/infra-alerta", json={}, headers={"X-Hook-Token": "abc"}).status_code == 404


def test_token_errado_da_401_e_nao_repassa(client):
    r = client.post("/api/hooks/banco", json={"a": 1}, headers={"X-Hook-Token": "errado"})
    assert r.status_code == 401 and not client.chamadas


def test_token_certo_repassa_com_o_segredo_da_rota(client):
    r = client.post("/api/hooks/banco", json={"app": "nu"}, headers={"X-Hook-Token": "segredo-banco"})
    assert r.status_code == 202
    url, headers = client.chamadas[0]
    assert url.endswith("/webhooks/banco") and headers["X-Gitlab-Token"] == "seg-hermes"


def test_corpo_grande_e_json_invalido(client):
    h = {"X-Hook-Token": "segredo-banco"}
    assert client.post("/api/hooks/banco", content=b"x" * 40000, headers=h).status_code == 413
    assert client.post("/api/hooks/banco", content=b"nao e json", headers=h).status_code == 400


def test_limite_por_minuto(client):
    h = {"X-Hook-Token": "segredo-banco"}
    codigos = [client.post("/api/hooks/banco", json={}, headers=h).status_code for _ in range(32)]
    assert codigos.count(429) == 2


# --- Rota `github`: autenticada pela assinatura HMAC do corpo, não por X-Hook-Token -------------------------------

import hashlib  # noqa: E402  (agrupado aqui para ficar junto dos testes que o usam)
import hmac as _hmac  # noqa: E402


def _assina(corpo: bytes, segredo: str = "seg-github") -> str:
    """Gerar o cabeçalho `X-Hub-Signature-256` como o GitHub faz."""
    return "sha256=" + _hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()


def test_github_sem_segredo_configurado_nao_existe(client):
    corpo = b'{"zen": "x"}'
    r = client.post("/api/hooks/github", content=corpo, headers={"X-Hub-Signature-256": _assina(corpo)})
    assert r.status_code == 404 and not client.chamadas


def test_github_assinatura_errada_ou_ausente_da_401(client, monkeypatch):
    monkeypatch.setenv("HOOK_SECRET_GITHUB", "seg-github")
    corpo = b'{"zen": "x"}'
    assert client.post("/api/hooks/github", content=corpo).status_code == 401
    errada = {"X-Hub-Signature-256": _assina(corpo, "outro-segredo")}
    assert client.post("/api/hooks/github", content=corpo, headers=errada).status_code == 401
    assert not client.chamadas


def test_github_nao_aceita_o_token_das_outras_rotas(client, monkeypatch):
    monkeypatch.setenv("HOOK_SECRET_GITHUB", "seg-github")
    monkeypatch.setenv("HOOK_TOKENS", "github=abc")
    r = client.post("/api/hooks/github", json={}, headers={"X-Hook-Token": "abc"})
    assert r.status_code == 401


def test_github_assinatura_certa_repassa_com_os_cabecalhos_do_github(client, monkeypatch):
    monkeypatch.setenv("HOOK_SECRET_GITHUB", "seg-github")
    corpo = b'{"action": "completed"}'
    h = {"X-Hub-Signature-256": _assina(corpo), "X-GitHub-Event": "workflow_run", "X-GitHub-Delivery": "d-1",
         "Content-Type": "application/json"}
    r = client.post("/api/hooks/github", content=corpo, headers=h)
    assert r.status_code == 202
    url, enviados = client.chamadas[0]
    enviados = {k.lower(): v for k, v in enviados.items()}
    assert url.endswith("/webhooks/github")
    assert enviados["x-github-event"] == "workflow_run" and enviados["x-hub-signature-256"] == _assina(corpo)
    assert "x-gitlab-token" not in enviados  # a autenticação no Hermes é a assinatura do próprio GitHub


def test_github_aceita_corpo_de_100kb_mas_recusa_acima_de_256kb(client, monkeypatch):
    monkeypatch.setenv("HOOK_SECRET_GITHUB", "seg-github")
    ok = b'{"x": "' + b"a" * 100_000 + b'"}'
    assert client.post("/api/hooks/github", content=ok,
                       headers={"X-Hub-Signature-256": _assina(ok)}).status_code == 202
    grande = b'{"x": "' + b"a" * 300_000 + b'"}'
    assert client.post("/api/hooks/github", content=grande,
                       headers={"X-Hub-Signature-256": _assina(grande)}).status_code == 413
