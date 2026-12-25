"""Testes de integração de Minhas dívidas e plano de quitação em PostgreSQL REAL (spec 092, US 10).

Cobre os 13 cenários da US 10, FR-050..059, FR-066..075, FR-077 e SC-012..016:
parcelas de empréstimo no livre (e desconto em folha), débito automático na caixa
"Pra conferir", atraso de cartão com estimativa, parcelamento de fatura, dívida com
pessoa com/sem agenda e resolvida por fora, plano de dívidas com ritmos/ordens/congelamento,
delta R$ 0 ao pagar parte do mês, "Este mês só o mínimo", renegociação, "o que pagar primeiro",
Desfazer em todas as ações, rotas REST e toolset MCP.

Só dados inventados. Sem ``DATABASE_URL`` (banco descartável) o módulo é pulado.
"""

import itertools
import os
import random
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import (  # noqa: E402
    schema,
    tools,
    tools_credit_cards as cc,
    tools_debts as debts,
    tools_inbox as inbox,
    tools_loans as loans,
    tools_personal_loans as ploans,
    tools_plan as plan,
    tools_setup as setup,
    toolset,
)
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402

F = "/api/finances"


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_debts_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    """Zerar todas as tabelas relevantes e fixar a data de referência em 2026-12-15."""
    schema.ensure_schema(force=True)
    for t in (
        "transactions", "installment_groups", "card_invoice_plans", "nami_inbox",
        "nami_merchant_rules", "nami_undo", "nami_debt_plan_months",
        "subscriptions", "credit_cards", "loans", "personal_loans", "accounts",
    ):
        run_dml(f"DELETE FROM {t}")
    run_dml("UPDATE nami_settings SET tracking_since = NULL, setup_done = FALSE, setup_skipped = FALSE")
    run_dml(
        "UPDATE nami_debt_plan SET ativo = FALSE, ordem = 'mais_cara', ritmo = 'equilibrado', "
        "extra_mensal = 0, folga_mensal = NULL, gasto_dia_a_dia = NULL, divida_inicial_total = 0, "
        "cartoes_congelados = '{}'::jsonb, origem_perguntada = FALSE, origem_nota = NULL, started_at = NULL "
        "WHERE id = 1"
    )

    def muda(a: int, m: int, d: int):
        alvo = date(a, m, d)
        for mod in (tools, plan, setup, cc, loans, ploans, debts):
            monkeypatch.setattr(mod, "_today_date", lambda alvo=alvo: alvo)
            if hasattr(mod, "_today"):
                monkeypatch.setattr(mod, "_today", lambda alvo=alvo: alvo.isoformat())
        monkeypatch.setattr(inbox, "_agora", lambda alvo=alvo: datetime(alvo.year, alvo.month, alvo.day, 12, tzinfo=tools._TZ))
        tools._invalidate_accounts_cache()
        tools._invalidate_cards_cache()

    muda(2026, 12, 15)
    return muda


@pytest.fixture
def api():
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    yield TestClient(app)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def _setup_base(renda: float = 5000.0):
    """Criar conta corrente Itau e renda mensal cadastrada."""
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('acc1', 'Itau', 'corrente', 'ativo', 2000)")
    tools._invalidate_accounts_cache()
    if renda > 0:
        run_dml(
            "INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
            "VALUES ('sub-r', 'Salário', %(r)s, 'mensal', '2026-12-05', 5, 'Itau', 'acc1', 'Receita', 'renda', 'ativa')",
            {"r": renda},
        )


def _cria_emprestimo(
    name: str = "Carro Onix",
    tipo: str = "veiculo",
    valor_original: float = 12000.0,
    taxa: float = 0.015,
    num_parcelas: int = 24,
    parcelas_pagas: int = 0,
    valor_parcela: float = 500.0,
    primeiro_vencimento: str = "2026-12-20",
    desconto_folha: bool = False,
) -> str:
    r = loans.register_loan(
        name=name, tipo=tipo, sistema_amortizacao="PRICE",
        valor_original=valor_original, taxa_juros_mensal=taxa,
        num_parcelas=num_parcelas, parcelas_pagas=parcelas_pagas,
        valor_parcela=valor_parcela, primeiro_vencimento=primeiro_vencimento,
        conta="Itau", desconto_folha=desconto_folha,
    )
    assert r["status"] == "ok", r
    return r["id"]


def _cria_cartao_com_atraso(
    name: str = "Nubank",
    taxa: float = 0.14,
    valor_atrasado: float = 1000.0,
    data_compra: str = "2026-10-15",
) -> str:
    r = cc.register_credit_card(
        name=name, account_name="Itau", limite=5000.0,
        taxa_juros_mensal=taxa, closing_day=6, due_day=13, current_debt=0.0,
    )
    assert r["status"] == "ok", r
    cid = r["id"]
    tx = tools.create_transaction(
        name="Compra antiga", valor=valor_atrasado, tipo="Despesa",
        categoria="Lazer", conta=name, card_id=cid, data=data_compra,
    )
    assert tx["status"] == "ok", tx
    return cid


# ─── Cenário 1, FR-050, SC-012, SC-016: Parcela de empréstimo no livre ───────

def test_cenario_1_parcela_emprestimo_no_livre_a_pagar_paguei_delta_zero_e_desfazer():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Carro", valor_parcela=500.0, primeiro_vencimento="2026-12-20")

    p1 = plan.get_month_plan()
    assert p1["loans_fora_do_livre"] is False
    assert p1["emprestimos_pendentes"] == 500.0
    assert p1["livre"] == 4500.0
    assert p1["tem_parcela_divida_mes"] is True
    assert any(a["kind"] == "emprestimo" and a["id"] == lid and a["valor"] == 500.0 for a in p1["a_pagar"])
    # Semana e por dia fecham com o livre.
    assert p1["livre_por_dia"] == round(p1["livre_semana"] / min(7, p1["dias_restantes"]), 2)

    # Pagar a parcela muda o "livre" em R$ 0 (SC-016)!
    pago = loans.register_loan_payment(lid, data="2026-12-15")
    assert pago["status"] == "ok" and pago["undo_token"]
    p2 = plan.get_month_plan()
    assert p2["livre"] == 4500.0
    assert p2["gasto"] == 500.0 and p2["emprestimos_pendentes"] == 0.0
    assert not any(a["kind"] == "emprestimo" and a["id"] == lid for a in p2["a_pagar"])

    # Desfazer restaura tudo e mantém o "livre" em R$ 4.500 (delta R$ 0).
    assert debts.undo_debt_action(pago["undo_token"])["status"] == "ok"
    assert debts.undo_debt_action(pago["undo_token"])["status"] == "ok"  # idempotente
    p3 = plan.get_month_plan()
    assert p3["livre"] == 4500.0 and p3["gasto"] == 0.0 and p3["emprestimos_pendentes"] == 500.0
    assert any(a["kind"] == "emprestimo" and a["id"] == lid for a in p3["a_pagar"])


def test_emprestimo_desconto_folha_abate_da_renda_e_nao_entra_em_a_pagar():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Consignado", tipo="consignado", valor_parcela=400.0, desconto_folha=True)

    p = plan.get_month_plan()
    assert p["desconto_folha"] == 400.0
    assert p["renda_total"] == 4600.0
    assert p["livre"] == 4600.0
    assert not any(a["id"] == lid for a in p["a_pagar"])


# ─── Cenário 2, FR-051, SC-014: Débito automático na caixa "Pra conferir" ────

def test_cenario_2_debito_automatico_reconhece_parcela_sem_contar_em_dobro_e_desfaz():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Empréstimo Carro", valor_parcela=500.0, primeiro_vencimento="2026-12-16")
    assert plan.get_month_plan()["livre"] == 4500.0

    # Notificação do banco de débito de R$ 500 perto do vencimento.
    iid = inbox.receive_notification(
        "com.nu.production", "Pix enviado", "Você enviou um Pix de R$ 500,00 para Financeira", "2026-12-15T10:00:00",
    )["id"]
    item = inbox.list_inbox()["items"][0]
    assert item["maybe_loan"] is not None
    assert item["maybe_loan"]["id"] == lid and item["maybe_loan"]["valor_diferente"] is False

    # Antes de confirmar: par forte pesa UMA vez só no "livre" (não dobra!).
    assert plan.get_month_plan()["livre"] == 4500.0

    # Tocar "Tá certo" sem loan_ids devolve em needs_confirmation (nunca liga calado).
    r_ask = inbox.accept_inbox([iid])
    assert len(r_ask["needs_confirmation"]) == 1 and r_ask["accepted"] == []

    # Confirmar que é a parcela do empréstimo: abate saldo, muda livre em R$ 0 e não cria gasto solto!
    r_ok = inbox.accept_inbox([iid], loan_ids={iid: lid})
    assert len(r_ok["accepted"]) == 1
    assert plan.get_month_plan()["livre"] == 4500.0
    assert run_select("SELECT parcelas_pagas FROM loans WHERE id = %s", (lid,))[0]["parcelas_pagas"] == 1
    tx = run_select("SELECT loan_id, valor FROM transactions WHERE id = %s", (r_ok["accepted"][0]["transaction_id"],))[0]
    assert tx["loan_id"] == lid and float(tx["valor"]) == 500.0

    # Desfazer via restore_inbox volta parcelas_pagas para 0 e pendência volta!
    assert len(inbox.restore_inbox(r_ok["undo_ids"])["restored"]) == 1
    assert run_select("SELECT parcelas_pagas FROM loans WHERE id = %s", (lid,))[0]["parcelas_pagas"] == 0
    assert plan.get_month_plan()["livre"] == 4500.0


def test_parcela_debitada_com_valor_diferente_pergunta_ao_dono():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Financiamento", valor_parcela=500.0, primeiro_vencimento="2026-12-16")
    # Valor com pequeno reajuste/juros de atraso (R$ 530 = +6%): pergunta com valor_diferente=True.
    inbox.receive_notification(
        "com.nu.production", "Boleto pago", "Boleto de R$ 530,00 pago em Banco", "2026-12-15T10:00:00",
    )
    item = inbox.list_inbox()["items"][0]
    assert item["maybe_loan"] is not None
    assert item["maybe_loan"]["id"] == lid and item["maybe_loan"]["valor_diferente"] is True


# ─── Cenário 3, FR-053: Fatura atrasada com estimativa ───────────────────────

def test_cenario_3_fatura_atrasada_mostra_dias_e_estimativa_de_custo():
    _setup_base()
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.14, valor_atrasado=1000.0, data_compra="2026-10-15")
    invs = cc.get_card_invoices(cid)["invoices"]
    atrasada = next(i for i in invs if i["status"] == "atrasada")
    assert atrasada["dias_atraso"] > 0
    assert atrasada["custo_atraso"]["estimativa"] is True
    assert atrasada["custo_atraso"]["custo_por_dia"] > 0

    # Cartão sem taxa cadastrada usa média BCB e marca taxa_estimada=True.
    cid2 = _cria_cartao_com_atraso(name="Itaú Card", taxa=0.0, valor_atrasado=800.0, data_compra="2026-10-15")
    invs2 = cc.get_card_invoices(cid2)["invoices"]
    atrasada2 = next(i for i in invs2 if i["status"] == "atrasada")
    assert atrasada2["custo_atraso"]["estimativa"] is True and atrasada2["custo_atraso"]["taxa_estimada"] is True

    # Visão geral de dívidas traz tudo junto (FR-052).
    ov = debts.get_debts_overview()
    assert ov["tem_atrasada"] is True and ov["atrasadas_count"] == 2
    assert ov["total_devido"] == 1800.0


# ─── Cenário 4, FR-054: Parcelamento de fatura + Desfazer ────────────────────

def test_cenario_4_parcelamento_fatura_tira_atraso_entra_nos_meses_seguintes_e_desfaz():
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.14, valor_atrasado=1000.0, data_compra="2026-10-15")
    livre_dez_antes = plan.get_month_plan("2026-12")["livre"]
    saldo_conta_antes = run_select("SELECT balance_inicial FROM accounts WHERE id = 'acc1'")[0]["balance_inicial"]

    res = debts.create_invoice_installment_plan(
        card_id=cid, invoice_id="2026-11", num_parcelas=6, valor_parcela=200.0, taxa_juros_mensal=0.05,
        first_due="2027-01-05",
    )
    assert res["status"] == "ok" and res["undo_token"]

    # Fatura deixa de constar como atrasada e não mexe no livre de dezembro nem na conta!
    invs = cc.get_card_invoices(cid, months=6)["invoices"]
    f_nov = next(i for i in invs if i["id"] == "2026-11")
    assert f_nov["status"] == "parcelada" and f_nov["parcelamento"]["num_parcelas"] == 6
    assert plan.get_month_plan("2026-12")["livre"] == livre_dez_antes
    assert run_select("SELECT balance_inicial FROM accounts WHERE id = 'acc1'")[0]["balance_inicial"] == saldo_conta_antes

    # Parcelas entram nas faturas e no "livre" dos meses seguintes (jan/2027).
    assert plan.get_month_plan("2027-01")["agendado"] == 200.0
    assert plan.get_month_plan("2027-01")["livre"] == 4800.0
    # Total devido continua visível em Minhas dívidas (6x 200 = 1200).
    assert debts.get_debts_overview()["total_devido"] == 1200.0

    # Desfazer devolve a fatura para atrasada e limpa as parcelas futuras.
    assert debts.undo_debt_action(res["undo_token"])["status"] == "ok"
    invs_pos = cc.get_card_invoices(cid, months=6)["invoices"]
    assert next(i for i in invs_pos if i["id"] == "2026-11")["status"] == "atrasada"
    assert plan.get_month_plan("2027-01")["agendado"] == 0.0


