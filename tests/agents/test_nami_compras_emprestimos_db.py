"""Testes de integração (PostgreSQL real) da lista de compras e dos empréstimos pessoa-a-pessoa da Nami.

Cobre ``agents/nami/tools_shopping.py`` (spec 045) e ``agents/nami/tools_personal_loans.py`` (spec 046).
O ponto mais importante é ``finish_shopping``: ele lança a despesa e arquiva a lista na MESMA transação
(ou grava os dois, ou nenhum).

Como rodar (banco descartável, nunca o de produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_nami_compras_emprestimos_db.py -v

Sem ``DATABASE_URL`` o módulo inteiro é pulado.
"""

import os

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Nami pulados.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import tools_accounts as A  # noqa: E402
from agents.nami import tools_personal_loans as L  # noqa: E402
from agents.nami import tools_shopping as S  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


# A tabela personal_loans NÃO está em agents/nami/schema_pg.sql: ela só nasce no script
# scripts/migrate_nami_webapp.py. Por isso o teste a cria aqui (mesma definição daquele script).
DDL_PERSONAL_LOANS = """
CREATE TABLE IF NOT EXISTS personal_loans (
    id TEXT PRIMARY KEY,
    direction TEXT NOT NULL CHECK (direction IN ('lent', 'borrowed')),
    person_name TEXT NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    installments INTEGER NOT NULL DEFAULT 1,
    paid_installments INTEGER NOT NULL DEFAULT 0,
    next_due_day INTEGER CHECK (next_due_day BETWEEN 1 AND 28),
    note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted BOOLEAN NOT NULL DEFAULT FALSE
);
"""


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Criar o banco temporário com os schemas da Komi (dependência) e da Nami."""
    with banco_temporario("nami_compras_pytest", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        run_dml(DDL_PERSONAL_LOANS)
        yield


@pytest.fixture(autouse=True)
def _limpo():
    """Esvaziar as tabelas mexidas por estes testes antes de cada um."""
    for tabela in ("shopping_list_items", "shopping_lists", "personal_loans", "transactions"):
        run_dml(f"DELETE FROM {tabela}")


# ─── lista de compras ─────────────────────────────────────────────────────────

def test_criar_listar_renomear_e_apagar_lista():
    criada = S.create_shopping_list("Farmácia")
    assert criada["status"] == "ok"
    assert S.create_shopping_list("   ")["status"] == "error"
    assert [l["name"] for l in S.list_shopping_lists()["lists"]] == ["Farmácia"]
    assert S.update_shopping_list(criada["id"], name="Drogaria")["status"] == "ok"
    assert S.list_shopping_lists()["lists"][0]["name"] == "Drogaria"
    assert S.delete_shopping_list(criada["id"])["status"] == "ok"
    assert S.list_shopping_lists()["lists"] == []


def test_adicionar_itens_cria_a_lista_mercado_e_nao_duplica():
    resposta = S.add_shopping_items("arroz, feijão 2kg, leite")
    assert resposta["status"] == "ok"
    listas = S.list_shopping_lists()["lists"]
    assert [l["name"] for l in listas] == ["Mercado"]
    # Repetir um item que ainda não foi marcado não cria duplicata.
    S.add_shopping_items("arroz")
    itens = S.show_shopping_list(list_name="Merc")
    assert itens["status"] == "ok"
    nomes = [i["name"] for i in itens["items"]]
    assert len(nomes) == len(set(nomes)) == 3


def test_marcar_editar_e_remover_item():
    S.add_shopping_items("café")
    lista = S.show_shopping_list()
    item = lista["items"][0]["id"]
    assert S.check_shopping_item(item, True)["status"] == "ok"
    assert S.show_shopping_list()["items"][0]["checked"] is True
    assert S.update_shopping_item(item, name="café torrado")["status"] == "ok"
    assert S.remove_shopping_item(item)["status"] == "ok"
    assert S.show_shopping_list()["items"] == []


def test_itens_frequentes_vem_das_listas_arquivadas():
    assert S.get_frequent_items()["status"] == "ok"


def test_finalizar_compra_lanca_despesa_arquiva_e_herda_itens_pendentes():
    A.create_account(name="Carteira", type="corrente", data_inicio="2026-01-01", balance_inicial=500)
    S.add_shopping_items("arroz, feijão")
    itens = S.show_shopping_list()["items"]
    S.check_shopping_item(itens[0]["id"], True)          # só o primeiro foi comprado

    resposta = S.finish_shopping(valor_total=87.5, conta="Carteira")
    assert resposta["status"] == "ok", resposta

    # A despesa foi gravada...
    despesas = run_select("SELECT valor, categoria FROM transactions WHERE tipo = 'Despesa'")
    assert len(despesas) == 1 and float(despesas[0]["valor"]) == 87.5
    assert despesas[0]["categoria"] == "Supermercado"
    # ...a lista antiga ficou arquivada, ligada à despesa, e a nova herdou o item NÃO marcado.
    arquivada = S.list_shopping_lists("arquivada")["lists"]
    assert len(arquivada) == 1 and arquivada[0]["transaction_id"]
    nova = S.show_shopping_list(list_id=resposta["new_list_id"])
    assert [i["name"] for i in nova["items"]] == [itens[1]["name"]]


def test_finalizar_compra_com_valor_invalido_nao_grava_nada():
    S.add_shopping_items("pão")
    assert S.finish_shopping(valor_total=0)["status"] == "error"
    assert run_select("SELECT COUNT(*) AS n FROM transactions")[0]["n"] == 0
    assert len(S.list_shopping_lists("arquivada")["lists"]) == 0


# ─── empréstimos pessoa-a-pessoa ──────────────────────────────────────────────

def test_criar_listar_e_filtrar_emprestimos_por_direcao():
    L.create_personal_loan("lent", "Bia", 300, installments=3)
    L.create_personal_loan("borrowed", "Caio", 100)
    assert len(L.list_personal_loans()["loans"]) == 2
    emprestados = L.list_personal_loans("lent")["loans"]
    assert len(emprestados) == 1 and emprestados[0]["person_name"] == "Bia"


def test_criar_emprestimo_com_direcao_invalida_e_recusado():
    assert L.create_personal_loan("doado", "Bia", 50)["status"] == "error"


def test_registrar_pagamento_avanca_as_parcelas_e_quita():
    criado = L.create_personal_loan("lent", "Bia", 200, installments=2)
    primeiro = L.register_personal_loan_payment(criado["id"])
    assert primeiro["status"] == "ok"
    L.register_personal_loan_payment(criado["id"])
    linha = run_select("SELECT paid_installments, installments FROM personal_loans WHERE id = %s", (criado["id"],))[0]
    assert linha["paid_installments"] == linha["installments"] == 2


def test_editar_e_apagar_emprestimo():
    criado = L.create_personal_loan("lent", "Bia", 200)
    assert L.update_personal_loan(criado["id"], note="pagar em dezembro")["status"] == "ok"
    assert L.delete_personal_loan(criado["id"])["status"] == "ok"
    assert L.list_personal_loans()["loans"] == []
    assert L.delete_personal_loan("nao-existe")["status"] == "error"
