"""Continuar em outro aparelho (spec 093, história 12) contra um PostgreSQL descartável.

Execute com:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
    pytest tests/test_handoff.py -v
"""

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agents.db import run_dml
from tests.agents.db_testing import banco_temporario
from webapp.backend import handoff, mobile_auth
from webapp.backend.deps import require_user
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")
client = TestClient(app)
EMAIL = "dono@example.com"


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco temporário só com as tabelas do site"""
    with banco_temporario("handoff_pytest", ["webapp/backend/schema_pg.sql"]):
        yield


@pytest.fixture
def pair():
    """Um computador e um celular conectados; `ask(aparelho, ...)` faz o pedido em nome de um deles"""
    pc, _ = mobile_auth.create_device(EMAIL, "Dono", "PC", "windows")
    phone, _ = mobile_auth.create_device(EMAIL, "Dono", "Pixel")
    before = app.dependency_overrides.get(require_user)

    def ask(device, method, path="", **kw):
        app.dependency_overrides[require_user] = lambda: {"email": EMAIL, "name": "Dono", "did": device}
        return client.request(method, f"/api/devices/handoff{path}", **kw)

    with patch.object(handoff, "warn_phone") as warn:
        yield pc, phone, ask, warn
    app.dependency_overrides.pop(require_user, None)
    if before:
        app.dependency_overrides[require_user] = before


def test_so_o_destino_responde_uma_vez_e_a_recusa_se_desfaz(pair):
    pc, phone, ask, warn = pair
    sent = ask(pc, "POST", json={"to_device": phone, "path": "/kurisu/nota/abc", "title": "Nota"}).json()["id"]
    warn.assert_called_once_with(phone)
    assert ask(pc, "GET").json()["incoming"] == []
    got = ask(phone, "GET").json()["incoming"]
    assert [(g["id"], g["from_name"], g["path"], g["title"], g["kind"]) for g in got] == [(sent, "PC", "/kurisu/nota/abc", "Nota", "screen")]

    assert ask(pc, "POST", f"/{sent}/accept").status_code == 409  # quem enviou não aceita por quem recebe
    assert ask(phone, "POST", f"/{sent}/refuse").status_code == 200
    assert ask(pc, "GET").json()["sent"][0]["status"] == "refused"
    assert ask(phone, "POST", f"/{sent}/reopen").status_code == 200
    assert ask(phone, "POST", f"/{sent}/accept").status_code == 200
    assert ask(phone, "POST", f"/{sent}/accept").status_code == 409
    assert ask(pc, "POST", f"/{sent}/cancel").status_code == 409


def test_vencido_nao_abre_e_aparelho_desconectado_recusa(pair):
    pc, phone, ask, _ = pair
    old = ask(pc, "POST", json={"to_device": phone, "path": "/nami"}).json()["id"]
    run_dml("UPDATE device_handoffs SET expires_at = NOW() WHERE id = %(id)s", {"id": old})
    assert ask(phone, "GET").json()["incoming"] == [] and ask(phone, "POST", f"/{old}/accept").status_code == 409
    new = ask(pc, "POST", json={"to_device": phone, "path": "/nami"}).json()["id"]
    assert client.delete(f"/api/devices/{phone}").status_code == 200
    assert {s["id"]: s["status"] for s in ask(pc, "GET").json()["sent"]} == {old: "expired", new: "refused"}
    assert ask(pc, "POST", json={"to_device": phone, "path": "/nami"}).status_code == 404


def test_endereco_de_fora_e_recusado(pair):
    pc, phone, ask, _ = pair
    for bad in ("https://evil.com", "//evil.com", "/\\evil.com", "/api/tasks", "/auth/logout"):
        assert ask(pc, "POST", json={"to_device": phone, "path": bad}).status_code == 422, bad