# ─── Cenário 5, FR-055: Dívida com pessoa com/sem agenda e resolvida ─────────

def test_cenario_5_divida_com_pessoa_com_e_sem_agenda_e_resolvida_sem_gasto():
    _setup_base(renda=5000.0)
    # Sem data nem valor mensal: só aparece na lista, não entra no livre nem em a_pagar.
    p_sem = ploans.create_personal_loan("borrowed", "João", 600.0)["id"]
    assert plan.get_month_plan()["livre"] == 5000.0
    assert not any(a["id"] == p_sem for a in plan.get_month_plan()["a_pagar"])
    assert any(p["id"] == p_sem and p["entra_no_livre"] is False for p in debts.get_debts_overview()["pessoas"])

    # Com data e valor mensal: entra em a_pagar e no livre!
    p_com = ploans.create_personal_loan(
        "borrowed", "Maria", 1000.0, installments=5, due_date="2026-12-20", monthly_amount=200.0,
    )["id"]
    pl = plan.get_month_plan()
    assert pl["livre"] == 4800.0
    assert any(a["kind"] == "pessoa" and a["id"] == p_com and a["valor"] == 200.0 for a in pl["a_pagar"])

    # Pagar parte da Maria muda o livre em R$ 0 (mesmo sem lançar Despesa) e tem Desfazer!
    pag = ploans.register_personal_loan_payment(p_com, valor=200.0, data="2026-12-15")
    assert pag["status"] == "ok" and pag["undo_token"]
    assert plan.get_month_plan()["livre"] == 4800.0
    assert debts.undo_debt_action(pag["undo_token"])["status"] == "ok"
    assert plan.get_month_plan()["livre"] == 4800.0

    # Marcar João como perdoado/resolvido por fora: sai da lista sem lançar gasto, e Desfazer traz de volta!
    res = ploans.resolve_personal_loan(p_sem, motivo="Perdoado")
    assert res["status"] == "ok" and res["undo_token"]
    assert not any(p["id"] == p_sem for p in debts.get_debts_overview()["pessoas"])
    assert run_select("SELECT COUNT(*) AS n FROM transactions WHERE deleted = FALSE")[0]["n"] == 0
    assert debts.undo_debt_action(res["undo_token"])["status"] == "ok"
    assert any(p["id"] == p_sem for p in debts.get_debts_overview()["pessoas"])


# ─── Cenários 6, 7, 9, 10, 12, 13: Plano de dívidas completo + Delta R$ 0 ───

def test_cenarios_6_7_9_10_12_13_plano_congelado_pagar_delta_zero_minimo_e_bola_de_neve():
    _setup_base(renda=5000.0)
    run_dml(
        "INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
        "VALUES ('sub-f', 'Aluguel', 1500, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')"
    )
    # Dívida de R$ 8.000 no cartão Nubank (cenário 9, compra antiga de 5 meses atrás) + empréstimo menor de R$ 600.
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=8000.0, data_compra="2026-07-15")
    lid = _cria_emprestimo(name="Empréstimo Pequeno", valor_original=600.0, taxa=0.015, num_parcelas=3, valor_parcela=200.0)

    # Sem histórico recente de gastos -> pede gasto_dia_a_dia (FR-067).
    sim0 = debts.simulate_debt_plan()
    assert sim0["precisa_gasto_dia_a_dia"] is True and sim0["gasto_dia_a_dia_origem"] == "sem_historico"

    # Informando gasto do dia a dia R$ 1.000 -> renda 5000 - fixas 1500 - parcela 200 - dia 1000 - folga 500 = cabe 1800.
    sim = debts.simulate_debt_plan(gasto_dia_a_dia=1000.0)
    assert sim["precisa_gasto_dia_a_dia"] is False
    assert sim["capacidade"]["folga"] == 500.0 and sim["capacidade"]["cabe_extra"] == 1800.0
    assert [r["id"] for r in sim["ritmos"]] == ["leve", "equilibrado", "rapido"]
    assert sim["ritmo_marcado"] == "equilibrado"
    assert sim["comparacao_ordens"]["mais_cara"]["primeira_divida"] == "Nubank"
    assert sim["comparacao_ordens"]["menor_primeiro"]["primeira_divida"] == "Empréstimo Pequeno"
    assert sim["comparacao_ordens"]["economia_juros_mais_cara"] >= 0

    # Salvar plano com R$ 480/mês extra no cartão (cenário 9): livre desconta R$ 480 + R$ 200 parcela, NUNCA R$ 8.000!
    salvo = debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=480.0, gasto_dia_a_dia=1000.0)
    assert salvo["status"] == "ok" and salvo["undo_token"]
    # O plano guarda só o corte; a dívida antiga (R$ 8.000) aparece calculada em Minhas dívidas.
    assert set(salvo["plano"]["cartoes_congelados"][cid]) == {"name", "taxa_juros_mensal", "congelado_data", "congelado_em"}
    assert debts.get_debts_overview()["cartoes"][0]["saldo_congelado_plano"] == 8000.0

    p_antes = plan.get_month_plan()
    # 5000 renda - 1500 aluguel - 200 parcela emp - 480 parte cartão plano = 2820! (Nunca 5000 - 8000!)
    assert p_antes["dividas_plano_mes"] == 480.0
    assert p_antes["livre"] == 2820.0

    # Compra NOVA de R$ 50 no cartão entra no gasto do mês mas NÃO muda a dívida congelada do plano (FR-071)!
    tools.create_transaction("Café", 50.0, "Despesa", "Comer Fora", conta="Nubank", card_id=cid, data="2026-12-15")
    assert plan.get_month_plan()["livre"] == 2770.0
    assert debts.get_debts_overview()["cartoes"][0]["saldo_congelado_plano"] == 8000.0

    # Cenário 12 + SC-016: pagar a parte do mês do cartão (R$ 480 transferência) muda o livre em R$ 0!
    pag_card = debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2026-12-15")
    assert pag_card["status"] == "ok" and pag_card["saldo_restante"] == 7520.0
    assert plan.get_month_plan()["livre"] == 2770.0  # delta R$ 0!

    # Desfazer pagamento do cartão restaura tudo e mantém o livre em R$ 2.770!
    assert debts.undo_debt_action(pag_card["undo_token"])["status"] == "ok"
    assert plan.get_month_plan()["livre"] == 2770.0
    assert debts.get_debts_overview()["cartoes"][0]["saldo_congelado_plano"] == 8000.0

    # Cenário 7: quitar o empréstimo pequeno via amortização extra -> comemora e propõe bola de neve!
    quita_emp = debts.pay_debt_plan_part("emprestimo_extra", lid, valor=600.0, data="2026-12-15")
    assert quita_emp["status"] == "ok" and quita_emp["quitou"] is True
    assert quita_emp["celebracao"] and "Nubank" in quita_emp["celebracao"]
    assert quita_emp["proxima_divida"]["name"] == "Nubank"
    assert debts.undo_debt_action(quita_emp["undo_token"])["status"] == "ok"

    # Cenário 13: "Este mês só o mínimo" recalcula data sem falar em atraso e tem Desfazer!
    min_res = debts.set_debt_plan_month_mode("minimo")
    assert min_res["status"] == "ok" and min_res["modo"] == "minimo"
    assert "atraso" not in min_res["message"].lower()
    assert debts.undo_debt_action(min_res["undo_token"])["status"] == "ok"

    # Desfazer o plano inteiro desativa o plano.
    assert debts.undo_debt_action(salvo["undo_token"])["status"] == "ok"
    assert debts.get_debts_overview()["plano_ativo"] is None


# ─── Cenários 8 e 11 + Rotas HTTP + Toolset MCP ──────────────────────────────

def test_cenarios_8_e_11_rotas_rest_e_toolset(api):
    _setup_base(renda=2500.0)
    run_dml(
        "INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
        "VALUES ('sub-f', 'Aluguel', 1600, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')"
    )
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.15, valor_atrasado=5000.0, data_compra="2026-10-15")
    lid = _cria_emprestimo(name="Pessoal", valor_original=2000.0, taxa=0.02, num_parcelas=10, valor_parcela=220.0)
    ploans.create_personal_loan("borrowed", "Amigo", 500.0, due_date="2026-12-25", monthly_amount=100.0)

    # GET /debts
    r_ov = api.get(f"{F}/debts")
    assert r_ov.status_code == 200 and r_ov.json()["total_devido"] > 7000

    # Cenário 11: nenhum ritmo cobre juros de R$ 5.000 a 15%/mês (R$ 750/mês) com renda 2500 -> renegociar!
    r_plan = api.get(f"{F}/debts/plan?gasto_dia_a_dia=300")
    assert r_plan.status_code == 200
    body_plan = r_plan.json()
    assert body_plan["ritmos"] == [] and body_plan["renegociar_recomendado"] is True
    assert body_plan["minimo_para_cair"] > 750.0

    # POST /debts/renegotiation/compare
    r_comp = api.post(f"{F}/debts/renegotiation/compare", json={
        "proposta_parcelas": 24, "proposta_valor_parcela": 260.0, "debt_ids": [cid],
    })
    assert r_comp.status_code == 200
    assert r_comp.json()["proposta"]["total_pago"] == 6240.0

    # Cenário 8: GET /debts/pay-first
    r_first = api.get(f"{F}/debts/pay-first?valor_disponivel=500")
    assert r_first.status_code == 200
    nomes = [o["name"] for o in r_first.json()["ordem"]]
    assert nomes == ["Nubank", "Pessoal", "Amigo"]

    # POST /loans/{id}/payment + POST /loans/{id}/payment/undo
    r_pay = api.post(f"{F}/loans/{lid}/payment", json={"data": "2026-12-15"})
    assert r_pay.status_code == 201 and r_pay.json()["undo_token"]
    r_undo = api.post(f"{F}/loans/{lid}/payment/undo", json={"undo_token": r_pay.json()["undo_token"]})
    assert r_undo.status_code == 200

    # GET /loans/priority?strategy=menor_primeiro
    r_prio = api.get(f"{F}/loans/priority?strategy=menor_primeiro")
    assert r_prio.status_code == 200 and r_prio.json()["strategy"] == "menor_primeiro"

    # Todas as tools novas da US 10 estão no toolset do chat/MCP.
    nomes_tools = {f.__name__ for f in toolset.TOOLS}
    esperadas = {
        "get_debts_overview", "simulate_debt_plan", "save_debt_plan",
        "set_debt_plan_month_mode", "pay_debt_plan_part", "compare_renegotiation_offer",
        "what_to_pay_first", "create_invoice_installment_plan", "undo_debt_action",
        "undo_loan_payment", "resolve_personal_loan",
    }
    assert esperadas <= nomes_tools


# ─── Regressões da revisão rodada 1 (achados 1..7 + ajustes de tela) ─────────

def test_r2_achado1_fatura_no_inicio_usa_parte_do_plano_e_quitar_fora_zera_reserva():
    _setup_base(renda=5000.0)
    run_dml(
        "INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
        "VALUES ('sub-f', 'Aluguel', 1500, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')"
    )
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=8000.0, data_compra="2026-07-15")
    assert debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=480.0, gasto_dia_a_dia=1000.0)["status"] == "ok"

    # Início mostra só a parte do mês do plano (R$ 480), nunca a fatura atrasada inteira (R$ 8.000).
    p0 = plan.get_month_plan()
    fats = [a for a in p0["a_pagar"] if a["kind"] == "fatura"]
    assert len(fats) == 1 and fats[0]["valor"] == 480.0 and fats[0]["plano_divida"] is True
    assert p0["livre"] == 3020.0

    # Pagar R$ 480 pela tela Cartões (register_card_payment) abate o congelado, zera restante do mês e mantém delta R$ 0.
    r_parc = cc.register_card_payment(cid, 480.0, data="2026-12-15")
    assert r_parc["status"] == "ok"
    p_parc = plan.get_month_plan()
    assert p_parc["livre"] == 3020.0
    assert [a for a in p_parc["a_pagar"] if a["kind"] == "fatura"] == []
    ov_parc = debts.get_debts_overview()
    assert ov_parc["cartoes"][0]["saldo_congelado_plano"] == 7520.0
    assert ov_parc["cartoes"][0]["pago_mes"] == 480.0
    assert ov_parc["cartoes"][0]["parte_mes_restante"] == 0.0
    assert ov_parc["plano_ativo"]["mes_resolvido"] is True

    # Agora desfaz esse pagamento e quita a dívida INTEIRA de R$ 8.000 fora do plano: reserva zera em dez e jan!
    tools.delete_transfer(r_parc["transfer_id"])
    assert cc.register_card_payment(cid, 8000.0, data="2026-12-15")["status"] == "ok"
    assert plan.get_month_plan("2026-12")["dividas_plano_mes"] == 0.0
    assert plan.get_month_plan("2027-01")["dividas_plano_mes"] == 0.0
    assert debts.get_debts_overview()["total_devido"] == 0.0


