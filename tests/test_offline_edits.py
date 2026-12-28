"""Edições feitas sem internet (spec 102): junta campos diferentes, pergunta no mesmo campo e nunca perde texto."""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

from webapp.backend import offline_edits as edits
from webapp.backend.deps import require_user
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="precisa do Postgres de teste")
OFFLINE = {"X-Offline-Base": "1"}


@pytest.fixture
def client(monkeypatch):
    app.dependency_overrides[require_user] = lambda: {"email": "a@b.c", "name": "A"}
    monkeypatch.setattr("webapp.backend.idempotency._email", lambda request: "a@b.c")
    yield TestClient(app)
    app.dependency_overrides.clear()


def _sql(sql, params=(), fetch=True):
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall() if fetch else None


@pytest.fixture
def task():
    from agents.kaguya.tools_tasks import create_task

    made = create_task(title="Comprar pilhas", description="AA")
    yield made["id"]
    _sql("DELETE FROM task_activity WHERE task_id = %s", (made["id"],), fetch=False)
    _sql("DELETE FROM tasks WHERE id = %s", (made["id"],), fetch=False)


def test_campos_diferentes_se_juntam(client, task):
    client.patch(f"/api/tasks/{task}", json={"description": "AAA"})  # mudou no computador
    # O formulário do celular manda a descrição também, mas ela não foi mexida lá.
    body = {"title": "Comprar pilhas novas", "description": "AA", "base": {"fields": {"title": "Comprar pilhas", "description": "AA"}}}
    assert client.patch(f"/api/tasks/{task}", json=body, headers=OFFLINE).status_code == 200
    assert _sql("SELECT title, description FROM tasks WHERE id = %s", (task,)) == [("Comprar pilhas novas", "AAA")]


def test_mesmo_campo_pergunta_e_nao_grava_nada(client, task):
    client.patch(f"/api/tasks/{task}", json={"title": "Pilhas do controle"})
    body = {"title": "Pilhas do relógio", "description": "outra", "base": {"fields": {"title": "Comprar pilhas", "description": "AA"}}}
    r = client.patch(f"/api/tasks/{task}", json=body, headers=OFFLINE)
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["fields"] == ["title"] and detail["message"]
    assert (detail["mine"], detail["theirs"]) == ({"title": "Pilhas do relógio"}, {"title": "Pilhas do controle"})
    assert _sql("SELECT title, description FROM tasks WHERE id = %s", (task,)) == [("Pilhas do controle", "AA")]
    # A pessoa escolheu a dela: reenvia com o valor atual como ponto de partida.
    body["base"]["fields"]["title"] = "Pilhas do controle"
    assert client.patch(f"/api/tasks/{task}", json=body, headers=OFFLINE).status_code == 200


def test_sem_login_nao_mostra_o_valor_do_outro(client, task, monkeypatch):
    monkeypatch.setattr("webapp.backend.idempotency._email", lambda request: None)
    app.dependency_overrides.clear()
    r = client.patch(f"/api/tasks/{task}", json={"title": "x", "base": {"fields": {"title": "y"}}}, headers=OFFLINE)
    assert r.status_code == 401 and "Comprar" not in r.text


def test_dois_textos_no_mesmo_lugar_do_diario_ficam_os_dois(client):
    day = "2019-03-07"
    page = client.post("/api/journal/page", json={"date": day}).json()["page"]["id"]
    try:
        client.post("/api/journal/bullets", json={"page_id": page, "position": 0, "content": "do computador"})
        body = {"page_id": page, "position": 0, "content": "do celular", "base": {"fields": {"content": None}}}
        assert client.post("/api/journal/bullets", json=body, headers=OFFLINE).status_code == 200
        rows = _sql("SELECT content FROM journal_bullets WHERE page_id = %s ORDER BY position", (page,))
        assert rows == [("do computador",), ("do celular",)]
    finally:
        _sql("DELETE FROM journal_bullets WHERE page_id = %s", (page,), fetch=False)
        _sql("DELETE FROM journal_pages WHERE id = %s", (page,), fetch=False)


def test_financas_repetida_ou_em_conflito_nao_cria_outro_lancamento(client):
    account = f"Conta {uuid.uuid4()}"
    from agents.nami.tools_accounts import create_account

    create_account(name=account, type="corrente", data_inicio="2026-01-01")
    key = str(uuid.uuid4())
    made = {"name": "Teste sem internet", "valor": 12.5, "tipo": "Despesa", "categoria": "Lazer", "data": "2026-12-27", "conta": account}
    headers = {"Idempotency-Key": key, "Authorization": "Bearer x"}
    ids = {client.post("/api/finances/transactions", json=made, headers=headers).json()["id"] for _ in range(2)}
    assert len(ids) == 1
    tx = ids.pop()
    try:
        client.patch(f"/api/finances/transactions/{tx}", json={"valor": 13})
        body = {"valor": 14, "base": {"fields": {"valor": "12.50"}}}
        assert client.patch(f"/api/finances/transactions/{tx}", json=body, headers=OFFLINE).status_code == 409
        assert _sql("SELECT COUNT(*), MAX(valor)::float FROM transactions WHERE name = %s", (made["name"],)) == [(1, 13.0)]
    finally:
        _sql("DELETE FROM transactions WHERE id = %s", (tx,), fetch=False)
        _sql("DELETE FROM accounts WHERE name = %s", (account,), fetch=False)
        _sql("DELETE FROM idempotency_keys WHERE key = %s", (key,), fetch=False)


def test_toda_edicao_aponta_para_uma_tabela_que_existe():
    tables = {t for _, t in edits._ROWS} | {"maomao_daily_state"}
    found = {r[0] for r in _sql("SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' AND column_name IN ('id', 'day') AND table_name = ANY(%s)", (sorted(tables),))}
    assert found == tables
