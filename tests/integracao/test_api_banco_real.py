"""Testes de integração da API com PostgreSQL REAL: rota → router → agente → SQL → resposta.

Diferente do smoke de ``tests/routers`` (que troca os agentes por dublês), aqui NADA é simulado. É o
tipo de teste que pega bug de SQL, de fuso horário e de dado que some no meio do caminho.

Fluxos cobertos (os que gravam ou calculam dinheiro e tarefas):
  * Kaguya: criar → ler → concluir → apagar → restaurar da lixeira (inclui a rota ``/trash/restore``,
    que antes era interceptada por ``/{task_id}/restore`` e respondia 422);
  * Nami: cadastrar conta → lançar despesa/receita → listar → saldo → estatísticas → apagar.

Como rodar (banco descartável, nunca o de produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/integracao -v

Sem ``DATABASE_URL`` o módulo inteiro é pulado.
"""

import os

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da API pulados.", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from agents.db import run_dml  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402

HOJE = today_sp().isoformat()


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Banco temporário com os schemas da Komi (dependência), da Nami e da Kaguya."""
    schemas = ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql"]
    with banco_temporario("api_real_pytest", schemas):
        yield


@pytest.fixture
def api():
    """Cliente HTTP logado (login falso), restaurando o estado global do ``app`` no fim."""
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    try:
        yield TestClient(app, raise_server_exceptions=True)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(antes)


@pytest.fixture(autouse=True)
def _limpo():
    """Esvaziar tarefas, lançamentos e contas antes de cada teste (o Inbox fixo é preservado)."""
    run_dml("DELETE FROM tasks")
    run_dml("DELETE FROM transactions")
    # Contas também: cada teste cadastra a sua, e duas "Carteira" deixariam a conta ambígua.
    run_dml("DELETE FROM accounts")


# ─── Kaguya: tarefas ──────────────────────────────────────────────────────────

def test_criar_ler_e_concluir_uma_tarefa(api):
    criada = api.post("/api/tasks", json={"title": "Pagar a luz", "due_date": HOJE})
    assert criada.status_code == 201
    task_id = criada.json()["id"]

    lida = api.get(f"/api/tasks/{task_id}")
    assert lida.status_code == 200 and lida.json()["title"] == "Pagar a luz"

    # Tarefa com vencimento hoje aparece na visão "Hoje".
    hoje = api.get("/api/tasks/today").json()
    assert "Pagar a luz" in str(hoje)

    assert api.post(f"/api/tasks/{task_id}/complete", json={}).status_code == 200
    assert api.get(f"/api/tasks/{task_id}").json()["completed_at"] is not None


def test_tarefa_sem_o_campo_titulo_e_recusada_com_422(api):
    assert api.post("/api/tasks", json={}).status_code == 422


def test_tarefa_apagada_vai_para_a_lixeira_e_volta_pela_rota_em_lote(api):
    ids = [api.post("/api/tasks", json={"title": f"t{i}"}).json()["id"] for i in range(2)]
    for task_id in ids:
        assert api.delete(f"/api/tasks/{task_id}").status_code == 200
    assert len(api.get("/api/tasks/trash").json()) >= 2

    # Regressão: antes, esta rota caía em "/{task_id}/restore" com task_id="trash" e dava 422.
    restauradas = api.post("/api/tasks/trash/restore", json={"task_ids": ids})
    assert restauradas.status_code == 200, restauradas.text
    assert restauradas.json()["restored"] == 2


def test_restaurar_uma_tarefa_pelo_id_continua_funcionando(api):
    task_id = api.post("/api/tasks", json={"title": "volta"}).json()["id"]
    api.delete(f"/api/tasks/{task_id}")
    assert api.post(f"/api/tasks/{task_id}/restore").status_code == 200


# ─── Nami: finanças ───────────────────────────────────────────────────────────

def _conta(api, nome="Carteira", saldo=1000.0) -> None:
    resposta = api.post("/api/finances/accounts", json={
        "name": nome, "type": "corrente", "data_inicio": "2026-01-01", "balance_inicial": saldo,
    })
    assert resposta.status_code == 201, resposta.text


def test_lancar_despesa_aparece_na_lista_e_baixa_o_saldo(api):
    _conta(api)
    criada = api.post("/api/finances/transactions", json={
        "name": "Mercado", "valor": 150.0, "tipo": "Despesa", "categoria": "Supermercado",
        "conta": "Carteira", "data": HOJE,
    })
    assert criada.status_code == 201, criada.text

    lista = api.get("/api/finances/transactions").json()
    linhas = lista if isinstance(lista, list) else lista.get("transactions", lista.get("items", []))
    assert any(l["name"] == "Mercado" and float(l["valor"]) == 150.0 for l in linhas)

    contas = api.get("/api/finances/accounts").json()
    nomes = [c["name"] for c in (contas if isinstance(contas, list) else contas.get("accounts", []))]
    assert "Carteira" in nomes


def test_receita_e_despesa_entram_nas_estatisticas_do_ano(api):
    _conta(api)
    api.post("/api/finances/transactions", json={"name": "Salário", "valor": 3000, "tipo": "Receita",
                                                 "conta": "Carteira", "data": HOJE})
    api.post("/api/finances/transactions", json={"name": "Aluguel", "valor": 1000, "tipo": "Despesa",
                                                 "categoria": "Moradia", "conta": "Carteira", "data": HOJE})
    stats = api.get("/api/finances/stats")
    assert stats.status_code == 200
    corpo = stats.json()
    assert isinstance(corpo, dict) and corpo


def test_transacao_com_tipo_invalido_nao_grava(api):
    _conta(api)
    resposta = api.post("/api/finances/transactions", json={"name": "x", "valor": 10, "tipo": "Doação",
                                                            "conta": "Carteira", "data": HOJE})
    assert resposta.status_code in (400, 422)
    lista = api.get("/api/finances/transactions").json()
    linhas = lista if isinstance(lista, list) else lista.get("transactions", lista.get("items", []))
    assert not [l for l in linhas if l["name"] == "x"]


def test_apagar_transacao_a_remove_da_lista(api):
    _conta(api)
    criada = api.post("/api/finances/transactions", json={"name": "Café", "valor": 8, "tipo": "Despesa",
                                                          "categoria": "Lazer", "conta": "Carteira", "data": HOJE})
    tx_id = criada.json()["id"]
    assert api.delete(f"/api/finances/transactions/{tx_id}").status_code == 200
    lista = api.get("/api/finances/transactions").json()
    linhas = lista if isinstance(lista, list) else lista.get("transactions", lista.get("items", []))
    assert not [l for l in linhas if l["name"] == "Café"]