def test_r2_achado2_amortizacao_extra_nao_apaga_parcela_normal_do_mes():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Carro", valor_parcela=500.0, primeiro_vencimento="2026-12-20")
    assert plan.get_month_plan()["livre"] == 4500.0

    r = debts.pay_debt_plan_part("emprestimo_extra", lid, valor=1000.0, data="2026-12-15")
    assert r["status"] == "ok"
    p1 = plan.get_month_plan()
    assert p1["emprestimos_pendentes"] == 500.0
    assert p1["livre"] == 3500.0
    assert any(a["kind"] == "emprestimo" and a["id"] == lid for a in p1["a_pagar"])


def test_r2_achado3_parcela_atrasada_mes_anterior_entra_no_livre_e_quita_mais_antiga(hoje):
    _setup_base(renda=5000.0)
    hoje(2026, 12, 3)
    lid = _cria_emprestimo(name="Carro", valor_parcela=500.0, primeiro_vencimento="2026-10-20", parcelas_pagas=1)

    p0 = plan.get_month_plan()
    # Nov (atrasada) + Dez (pendente) = R$ 1.000 comprometidos até o fim de dezembro.
    assert p0["emprestimos_pendentes"] == 1000.0
    assert p0["livre"] == 4000.0
    emp_a_pagar = [a for a in p0["a_pagar"] if a["kind"] == "emprestimo"]
    assert any(a["due"] == "2026-11-20" and a["status"] == "atrasada" for a in emp_a_pagar)

    # Pagar uma parcela quita a atrasada de novembro (2026-11-20), não a de dezembro!
    r = loans.register_loan_payment(lid, data="2026-12-03")
    assert r["status"] == "ok" and r["loan_due"] == "2026-11-20"
    p1 = plan.get_month_plan()
    assert p1["livre"] == 4000.0  # delta R$ 0!
    assert p1["emprestimos_pendentes"] == 500.0
    assert debts.get_debts_overview()["emprestimos"][0]["proximo_vencimento"] == "2026-12-20"


def test_r2_achado4_pessoa_extra_com_despesa_mantem_delta_zero():
    _setup_base(renda=5000.0)
    pid = ploans.create_personal_loan(
        "borrowed", "Maria", 1000.0, installments=5, due_date="2026-12-20", monthly_amount=200.0,
    )["id"]
    assert debts.save_debt_plan(ritmo="personalizado", ordem="menor_primeiro", extra_mensal=100.0, gasto_dia_a_dia=1000.0)["status"] == "ok"

    p0 = plan.get_month_plan()
    assert p0["livre"] == 4700.0 and p0["emprestimos_pendentes"] == 200.0 and p0["dividas_plano_mes"] == 100.0

    r = debts.pay_debt_plan_part("pessoa", pid, valor=300.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
    assert r["status"] == "ok"
    p1 = plan.get_month_plan()
    assert p1["livre"] == 4700.0  # delta R$ 0: extra não contou duas vezes!
    assert p1["dividas_plano_mes"] == 0.0 and p1["gasto"] == 300.0


def test_r2_achado5_desfazer_fora_de_ordem_preserva_pagamentos_posteriores():
    _setup_base(renda=5000.0)
    run_dml(
        "INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
        "VALUES ('sub-f', 'Aluguel', 1500, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')"
    )
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=8000.0, data_compra="2026-07-15")
    lid = _cria_emprestimo(name="Carro", valor_original=6000.0, valor_parcela=500.0, primeiro_vencimento="2026-12-20")
    pid = ploans.create_personal_loan("borrowed", "Maria", 1000.0, installments=5, due_date="2026-12-20", monthly_amount=200.0)["id"]
    debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=480.0, gasto_dia_a_dia=1000.0)

    # 1) Cartão: dois pagamentos, desfaz o primeiro -> segundo pagamento de 300 continua no congelado (7700)!
    pa = debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2026-12-15")
    pb = debts.pay_debt_plan_part("cartao", cid, valor=300.0, data="2026-12-15")
    assert debts.undo_debt_action(pa["undo_token"])["status"] == "ok"
    c = debts.get_debts_overview()["cartoes"][0]
    assert c["saldo_congelado_plano"] == 7700.0 and c["saldo_divida_atual"] == 7700.0

    # 2) Editar plano -> pagar 200 -> desfazer edição do plano -> pagamento de 200 NÃO some (7500)!
    edit_plan = debts.save_debt_plan(ritmo="personalizado", ordem="menor_primeiro", extra_mensal=600.0, gasto_dia_a_dia=1000.0)
    debts.pay_debt_plan_part("cartao", cid, valor=200.0, data="2026-12-15")
    assert debts.undo_debt_action(edit_plan["undo_token"])["status"] == "ok"
    assert debts.get_debts_overview()["cartoes"][0]["saldo_congelado_plano"] == 7500.0

    # 3) Pessoa: paga 200, paga 300, desfaz o de 200 -> paid_amount fica 300!
    ma = ploans.register_personal_loan_payment(pid, valor=200.0, data="2026-12-15")
    ploans.register_personal_loan_payment(pid, valor=300.0, data="2026-12-16")
    assert debts.undo_debt_action(ma["undo_token"])["status"] == "ok"
    assert float(run_select("SELECT paid_amount FROM personal_loans WHERE id = %s", (pid,))[0]["paid_amount"]) == 300.0

    # 4) Empréstimo extra: paga 200, paga 300, desfaz o de 200 -> amortizacao_extra fica 300!
    ea = debts.pay_debt_plan_part("emprestimo_extra", lid, valor=200.0, data="2026-12-15")
    debts.pay_debt_plan_part("emprestimo_extra", lid, valor=300.0, data="2026-12-16")
    assert debts.undo_debt_action(ea["undo_token"])["status"] == "ok"
    assert float(run_select("SELECT amortizacao_extra FROM loans WHERE id = %s", (lid,))[0]["amortizacao_extra"]) == 300.0
    assert pb["status"] == "ok"


def test_r2_achado6_e_7_debts_pago_mes_e_duas_faturas_atrasadas():
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.10, valor_atrasado=1000.0, data_compra="2026-09-15")
    # Segunda fatura atrasada (mais nova, menos dias de atraso).
    tools.create_transaction("Outra antiga", 1000.0, "Despesa", "Lazer", conta="Nubank", card_id=cid, data="2026-10-15")

    invs = cc.get_card_invoices(cid)["invoices"]
    atrasadas = [i for i in invs if i["status"] == "atrasada"]
    assert len(atrasadas) == 2
    soma_individual = round(sum(i["custo_atraso"]["custo_acumulado"] for i in atrasadas), 2)

    ov0 = debts.get_debts_overview()
    assert ov0["cartoes"][0]["custo_atraso"]["custo_acumulado"] == pytest.approx(soma_individual, abs=0.02)
    # Sem plano ativo, fatura atrasada à vista não entra como "por mês" recorrente (achado 8 da tela).
    assert ov0["total_por_mes"] == 0.0 and ov0["total_atrasado_avista"] == 2000.0

    # Com plano ativo de 480: /debts mostra pago_mes e parte_mes_restante antes e depois de pagar.
    debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=480.0, gasto_dia_a_dia=1000.0)
    ov1 = debts.get_debts_overview()
    assert ov1["pago_mes_total"] == 0.0 and ov1["plano_ativo"]["parte_mes_restante"] == 480.0
    assert ov1["plano_ativo"]["mes_resolvido"] is False
    assert ov1["proximo_passo_mes"]["valor_restante"] == 480.0

    debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2026-12-15")
    ov2 = debts.get_debts_overview()
    assert ov2["pago_mes_total"] == 480.0
    assert ov2["plano_ativo"]["pago_mes"] == 480.0
    assert ov2["plano_ativo"]["parte_mes_restante"] == 0.0
    assert ov2["plano_ativo"]["mes_resolvido"] is True
    assert ov2["proximo_passo_mes"] is None


def test_r2_tela_desconto_folha_sem_conta_patch_folha_e_valor_liberado(api):
    _setup_base(renda=5000.0)
    # Cadastrar empréstimo com desconto em folha sem informar conta deve funcionar (201).
    r_new = api.post(f"{F}/loans", json={
        "nome": "Consignado Folha", "tipo": "consignado", "sistema": "PRICE",
        "valor_original": 3000.0, "taxa_juros_mensal": 0.015, "prazo_meses": 10,
        "parcelas_pagas": 0, "valor_parcela": 325.0, "data_inicio": "2026-12-20",
        "conta": "", "desconto_folha": True,
    })
    assert r_new.status_code == 201, r_new.text
    lid_folha = r_new.json()["id"]
    assert plan.get_month_plan()["desconto_folha"] == 325.0

    # PATCH /loans/{id} aceita alterar desconto_folha informando a conta de débito.
    assert api.patch(f"{F}/loans/{lid_folha}", json={"desconto_folha": False, "conta": "Itau"}).status_code == 200
    assert plan.get_month_plan()["desconto_folha"] == 0.0
    assert plan.get_month_plan()["emprestimos_pendentes"] == 325.0

    # Quitar empréstimo por amortização extra devolve valor_liberado_mensal == parcela mensal.
    lid = _cria_emprestimo(name="Curto", valor_original=600.0, taxa=0.01, num_parcelas=3, valor_parcela=205.0)
    r_q = debts.pay_debt_plan_part("emprestimo_extra", lid, valor=600.0, data="2026-12-15")
    assert r_q["quitou"] is True and r_q["valor_liberado_mensal"] == 205.0


def test_r3_proximo_passo_e_parte_mes_ignoram_parcela_mes_seguinte():
    """(1) proximo_passo_mes e parte_mes_restante não incluem parcela que só vence no mês seguinte."""
    _setup_base(renda=5000.0)
    # 1) Empréstimo que só começa em janeiro/2027 (hoje é 2026-12-15).
    lid_jan = _cria_emprestimo(
        name="Curso Janeiro", valor_original=3000.0, taxa=0.01, num_parcelas=6,
        valor_parcela=520.0, primeiro_vencimento="2027-01-10",
    )
    # 2) Fatura atrasada recém-parcelada com 1ª parcela em janeiro/2027.
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.12, valor_atrasado=1200.0, data_compra="2026-10-15")
    invs = cc.get_card_invoices(cid)["invoices"]
    atrasada = next(i for i in invs if i["status"] == "atrasada")
    r_parc = debts.create_invoice_installment_plan(
        cid, atrasada["id"], num_parcelas=4, valor_parcela=330.0, first_due="2027-01-10",
    )
    assert r_parc["status"] == "ok"
    # 3) Dívida com pessoa marcada só para janeiro/2027.
    pid = ploans.create_personal_loan("borrowed", "Lucas", 400.0, installments=1, due_date="2027-01-15")["id"]

    ov = debts.get_debts_overview()
    assert ov["parte_mes_restante_total"] == 0.0
    assert ov["proximo_passo_mes"] is None
    emp = next(e for e in ov["emprestimos"] if e["id"] == lid_jan)
    car = next(c for c in ov["cartoes"] if c["id"] == cid)
    pes = next(p for p in ov["pessoas"] if p["id"] == pid)
    assert emp["parte_mes_plano"] == 0.0 and emp["parte_mes_restante"] == 0.0
    assert car["parte_mes_plano"] == 0.0 and car["parte_mes_restante"] == 0.0 and car["valor_por_mes"] == 330.0
    assert pes["parte_mes_plano"] == 0.0 and pes["parte_mes_restante"] == 0.0 and pes["proximo_vencimento"] == "2027-01-15"

    # Com plano ativo de extra = 0 (só parcelas): ainda não há nada para pagar em dezembro!
    assert debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=0.0, gasto_dia_a_dia=1000.0)["status"] == "ok"
    ov_plan = debts.get_debts_overview()
    assert ov_plan["proximo_passo_mes"] is None
    assert ov_plan["plano_ativo"]["parte_mes_restante"] == 0.0
    assert ov_plan["plano_ativo"]["mes_resolvido"] is True


def test_r3_patch_emprestimo_conta_folha_para_debito_com_desfazer(api):
    """(2) PATCH /loans/{id} aceita conta para sair da folha, permite pagar parcela e tem Desfazer."""
    _setup_base(renda=5000.0)
    r_new = api.post(f"{F}/loans", json={
        "nome": "Consignado Banco", "tipo": "consignado", "sistema": "PRICE",
        "valor_original": 3000.0, "taxa_juros_mensal": 0.015, "prazo_meses": 10,
        "parcelas_pagas": 0, "valor_parcela": 325.0, "data_inicio": "2026-12-20",
        "conta": "", "desconto_folha": True,
    })
    assert r_new.status_code == 201
    lid = r_new.json()["id"]

    # Sem conta, voltar para débito em conta deve recusar (400) em vez de deixar contrato quebrado.
    r_sem_conta = api.patch(f"{F}/loans/{lid}", json={"desconto_folha": False})
    assert r_sem_conta.status_code == 400

    # Informando a conta, volta para débito em conta e devolve undo_token.
    r_patch = api.patch(f"{F}/loans/{lid}", json={"desconto_folha": False, "conta": "Itau"})
    assert r_patch.status_code == 200, r_patch.text
    body = r_patch.json()
    assert body["conta"] == "Itau" and body["account_id"] == "acc1" and body["desconto_folha"] is False
    undo_patch = body["undo_token"]
    assert undo_patch

    # Agora pagar a parcela funciona (201) na conta Itau (antes dava 400)!
    r_pay = api.post(f"{F}/loans/{lid}/payment", json={"data": "2026-12-15"})
    assert r_pay.status_code == 201, r_pay.text
    assert api.post(f"{F}/loans/{lid}/payment/undo", json={"undo_token": r_pay.json()["undo_token"]}).status_code == 200

    # Desfazer do PATCH devolve exatamente para folha de pagamento sem conta.
    r_undo = api.post(f"{F}/debts/undo", json={"undo_token": undo_patch})
    assert r_undo.status_code == 200
    row = run_select("SELECT desconto_folha, conta, account_id FROM loans WHERE id = %s", (lid,))[0]
    assert row["desconto_folha"] is True and row["conta"] == "Folha de pagamento" and row["account_id"] is None
    assert plan.get_month_plan()["desconto_folha"] == 325.0

    # Idempotente ao repetir o Desfazer.
    assert api.post(f"{F}/debts/undo", json={"undo_token": undo_patch}).status_code == 200


