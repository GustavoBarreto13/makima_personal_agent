"""Rotas das entradas da Nami com PostgreSQL real: contrato, dado inválido e login (spec 092). Dados inventados."""

import os
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml  # noqa: E402
from agents.kaguya import gcal_sync  # noqa: E402
from agents.nami import drive_boletos, schema, tools_boletos as bol, tools_inbox as inbox  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402

API = "/api/finances"
FATURA = b"date,title,amount\n2026-12-20,Padaria Sol,8.50\n2026-12-19,Mercado Bom,120.00\n"


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_ent_rotas_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture
def http(monkeypatch):
    for t in ("nami_inbox", "nami_comprovantes", "nami_boletos", "nami_undo", "credit_cards", "tasks"):
        run_dml(f"DELETE FROM {t}")
    run_dml("INSERT INTO credit_cards (id, name, closing_day, due_day, status) VALUES ('cartao', 'Nubank', 3, 10, 'ativo')")
    monkeypatch.setattr(drive_boletos, "cliente", lambda: None)
    for f in ("push_task", "remove_task_event"):
        monkeypatch.setattr(gcal_sync, f, lambda *a, **k: None)      # ninguém fala com o Google nos testes
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def boleto(pdf=b"%PDF-1 x"):
    with inbox.cursor_dict() as cur:
        bol.chegou_boleto(cur, "e1", {"linha": None, "valor": Decimal("99.90"), "vencimento": date.today(), "cobrador": "Enel", "saude": "nao", "suspeita": False}, pdf, "b.pdf", "", date.today())
    return bol.list_boletos()["items"][0]["id"]


def test_importar_previa_grava_e_desfaz(http):
    def manda(gravar):
        return http.post(f"{API}/importar", files={"arquivo": ("f.csv", FATURA)}, data={"card_id": "cartao", "gravar": gravar}).json()
    assert manda("false")["novas"] == 2 and http.get(f"{API}/inbox").json()["total"] == 0
    token = manda("true")["undo_token"]
    assert http.get(f"{API}/inbox").json()["total"] == 2
    assert http.post(f"{API}/entradas/undo", json={"undo_token": token}).json()["changed"]
    assert http.get(f"{API}/inbox").json()["total"] == 0


def test_boleto_pela_tela(http):
    id = boleto()
    assert http.get(f"{API}/entradas").json()["boletos_total"] == 1
    assert http.patch(f"{API}/boletos/{id}", json={"cobrador": "Enel SP"}).json()["antes"] == {"cobrador": "Enel"}
    pdf = http.get(f"{API}/boletos/{id}/pdf")
    assert pdf.content == b"%PDF-1 x" and pdf.headers["content-disposition"].startswith("attachment")
    r = http.post(f"{API}/boletos/{id}/accept").json()
    assert http.get(f"{API}/boletos").json()["items"][0]["id"] == id and http.get(f"{API}/boletos?status=x").status_code == 422
    assert "ainda não está ligado" in r["message"] and http.get(f"{API}/entradas").json()["boletos"] == []
    assert http.post(f"{API}/boletos/undo", json={"undo_token": r["undo_id"]}).json()["changed"]


@pytest.mark.parametrize("metodo, rota, corpo, codigo", [
    ("post", "/inbox/ignore-old", {"antes_de": "ontem"}, 422), ("post", "/entradas/undo", {"undo_token": "x"}, 404), ("post", "/entradas/undo", {}, 422),
    ("post", "/boletos/undo", {"undo_token": "x~1"}, 404), ("patch", "/boletos/x", {"valor": -1}, 422), ("patch", "/boletos/x", {"nada": 1}, 422),
    ("patch", "/boletos/x", {}, 400), ("patch", "/boletos/x", {"valor": 5}, 404), ("post", "/boletos/x/accept", None, 404), ("post", "/boletos/x/ignore", None, 404),
    ("get", "/boletos/x/pdf", None, 404), ("get", "/entradas?limit=0", None, 422), ("post", "/boletos/a%00b/accept", None, 404)])
def test_dado_invalido_nunca_da_500(http, metodo, rota, corpo, codigo):
    assert http.request(metodo, API + rota, json=corpo).status_code == codigo


@pytest.mark.parametrize("arquivo, dados, codigo", [
    (b"lixo", {"card_id": "cartao"}, 400), (FATURA, {}, 400), (FATURA, {"card_id": "x"}, 400), (b"0" * (2 * 1024 * 1024 + 1), {"card_id": "cartao"}, 413),
    (FATURA, {"card_id": "cartao", "gravar": "talvez"}, 422)], ids=["lixo", "sem-origem", "origem-errada", "enorme", "gravar-estranho"])
def test_arquivo_invalido(http, arquivo, dados, codigo):
    assert http.post(f"{API}/importar", files={"arquivo": ("f.csv", arquivo)}, data=dados).status_code == codigo


def test_sem_login_nada_abre(http):
    app.dependency_overrides.pop(require_user)
    for metodo, rota in (("get", "/entradas"), ("post", "/importar"), ("get", "/boletos/x/pdf"), ("post", "/boletos/x/accept"), ("post", "/inbox/ignore-old")):
        assert http.request(metodo, API + rota).status_code == 401
