"""Registro rápido (spec 097) contra um PostgreSQL descartável: não duplicar, editar, desfazer, refazer e conflito.

Execute com:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
    pytest tests/test_quick_captures.py -v
"""

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agents.db import run_dml, run_select
from tests.agents.db_testing import banco_temporario
from tests.agents.komi_testing import SCHEMAS_COMPLETOS
from webapp.backend import capture_store
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

client = TestClient(app, raise_server_exceptions=True)
BASE = "/api/hub/capture"
EU = "test@example.com"  # e-mail do login falso (conftest.py da raiz)
GASTO = {"name": "Almoço", "valor": 32.5, "categoria": "Comer Fora", "data": "2026-12-20", "account_id": "nu"}
PEDIDOS = {
    "expense": GASTO,
    "task": {"title": "Comprar arroz", "due_date": "2026-12-28"},
    "note": {"title": "Portão", "body": "Portão\na senha mudou"},
}


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco temporário com as tabelas dos três agentes que recebem registros"""
    from agents.kurisu.notes import schema as kurisu
    from agents.nami import schema as nami
    from agents.nami import tools

    def esquecer():
        # Esses módulos lembram, no processo, contas e schemas de outro banco.
        nami.reset_for_tests()
        kurisu.reset_for_tests()
        tools._invalidate_accounts_cache()
        tools._invalidate_cards_cache()
        capture_store._READY = False

    with banco_temporario("quick_captures_pytest", [*SCHEMAS_COMPLETOS, "agents/kurisu/notes/schema_pg.sql", "webapp/backend/schema_pg.sql"]):
        esquecer()
        run_dml("INSERT INTO accounts (id, name, status) VALUES ('nu', 'Nubank', 'ativo'), ('pj', 'Nubank PJ', 'ativo')")
        yield
    esquecer()


@pytest.fixture(autouse=True)
def limpo():
    """Cada teste começa sem registros"""
    for tabela in ("quick_captures", "idempotency_keys", "transactions", "tasks", "kurisu_notes"):
        run_dml(f"DELETE FROM {tabela}")


def salvar(kind="expense", key="k1", fields=None):
    """Salvar pelo endpoint, como o app faz"""
    return client.post(f"{BASE}/commit", json={"kind": kind, "fields": fields or PEDIDOS[kind]}, headers={"Idempotency-Key": key})


def vivos(kind):
    """Quantos itens deste tipo existem fora da lixeira"""
    tabela, cond = {"expense": ("transactions", "deleted = FALSE"), "task": ("tasks", "deleted_at IS NULL"),
                    "note": ("kurisu_notes", "deleted_at IS NULL")}[kind]
    return run_select(f"SELECT COUNT(*) AS n FROM {tabela} WHERE {cond}")[0]["n"]


@pytest.mark.parametrize("kind", ["expense", "task", "note"])
def test_salvar_desfazer_e_refazer_em_cada_agente(kind):
    r = salvar(kind)
    assert r.status_code == 201 and r.json()["capture_id"] == "k1" and vivos(kind) == 1
    # Repetir o mesmo toque não muda o resultado.
    for acao, total in (("undo", 0), ("undo", 0), ("redo", 1), ("redo", 1)):
        assert client.post(f"{BASE}/k1/{acao}").json() == {"status": "ok", "found": True}
        assert vivos(kind) == total
    assert client.get(f"{BASE}/history").json()["items"][0]["status"] == "saved"


def test_gasto_fica_na_conta_escolhida_e_valor_invalido_nao_grava():
    salvar()
    assert run_select("SELECT account_id, conta FROM transactions") == [{"account_id": "nu", "conta": "Nubank"}]
    for ruim in ({"valor": 0}, {"valor": -5}, {"valor": "abc"}, {"account_id": "sumiu"}, {"data": "2026-13-01"}):
        assert salvar(key="ruim", fields={**GASTO, **ruim}).status_code == 400
    # A recusa não prende o id: corrigir e tentar de novo com o mesmo funciona.
    assert vivos("expense") == 1 and salvar(key="ruim").status_code == 201


def test_reenvio_nao_duplica_nem_quando_o_servidor_caiu_no_meio():
    # Direto na camada de dados, para testar a proteção dela e não só a do middleware.
    for kind, campos in PEDIDOS.items():
        with patch.object(capture_store, "_mark", side_effect=RuntimeError("queda")), pytest.raises(RuntimeError):
            capture_store.create(EU, f"q-{kind}", kind, campos, None)
        assert vivos(kind) == 1
        for _ in range(2):
            capture_store.create(EU, f"q-{kind}", kind, campos, None)
        assert vivos(kind) == 1
        # Outro registro igual, com id próprio, é um segundo item de verdade.
        capture_store.create(EU, f"r-{kind}", kind, campos, None)
        assert vivos(kind) == 2


def test_editar_e_desfazer_a_edicao():
    salvar()
    r = client.patch(f"{BASE}/k1", json={"fields": {"valor": 40, "account_id": "pj"}}).json()
    assert r["amount"] == "R$ 40" and r["previous"]["valor"] == 32.5
    assert run_select("SELECT valor::float8 AS v, account_id AS a FROM transactions") == [{"v": 40.0, "a": "pj"}]
    client.patch(f"{BASE}/k1", json={"fields": r["previous"]})
    assert run_select("SELECT valor::float8 AS v, account_id AS a FROM transactions") == [{"v": 32.5, "a": "nu"}]


@pytest.mark.parametrize("kind, sql", [
    ("expense", "UPDATE transactions SET valor = 99"),
    ("task", "UPDATE tasks SET title = 'Outra'"),
    ("note", "UPDATE kurisu_notes SET content_hash = 'x'"),
])
def test_item_mudado_por_fora_pede_revisao_antes_de_desfazer(kind, sql):
    salvar(kind)
    run_dml(sql)
    r = client.post(f"{BASE}/k1/undo")
    assert r.status_code == 409 and r.json()["detail"]["changed"] and vivos(kind) == 1
    # Depois de revisar, a pessoa confirma e o Desfazer continua disponível.
    assert client.post(f"{BASE}/k1/undo", json={"force": True}).status_code == 200 and vivos(kind) == 0


def test_texto_da_nota_nao_fica_no_historico_e_outra_conta_nao_ve():
    salvar("note")
    assert "senha mudou" not in str(run_select("SELECT fields FROM quick_captures"))
    assert capture_store.history("outra@example.com")["items"] == []
    assert capture_store.undo("outra@example.com", "k1") is False and vivos("note") == 1


def test_refazer_nao_mexe_em_lancamento_ligado_a_divida():
    salvar()
    run_dml("UPDATE transactions SET deleted = TRUE, transfer_id = 't1'")
    run_dml("UPDATE quick_captures SET status = 'undone'")
    assert client.post(f"{BASE}/k1/redo").status_code == 400 and vivos("expense") == 0


def test_sem_conta_na_frase_sugere_a_ultima_usada():
    def conta():
        return client.post(f"{BASE}/parse", json={"text": "gastei 15 no estacionamento"}).json()["fields"].get("account_id")

    assert conta() is None
    salvar(fields={**GASTO, "account_id": "pj"})
    assert conta() == "pj"