def test_r3_valor_liberado_mensal_cartao_usa_parte_mensal_combinada():
    """(3) Quitar cartão devolve a parte mensal combinada no plano (ou 0 sem plano), nunca o pagamento inteiro."""
    _setup_base(renda=6000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.10, valor_atrasado=2000.0, data_compra="2026-10-15")
    _cria_emprestimo(name="Carro", valor_original=6000.0, taxa=0.015, num_parcelas=12, valor_parcela=550.0)

    r_plan = debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=480.0, gasto_dia_a_dia=1000.0)
    assert r_plan["status"] == "ok"

    # Paga os R$ 2.000 inteiros de uma vez: quitou, mas o valor mensal liberado é R$ 480 (combinado), não R$ 2.000!
    r_quit = debts.pay_debt_plan_part("cartao", cid, valor=2000.0, data="2026-12-15")
    assert r_quit["status"] == "ok" and r_quit["quitou"] is True
    assert r_quit["valor_liberado_mensal"] == 480.0
    assert "480.00" in (r_quit["celebracao"] or "")
    assert "2000.00" not in (r_quit["celebracao"] or "")

    # Desfaz pagamento e desfaz plano -> quitar cartão SEM plano devolve valor_liberado_mensal == 0.0.
    assert debts.undo_debt_action(r_quit["undo_token"])["status"] == "ok"
    assert debts.undo_debt_action(r_plan["undo_token"])["status"] == "ok"
    r_sem_plano = debts.pay_debt_plan_part("cartao", cid, valor=2000.0, data="2026-12-15")
    assert r_sem_plano["status"] == "ok" and r_sem_plano["quitou"] is True
    assert r_sem_plano["valor_liberado_mensal"] == 0.0


# ─── Revisão R2 do cálculo (rodada 4): cartão no plano x faturas novas, folha e Desfazer da edição ───

def _plano_so_cartao(extra: float) -> dict:
    """Plano personalizado com aluguel cadastrado (o que cabe no mês fica positivo)."""
    run_dml(
        "INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
        "VALUES ('sub-f', 'Aluguel', 1500, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')"
    )
    s = debts.save_debt_plan(ritmo="personalizado", ordem="mais_cara", extra_mensal=extra, gasto_dia_a_dia=1000.0)
    assert s["status"] == "ok", s
    return s


def _fatura_normal(p: dict, cid: str) -> list[dict]:
    """Faturas do cartão em "A pagar" que não são a parte do mês do plano."""
    return [a for a in p["a_pagar"] if a["kind"] == "fatura" and a["id"] == cid and not a.get("plano_divida")]


def test_r4_fatura_de_compra_nova_em_cartao_congelado_volta_para_a_pagar_e_nao_abate_o_plano(hoje):
    """(A) Compra depois do plano vira fatura normal em "A pagar"; pagá-la não abate a dívida congelada."""
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=8000.0, data_compra="2026-07-15")
    _plano_so_cartao(extra=480.0)

    # Compra nova em 20/12 cai na fatura que fecha 06/01 e vence 13/01.
    hoje(2026, 12, 20)
    assert tools.create_transaction("Mercado", 300.0, "Despesa", "Supermercado", conta="Nubank", card_id=cid, data="2026-12-20")["status"] == "ok"
    hoje(2027, 1, 8)
    p0 = plan.get_month_plan()
    novas = _fatura_normal(p0, cid)
    assert [(a["valor"], a["due"], a["invoice"], a["status"]) for a in novas] == [(300.0, "2027-01-13", "2027-01", "pendente")]
    parte = [a for a in p0["a_pagar"] if a["kind"] == "fatura" and a.get("plano_divida")]
    assert [a["valor"] for a in parte] == [480.0]

    # Pagar a fatura nova pela tela Cartões: some de "A pagar", a dívida congelada continua 8.000 e a parte do mês, 480.
    assert cc.register_card_payment(cid, 300.0, data="2027-01-08")["status"] == "ok"
    p1 = plan.get_month_plan()
    ov1 = debts.get_debts_overview()
    car1 = next(c for c in ov1["cartoes"] if c["id"] == cid)
    assert _fatura_normal(p1, cid) == []
    assert car1["saldo_congelado_plano"] == 8000.0
    assert car1["parte_mes_restante"] == 480.0 and car1["pago_mes"] == 0.0
    assert [a["valor"] for a in p1["a_pagar"] if a.get("plano_divida")] == [480.0]
    assert p1["livre"] == p0["livre"]  # pagar fatura é transferência: R$ 0 no livre

    # Pela parte do plano, abate a dívida congelada; pagamento solto sem fatura nova fechada também abate.
    assert debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2027-01-08")["status"] == "ok"
    assert cc.register_card_payment(cid, 200.0, data="2027-01-08")["status"] == "ok"
    car2 = next(c for c in debts.get_debts_overview()["cartoes"] if c["id"] == cid)
    assert car2["saldo_congelado_plano"] == 7320.0
    assert plan.get_month_plan()["livre"] == p0["livre"]

    # Fatura nova vencida e não paga entra como atrasada e acende o atalho do Início.
    hoje(2027, 1, 20)
    assert tools.create_transaction("Farmácia", 90.0, "Despesa", "Saúde", conta="Nubank", card_id=cid, data="2027-01-20")["status"] == "ok"
    hoje(2027, 2, 14)
    p3 = plan.get_month_plan()
    assert [(a["valor"], a["status"]) for a in _fatura_normal(p3, cid)] == [(90.0, "atrasada")]
    assert p3["tem_divida_atrasada"] is True


def test_r4_cartao_congelado_quitado_segue_mostrando_faturas_novas(hoje):
    """(A) Depois de quitar a dívida congelada, as faturas das compras novas continuam em "A pagar"."""
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=1000.0, data_compra="2026-07-15")
    _plano_so_cartao(extra=1500.0)
    assert debts.pay_debt_plan_part("cartao", cid, valor=1000.0, data="2026-12-15")["quitou"] is True

    hoje(2026, 12, 20)
    assert tools.create_transaction("Mercado", 300.0, "Despesa", "Supermercado", conta="Nubank", card_id=cid, data="2026-12-20")["status"] == "ok"
    hoje(2027, 1, 8)
    p = plan.get_month_plan()
    assert [(a["valor"], a["due"]) for a in _fatura_normal(p, cid)] == [(300.0, "2027-01-13")]
    assert p["dividas_plano_mes"] == 0.0
    # Pagar a fatura nova a tira da lista; o cartão quitado no plano não volta a reservar nada.
    assert cc.register_card_payment(cid, 300.0, data="2027-01-08")["status"] == "ok"
    p2 = plan.get_month_plan()
    assert _fatura_normal(p2, cid) == [] and p2["dividas_plano_mes"] == 0.0


def test_r4_emprestimo_em_folha_anda_pela_data_e_troca_para_conta_sem_cobrar_meses_passados(hoje):
    """(B) Consignado em folha: parcelas vencidas contam como pagas; trocar para conta não cria atrasadas nem mexe no livre."""
    _setup_base(renda=5000.0)
    r = loans.register_loan(
        name="Consignado", tipo="consignado", sistema_amortizacao="PRICE", valor_original=9600.0,
        taxa_juros_mensal=0.015, num_parcelas=24, parcelas_pagas=0, valor_parcela=480.0,
        primeiro_vencimento="2026-01-05", conta="", desconto_folha=True,
    )
    assert r["status"] == "ok", r
    lid = r["id"]
    row = run_select("SELECT * FROM loans WHERE id = %s", (lid,))[0]
    saldo_12 = loans.loan_balance_value({**row, "parcelas_pagas": 12})
    assert saldo_12 < 9600.0

    # Em 15/12 já saíram do salário 12 parcelas (jan a dez): saldo, término e próxima parcela andam sozinhos.
    p0 = plan.get_month_plan()
    assert p0["desconto_folha"] == 480.0 and p0["livre"] == 4520.0
    emp0 = next(e for e in debts.get_debts_overview()["emprestimos"] if e["id"] == lid)
    assert emp0["parcelas_pagas"] == 12 and emp0["parcelas_restantes"] == 12
    assert emp0["saldo"] == saldo_12
    assert emp0["proximo_vencimento"] == "2027-01-05" and emp0["data_termino"] == "2027-12"
    lista = next(x for x in loans.list_loans()["loans"] if x["id"] == lid)
    assert lista["parcelas_pagas"] == 12 and lista["saldo_devedor"] == saldo_12
    assert loans.get_loan_balance(lid)["parcelas_restantes"] == 12

    # Trocar para débito em conta: grava as 12 como pagas e o livre de dezembro não muda (a de 05/12 já saiu da renda).
    u = loans.update_loan(lid, desconto_folha=False, conta="Itau")
    assert u["status"] == "ok" and u["parcelas_pagas"] == 12, u
    p1 = plan.get_month_plan()
    assert p1["emprestimos_pendentes"] == 0.0 and p1["desconto_folha"] == 480.0 and p1["livre"] == 4520.0
    assert not any(a["kind"] == "emprestimo" for a in p1["a_pagar"])
    emp1 = next(e for e in debts.get_debts_overview()["emprestimos"] if e["id"] == lid)
    assert emp1["saldo"] == saldo_12 and emp1["atrasada"] is False

    # Em janeiro a parcela 13 sai da conta: entra em "A pagar" e no livre, sem desconto na renda.
    hoje(2027, 1, 2)
    pj = plan.get_month_plan()
    assert pj["desconto_folha"] == 0.0 and pj["emprestimos_pendentes"] == 480.0
    assert [(a["due"], a["parcela_numero"], a["status"]) for a in pj["a_pagar"] if a["kind"] == "emprestimo"] == [
        ("2027-01-05", 13, "pendente"),
    ]

    # Desfazer a troca volta para a folha, com o contador de antes.
    hoje(2026, 12, 15)
    assert debts.undo_debt_action(u["undo_token"])["status"] == "ok"
    back = run_select("SELECT parcelas_pagas, desconto_folha, account_id, folha_ate FROM loans WHERE id = %s", (lid,))[0]
    assert back["parcelas_pagas"] == 0 and back["desconto_folha"] is True and back["account_id"] is None and back["folha_ate"] is None
    p2 = plan.get_month_plan()
    assert p2["desconto_folha"] == 480.0 and p2["livre"] == 4520.0


def test_r4_troca_folha_para_conta_antes_do_vencimento_do_mes_mantem_livre(hoje):
    """(B) Trocando antes da parcela do mês, ela passa a sair da conta: vira "A pagar" com o mesmo livre."""
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Consignado", tipo="consignado", valor_original=6000.0, num_parcelas=12,
                           valor_parcela=550.0, primeiro_vencimento="2026-10-20", desconto_folha=True)
    assert plan.get_month_plan()["livre"] == 4450.0
    assert loans.update_loan(lid, desconto_folha=False, conta="Itau")["status"] == "ok"
    p = plan.get_month_plan()
    assert p["livre"] == 4450.0 and p["desconto_folha"] == 0.0 and p["emprestimos_pendentes"] == 550.0
    assert [(a["due"], a["status"]) for a in p["a_pagar"] if a["kind"] == "emprestimo"] == [("2026-12-20", "pendente")]
    # 20/10 e 20/11 já saíram do salário; 20/12 ainda não.
    assert run_select("SELECT parcelas_pagas FROM loans WHERE id = %s", (lid,))[0]["parcelas_pagas"] == 2


def test_r4_desfazer_edicao_de_emprestimo_preserva_o_que_aconteceu_depois(hoje):
    """(C) Desfazer a edição volta só os campos mudados; parcela paga depois e nome trocado depois ficam."""
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(name="Carro", valor_parcela=500.0, primeiro_vencimento="2026-12-20")

    # Cenário da revisão: edita só a nota, paga a parcela e desfaz a edição.
    u = loans.update_loan(lid, notes="nota")
    pago = loans.register_loan_payment(lid, data="2026-12-15")
    assert pago["status"] == "ok"
    assert debts.undo_debt_action(u["undo_token"])["status"] == "ok"
    row = run_select("SELECT parcelas_pagas, notes FROM loans WHERE id = %s", (lid,))[0]
    assert row["parcelas_pagas"] == 1 and row["notes"] is None

    # Nome trocado de novo depois da edição: o Desfazer da primeira não apaga a troca mais nova.
    u1 = loans.update_loan(lid, name="Carro Onix")
    assert loans.update_loan(lid, name="Onix 2020")["status"] == "ok"
    assert debts.undo_debt_action(u1["undo_token"])["status"] == "ok"
    assert run_select("SELECT name FROM loans WHERE id = %s", (lid,))[0]["name"] == "Onix 2020"

    # Corrigir o contador e pagar depois: o Desfazer volta só a diferença da correção.
    u2 = loans.update_loan(lid, parcelas_pagas=3)
    assert loans.register_loan_payment(lid, data="2026-12-15")["status"] == "ok"  # 3 -> 4
    assert debts.undo_debt_action(u2["undo_token"])["status"] == "ok"
    assert run_select("SELECT parcelas_pagas FROM loans WHERE id = %s", (lid,))[0]["parcelas_pagas"] == 2

    # Folha -> conta, paga a parcela do mês e desfaz a troca: a parcela paga continua contada e viva.
    lid2 = _cria_emprestimo(name="Consignado", tipo="consignado", valor_original=6000.0, num_parcelas=12,
                            valor_parcela=550.0, primeiro_vencimento="2026-10-20", desconto_folha=True)
    livre0 = plan.get_month_plan()
    u3 = loans.update_loan(lid2, desconto_folha=False, conta="Itau")
    pago2 = loans.register_loan_payment(lid2, data="2026-12-15")
    assert pago2["status"] == "ok" and pago2["parcelas_pagas"] == 3
    assert debts.undo_debt_action(u3["undo_token"])["status"] == "ok"
    row2 = run_select("SELECT parcelas_pagas, desconto_folha FROM loans WHERE id = %s", (lid2,))[0]
    assert row2["parcelas_pagas"] == 1 and row2["desconto_folha"] is True
    assert run_select("SELECT deleted FROM transactions WHERE id = %s", (pago2["transaction_id"],))[0]["deleted"] is False
    # A parcela de dezembro foi paga pela conta (despesa viva): sai da folha deste mês, e o livre fica igual.
    p = plan.get_month_plan()
    assert p["livre"] == livre0["livre"] and p["gasto"] == livre0["gasto"] + 550.0


# ─── Desenho novo do plano: uma conta só por cartão (E1..E3, P1, P2, SAC, Desfazer, H1..H4) ───

def _compra(cid: str, valor: float, dia: str, tipo: str = "Despesa") -> str:
    """Lançar compra (ou estorno, com ``tipo="Receita"``) no cartão de teste e devolver o ID."""
    r = tools.create_transaction("Mercado", valor, tipo, "Supermercado", conta="Nubank", card_id=cid, data=dia)
    assert r["status"] == "ok", r
    return r["id"]


def _cartao(cid: str) -> dict:
    """Cartão como aparece em Minhas dívidas."""
    return next(c for c in debts.get_debts_overview()["cartoes"] if c["id"] == cid)


def _parte_do_plano(p: dict, cid: str) -> list[dict]:
    """Itens de "A pagar" que são a parte do mês do plano para o cartão."""
    return [a for a in p["a_pagar"] if a["kind"] == "fatura" and a["id"] == cid and a.get("plano_divida")]


def _cartao_no_plano(valor: float = 8000.0, extra: float = 480.0, data_compra: str = "2026-07-15") -> str:
    """Criar o cartão com dívida antiga e salvar o plano em 15/12/2026."""
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=valor, data_compra=data_compra)
    _plano_so_cartao(extra=extra)
    return cid


def _consignado(sistema: str = "PRICE", valor_original: float = 9600.0, taxa: float = 0.015, n: int = 24,
                parcela: float = 480.0, venc: str = "2026-01-05", conta: str = "", folha: bool = True) -> str:
    """Cadastrar um empréstimo em folha (ou em conta) e devolver o ID."""
    r = loans.register_loan(
        name="Consignado", tipo="consignado", sistema_amortizacao=sistema, valor_original=valor_original,
        taxa_juros_mensal=taxa, num_parcelas=n, parcelas_pagas=0, valor_parcela=parcela,
        primeiro_vencimento=venc, conta=conta, desconto_folha=folha,
    )
    assert r["status"] == "ok", r
    return r["id"]


def test_e1_estorno_de_compra_nova_nao_cria_fatura_fantasma(hoje):
    cid = _cartao_no_plano()
    hoje(2027, 1, 8)
    _compra(cid, 300.0, "2026-12-20")
    _compra(cid, 300.0, "2026-12-22", tipo="Receita")
    assert _fatura_normal(plan.get_month_plan(), cid) == []
    # Pagar a parte do mês pela tela Cartões abate tudo na dívida antiga.
    assert cc.register_card_payment(cid, 480.0, data="2027-01-08")["status"] == "ok"
    car = _cartao(cid)
    assert (car["pago_mes"], car["parte_mes_restante"], car["saldo_congelado_plano"]) == (480.0, 0.0, 7520.0)


def test_e2_estorno_com_divida_antiga_quitada_nao_acende_atraso(hoje):
    cid = _cartao_no_plano(valor=1000.0, extra=1500.0)
    assert debts.pay_debt_plan_part("cartao", cid, valor=1000.0, data="2026-12-15")["quitou"] is True
    hoje(2027, 1, 14)
    _compra(cid, 300.0, "2026-12-20")
    _compra(cid, 300.0, "2026-12-22", tipo="Receita")
    p = plan.get_month_plan()
    assert _fatura_normal(p, cid) == [] and p["tem_divida_atrasada"] is False
    assert all(i["restante"] == 0.0 for i in cc.get_card_invoices(cid)["invoices"])


def test_e3_estorno_de_compra_antiga_mais_compra_nova_cobra_a_divida_real(hoje):
    cid = _cartao_no_plano()
    hoje(2027, 1, 8)
    _compra(cid, 1000.0, "2026-12-20", tipo="Receita")
    _compra(cid, 1000.0, "2026-12-21")
    car = _cartao(cid)
    assert (car["saldo_congelado_plano"], car["saldo_divida_atual"]) == (7000.0, 8000.0)
    assert [a["valor"] for a in _fatura_normal(plan.get_month_plan(), cid)] == [1000.0]


def test_p1_pagar_pelo_plano_com_fatura_nova_fechada_devolve_o_mesmo_saldo_da_tela(hoje):
    cid = _cartao_no_plano()
    hoje(2027, 1, 8)
    _compra(cid, 300.0, "2026-12-20")
    livre = plan.get_month_plan()["livre"]
    r = debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2027-01-08")
    assert r["saldo_restante"] == 7520.0 == _cartao(cid)["saldo_congelado_plano"]
    # Uma anotação só: a marca está na própria transferência e o mês não guarda pagamento de cartão.
    fontes = run_select("SELECT DISTINCT source FROM transactions WHERE transfer_id = %s", (r["transfer_id"],))
    assert [f["source"] for f in fontes] == ["plano_dividas"]
    assert run_select("SELECT 1 FROM nami_debt_plan_months WHERE pagamentos <> '[]'::jsonb") == []
    p = plan.get_month_plan()
    assert p["livre"] == livre and [a["valor"] for a in _fatura_normal(p, cid)] == [300.0]


def test_p2_quitar_pelo_plano_com_fatura_nova_fechada_comemora(hoje):
    cid = _cartao_no_plano(valor=480.0)
    hoje(2027, 1, 8)
    _compra(cid, 300.0, "2026-12-20")
    r = debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2027-01-08")
    assert (r["saldo_restante"], r["quitou"], r["valor_liberado_mensal"]) == (0.0, True, 480.0)
    assert r["celebracao"]


def test_reserva_do_mes_usa_so_a_parte_que_abateu_a_divida_antiga(hoje):
    """Pagar 600 pelo plano com 480 de dívida antiga: 120 vão para a compra nova, que já está no gasto."""
    cid = _cartao_no_plano(valor=480.0)
    hoje(2027, 1, 8)
    _compra(cid, 300.0, "2026-12-20")
    antes = plan.get_month_plan()
    assert debts.pay_debt_plan_part("cartao", cid, valor=600.0, data="2027-01-08")["quitou"] is True
    depois = plan.get_month_plan()
    assert depois["dividas_plano_mes"] == antes["dividas_plano_mes"] == 480.0 and depois["livre"] == antes["livre"]
    assert [a["valor"] for a in _fatura_normal(depois, cid)] == [180.0]


def test_sac_em_folha_desconta_a_parcela_do_mes_e_trocar_para_conta_nao_mexe_no_livre():
    _setup_base(renda=5000.0)
    lid = _consignado("SAC", 12000.0, 0.02, 12, 1240.0)
    # Dezembro é a 12ª parcela: 1.000 de amortização + 20 de juros.
    antes = plan.get_month_plan()
    assert antes["desconto_folha"] == 1020.0
    assert loans.update_loan(lid, desconto_folha=False, conta="Itau")["status"] == "ok"
    assert plan.get_month_plan()["livre"] == antes["livre"] == 3980.0


def test_h4_sac_em_conta_usa_o_valor_de_cada_parcela(hoje):
    _setup_base(renda=5000.0)
    lid = _consignado("SAC", 12000.0, 0.02, 12, 1240.0, venc="2026-12-20", conta="Itau", folha=False)
    assert plan.get_month_plan("2027-11")["emprestimos_pendentes"] == 1020.0
    # Duas em aberto no mesmo mês (dezembro atrasada e janeiro): 1.240 + 1.220, na lista e nas somas.
    hoje(2027, 1, 15)
    p = plan.get_month_plan()
    assert [a["valor"] for a in p["a_pagar"] if a["kind"] == "emprestimo"] == [1240.0, 1220.0]
    assert p["emprestimos_pendentes"] == 2460.0
    emp = next(e for e in debts.get_debts_overview()["emprestimos"] if e["id"] == lid)
    assert emp["parte_mes_restante"] == 2460.0


def test_desfazer_folha_para_conta_fora_de_ordem_nao_muda_nada_e_funciona_depois():
    _setup_base(renda=5000.0)
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('acc2', 'Bradesco', 'corrente', 'ativo', 0)")
    tools._invalidate_accounts_cache()
    lid = _consignado()
    u1 = loans.update_loan(lid, desconto_folha=False, conta="Itau")
    u2 = loans.update_loan(lid, conta="Bradesco")
    sql = "SELECT parcelas_pagas, desconto_folha, conta, folha_ate FROM loans WHERE id = %s"
    antes = run_select(sql, (lid,))[0]
    r = debts.undo_debt_action(u1["undo_token"])
    assert r["status"] == "ok" and r["changed"] is False and "mais nova" in r["message"]
    assert run_select(sql, (lid,))[0] == antes and antes["parcelas_pagas"] == 12
    # Na ordem certa, o mesmo recibo continua valendo.
    assert debts.undo_debt_action(u2["undo_token"])["status"] == "ok"
    assert debts.undo_debt_action(u1["undo_token"])["status"] == "ok"
    fim = run_select(sql, (lid,))[0]
    assert (fim["parcelas_pagas"], fim["desconto_folha"], fim["folha_ate"]) == (0, True, None)


def test_desfazer_edicao_em_parte_guarda_o_resto_para_depois():
    """Nome volta na hora; a forma de pagar espera a edição mais nova ser desfeita, sem voltar o contador duas vezes."""
    _setup_base(renda=5000.0)
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('acc2', 'Bradesco', 'corrente', 'ativo', 0)")
    tools._invalidate_accounts_cache()
    lid = _consignado()
    u1 = loans.update_loan(lid, name="Outro nome", desconto_folha=False, conta="Itau")
    u2 = loans.update_loan(lid, conta="Bradesco")
    assert debts.undo_debt_action(u1["undo_token"])["changed"] is True
    row = run_select("SELECT name, parcelas_pagas, conta FROM loans WHERE id = %s", (lid,))[0]
    assert (row["name"], row["parcelas_pagas"], row["conta"]) == ("Consignado", 12, "Bradesco")
    debts.undo_debt_action(u2["undo_token"])
    debts.undo_debt_action(u1["undo_token"])
    debts.undo_debt_action(u1["undo_token"])
    fim = run_select("SELECT parcelas_pagas, desconto_folha FROM loans WHERE id = %s", (lid,))[0]
    assert (fim["parcelas_pagas"], fim["desconto_folha"]) == (0, True)


def test_h1_apagar_compra_antiga_e_comprar_de_novo_cobra_a_divida_real(hoje):
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=7000.0, data_compra="2026-07-15")
    errada = _compra(cid, 1000.0, "2026-07-16")
    _plano_so_cartao(extra=480.0)
    hoje(2027, 1, 8)
    assert tools.delete_transaction(errada)["status"] == "ok"
    _compra(cid, 1000.0, "2026-12-20")
    car = _cartao(cid)
    assert (car["saldo_congelado_plano"], car["saldo_divida_atual"]) == (7000.0, 8000.0)
    assert [a["valor"] for a in _fatura_normal(plan.get_month_plan(), cid)] == [1000.0]


def test_h2_pagar_fatura_nova_quita_a_mesma_fatura_na_tela_cartoes(hoje):
    cid = _cartao_no_plano()
    hoje(2027, 1, 8)
    _compra(cid, 300.0, "2026-12-20")
    assert cc.register_card_payment(cid, 300.0, data="2027-01-08")["status"] == "ok"
    invs = {i["id"]: i for i in cc.get_card_invoices(cid)["invoices"]}
    assert (invs["2027-01"]["restante"], invs["2027-01"]["status"]) == (0.0, "paga")
    assert (invs["2026-08"]["restante"], invs["2026-08"]["status"]) == (8000.0, "atrasada")
    assert _fatura_normal(plan.get_month_plan(), cid) == []


def test_h3a_apagar_no_extrato_o_extra_do_emprestimo_desfaz_o_abatimento_uma_vez_so():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(primeiro_vencimento="2026-12-20")
    _plano_so_cartao(extra=500.0)
    livre = plan.get_month_plan()["livre"]
    r = debts.pay_debt_plan_part("emprestimo_extra", lid, valor=500.0, data="2026-12-15")
    fica = debts.pay_debt_plan_part("emprestimo_extra", lid, valor=100.0, data="2026-12-15")
    assert tools.delete_transaction(r["transaction_id"])["status"] == "ok"
    extra = "SELECT amortizacao_extra FROM loans WHERE id = %s"
    assert float(run_select(extra, (lid,))[0]["amortizacao_extra"]) == 100.0
    # Repetir a exclusão ou usar o Desfazer depois não tira de novo.
    assert tools.delete_transaction(r["transaction_id"])["status"] == "error"
    assert debts.undo_debt_action(r["undo_token"])["status"] == "ok"
    assert float(run_select(extra, (lid,))[0]["amortizacao_extra"]) == 100.0
    assert tools.delete_transaction(fica["transaction_id"])["status"] == "ok"
    assert plan.get_month_plan()["livre"] == livre


def test_h3a_apagar_no_extrato_a_parcela_do_emprestimo_volta_o_contador_uma_vez_so():
    _setup_base(renda=5000.0)
    lid = _cria_emprestimo(primeiro_vencimento="2026-12-20", parcelas_pagas=3)
    livre = plan.get_month_plan()["livre"]
    r = loans.register_loan_payment(lid, data="2026-12-15")
    assert tools.delete_transaction(r["transaction_id"])["status"] == "ok"
    assert loans.undo_loan_payment(undo_token=r["undo_token"])["status"] == "ok"
    assert run_select("SELECT parcelas_pagas FROM loans WHERE id = %s", (lid,))[0]["parcelas_pagas"] == 3
    assert plan.get_month_plan()["livre"] == livre


def test_h3b_apagar_no_extrato_o_pagamento_do_cartao_devolve_a_reserva():
    cid = _cartao_no_plano(valor=300.0)
    antes = plan.get_month_plan()["dividas_plano_mes"]
    assert antes == 312.0
    r = debts.pay_debt_plan_part("cartao", cid, valor=900.0, data="2026-12-15")
    assert plan.get_month_plan()["dividas_plano_mes"] == 312.0
    assert tools.delete_transfer(r["transfer_id"])["status"] == "ok"
    assert plan.get_month_plan()["dividas_plano_mes"] == 312.0


def test_pagamento_a_pessoa_com_despesa_apagada_nao_conta():
    _setup_base(renda=5000.0)
    pid = ploans.create_personal_loan("borrowed", "Maria", 1000.0, installments=5, due_date="2026-12-20", monthly_amount=200.0)["id"]
    livre = plan.get_month_plan()["livre"]
    r = debts.pay_debt_plan_part("pessoa", pid, valor=200.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
    assert debts.get_debts_overview()["pessoas"][0]["pago_mes"] == 200.0
    assert tools.delete_transaction(r["transaction_id"])["status"] == "ok"
    assert debts.get_debts_overview()["pessoas"][0]["pago_mes"] == 0.0
    assert plan.get_month_plan()["livre"] == livre


def test_parte_do_plano_nunca_repete_a_chave_da_fatura(hoje):
    """Dívida antiga e compra nova na mesma fatura: cada item de "A pagar" tem a própria chave."""
    cid = _cartao_no_plano(valor=1000.0, data_compra="2026-12-10")
    hoje(2027, 1, 14)
    _compra(cid, 300.0, "2026-12-20")
    p = plan.get_month_plan()
    assert [a["invoice"] for a in _parte_do_plano(p, cid)] == ["plano-2027-01"]
    assert [(a["invoice"], a["valor"]) for a in _fatura_normal(p, cid)] == [("2027-01", 300.0)]
    # Na tela Cartões é uma fatura só, com as duas compras.
    f = next(i for i in cc.get_card_invoices(cid)["invoices"] if i["id"] == "2027-01")
    assert (f["total"], f["restante"]) == (1300.0, 1300.0)


def test_parcelar_fatura_antiga_ou_nova_no_plano_abate_a_fatura_certa(hoje):
    cid = _cartao_no_plano()
    hoje(2027, 1, 8)
    _compra(cid, 300.0, "2026-12-20")
    nova = debts.create_invoice_installment_plan(cid, "2027-01", num_parcelas=3, valor_parcela=110.0, first_due="2027-02-01")
    assert nova["valor_fatura"] == 300.0
    car = _cartao(cid)
    assert car["saldo_congelado_plano"] == 8000.0 and car["pago_mes"] == 0.0
    assert _fatura_normal(plan.get_month_plan(), cid) == []
    assert debts.undo_debt_action(nova["undo_token"])["status"] == "ok"
    antiga = debts.create_invoice_installment_plan(cid, "2026-08", num_parcelas=10, valor_parcela=900.0, first_due="2027-02-01")
    assert antiga["valor_fatura"] == 8000.0
    p = plan.get_month_plan()
    assert _parte_do_plano(p, cid) == [] and [a["valor"] for a in _fatura_normal(p, cid)] == [300.0]
    assert _cartao(cid)["saldo_congelado_plano"] == 0.0


def test_sorteio_inicio_minhas_dividas_e_cartoes_mostram_o_mesmo_valor(hoje):
    """Versão menor da regra-mãe no banco: as três telas concordam depois de cada mistura de lançamentos."""
    rng = random.Random(92)
    _setup_base(renda=5000.0)
    _cria_emprestimo(name="Carro", primeiro_vencimento="2026-12-20")
    _plano_so_cartao(extra=100.0)
    for rodada in range(12):
        run_dml("DELETE FROM transactions WHERE card_id IS NOT NULL OR transfer_id IS NOT NULL")
        run_dml("DELETE FROM card_invoice_plans")
        run_dml("DELETE FROM credit_cards")
        run_dml("UPDATE nami_debt_plan SET ativo = FALSE, cartoes_congelados = '{}'::jsonb")
        hoje(2026, 12, 15)
        cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=rng.randint(200, 4000), data_compra="2026-07-15")
        ids = [_compra(cid, rng.randint(50, 900), "2026-09-20")]
        assert debts.save_debt_plan(ritmo="personalizado", extra_mensal=480.0, gasto_dia_a_dia=1000.0)["status"] == "ok"
        hoje(2027, 3, 20)
        for _ in range(8):
            # Compras a partir de 07/12 ficam só em faturas novas (inclui retroativas e futuras).
            dia = (date(2026, 12, 7) + timedelta(rng.randint(0, 125))).isoformat()
            valor, acao = rng.randint(10, 900), rng.choice(["compra", "compra", "estorno", "plano", "cartoes"])
            if acao in ("compra", "estorno"):
                ids.append(_compra(cid, valor, dia, "Despesa" if acao == "compra" else "Receita"))
            elif acao == "plano":
                assert debts.pay_debt_plan_part("cartao", cid, valor=valor, data=dia)["status"] == "ok"
            else:
                assert cc.register_card_payment(cid, valor, data=dia)["status"] == "ok"
        abertas = [i for i in cc.get_card_invoices(cid)["invoices"] if i["restante"] > 0 and i["status"] in ("fechada", "atrasada")]
        if abertas and rodada % 2:
            debts.create_invoice_installment_plan(cid, rng.choice(abertas)["id"], 3, 100.0, first_due="2027-04-01")
        if rodada % 3 == 0:
            assert tools.delete_transaction(rng.choice(ids))["status"] == "ok"
        for h in (date(2027, 1, 8), date(2027, 2, 14), date(2027, 4, 10)):
            hoje(h.year, h.month, h.day)
            invs = cc.get_card_invoices(cid, months=12)
            real = invs["card"]["divida_atual"]
            soma = float(run_select(
                "SELECT COALESCE(SUM(CASE WHEN tipo = 'Despesa' THEN valor ELSE -valor END), 0) AS s FROM transactions "
                "WHERE card_id = %s AND deleted = FALSE AND data <= %s", (cid, h))[0]["s"])
            futuras = float(run_select(
                "SELECT COALESCE(SUM(valor), 0) AS s FROM transactions WHERE card_id = %s AND deleted = FALSE "
                "AND tipo = 'Despesa' AND data > %s", (cid, h))[0]["s"])
            contexto = (rodada, h)
            restante = {i["id"]: i["restante"] for i in invs["invoices"]}
            # Cartões: o que falta soma a dívida real mais o que ainda vai cair (menos o crédito).
            assert sum(restante.values()) == pytest.approx(max(soma, 0) + max(futuras + min(soma, 0), 0)), contexto
            # Minhas dívidas: a dívida antiga é a soma das faturas de antes do plano.
            car = next((c for c in debts.get_debts_overview()["cartoes"] if c["id"] == cid), None)
            antiga = sum(v for k, v in restante.items() if k <= "2026-12")
            assert (car["saldo_congelado_plano"] if car else 0.0) == pytest.approx(antiga), contexto
            assert (car["saldo_divida_atual"] if car else 0.0) == pytest.approx(real), contexto
            # Início: cada fatura nova fechada aparece com o mesmo valor da tela Cartões.
            inicio = {a["invoice"]: a["valor"] for a in _fatura_normal(plan.get_month_plan(), cid)}
            telas = {i["id"]: i["restante"] for i in invs["invoices"]
                     if i["id"] > "2026-12" and i["status"] in ("fechada", "atrasada") and i["restante"] > 0}
            assert inicio == telas, contexto


# ─── Ajustes da rodada 1: pessoa no extrato, cartão fora do plano, compra do mês e plano fora de ordem ───

def _segundo_cartao(nome: str = "Visa BB") -> str:
    """Criar um cartão zerado, mais caro que o Nubank dos testes (14% ao mês)."""
    r = cc.register_credit_card(name=nome, account_name="Itau", limite=5000.0, taxa_juros_mensal=0.14, closing_day=6, due_day=13)
    assert r["status"] == "ok", r
    return r["id"]


def _livre_e_a_pagar() -> tuple:
    """O que o Início mostra de dinheiro: livre, reserva do plano e "A pagar"."""
    p = plan.get_month_plan()
    return p["livre"], p["dividas_plano_mes"], p["a_pagar"]


@pytest.mark.parametrize("parcelas,total", [(1, 200.0), (5, 1000.0)])
@pytest.mark.parametrize("desfaz_antes", [False, True])
def test_a_apagar_despesa_do_pagamento_a_pessoa_devolve_o_saldo_uma_vez_so(parcelas, total, desfaz_antes):
    _setup_base(renda=5000.0)
    pid = ploans.create_personal_loan("borrowed", "Maria", total, installments=parcelas, due_date="2026-12-20")["id"]
    sql = "SELECT paid_amount, paid_installments, status FROM personal_loans WHERE id = %s"
    antes, inicio = run_select(sql, (pid,))[0], _livre_e_a_pagar()
    r = debts.pay_debt_plan_part("pessoa", pid, valor=200.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
    assert r["status"] == "ok" and run_select(sql, (pid,))[0] != antes
    if desfaz_antes:
        assert debts.undo_debt_action(r["undo_token"])["status"] == "ok"
        assert tools.delete_transaction(r["transaction_id"])["status"] == "error"
    else:
        assert tools.delete_transaction(r["transaction_id"])["status"] == "ok"
        # Confere já aqui: o Desfazer logo abaixo também devolveria o saldo e esconderia o erro.
        assert run_select(sql, (pid,))[0] == antes
        assert _livre_e_a_pagar() == inicio
        assert tools.delete_transaction(r["transaction_id"])["status"] == "error"
        assert debts.undo_debt_action(r["undo_token"])["status"] == "ok"
    assert run_select(sql, (pid,))[0] == antes
    assert _livre_e_a_pagar() == inicio


def test_a_apagar_um_pagamento_a_pessoa_preserva_o_outro():
    _setup_base(renda=5000.0)
    pid = ploans.create_personal_loan("borrowed", "Maria", 1000.0, installments=5, due_date="2026-12-20")["id"]
    p1 = debts.pay_debt_plan_part("pessoa", pid, valor=200.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
    debts.pay_debt_plan_part("pessoa", pid, valor=300.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
    assert tools.delete_transaction(p1["transaction_id"])["status"] == "ok"
    # Logo depois de apagar, e de novo depois do Desfazer: só o segundo pagamento continua valendo.
    for _ in range(2):
        row = run_select("SELECT paid_amount, paid_installments, status FROM personal_loans WHERE id = %s", (pid,))[0]
        assert (float(row["paid_amount"]), row["paid_installments"], row["status"]) == (300.0, 1, "ativo")
        assert debts.undo_debt_action(p1["undo_token"])["status"] == "ok"


def test_b_compra_em_cartao_que_estava_zerado_pesa_uma_vez_so_no_livre(hoje):
    _setup_base(renda=5000.0)
    antigo = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=100.0, data_compra="2026-07-15")
    zerado = _segundo_cartao()
    _plano_so_cartao(extra=480.0)
    livre, reserva, _ = _livre_e_a_pagar()
    assert (livre, reserva) == (3396.0, 104.0)
    assert tools.create_transaction("Mercado", 300.0, "Despesa", "Supermercado", conta="Visa BB", card_id=zerado, data="2026-12-15")["status"] == "ok"
    assert _livre_e_a_pagar()[:2] == (3096.0, 104.0)

    # Salvar de novo com o plano ativo não puxa a compra nova para a reserva.
    s2 = debts.save_debt_plan(ritmo="personalizado", ordem="menor_primeiro", extra_mensal=480.0, gasto_dia_a_dia=1000.0)
    assert set(s2["plano"]["cartoes_congelados"]) == {antigo}
    assert _livre_e_a_pagar()[:2] == (3096.0, 104.0)

    # Minhas dívidas mostra o cartão e o total, mas a parte do mês e a próxima dívida são só do plano.
    ov = debts.get_debts_overview()
    car = next(c for c in ov["cartoes"] if c["id"] == zerado)
    assert (car["saldo"], car["parte_mes_plano"], car["parte_mes_restante"]) == (300.0, 0.0, 0.0)
    assert ov["total_devido"] == 400.0 and ov["plano_ativo"]["parte_mes"] == 104.0
    assert ov["plano_ativo"]["proxima_divida"]["name"] == "Nubank"
    # Os ritmos olham só o plano; "o que pagar primeiro" e a renegociação seguem vendo todas as dívidas.
    ritmo = debts.simulate_debt_plan(extra_mensal=480.0)["personalizado"]
    assert [d["id"] for d in ritmo["cronograma_dividas"]] == [antigo]
    assert {o["name"] for o in debts.what_to_pay_first()["ordem"]} == {"Nubank", "Visa BB"}
    assert debts.compare_renegotiation_offer(3, 110.0, debt_ids=[zerado])["status"] == "ok"

    # Mês seguinte: fatura normal em "A pagar", sem reserva nova, e pagar por qualquer caminho dá R$ 0 no livre.
    hoje(2027, 1, 8)
    livre_jan, reserva_jan, a_pagar = _livre_e_a_pagar()
    assert (livre_jan, reserva_jan) == (3396.0, 104.0)
    assert [a["valor"] for a in a_pagar if a["id"] == zerado and not a.get("plano_divida")] == [300.0]
    assert _parte_do_plano({"a_pagar": a_pagar}, zerado) == []
    pago = debts.pay_debt_plan_part("cartao", zerado, valor=300.0, data="2027-01-08")
    assert pago["quitou"] is True and pago["proxima_divida"]["name"] == "Nubank"
    assert _livre_e_a_pagar()[:2] == (livre_jan, reserva_jan)
    # Pagar essa fatura não é pagar a parte do mês do plano.
    resumo = debts.get_debts_overview()["plano_ativo"]
    assert (resumo["pago_mes"], resumo["parte_mes_restante"]) == (0.0, 104.0)


def test_c_compra_do_mes_antes_do_plano_nao_pesa_duas_vezes(hoje):
    cid = _cartao_no_plano(valor=1000.0, data_compra="2026-12-10")
    # Renda 5.000 - aluguel 1.500 - compra 1.000: a parte de 480 é da própria compra, que já está no gasto.
    inicio = _livre_e_a_pagar()
    assert inicio[:2] == (2500.0, 0.0)
    assert [a["valor"] for a in _parte_do_plano({"a_pagar": inicio[2]}, cid)] == [480.0]
    assert _cartao(cid)["parte_mes_restante"] == 480.0 and plan.get_month_plan()["tem_parcela_divida_mes"] is True
    # Pagar a parte, mais que a parte ou tudo, e depois desfazer ou apagar: R$ 0 no livre.
    for valor in (480.0, 700.0, 1000.0):
        r = debts.pay_debt_plan_part("cartao", cid, valor=valor, data="2026-12-15")
        assert _livre_e_a_pagar()[:2] == (2500.0, 0.0), valor
        if valor == 700.0:
            tools.delete_transfer(r["transfer_id"])
        else:
            debts.undo_debt_action(r["undo_token"])
        assert _livre_e_a_pagar() == inicio, valor
    # Em janeiro a compra já é de mês anterior: reserva a parte inteira.
    hoje(2027, 1, 8)
    assert _livre_e_a_pagar()[:2] == (3020.0, 480.0)


def test_c_divida_de_meses_anteriores_vem_primeiro_na_reserva():
    _setup_base(renda=5000.0)
    cid = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=300.0, data_compra="2026-07-15")
    _compra(cid, 1000.0, "2026-12-10")
    _plano_so_cartao(extra=480.0)
    assert _livre_e_a_pagar()[:2] == (2200.0, 300.0)
    r = debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2026-12-15")
    assert _livre_e_a_pagar()[:2] == (2200.0, 300.0)
    debts.undo_debt_action(r["undo_token"])
    # Estorno (antes ou depois do plano) já voltou para o livre: só o gasto líquido do mês cobre a parte.
    _compra(cid, 900.0, "2026-12-15", tipo="Receita")
    p = plan.get_month_plan()
    assert p["gasto"] == 100.0 and p["dividas_plano_mes"] == 316.0 and p["livre"] == 3084.0


def test_c_recomecar_de_hoje_so_cobre_compras_que_ainda_contam_no_gasto():
    cid = _cartao_no_plano(valor=1000.0, data_compra="2026-12-10")
    assert plan.get_month_plan()["dividas_plano_mes"] == 0.0
    # A compra de 10/12 saiu do gasto ao recomeçar em 15/12, então a reserva volta inteira.
    run_dml("UPDATE nami_settings SET tracking_since = '2026-12-15'")
    p = plan.get_month_plan()
    assert p["gasto"] == 0.0 and p["dividas_plano_mes"] == 480.0
    assert _cartao(cid)["saldo_congelado_plano"] == 1000.0


@pytest.mark.parametrize("ordem", list(itertools.permutations(range(3))))
def test_d_desfazer_tres_salvamentos_do_plano_em_qualquer_ordem(ordem):
    _setup_base(renda=5000.0)
    _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=8000.0, data_compra="2026-07-15")
    recibos = [_plano_so_cartao(extra=400.0)["undo_token"]]
    for extra in (500.0, 600.0):
        recibos.append(debts.save_debt_plan(ritmo="personalizado", extra_mensal=extra, gasto_dia_a_dia=1000.0)["undo_token"])
    valendo = {0: 400.0, 1: 500.0, 2: 600.0}
    for i in ordem:
        mais_nova = i == max(valendo)
        r = debts.undo_debt_action(recibos[i])
        assert r["status"] == "ok"
        if not mais_nova:
            assert r["changed"] is False and "mais novo" in r["message"]
        del valendo[i]
        # Vale sempre o salvamento mais novo que não foi desfeito; sem nenhum, a reserva zera.
        assert plan.get_month_plan()["dividas_plano_mes"] == (valendo[max(valendo)] if valendo else 0.0)
        assert debts.undo_debt_action(recibos[i])["status"] == "ok"
    row = run_select("SELECT ativo, extra_mensal, cartoes_congelados, started_at FROM nami_debt_plan WHERE id = 1")[0]
    assert (row["ativo"], float(row["extra_mensal"]), row["cartoes_congelados"], row["started_at"]) == (False, 0.0, {}, None)


def test_c_sorteio_pagar_a_parte_do_mes_nunca_muda_o_livre():
    """Mistura compras antigas, do mês e novas em dois cartões; pagar, desfazer ou apagar dá R$ 0 no livre."""
    rng = random.Random(921)
    _setup_base(renda=5000.0)
    casos = 0
    for _ in range(12):
        run_dml("DELETE FROM transactions WHERE card_id IS NOT NULL OR transfer_id IS NOT NULL")
        run_dml("DELETE FROM credit_cards")
        run_dml("UPDATE nami_debt_plan SET ativo = FALSE, cartoes_congelados = '{}'::jsonb")
        cartoes = [
            _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=float(rng.randint(50, 900)), data_compra="2026-07-15"),
            _segundo_cartao(),
        ]
        for cid in cartoes:
            _compra(cid, float(rng.randint(50, 900)), "2026-12-10")
        assert debts.save_debt_plan(ritmo="personalizado", extra_mensal=480.0, gasto_dia_a_dia=1000.0)["status"] == "ok"
        for cid in cartoes:
            _compra(cid, float(rng.randint(10, 300)), "2026-12-15", tipo=rng.choice(["Despesa", "Receita"]))
        inicio = _livre_e_a_pagar()
        for cid in cartoes:
            # Cartão que o estorno zerou some de Minhas dívidas: não há parte para pagar.
            parte = next((c["parte_mes_restante"] for c in debts.get_debts_overview()["cartoes"] if c["id"] == cid), 0.0)
            if parte <= 0:
                continue
            casos += 1
            r = debts.pay_debt_plan_part("cartao", cid, valor=parte, data="2026-12-15")
            assert _livre_e_a_pagar()[0] == inicio[0]
            if rng.random() < 0.5:
                tools.delete_transfer(r["transfer_id"])
            else:
                debts.undo_debt_action(r["undo_token"])
            assert _livre_e_a_pagar() == inicio
    assert casos > 10


def test_a_apagar_pagamento_a_pessoa_no_meio_do_plano_nao_mexe_no_cartao():
    cid = _cartao_no_plano(valor=1000.0, data_compra="2026-12-10")
    pid = ploans.create_personal_loan("borrowed", "Maria", 200.0, installments=1, due_date="2026-12-20")["id"]
    inicio = _livre_e_a_pagar()
    cartao = debts.pay_debt_plan_part("cartao", cid, valor=480.0, data="2026-12-15")
    pessoa = debts.pay_debt_plan_part("pessoa", pid, valor=200.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
    assert tools.delete_transaction(pessoa["transaction_id"])["status"] == "ok"
    assert _livre_e_a_pagar()[:2] == inicio[:2]
    assert _cartao(cid)["saldo_congelado_plano"] == 520.0
    assert debts.undo_debt_action(cartao["undo_token"])["status"] == "ok"
    assert _livre_e_a_pagar() == inicio


# ─── Plano quitado: salvar começa um plano novo ───

def _salvar(extra: float) -> dict:
    """Salvar o plano sem recriar renda e contas (já montadas pelo cenário)."""
    return debts.save_debt_plan(ritmo="personalizado", extra_mensal=extra, gasto_dia_a_dia=1000.0)


def _plano_quitado_e_outro_cartao_com_divida(hoje) -> tuple[str, str, dict]:
    """Plano só com o Nubank (R$ 100), quitado em dezembro; em fevereiro o Visa deve 300 antigos + 1.000 do mês."""
    _setup_base(renda=5000.0)
    quitado = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=100.0, data_compra="2026-07-15")
    outro = _segundo_cartao()
    primeiro = _plano_so_cartao(extra=480.0)
    _compra(outro, 300.0, "2026-12-15")
    debts.pay_debt_plan_part("cartao", quitado, valor=100.0, data="2026-12-15")
    hoje(2027, 2, 20)
    _compra(outro, 1000.0, "2027-02-10")
    return quitado, outro, primeiro


def test_b_plano_quitado_salvar_comeca_um_plano_novo_e_desfazer_volta(hoje):
    quitado, outro, _ = _plano_quitado_e_outro_cartao_com_divida(hoje)
    # Compra nova no cartão já quitado também é dívida na hora de começar de novo.
    _compra(quitado, 50.0, "2027-01-20")
    antes, inicio = run_select("SELECT * FROM nami_debt_plan WHERE id = 1")[0], _livre_e_a_pagar()
    assert inicio[1] == 0.0

    # A simulação mostra as mesmas dívidas que o salvamento vai usar.
    sim = debts.simulate_debt_plan(extra_mensal=480.0)
    salvo = _salvar(480.0)
    assert salvo["status"] == "ok", salvo
    assert sim["personalizado"] == salvo["simulacao"]
    assert {(d["id"], d["saldo_inicial"]) for d in salvo["simulacao"]["cronograma_dividas"]} == {(quitado, 50.0), (outro, 1300.0)}

    plano = salvo["plano"]
    assert set(plano["cartoes_congelados"]) == {quitado, outro}
    assert {c["congelado_data"] for c in plano["cartoes_congelados"].values()} == {"2027-02-20"}
    assert (plano["started_at"], plano["divida_inicial_total"]) == ("2027-02-20", 1350.0)
    # Compra de 1.000 deste mês já está no gasto: a reserva cobre só dívida de meses anteriores.
    # (parte de 480 no Visa: 300 de dezembro + 180 da compra deste mês).
    assert _livre_e_a_pagar()[:2] == (inicio[0] - 300.0, 300.0)

    # Desfazer volta ao plano anterior, já quitado, com reserva zero.
    assert debts.undo_debt_action(salvo["undo_token"])["status"] == "ok"
    depois = run_select("SELECT * FROM nami_debt_plan WHERE id = 1")[0]
    assert {k: v for k, v in depois.items() if k != "updated_at"} == {k: v for k, v in antes.items() if k != "updated_at"}
    assert _livre_e_a_pagar() == inicio


@pytest.mark.parametrize("ordem", list(itertools.permutations(range(3))))
def test_d_desfazer_em_qualquer_ordem_passando_pelo_plano_novo(hoje, ordem):
    _, outro, primeiro = _plano_quitado_e_outro_cartao_com_divida(hoje)
    recibos = [primeiro["undo_token"], _salvar(480.0)["undo_token"], _salvar(600.0)["undo_token"]]
    # O primeiro plano está quitado (reserva zero); os outros dois são do plano novo, só com o segundo cartão.
    valendo = {0: 480.0, 1: 480.0, 2: 600.0}
    for i in ordem:
        assert debts.undo_debt_action(recibos[i])["status"] == "ok"
        del valendo[i]
        row = run_select("SELECT ativo, extra_mensal, cartoes_congelados FROM nami_debt_plan WHERE id = 1")[0]
        assert row["ativo"] is bool(valendo)
        if valendo:
            atual = max(valendo)
            assert float(row["extra_mensal"]) == valendo[atual]
            assert (outro in row["cartoes_congelados"]) is (atual > 0)
        if not valendo or max(valendo) == 0:
            assert plan.get_month_plan()["dividas_plano_mes"] == 0.0


def test_b_com_divida_ainda_no_plano_salvar_nao_recomeca(hoje):
    _setup_base(renda=5000.0)
    quitado = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=100.0, data_compra="2026-07-15")
    outro = _segundo_cartao()
    ploans.create_personal_loan("borrowed", "Maria", 1000.0, installments=5, due_date="2027-01-20")
    primeiro = _plano_so_cartao(extra=480.0)["plano"]
    debts.pay_debt_plan_part("cartao", quitado, valor=100.0, data="2026-12-15")
    _compra(outro, 300.0, "2026-12-15")
    hoje(2027, 2, 20)
    # A dívida com a Maria continua: mesmo plano, mesmo começo, e o outro cartão segue de fora.
    ids = {d["id"] for d in debts.simulate_debt_plan(extra_mensal=500.0)["personalizado"]["cronograma_dividas"]}
    novo = _salvar(500.0)["plano"]
    assert outro not in ids and set(novo["cartoes_congelados"]) == {quitado}
    assert (novo["started_at"], novo["divida_inicial_total"]) == (primeiro["started_at"], primeiro["divida_inicial_total"])


# ─── Rodada 2: recomeçar não esquece o que o plano já pagou; perdão não é desfeito por tabela ───

def _quitar_nubank_com_visa_novo(compra_nubank: float = 0.0) -> tuple[str, str, dict, dict]:
    """Plano só com o Nubank (R$ 100), quitado em 15/12, e R$ 300 comprados no Visa, que estava zerado."""
    _setup_base(renda=5000.0)
    nubank = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=100.0, data_compra="2026-07-15")
    visa = _segundo_cartao()
    primeiro = _plano_so_cartao(extra=480.0)
    _compra(visa, 300.0, "2026-12-15")
    if compra_nubank:
        _compra(nubank, compra_nubank, "2026-12-15")
    pago = debts.pay_debt_plan_part("cartao", nubank, valor=100.0, data="2026-12-15")
    return nubank, visa, primeiro, pago


def test_recomecar_no_mes_da_quitacao_nao_devolve_dinheiro_ja_pago(hoje):
    nubank, visa, _, _ = _quitar_nubank_com_visa_novo()
    assert _livre_e_a_pagar()[:2] == (3096.0, 104.0)
    sim = debts.simulate_debt_plan(extra_mensal=480.0)["personalizado"]
    salvo = _salvar(480.0)
    assert sim == salvo["simulacao"] and [d["id"] for d in sim["cronograma_dividas"]] == [visa]
    cortes = salvo["plano"]["cartoes_congelados"]
    assert set(cortes) == {nubank, visa} and cortes[nubank]["congelado_em"] < cortes[visa]["congelado_em"]
    assert salvo["plano"]["divida_inicial_total"] == 300.0

    # 5.000 - 1.500 - 300 do gasto - 100 já pagos - 42 do Visa que ainda não estão no gasto.
    for dia in ((2026, 12, 15), (2026, 12, 31)):
        hoje(*dia)
        assert _livre_e_a_pagar()[:2] == (3058.0, 142.0), dia
    resumo = debts.get_debts_overview()["plano_ativo"]
    assert (resumo["parte_mes"], resumo["pago_mes"], resumo["parte_mes_restante"]) == (442.0, 100.0, 342.0)
    hoje(2027, 1, 1)
    assert _livre_e_a_pagar()[:2] == (3158.0, 342.0)


def test_recomecar_e_pagar_a_parte_do_plano_novo_nao_muda_o_livre():
    _, visa, _, _ = _quitar_nubank_com_visa_novo()
    _salvar(480.0)
    inicio = _livre_e_a_pagar()
    # Pelo plano ou quitando pela tela Cartões, os R$ 100 do plano anterior continuam contando.
    r = debts.pay_debt_plan_part("cartao", visa, valor=300.0, data="2026-12-15")
    assert _livre_e_a_pagar()[:2] == inicio[:2]
    debts.undo_debt_action(r["undo_token"])
    assert _livre_e_a_pagar() == inicio
    cc.register_card_payment(visa, 300.0, data="2026-12-15")
    assert _livre_e_a_pagar()[:2] == (3100.0, 100.0)


def test_recomecar_conta_tambem_o_que_foi_pago_pela_tela_cartoes():
    _setup_base(renda=5000.0)
    nubank = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=100.0, data_compra="2026-07-15")
    visa = _segundo_cartao()
    _plano_so_cartao(extra=480.0)
    _compra(visa, 300.0, "2026-12-15")
    cc.register_card_payment(nubank, 60.0, data="2026-12-15")
    debts.pay_debt_plan_part("cartao", nubank, valor=40.0, data="2026-12-15")
    _salvar(480.0)
    assert _livre_e_a_pagar()[:2] == (3058.0, 142.0)


def test_desfazer_pagamento_antigo_depois_do_recomeco_devolve_a_divida_dentro_do_plano():
    nubank, visa, _, pago = _quitar_nubank_com_visa_novo()
    _salvar(480.0)
    assert debts.undo_debt_action(pago["undo_token"])["status"] == "ok"
    assert _cartao(nubank)["saldo_congelado_plano"] == 100.0 and _cartao(nubank)["parte_mes_plano"] == 104.0
    livre, reserva, a_pagar = _livre_e_a_pagar()
    # Mesmo resultado de um plano com os dois cartões: 104 do Nubank + 42 do Visa.
    assert (livre, reserva) == (3054.0, 146.0)
    assert [a["valor"] for a in _parte_do_plano({"a_pagar": a_pagar}, nubank)] == [104.0]
    ids = {d["id"] for d in debts.simulate_debt_plan(extra_mensal=480.0)["personalizado"]["cronograma_dividas"]}
    assert ids == {nubank, visa}


def test_cartao_quitado_neste_mes_com_compra_nova_so_ganha_corte_no_mes_seguinte(hoje):
    nubank, visa, _, _ = _quitar_nubank_com_visa_novo(compra_nubank=50.0)
    cortes = _salvar(480.0)["plano"]["cartoes_congelados"]
    assert cortes[nubank]["congelado_em"] < cortes[visa]["congelado_em"]
    # A compra de 50 é gasto e fatura normal; não entra na reserva.
    assert _livre_e_a_pagar()[:2] == (3008.0, 142.0)
    assert [i["restante"] for i in cc.get_card_invoices(nubank)["invoices"] if i["restante"] > 0] == [50.0]
    item = _cartao(nubank)
    assert (item["saldo_congelado_plano"], item["parte_mes_restante"]) == (0.0, 0.0)


def test_so_sobrou_compra_nova_em_cartao_quitado_neste_mes_explica_e_espera(hoje):
    _setup_base(renda=5000.0)
    nubank = _cria_cartao_com_atraso(name="Nubank", taxa=0.04, valor_atrasado=100.0, data_compra="2026-07-15")
    primeiro = _plano_so_cartao(extra=480.0)["plano"]["cartoes_congelados"][nubank]
    _compra(nubank, 50.0, "2026-12-15")
    debts.pay_debt_plan_part("cartao", nubank, valor=100.0, data="2026-12-15")
    antes = _livre_e_a_pagar()
    r = _salvar(480.0)
    assert r["status"] == "error" and "faturas normais" in r["message"]
    assert debts.simulate_debt_plan(extra_mensal=480.0)["personalizado"]["cronograma_dividas"] == []
    assert _livre_e_a_pagar() == antes
    # No mês seguinte não há pagamento do plano: agora ganha corte novo.
    hoje(2027, 1, 20)
    novo = _salvar(480.0)["plano"]
    assert novo["cartoes_congelados"][nubank]["congelado_em"] > primeiro["congelado_em"]
    assert novo["divida_inicial_total"] == 50.0


@pytest.mark.parametrize("ordem", list(itertools.permutations(range(3))))
def test_recomecar_no_mesmo_mes_e_desfazer_os_salvamentos_em_qualquer_ordem(ordem):
    _, _, primeiro, _ = _quitar_nubank_com_visa_novo()
    recibos = [primeiro["undo_token"], _salvar(480.0)["undo_token"], _salvar(600.0)["undo_token"]]
    # Livre com o salvamento mais novo ainda valendo; -1 é sem plano nenhum.
    livres = {2: 3058.0, 1: 3058.0, 0: 3096.0, -1: 3200.0}
    valendo = {0, 1, 2}
    assert _livre_e_a_pagar()[0] == livres[2]
    for i in ordem:
        assert debts.undo_debt_action(recibos[i])["status"] == "ok"
        valendo.discard(i)
        assert _livre_e_a_pagar()[0] == livres[max(valendo, default=-1)]


@pytest.mark.parametrize("como", ["extrato", "desfazer"])
@pytest.mark.parametrize("parcelas,total", [(5, 1000.0), (1, 200.0)])
def test_voltar_pagamento_a_pessoa_nao_desfaz_o_perdao(como, parcelas, total):
    _setup_base(renda=5000.0)
    pid = ploans.create_personal_loan("borrowed", "Maria", total, installments=parcelas, due_date="2026-12-20")["id"]
    sql = "SELECT paid_amount, paid_installments, status FROM personal_loans WHERE id = %s"
    antes = _livre_e_a_pagar()

    def voltar(r: dict) -> None:
        feito = tools.delete_transaction(r["transaction_id"]) if como == "extrato" else debts.undo_debt_action(r["undo_token"])
        assert feito["status"] == "ok"

    def estado() -> tuple:
        row = run_select(sql, (pid,))[0]
        return float(row["paid_amount"]), row["paid_installments"], row["status"]

    def pagar_e_perdoar() -> tuple[dict, dict]:
        r = debts.pay_debt_plan_part("pessoa", pid, valor=200.0, data="2026-12-15", from_account="Itau", lanca_despesa=True)
        p = ploans.resolve_personal_loan(pid, "Perdoado")
        assert (r["status"], p["status"]) == ("ok", "ok")
        return r, p

    # Ordem 1: volta o pagamento (o perdão fica) e só depois desfaz o perdão.
    pagamento, perdao = pagar_e_perdoar()
    voltar(pagamento)
    assert estado() == (0.0, 0, "resolvido")
    assert _livre_e_a_pagar()[0] == 5000.0 and all(a["id"] != pid for a in _livre_e_a_pagar()[2])
    assert debts.undo_debt_action(perdao["undo_token"])["status"] == "ok"
    assert estado() == (0.0, 0, "ativo") and _livre_e_a_pagar() == antes

    # Ordem 2: desfaz o perdão e depois volta o pagamento.
    pagamento, perdao = pagar_e_perdoar()
    assert debts.undo_debt_action(perdao["undo_token"])["status"] == "ok"
    assert estado() == (200.0, 1, "quitado" if total == 200.0 else "ativo")
    voltar(pagamento)
    assert estado() == (0.0, 0, "ativo") and _livre_e_a_pagar() == antes


def test_recomecar_duas_vezes_no_mesmo_mes_soma_tudo_que_foi_pago():
    nubank, visa, _, pago = _quitar_nubank_com_visa_novo()
    _salvar(480.0)
    debts.pay_debt_plan_part("cartao", visa, valor=300.0, data="2026-12-15")
    elo = _segundo_cartao("Elo")
    _compra(elo, 200.0, "2026-12-15")
    segundo = _salvar(480.0)
    assert set(segundo["plano"]["cartoes_congelados"]) == {nubank, visa, elo}
    # 3.500 - 500 do gasto - 100 do Nubank - 28 do Elo; os 300 do Visa já estão no gasto.
    inicio = _livre_e_a_pagar()
    assert inicio[:2] == (2872.0, 128.0)
    # Voltar e refazer o pagamento mais antigo cai no mesmo lugar.
    debts.undo_debt_action(pago["undo_token"])
    refeito = debts.pay_debt_plan_part("cartao", nubank, valor=100.0, data="2026-12-15")
    assert refeito["quitou"] is True and _livre_e_a_pagar() == inicio
    # Desfazer o recomeço: sem o plano do Elo, vale o anterior, com a parte do Visa inteira reservada.
    debts.undo_debt_action(segundo["undo_token"])
    assert _livre_e_a_pagar()[:2] == (2858.0, 142.0)
