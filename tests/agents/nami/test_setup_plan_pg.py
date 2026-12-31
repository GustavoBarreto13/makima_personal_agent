"""Começo, recomeço, plano do mês e desfazer do "Paguei" em PostgreSQL REAL (spec 092). Só dados inventados.

Sem ``DATABASE_URL`` (banco descartável) o módulo é pulado.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import schema, tools, tools_credit_cards, tools_inbox as inbox, tools_plan as plan, tools_setup as setup  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402

DADOS = ("accounts", "credit_cards", "subscriptions", "transactions", "nami_settings", "nami_inbox")
CORPO = {
    "renda": {"valor": 3100, "dia": 5}, "saldo": 250.5,
    "contas": [{"name": "Luz", "categoria": "Moradia", "valor": 310, "dia": 20, "aproximado": True},
               {"name": "Aluguel", "categoria": "Moradia", "valor": 930, "dia": 31, "aproximado": False}],
    "cartoes": [{"name": "Nubank", "last4": "1234", "due_day": 5}],
}


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_setup_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    """Banco vazio e um "hoje" que o teste pode mudar com ``hoje(ano, mes, dia)``."""
    for t in ("transactions", "installment_groups", "nami_inbox", "nami_merchant_rules", "nami_undo", "subscriptions",
              "credit_cards", "accounts", "loans"):
        run_dml(f"DELETE FROM {t}")
    run_dml("UPDATE nami_settings SET tracking_since = NULL, setup_done = FALSE, setup_skipped = FALSE")

    def muda(a, m, d):
        for modulo in (tools, plan, setup, tools_credit_cards):
            monkeypatch.setattr(modulo, "_today_date", lambda: date(a, m, d))
        monkeypatch.setattr(inbox, "_agora", lambda: datetime(a, m, d, 12, tzinfo=tools._TZ))
        tools._invalidate_accounts_cache()
        tools._invalidate_cards_cache()
    muda(2026, 12, 15)
    return muda


def foto():
    return {t: run_select(f"SELECT * FROM {t} ORDER BY id") for t in DADOS}


def gasta(valor, dia, tipo="Despesa", sub=None):
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, data, subscription_id) VALUES "
            "(gen_random_uuid()::text, 'x', %(v)s, %(t)s, 'Lazer', 'x', %(d)s, %(s)s)", {"v": valor, "d": dia, "t": tipo, "s": sub})


def chega(valor="100,00", dia="2026-12-15"):
    return inbox.receive_notification("com.nu.production", "Compra aprovada", f"Compra de R$ {valor} aprovada em Loja", f"{dia}T10:00:00")["id"]


# ─── Plano: nada muda para quem não usa a novidade ───────────────────────────

def test_plano_sem_pendencia_e_sem_recomeco_da_os_mesmos_numeros():
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('c', 'C', 'corrente', 'ativo', 1000)")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status) VALUES "
            "('r', 'Sal', 3000, 'mensal', '2026-12-05', 5, 'renda', 'ativa'), ('l', 'Luz', 300, 'mensal', '2026-12-20', 20, 'conta_fixa', 'ativa'),"
            "('a', 'Água', 80, 'mensal', '2026-12-10', 10, 'conta_fixa', 'ativa')")
    gasta(200, "2026-12-03"); gasta(50, "2026-12-28"); gasta(3000, "2026-12-05", "Receita", "r")
    p = plan.get_month_plan()
    assert {k: p[k] for k in ("renda_recebida", "renda_pendente", "gasto", "agendado", "pendente", "livre", "livre_por_dia",
                              "dias_restantes", "renda_total", "a_sair", "estourou")} == {
        "renda_recebida": 3000.0, "renda_pendente": 0.0, "gasto": 200.0, "agendado": 50.0, "pendente": 380.0, "livre": 2370.0,
        "livre_por_dia": 139.41, "dias_restantes": 17, "renda_total": 3000.0, "a_sair": 430.0, "estourou": False}
    assert [a["name"] for a in p["a_pagar"]] == ["Água", "Luz"] and p["barra"] == {"gasto": 200.0, "a_sair": 430.0, "livre": 2370.0}
    assert {k: p[k] for k in ("inbox_pendente", "inbox_count", "base", "tracking_since", "needs_setup", "loans_fora_do_livre")} == {
        "inbox_pendente": 0.0, "inbox_count": 0, "base": "mes", "tracking_since": None, "needs_setup": False, "loans_fora_do_livre": False}


def test_pendente_desconta_do_livre_ignorar_devolve_e_aceitar_nao_muda():
    setup.finish_setup(**{**CORPO, "renda": {"valor": 3100, "dia": 5}})
    antes = plan.get_month_plan()["livre"]
    id = chega()
    p = plan.get_month_plan()
    assert (p["livre"], p["inbox_pendente"], p["inbox_count"]) == (antes - 100, 100.0, 1)
    assert p["barra"]["a_sair"] >= 100 and inbox.list_inbox()["total_valor"] == p["inbox_pendente"]
    inbox.accept_inbox([id])
    assert plan.get_month_plan()["livre"] == antes - 100       # confirmar não desconta duas vezes
    inbox.restore_inbox([id]); inbox.ignore_inbox([id])
    assert plan.get_month_plan()["livre"] == antes


# ─── Plano: mês de começo ou recomeço ────────────────────────────────────────

@pytest.mark.parametrize("dia, base, fator", [
    ((2026, 12, 15), "estimativa", 17 / 31), ((2026, 12, 31), "estimativa", 1 / 31), ((2027, 2, 15), "estimativa", 14 / 28),
    ((2028, 2, 29), "estimativa", 1 / 29), ((2026, 12, 1), "mes", 1.0)])
def test_recomeco_usa_a_parte_do_mes_que_falta(hoje, dia, base, fator):
    hoje(*dia)
    setup.finish_setup(**CORPO)                                 # renda 3100, contas 1240
    p = plan.get_month_plan()
    assert p["base"] == base and p["livre"] == pytest.approx((3100 - 1240) * fator, abs=0.02)
    assert p["tracking_since"] == date(*dia).isoformat()
    assert p["renda_total"] == pytest.approx(p["barra"]["gasto"] + p["barra"]["a_sair"] + p["barra"]["livre"], abs=0.02)


def test_estimativa_so_conta_avulsos_desde_o_recomeco_e_recorrencia_nao_entra_de_novo():
    setup.finish_setup(**CORPO)
    base = plan.get_month_plan()["livre"]
    gasta(500, "2026-12-14")                                    # antes do recomeço: fora
    gasta(40, "2026-12-15"); gasta(60, "2026-12-30"); gasta(25, "2026-12-15", "Receita")
    luz = run_select("SELECT id FROM subscriptions WHERE name = 'Luz'")[0]["id"]
    tools.mark_subscription_paid(luz, 310)                      # já está na parte das contas fixas
    chega(dia="2026-12-10")                                     # pendente de antes do recomeço: fora
    p = plan.get_month_plan()
    assert p["livre"] == pytest.approx(base - 40 - 60 + 25, abs=0.02) and p["inbox_pendente"] == 0.0 == inbox.list_inbox()["total_valor"]
    assert p["gasto"] == 40.0


def test_conta_vencida_antes_do_recomeco_sai_de_a_pagar_e_o_mes_seguinte_e_normal(hoje):
    hoje(2026, 12, 25)
    setup.finish_setup(**CORPO)                                 # Luz vence dia 20: já passou
    assert "Luz" not in [a["name"] for a in plan.get_month_plan()["a_pagar"]]
    hoje(2027, 1, 21)
    p = plan.get_month_plan()
    assert p["base"] == "mes" and p["livre"] == 3100 - 1240 and "Luz" in [a["name"] for a in p["a_pagar"]]


def test_emprestimo_ativo_agora_entra_no_livre_e_encerra_aviso_fr075():
    run_dml("INSERT INTO loans (id, name, status) VALUES ('e', 'Carro', 'ativo')")
    assert plan.get_month_plan()["loans_fora_do_livre"] is False


# ─── Começo ──────────────────────────────────────────────────────────────────

def test_comeco_cria_tudo_e_desfazer_deixa_como_antes():
    antes = foto()
    assert setup.get_setup()["needs_setup"] is True and plan.get_month_plan()["needs_setup"] is True
    r = setup.finish_setup(**CORPO)
    conta = run_select("SELECT * FROM accounts")[0]
    assert (conta["name"], conta["balance_inicial"], conta["status"]) == ("Conta principal", 250.5, "ativo")
    cartao = run_select("SELECT * FROM credit_cards")[0]
    assert (cartao["closing_day"], cartao["due_day"], cartao["last4"], cartao["account_id"]) == (28, 5, "1234", conta["id"])
    subs = {s["name"]: s for s in run_select("SELECT * FROM subscriptions")}
    assert subs["Aluguel"]["next_billing"] == date(2026, 12, 31) and subs["Renda"]["next_billing"] == date(2027, 1, 5)
    assert subs["Renda"]["kind"] == "renda" and "aproximado" in subs["Luz"]["notes"] and setup.get_setup()["needs_setup"] is False
    assert setup.undo_setup(r["undo_token"])["status"] == "ok" == setup.undo_setup(r["undo_token"])["status"]
    assert foto() == antes


@pytest.mark.parametrize("mudanca", [
    {"contas": [*CORPO["contas"], {"name": "X", "categoria": "Nada", "valor": 1, "dia": 1}]},
    {"cartoes": [{"name": "A", "last4": "12a4", "due_day": 5}]}, {"cartoes": [{"name": "A", "last4": "", "due_day": 32}]},
    {"renda": {"valor": 0, "dia": 5}}, {"renda": {"valor": 10, "dia": 0}}, {"saldo": float("nan")},
    {"contas": [{"name": " ", "categoria": "Moradia", "valor": 1, "dia": 1}]}])
def test_comeco_invalido_nao_grava_nada(mudanca):
    antes = foto()
    assert setup.finish_setup(**{**CORPO, **mudanca})["code"] == "invalid" and foto() == antes


def test_falha_no_meio_do_comeco_nao_deixa_metade(monkeypatch):
    antes = foto()
    monkeypatch.setattr(setup, "_guardar_desfazer", lambda *a: (_ for _ in ()).throw(RuntimeError("caiu")))
    with pytest.raises(RuntimeError):
        setup.finish_setup(**CORPO)
    assert foto() == antes


def test_comeco_repetido_ou_simultaneo_nao_duplica():
    with ThreadPoolExecutor(6) as ex:
        tokens = {r["undo_token"] for r in ex.map(lambda _: setup.finish_setup(**CORPO), range(6))}
    assert len(tokens) == 1 and len(run_select("SELECT 1 FROM subscriptions")) == 3


def test_comeco_com_conta_existente_ajusta_o_saldo_e_o_desfazer_preserva_o_resto():
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('c', 'Itaú', 'corrente', 'ativo', 10)")
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, data) VALUES ('t', 'x', 4, 'Despesa', 'Lazer', 'c', 'c', '2026-12-01')")
    antes = foto()
    r = setup.finish_setup(**CORPO)
    from agents.nami.tools_accounts import get_account_balance
    assert get_account_balance("c")["saldo_atual"] == 250.5 and len(run_select("SELECT 1 FROM accounts")) == 1
    run_dml("INSERT INTO credit_cards (id, name, status) VALUES ('meu', 'Meu', 'ativo')")
    setup.undo_setup(r["undo_token"])
    assert run_select("SELECT id FROM credit_cards") == [{"id": "meu"}]
    run_dml("DELETE FROM credit_cards")
    assert foto() == antes


def test_desfazer_do_comeco_recusa_se_ja_houve_lancamento_e_aceita_depois_de_desfazer_o_lancamento():
    token = setup.finish_setup(**CORPO)["undo_token"]
    id = chega()
    inbox.accept_inbox([id])
    antes = foto()
    assert setup.undo_setup(token)["code"] == "conflict" and foto() == antes
    inbox.restore_inbox([id])
    assert setup.undo_setup(token)["status"] == "ok" and inbox.list_inbox()["items"][0]["card_id"] is None


@pytest.mark.parametrize("ordem", [(0, 1), (1, 0)])
def test_comeco_e_recomeco_desfeitos_em_qualquer_ordem(hoje, ordem):
    antes = foto()
    tokens = [setup.finish_setup(**CORPO)["undo_token"]]
    hoje(2026, 12, 20)
    tokens.append(setup.restart_tracking()["undo_token"])
    setup.undo_setup(tokens[ordem[0]])
    assert str(run_select("SELECT tracking_since FROM nami_settings")[0]["tracking_since"]) == ("2026-12-20", "2026-12-15")[ordem[0]]
    setup.undo_setup(tokens[ordem[1]])
    assert foto() == antes


def test_pular_e_recomecar_repetidos_devolvem_o_mesmo_token():
    a, b = setup.skip_setup(), setup.skip_setup()
    assert a["undo_token"] == b["undo_token"] and setup.get_setup()["needs_setup"] is False
    setup.undo_setup(a["undo_token"])
    assert setup.get_setup()["needs_setup"] is True
    c, d = setup.restart_tracking(), setup.restart_tracking()
    assert c == d and c["tracking_since"] == "2026-12-15"
    assert setup.undo_setup("nao-existe")["code"] == "not_found"


# ─── Desfazer do "Paguei" ────────────────────────────────────────────────────

def _aluguel():
    setup.finish_setup(**CORPO)
    return run_select("SELECT id FROM subscriptions WHERE name = 'Aluguel'")[0]["id"]


def _vence(id):
    return run_select("SELECT next_billing FROM subscriptions WHERE id = %(i)s", {"i": id})[0]["next_billing"]


def test_desfazer_paguei_apaga_o_lancamento_e_volta_o_dia_31():
    id = _aluguel()
    run_dml("UPDATE subscriptions SET next_billing = '2027-01-31' WHERE id = %(i)s", {"i": id})
    tx = tools.mark_subscription_paid(id, 930, data="2027-01-31")["transaction_id"]
    assert _vence(id) == date(2027, 2, 28)
    for _ in range(2):                                          # repetir não volta mais um mês
        assert tools.undo_subscription_payment(id, tx)["status"] == "ok"
        assert _vence(id) == date(2027, 1, 31)
    assert run_select("SELECT 1 FROM transactions WHERE deleted = FALSE") == []
    assert tools.undo_subscription_payment(id, "nao-existe")["code"] == "not_found"


@pytest.mark.parametrize("ordem", [(0, 1), (1, 0)])
def test_desfazer_dois_pagamentos_em_qualquer_ordem(ordem):
    id = _aluguel()
    inicio = _vence(id)
    txs = [tools.mark_subscription_paid(id, 930)["transaction_id"] for _ in range(2)]
    tools.undo_subscription_payment(id, txs[ordem[0]])
    # Sem o de dezembro, dezembro volta a ser o próximo; sem o de janeiro, janeiro.
    assert _vence(id) == (inicio if ordem[0] == 0 else date(2027, 1, 31))
    tools.undo_subscription_payment(id, txs[ordem[1]])
    assert _vence(id) == inicio


def test_desfazer_paguei_respeita_vencimento_mudado_a_mao():
    id = _aluguel()
    tx = tools.mark_subscription_paid(id, 930)["transaction_id"]
    run_dml("UPDATE subscriptions SET next_billing = '2027-03-09' WHERE id = %(i)s", {"i": id})
    tools.undo_subscription_payment(id, tx)
    assert _vence(id) == date(2027, 3, 9)


# ─── A2: pendência + recorrência pesam uma vez só no "livre" ─────────────────

def _so(renda=None, contas=()):
    corpo = {"renda": renda, "saldo": None, "contas": [{"categoria": "Moradia", "aproximado": False, **c} for c in contas], "cartoes": []}
    return setup.finish_setup(**corpo)


def _pix(valor, titulo="Pix enviado", texto="Você enviou R$ {} para Fulano"):
    return inbox.receive_notification("com.nu.production", titulo, texto.format(valor), None)["id"]


SOL = "Você enviou R$ {} para Imobiliária Sol"      # nome igual ao da conta cadastrada: par forte


def _entra(valor):
    return _pix(valor, "Transferência recebida", "Você recebeu uma transferência de R$ {} de Fulano")


# (dia de hoje, base do plano, parte do mês que falta)
MODOS = [(1, "mes", 1), (23, "estimativa", 9 / 31)]


@pytest.mark.parametrize("sentido", ["gasto", "renda"])
@pytest.mark.parametrize("do_banco", ["1.000,00", "1.150,00", "850,00"])
@pytest.mark.parametrize("dia, base, fator", MODOS)
def test_confirmar_e_essa_nao_muda_o_livre(hoje, dia, base, fator, do_banco, sentido):
    """No mês inteiro o par pesa o valor do banco; no mês de recomeço, a parte proporcional do cadastrado. Antes e depois."""
    hoje(2026, 12, dia)
    if sentido == "gasto":
        _so(contas=[{"name": "Imobiliária Sol", "valor": 1000, "dia": dia}])
        id, sinal = _pix(do_banco, texto=SOL), -1
    else:
        _so(renda={"valor": 1000, "dia": dia})
        run_dml("UPDATE subscriptions SET name = 'Fulano'")
        id, sinal = _entra(do_banco), 1
    valor = float(do_banco.replace(".", "").replace(",", "."))
    antes = plan.get_month_plan()
    assert antes["base"] == base and antes["livre"] == pytest.approx(sinal * (valor if base == "mes" else 1000 * fator), abs=0.01)
    assert antes["inbox_pendente"] == inbox.list_inbox()["total_valor"] >= 0 and antes["pendente"] >= 0
    assert antes["renda_total"] == pytest.approx(antes["gasto"] + antes["a_sair"] + antes["livre"], abs=0.02)
    rec = inbox.list_inbox()["items"][0]["maybe_recurrence"]["id"]
    r = inbox.accept_inbox([id], recurrence_ids={id: rec})
    assert plan.get_month_plan()["livre"] == antes["livre"]
    inbox.restore_inbox(r["undo_ids"])
    assert plan.get_month_plan()["livre"] == antes["livre"]


@pytest.mark.parametrize("dia, base, fator", MODOS)
def test_e_outra_desconta_o_valor_cheio(hoje, dia, base, fator):
    hoje(2026, 12, dia)
    _so(contas=[{"name": "Aluguel", "valor": 1000, "dia": dia}])
    id = _pix("1.000,00")
    inbox.accept_inbox([], force_ids=[id])
    assert plan.get_month_plan()["livre"] == pytest.approx(-1000 * fator - 1000, abs=0.01)


# (hoje, dia do vencimento, vencimento gravado, vencimento depois de "É essa", já pagou o mês?)
PAGAMENTOS = [
    ("em dia", (2026, 12, 23), "2026-12-23", "2027-01-23", False),
    ("adiantado", (2026, 12, 20), "2026-12-23", "2027-01-23", False),
    ("adiantado, mês seguinte", (2026, 12, 30), "2027-01-02", "2027-02-02", True),
    ("atrasado", (2026, 12, 23), "2026-12-20", "2027-01-20", False),
    ("atrasado e já avançado", (2026, 12, 23), "2027-01-20", "2027-01-20", False),
    ("atrasado, mês anterior", (2027, 1, 2), "2026-12-30", "2027-01-30", False),
]


@pytest.mark.parametrize("ciclo", ["mensal", "anual"])
@pytest.mark.parametrize("caso, dia, vence, depois, pago", PAGAMENTOS, ids=[c[0] for c in PAGAMENTOS])
def test_e_essa_nao_pula_mes_nao_muda_o_livre_e_o_desfazer_devolve_o_vencimento(hoje, caso, dia, vence, depois, pago, ciclo):
    hoje(*dia)
    if ciclo == "anual":
        # Na anual, o ciclo seguinte é o mesmo dia do ano que vem.
        avancou = depois != vence
        if not avancou:
            vence = "2027-12-20"
        depois = f"{int(vence[:4]) + 1}{vence[4:]}" if avancou else vence
    run_dml("INSERT INTO accounts (id, name, type, status) VALUES ('c', 'NuConta', 'corrente', 'ativo')")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id) VALUES "
            "('r', 'Imobiliária Sol', 1000, %(c)s, %(v)s, %(d)s, 'conta_fixa', 'ativa', 'NuConta', 'c')", {"c": ciclo, "v": vence, "d": int(vence[8:])})
    if pago and ciclo == "mensal":
        gasta(1000, "2026-12-02", sub="r")
    antes = plan.get_month_plan()["livre"]
    id = _pix("1.000,00", texto=SOL)
    com_pendencia = plan.get_month_plan()["livre"]
    r = inbox.accept_inbox([id], recurrence_ids={id: "r"})
    assert r["accepted"] and _vence("r").isoformat() == depois
    assert plan.get_month_plan()["livre"] == com_pendencia
    for _ in range(2):
        inbox.restore_inbox(r["undo_ids"])
        assert _vence("r").isoformat() == vence
    inbox.ignore_inbox([id])
    assert plan.get_month_plan()["livre"] == antes


@pytest.mark.parametrize("primeiro", ["banco", "paguei"])
@pytest.mark.parametrize("desfaz_antes", ["banco", "paguei"])
def test_e_essa_que_nao_avancou_e_paguei_desfeitos_em_qualquer_ordem(hoje, primeiro, desfaz_antes):
    hoje(2026, 12, 23)
    _so(contas=[{"name": "Aluguel", "valor": 1000, "dia": 20}])            # já grava 20/01
    rec = run_select("SELECT id FROM subscriptions")[0]["id"]
    id = _pix("1.000,00")
    feitos = {}

    def banco():
        feitos["banco"] = inbox.accept_inbox([id], recurrence_ids={id: rec})["undo_ids"]

    def paguei():
        feitos["paguei"] = tools.mark_subscription_paid(rec, 1000, data="2027-01-20")["transaction_id"]

    for acao in ((banco, paguei) if primeiro == "banco" else (paguei, banco)):
        acao()
    assert _vence(rec) == date(2027, 2, 20)
    desfazer = {"banco": lambda: inbox.restore_inbox(feitos["banco"]), "paguei": lambda: tools.undo_subscription_payment(rec, feitos["paguei"])}
    desfazer.pop(desfaz_antes)()
    assert _vence(rec) == (date(2027, 2, 20) if desfaz_antes == "banco" else date(2027, 1, 20))
    desfazer.popitem()[1]()
    assert _vence(rec) == date(2027, 1, 20)


def test_salario_do_banco_nao_soma_com_a_renda(hoje):
    hoje(2026, 12, 23)
    _so(renda={"valor": 3000, "dia": 23})
    assert plan.get_month_plan()["livre"] == 870.97
    id = _pix("3.000,00", "Transferência recebida", "Você recebeu uma transferência de R$ {} de Empresa")
    assert plan.get_month_plan()["livre"] == 870.97
    inbox.accept_inbox([id], recurrence_ids={id: inbox.list_inbox()["items"][0]["maybe_recurrence"]["id"]})
    assert plan.get_month_plan()["livre"] == 870.97


# ─── M2: segundo envio do começo ─────────────────────────────────────────────

MUDADO = {**CORPO, "contas": [{**CORPO["contas"][0], "valor": 320}, CORPO["contas"][1]]}


def _nomes():
    return sorted(r["name"] for t in ("accounts", "credit_cards", "subscriptions") for r in run_select(f"SELECT name FROM {t}"))


@pytest.mark.parametrize("com_conta", [False, True])
def test_comeco_reenviado_com_um_campo_mudado_troca_em_vez_de_duplicar(com_conta):
    if com_conta:
        run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('c', 'Itaú', 'corrente', 'ativo', 10)")
    zero = foto()
    a = setup.finish_setup(**CORPO)
    um_, nomes = foto(), _nomes()
    b = setup.finish_setup(**MUDADO)
    assert _nomes() == nomes and a["undo_token"] != b["undo_token"]
    assert run_select("SELECT valor FROM subscriptions WHERE name = 'Luz'")[0]["valor"] == 320
    for _ in range(2):
        assert setup.undo_setup(b["undo_token"])["status"] == "ok" and foto() == um_        # volta ao primeiro envio
    setup.undo_setup(a["undo_token"])
    assert foto() == zero


def test_comeco_trocado_e_desfeito_na_ordem_contraria():
    zero = foto()
    a, b = setup.finish_setup(**CORPO)["undo_token"], setup.finish_setup(**MUDADO)["undo_token"]
    segundo = foto()
    assert setup.undo_setup(a)["status"] == "ok" and foto() == segundo      # o primeiro já não vale: nada na tela muda
    assert setup.undo_setup(b)["status"] == "ok" and foto() == zero


def test_dois_envios_diferentes_ao_mesmo_tempo_nao_duplicam():
    with ThreadPoolExecutor(2) as ex:
        list(ex.map(lambda c: setup.finish_setup(**c), (CORPO, MUDADO)))
    assert len(run_select("SELECT 1 FROM subscriptions")) == 3 and len(run_select("SELECT 1 FROM credit_cards")) == 1


def test_comeco_reenviado_depois_de_usado_explica_onde_mudar_e_nao_mexe_em_nada():
    setup.finish_setup(**CORPO)
    inbox.accept_inbox([chega()])
    antes = foto()
    r = setup.finish_setup(**MUDADO)
    assert r["code"] == "conflict" and "Cartões" in r["message"] and foto() == antes


def test_aviso_que_chegou_antes_do_cartao_ganha_o_cartao_no_comeco():
    antes_id = chega()
    antes = foto()
    token = setup.finish_setup(**CORPO)["undo_token"]
    assert inbox.list_inbox()["items"][0]["card_id"] == run_select("SELECT id FROM credit_cards")[0]["id"]
    setup.finish_setup(**MUDADO)
    assert inbox.list_inbox()["items"][0]["card_id"] == run_select("SELECT id FROM credit_cards")[0]["id"] and antes_id
    assert token and antes["nami_inbox"][0]["card_id"] is None


# ─── Uma regra só para avançar o vencimento: "Paguei", "É esse", "Pular" e o job ─────────────────────────────

def _conta(vence, dia, ciclo="mensal", auto=False):
    run_dml("INSERT INTO accounts (id, name, type, status) VALUES ('c', 'NuConta', 'corrente', 'ativo')")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id, auto_lancar) "
            "VALUES ('r', 'Imobiliária Sol', 200, %(c)s, %(v)s, %(d)s, 'conta_fixa', 'ativa', 'NuConta', 'c', %(a)s)",
            {"c": ciclo, "v": vence, "d": dia, "a": auto})


def test_paguei_de_conta_atrasada_no_comeco_mantem_o_proximo_mes(hoje):
    hoje(2026, 12, 23)
    _so(contas=[{"name": "Luz", "valor": 200, "dia": 20}])
    id = run_select("SELECT id FROM subscriptions")[0]["id"]
    tx = tools.mark_subscription_paid(id, 200)["transaction_id"]
    assert _vence(id) == date(2027, 1, 20) and tools.get_recurring_status()["items"][0]["cycle_status"] == "paga"
    hoje(2027, 1, 18)
    tx2 = tools.mark_subscription_paid(id, 200)["transaction_id"]
    assert _vence(id) == date(2027, 2, 20)
    tools.undo_subscription_payment(id, tx)
    assert _vence(id) == date(2027, 2, 20)                     # o de dezembro não tinha mexido na data
    tools.undo_subscription_payment(id, tx2)
    assert _vence(id) == date(2027, 1, 20)


@pytest.mark.parametrize("acao", ["paguei", "pular"])
@pytest.mark.parametrize("quando, vence, ciclo, depois", [
    ((2026, 12, 10), "2026-12-20", "mensal", "2027-01-20"),    # adiantado normal
    ((2026, 12, 20), "2026-12-20", "mensal", "2027-01-20"),    # em dia
    ((2026, 12, 23), "2026-12-20", "mensal", "2027-01-20"),    # atrasado, vencimento ainda não andou
    ((2026, 12, 23), "2027-01-20", "mensal", "2027-01-20"),    # atrasado, vencimento já andou
    ((2026, 12, 10), "2026-12-20", "anual", "2027-12-20"),
    ((2026, 12, 23), "2027-12-20", "anual", "2027-12-20"),
    ((2026, 12, 23), "2026-10-20", "mensal", "2027-01-20"),    # meses esquecidos: quita dezembro e segue em janeiro
])
def test_paguei_e_pular_avancam_so_quando_o_ciclo_pede(hoje, acao, quando, vence, ciclo, depois):
    hoje(*quando)
    _conta(vence, 20, ciclo)
    r = tools.mark_subscription_paid("r", 200) if acao == "paguei" else tools.skip_subscription_cycle("r")
    assert r["status"] == "ok" and _vence("r").isoformat() == depois
    if acao == "paguei":
        for _ in range(2):
            tools.undo_subscription_payment("r", r["transaction_id"])
            assert _vence("r").isoformat() == vence


@pytest.mark.parametrize("acao", ["paguei", "pular"])
def test_mes_ja_pago_permite_adiantar_ou_pular_o_seguinte(hoje, acao):
    hoje(2026, 12, 23)
    _conta("2027-01-20", 20)
    gasta(200, "2026-12-20", sub="r")
    tools.mark_subscription_paid("r", 200) if acao == "paguei" else tools.skip_subscription_cycle("r")
    assert _vence("r") == date(2027, 2, 20)


def test_pular_duas_vezes_sem_querer_nao_pula_dois_meses(hoje):
    hoje(2026, 12, 15)
    _conta("2026-12-20", 20)
    tools.skip_subscription_cycle("r"); tools.skip_subscription_cycle("r")
    assert _vence("r") == date(2027, 1, 20)


def _roda_job(monkeypatch, *dia):
    from scripts import process_recurring_charges as job
    monkeypatch.setattr(job, "_today_date", lambda: date(*dia))
    return job.process()


def test_job_lanca_janeiro_uma_vez_depois_do_paguei_atrasado(hoje, monkeypatch):
    hoje(2026, 12, 23)
    _conta("2027-01-20", 20, auto=True)
    tools.mark_subscription_paid("r", 200)
    assert _roda_job(monkeypatch, 2027, 1, 19)["launched"] == 0
    hoje(2027, 1, 20)
    assert [_roda_job(monkeypatch, 2027, 1, 20)["launched"] for _ in range(3)] == [1, 0, 0]
    assert _vence("r") == date(2027, 2, 20)
    assert [str(t["data"]) for t in run_select("SELECT data FROM transactions ORDER BY data")] == ["2026-12-23", "2027-01-20"]


@pytest.mark.parametrize("vence, dia, ja_pago", [
    ("2027-01-28", 28, "2027-01-02"),                          # o mês já tem um pagamento (o de dezembro, atrasado)
    ("2027-01-25", 5, None),                                   # vencimento mudado à mão, diferente do dia fixo
])
def test_job_nunca_relanca_a_mesma_conta_no_dia_seguinte(hoje, monkeypatch, vence, dia, ja_pago):
    hoje(2027, 1, 28)
    _conta(vence, dia, auto=True)
    if ja_pago:
        gasta(200, ja_pago, sub="r")
    assert _roda_job(monkeypatch, 2027, 1, 28)["launched"] == 1
    assert _vence("r") > date(2027, 1, 28)
    assert _roda_job(monkeypatch, 2027, 1, 29)["launched"] == 0


# ─── R1 da revisão: palpite fraco não mexe no "livre" ────────────────────────

@pytest.mark.parametrize("dia, base, fator", MODOS)
def test_tv_no_cartao_com_aluguel_cadastrado_soma_os_dois(hoje, dia, base, fator):
    hoje(2026, 12, dia)
    _so(contas=[{"name": "Aluguel", "valor": 1000, "dia": dia}])
    chega("850,00", f"2026-12-{dia:02d}")
    assert inbox.list_inbox()["items"][0]["maybe_recurrence"] is None
    p = plan.get_month_plan()
    assert (p["base"], p["inbox_pendente"]) == (base, 850.0) and p["livre"] == pytest.approx(-1000 * fator - 850, abs=0.01)


@pytest.mark.parametrize("dia, base, fator", MODOS)
def test_par_fraco_pesa_os_dois_ate_a_resposta(hoje, dia, base, fator):
    hoje(2026, 12, dia)
    _so(contas=[{"name": "Aluguel", "valor": 1000, "dia": dia}])
    id = _pix("1.000,00")
    rec = inbox.list_inbox()["items"][0]["maybe_recurrence"]["id"]
    assert plan.get_month_plan()["livre"] == pytest.approx(-1000 * fator - 1000, abs=0.01)
    r = inbox.accept_inbox([id], recurrence_ids={id: rec})                 # "É essa" solta a parte contada a mais
    assert plan.get_month_plan()["livre"] == pytest.approx(-1000 * fator, abs=0.01)
    inbox.restore_inbox(r["undo_ids"])
    inbox.accept_inbox([], force_ids=[id])                                 # "É outra" deixa como estava
    assert plan.get_month_plan()["livre"] == pytest.approx(-1000 * fator - 1000, abs=0.01)


@pytest.mark.parametrize("dia, esperado", [(1, 3000), (23, 870.97)])
def test_salario_com_o_nome_da_empresa_pergunta_e_nao_soma_duas_vezes(hoje, dia, esperado):
    hoje(2026, 12, dia)
    _so(renda={"valor": 3000, "dia": dia})
    id = _pix("3.000,00", "Pix recebido", "Você recebeu um Pix de R$ {} de EMPRESA X")
    rec = inbox.list_inbox()["items"][0]["maybe_recurrence"]
    assert rec and plan.get_month_plan()["livre"] == esperado
    inbox.accept_inbox([id], recurrence_ids={id: rec["id"]})
    assert plan.get_month_plan()["livre"] == esperado


def test_anuncio_de_credito_nao_derruba_o_livre():
    antes = plan.get_month_plan()["livre"]
    id = _pix("5.000,00", "Crédito", "R$ {} pré-aprovado para você")
    p = plan.get_month_plan()
    assert id and (p["livre"], p["inbox_pendente"], p["inbox_count"]) == (antes, 0.0, 1) and inbox.list_inbox()["total_valor"] == 0


# ─── R2 da revisão: a qual vencimento o pagamento se refere ──────────────────

def _status():
    return tools.get_recurring_status()["items"][0]["cycle_status"]


def _paga(como, dia):
    """Pagar a conta `r` pelo "Paguei", por "É esse" ou pelo job; devolve como desfazer."""
    if como == "paguei":
        tx = tools.mark_subscription_paid("r", 200)["transaction_id"]
        return lambda: tools.undo_subscription_payment("r", tx)
    id = _pix("200,00", texto=SOL)
    recibos = inbox.accept_inbox([id], recurrence_ids={id: "r"})["undo_ids"]

    def desfaz():
        inbox.restore_inbox(recibos)
        inbox.ignore_inbox([id])
    return desfaz


def _due():
    return [(str(t["data"]), str(t["subscription_due"])) for t in
            run_select("SELECT data, subscription_due FROM transactions WHERE deleted = FALSE AND subscription_id = 'r' ORDER BY data")]


@pytest.mark.parametrize("como", ["paguei", "e_esse"])
def test_pago_em_dezembro_o_que_vence_em_janeiro(hoje, como):
    hoje(2026, 12, 30)
    _conta("2027-01-01", 1)
    gasta(200, "2026-12-01", sub="r")                                      # dezembro pago antes da coluna existir
    futuro = plan.get_month_plan("2027-01")["livre"]
    desfaz = _paga(como, 30)
    assert _due() == [("2026-12-01", "None"), ("2026-12-30", "2027-01-01")] and _vence("r") == date(2027, 2, 1)
    p = plan.get_month_plan()
    assert (p["gasto"], p["livre"]) == (400.0, -400.0)                     # gasto de dezembro
    assert plan.get_month_plan("2027-01")["livre"] == futuro + 200
    hoje(2027, 1, 2)
    p = plan.get_month_plan()
    assert _status() == "paga" and (p["pendente"], p["gasto"], p["livre"], p["a_pagar"]) == (0.0, 0.0, 0.0, [])
    desfaz()
    assert _status() == "atrasada" and _vence("r") == date(2027, 1, 1) and plan.get_month_plan()["livre"] == -200.0


@pytest.mark.parametrize("como", ["paguei", "e_esse"])
def test_pago_em_janeiro_o_que_venceu_em_dezembro(hoje, como):
    hoje(2027, 1, 2)
    _conta("2026-12-30", 30)
    desfaz = _paga(como, 2)
    assert _due() == [("2027-01-02", "2026-12-30")] and _vence("r") == date(2027, 1, 30) and _status() == "pendente"
    p = plan.get_month_plan()
    assert (p["gasto"], p["pendente"], p["livre"]) == (200.0, 200.0, -400.0)
    hoje(2027, 1, 30)
    tools.mark_subscription_paid("r", 200)
    assert _status() == "paga" and _vence("r") == date(2027, 2, 28) and _due()[-1] == ("2027-01-30", "2027-01-30")
    desfaz()
    assert _status() == "paga"


def test_lancamento_antigo_sem_a_coluna_vale_pela_data(hoje):
    hoje(2027, 1, 2)
    _conta("2027-02-01", 1)
    gasta(200, "2026-12-30", sub="r")
    assert _status() == "atrasada"                                         # como hoje: conta só para dezembro
    gasta(200, "2027-01-02", sub="r")
    assert _status() == "paga"


def test_job_grava_o_vencimento_e_nao_quita_o_mes_vizinho(hoje, monkeypatch):
    hoje(2027, 1, 2)                                                       # o job ficou parado e a conta venceu dia 30
    _conta("2026-12-30", 30, auto=True)
    assert _roda_job(monkeypatch, 2027, 1, 2)["launched"] == 1
    assert _due() == [("2026-12-30", "2026-12-30")] and _status() == "pendente"
    assert _roda_job(monkeypatch, 2027, 1, 3)["launched"] == 0


def test_adiantar_o_mes_seguinte_nao_deixa_ele_pendente(hoje):
    hoje(2026, 12, 23)
    _conta("2027-01-20", 20)
    gasta(200, "2026-12-20", sub="r")
    tools.mark_subscription_paid("r", 200)
    hoje(2027, 1, 5)
    assert _due()[-1] == ("2026-12-23", "2027-01-20") and _status() == "paga"


def test_no_recomeco_o_pago_do_mes_vizinho_conta_inteiro(hoje):
    """Janeiro já não vai cobrar, então dezembro precisa contar: senão o dinheiro sumiria dos dois meses."""
    hoje(2026, 12, 23)
    _so(contas=[{"name": "Imobiliária Sol", "valor": 1000, "dia": 1}])
    parte = 1000 * 9 / 31
    hoje(2026, 12, 30)
    id = _pix("1.000,00", texto=SOL)
    antes = plan.get_month_plan()["livre"]
    assert antes == pytest.approx(-parte - 1000, abs=0.01)
    r = inbox.accept_inbox([id], recurrence_ids={id: inbox.list_inbox()["items"][0]["maybe_recurrence"]["id"]})
    assert r["accepted"] and plan.get_month_plan()["livre"] == antes


@pytest.mark.parametrize("mes", ["", "2027-01"])
def test_par_forte_do_mes_vizinho_tambem_nao_muda_ao_confirmar(hoje, mes):
    hoje(2026, 12, 30)
    _conta("2027-01-01", 1)
    gasta(200, "2026-12-01", sub="r")
    id = _pix("210,00", texto=SOL)
    olhar = [lambda: plan.get_month_plan(mes)["livre"]]
    antes = olhar[0]()
    inbox.accept_inbox([id], recurrence_ids={id: "r"})
    assert olhar[0]() == antes
    hoje(2027, 1, 1)
    assert _status() == "paga"


def test_par_forte_pago_adiantado_ja_nao_pesa_no_mes_seguinte(hoje):
    hoje(2026, 12, 30)
    _conta("2027-01-01", 1)
    id = _pix("200,00", texto=SOL)
    gasta(200, "2026-12-01", sub="r")
    hoje(2027, 1, 1)
    antes = plan.get_month_plan()["livre"]
    inbox.accept_inbox([id], recurrence_ids={id: "r"})
    assert antes == plan.get_month_plan()["livre"] == 0.0


# ─── Renda ligada a uma recorrência conta no mês do vencimento ───────────────

def _salario(vence, dia):
    run_dml("INSERT INTO accounts (id, name, type, status) VALUES ('c', 'NuConta', 'corrente', 'ativo')")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id) VALUES "
            "('r', 'Fulano', 3000, 'mensal', %(v)s, %(d)s, 'renda', 'ativa', 'NuConta', 'c')", {"v": vence, "d": dia})


def _recebe(como):
    if como == "recebi":
        tools.mark_subscription_paid("r", 3000)
    else:
        id = _entra("3.000,00")
        antes = [plan.get_month_plan(m)["livre"] for m in ("", "2027-01")]
        assert inbox.accept_inbox([id], recurrence_ids={id: "r"})["accepted"]
        assert [plan.get_month_plan(m)["livre"] for m in ("", "2027-01")] == antes        # par forte: confirmar não muda


def _renda(mes=""):
    p = plan.get_month_plan(mes)
    return p["renda_recebida"], p["renda_pendente"], p["livre"]


@pytest.mark.parametrize("como", ["recebi", "e_esse"])
def test_salario_de_janeiro_que_caiu_em_dezembro_conta_so_em_janeiro(hoje, como):
    hoje(2026, 12, 30)
    _salario("2027-01-05", 5)
    gasta(3000, "2026-12-05", "Receita", "r")                              # o de dezembro, lançado antes da coluna existir
    assert _renda() == (3000.0, 0.0, 3000.0)
    _recebe(como)
    assert _renda() == (3000.0, 0.0, 3000.0) and _renda("2027-01") == (3000.0, 0.0, 3000.0)
    hoje(2027, 1, 6)
    assert _status() == "paga" and _renda() == (3000.0, 0.0, 3000.0) and _renda("2026-12")[0] == 3000.0


@pytest.mark.parametrize("como", ["recebi", "e_esse"])
def test_salario_de_dezembro_que_caiu_em_janeiro_conta_so_em_dezembro(hoje, como):
    hoje(2027, 1, 2)
    _salario("2026-12-30", 30)
    assert _renda() == (0.0, 3000.0, 3000.0)
    if como == "recebi":
        _recebe(como)
    else:
        id = _entra("3.000,00")
        assert _renda() == (0.0, 3000.0, 3000.0)
        inbox.accept_inbox([id], recurrence_ids={id: "r"})
    assert _renda() == (0.0, 3000.0, 3000.0) and _status() == "pendente"   # janeiro ainda espera o dele
    assert _renda("2026-12") == (3000.0, 0.0, 3000.0)


@pytest.mark.parametrize("como", ["recebi", "e_esse"])
def test_no_recomeco_o_salario_adiantado_nao_soma_em_dezembro(hoje, como):
    hoje(2026, 12, 23)
    setup.restart_tracking()
    _salario("2027-01-05", 5)
    hoje(2026, 12, 30)
    parte = round(3000 * 9 / 31, 2)
    assert plan.get_month_plan()["base"] == "estimativa" and _renda()[2] == parte
    _recebe(como)
    assert _renda()[2] == parte and _renda("2027-01") == (3000.0, 0.0, 3000.0)
    hoje(2027, 1, 10)
    assert _renda() == (3000.0, 0.0, 3000.0)
    setup.restart_tracking()                                               # recomeço em janeiro: só a parte do mês, uma vez
    p = plan.get_month_plan()
    assert p["base"] == "estimativa" and p["livre"] == round(3000 * 22 / 31, 2)


def test_gasto_saldo_e_renda_avulsa_continuam_pela_data(hoje):
    from agents.nami.tools_accounts import get_accounts_overview
    hoje(2026, 12, 30)
    _salario("2027-01-05", 5)
    gasta(3000, "2026-12-05", "Receita", "r")
    antes = get_accounts_overview()["saldo_total"]
    tools.mark_subscription_paid("r", 3000)
    assert get_accounts_overview()["saldo_total"] == antes + 3000          # o dinheiro já está na conta
    gasta(100, "2026-12-30", "Receita")
    gasta(40, "2026-12-30")
    p = plan.get_month_plan()
    assert (p["renda_recebida"], p["gasto"], p["livre"]) == (3100.0, 40.0, 3060.0)


@pytest.mark.parametrize("dia, quitado, vence", [(29, "2027-01-05", "2027-02-05"), (28, "2026-12-05", "2027-01-05")])
def test_o_proximo_vencimento_gravado_vale_com_ate_uma_semana(hoje, dia, quitado, vence):
    hoje(2026, 12, dia)
    _salario("2027-01-05", 5)
    tx = tools.mark_subscription_paid("r", 3000)["transaction_id"]
    assert _due() == [(f"2026-12-{dia}", quitado)] and _vence("r").isoformat() == vence
    tools.undo_subscription_payment("r", tx)
    assert _due() == [] and _vence("r") == date(2027, 1, 5)


@pytest.mark.parametrize("recomeco", [False, True])
def test_salario_do_dia_5_que_caiu_dia_30_por_pix_pergunta_e_conta_em_janeiro(hoje, recomeco):
    hoje(2026, 12, 23)
    if recomeco:
        setup.restart_tracking()
    _salario("2027-01-05", 5)
    run_dml("UPDATE subscriptions SET name = 'Salário'")
    if not recomeco:
        gasta(3000, "2026-12-05", "Receita", "r")
    hoje(2026, 12, 30)
    id = _pix("3.000,00", "Pix recebido", "Você recebeu um Pix de R$ {} de EMPRESA X")

    def tudo():
        return _renda(), _renda("2027-01"), _vence("r"), _due(), inbox.list_inbox()
    antes = tudo()
    assert antes[4]["items"][0]["maybe_recurrence"] == {"id": "r", "name": "Salário", "categoria": None, "valor": 3000.0, "due": "2027-01-05"}
    assert inbox.accept_inbox([id])["needs_confirmation"] and antes[1] == (0.0, 3000.0, 3000.0)
    r = inbox.accept_inbox([id], recurrence_ids={id: "r"})
    assert _renda() == antes[0] and _renda("2027-01") == (3000.0, 0.0, 3000.0)
    assert _due()[-1] == ("2026-12-30", "2027-01-05") and _vence("r") == date(2027, 2, 5)
    for _ in range(2):
        inbox.restore_inbox(r["undo_ids"])
        assert tudo() == antes


# ─── Lupa, rodada 3: atrasada paga no fim do mês ─────────────────────────────

@pytest.mark.parametrize("como", ["paguei", "e_esse"])
def test_aluguel_atrasado_pago_no_fim_do_mes_quita_dezembro(hoje, como):
    hoje(2026, 12, 28)
    _conta("2026-12-01", 1)
    desfaz = _paga(como, 28)
    assert _due() == [("2026-12-28", "2026-12-01")] and _vence("r") == date(2027, 1, 1)
    assert plan.get_month_plan()["livre"] == -200.0 and plan.get_month_plan("2027-01")["livre"] == -200.0
    desfaz()
    assert _due() == [] and _vence("r") == date(2026, 12, 1)


# ─── Prisma: "Paguei" com a pendência da mesma conta ainda na tela ───────────

@pytest.mark.parametrize("loja, do_banco", [("Internet", "100,00"), ("Internet", "112,00"), ("Fulano", "104,00")])
@pytest.mark.parametrize("dia, vence, dia_do_paguei", [(23, "2026-12-20", 23), (20, "2026-12-20", 26), (30, "2027-01-01", 30), (28, "2026-12-01", 28)])
def test_paguei_transforma_a_pendencia_da_conta_em_possivel_repetido(hoje, dia, vence, dia_do_paguei, loja, do_banco):
    hoje(2026, 12, dia)
    run_dml("INSERT INTO accounts (id, name, type, status) VALUES ('c', 'NuConta', 'corrente', 'ativo')")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id) VALUES "
            "('r', 'Internet', 100, 'mensal', %(v)s, %(d)s, 'conta_fixa', 'ativa', 'NuConta', 'c')", {"v": vence, "d": int(vence[8:])})
    id = _pix(do_banco, texto="Você enviou R$ {} para " + loja)
    assert inbox.list_inbox()["items"][0]["maybe_recurrence"]["id"] == "r"
    hoje(2026, 12, dia_do_paguei)
    tx = tools.mark_subscription_paid("r", 100)["transaction_id"]
    item = inbox.list_inbox()["items"][0]
    assert item["maybe_duplicate_of"]["id"] == tx and item["maybe_recurrence"] is None
    assert plan.get_month_plan()["gasto"] == 100 and plan.get_month_plan()["inbox_pendente"] == 0
    # "Tudo certo" e o "É essa" de uma tela desatualizada: perguntam, nunca lançam em dobro.
    for pedido in ({}, {"recurrence_ids": {id: "r"}}):
        r = inbox.accept_inbox([id], **pedido)
        assert r["accepted"] == [] and r["needs_confirmation"][0]["maybe_duplicate_of"]["id"] == tx
    assert len(run_select("SELECT 1 FROM transactions WHERE deleted = FALSE")) == 1
    tools.undo_subscription_payment("r", tx)                               # desfez o "Paguei": volta a pergunta da conta
    hoje(2026, 12, dia)
    item = inbox.list_inbox()["items"][0]
    assert item["maybe_recurrence"]["id"] == "r" and item["maybe_duplicate_of"] is None


def test_paguei_e_e_essa_ao_mesmo_tempo_nunca_lancam_em_dobro(hoje):
    from concurrent.futures import ThreadPoolExecutor
    hoje(2026, 12, 23)
    _conta("2026-12-20", 20)
    for vez in range(6):
        id = _pix("200,00", texto=f"Você enviou R$ {{}} para Imobiliária Sol {vez}")
        with ThreadPoolExecutor(2) as ex:
            pago = ex.submit(tools.mark_subscription_paid, "r", 200)
            aceito = ex.submit(inbox.accept_inbox, [id], None, {id: "r"})
        r = aceito.result()
        # Se o "É essa" entrou primeiro, o "Paguei" adianta o mês seguinte; dezembro nunca tem dois.
        dues = [d for _, d in _due()]
        assert len(dues) == len(set(dues)) and (r["accepted"] or r["needs_confirmation"] or r["failed"])
        tools.undo_subscription_payment("r", pago.result()["transaction_id"])
        inbox.restore_inbox(r["undo_ids"])
        inbox.ignore_inbox([id])
        assert _due() == [] and _vence("r") == date(2026, 12, 20)


def test_duas_compras_iguais_uma_paga_so_explica_uma(hoje):
    hoje(2026, 12, 23)
    _conta("2026-12-20", 20)
    tools.mark_subscription_paid("r", 200)
    ids = [_pix("210,00", texto=SOL), _pix("205,00", texto=SOL)]
    assert sum(bool(i["maybe_duplicate_of"]) for i in inbox.list_inbox()["items"]) == 1 and len(ids) == 2


# ─── Lupa: "Paguei" quitou o mês anterior e o aviso do banco ficou no meio do caminho ────────────────────────

def _vivo(vence, kind):
    run_dml("INSERT INTO accounts (id, name, type, status) VALUES ('c', 'NuConta', 'corrente', 'ativo')")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id) VALUES "
            "('r', 'Vivo', 100, 'mensal', %(v)s, %(d)s, %(k)s, 'ativa', 'NuConta', 'c')", {"v": vence, "d": int(vence[8:]), "k": kind})


def _aviso(hoje, dia, kind, valor="100,00"):
    """O banco avisa, neste dia, um pagamento (ou recebimento) da Vivo."""
    hoje(*map(int, dia.split("-")))
    return _pix(valor, *(("Pix recebido", "Você recebeu um Pix de R$ {} de Vivo") if kind == "renda"
                         else ("Pix enviado", "Você enviou R$ {} para Vivo")))


def _paguei_em(hoje, dia):
    hoje(*map(int, dia.split("-")))
    return tools.mark_subscription_paid("r", 100)["transaction_id"]


def _perguntas():
    """O que cada pendência pergunta: (repetido de qual lançamento, vencimento da conta sugerida)."""
    return {i["id"]: ((i["maybe_duplicate_of"] or {}).get("id"), (i["maybe_recurrence"] or {}).get("due"))
            for i in inbox.list_inbox(50)["items"]}


@pytest.mark.parametrize("kind", ["conta_fixa", "renda"])
@pytest.mark.parametrize("vence, aviso, paguei", [
    ("2026-11-28", "2026-12-05", "2026-12-12"),       # o caso da Lupa: aviso a 7 dias do vencimento e a 7 do "Paguei"
    ("2026-11-28", "2026-12-08", "2026-12-05"),       # ordem inversa: "Paguei" antes, aviso depois
    ("2026-11-28", "2026-12-10", "2026-12-05"),       # o último dia da folga depois do "Paguei"
    ("2026-12-01", "2026-11-26", "2026-12-31"),       # aviso adiantado e "Paguei" só no fim do mês
])
def test_aviso_entre_o_vencimento_e_o_paguei_e_possivel_repetido(hoje, vence, aviso, paguei, kind):
    _vivo(vence, kind)
    if aviso < paguei:
        id = _aviso(hoje, aviso, kind)
        assert _perguntas() == {id: (None, vence)}
        tx = _paguei_em(hoje, paguei)
    else:
        tx = _paguei_em(hoje, paguei)
        id = _aviso(hoje, aviso, kind)
    assert _due() == [(paguei, vence)] and _perguntas() == {id: (tx, None)}
    # O "livre" conta o dinheiro uma vez só: com ou sem a pendência na caixa, dá o mesmo.
    com = plan.get_month_plan()
    recibo = inbox.ignore_inbox([id])["undo_ids"]
    assert (com["livre"], com["inbox_pendente"]) == (plan.get_month_plan()["livre"], 0.0)
    inbox.restore_inbox(recibo)
    # "Tudo certo" e "É essa" de uma tela desatualizada perguntam; nenhum lança.
    for pedido in ({}, {"recurrence_ids": {id: "r"}}):
        r = inbox.accept_inbox([id], **pedido)
        assert r["accepted"] == [] and r["needs_confirmation"][0]["maybe_duplicate_of"]["id"] == tx
    assert _due() == [(paguei, vence)]
    # É pergunta, não descarte: "É outro" lança separado, e desfazer traz a pergunta de volta.
    r = inbox.accept_inbox([id], force_ids=[id])
    assert r["accepted"] and len(run_select("SELECT 1 FROM transactions WHERE deleted = FALSE")) == 2
    inbox.restore_inbox(r["undo_ids"])
    assert _perguntas() == {id: (tx, None)}
    # Desfazer o "Paguei" devolve a pergunta da conta, e "É essa" quita o mesmo vencimento, uma vez.
    tools.undo_subscription_payment("r", tx)
    assert _perguntas() == {id: (None, vence)} and _vence("r") == date.fromisoformat(vence)
    assert inbox.accept_inbox([id], recurrence_ids={id: "r"})["accepted"] and _due() == [(aviso, vence)]


@pytest.mark.parametrize("kind", ["conta_fixa", "renda"])
@pytest.mark.parametrize("valor", ["100,00", "112,00"])
@pytest.mark.parametrize("aviso_nov, aviso_dez", [("2026-12-05", "2026-12-28"), ("2026-12-12", "2026-12-16")])
def test_dois_meses_reais_seguidos_nao_sao_repetidos_um_do_outro(hoje, aviso_nov, aviso_dez, valor, kind):
    _vivo("2026-11-28", kind)
    novembro = _aviso(hoje, aviso_nov, kind, valor)
    tx = _paguei_em(hoje, "2026-12-12")
    dezembro = _aviso(hoje, aviso_dez, kind, valor)
    esperado = {novembro: (tx, None), dezembro: (None, "2026-12-28")}
    assert _perguntas() == esperado
    # "É o mesmo" em novembro não faz a marca pular para o aviso de dezembro.
    recibo = inbox.ignore_inbox([novembro])["undo_ids"]
    assert _perguntas() == {dezembro: esperado[dezembro]}
    inbox.restore_inbox(recibo)
    # "É essa" em dezembro quita dezembro; novembro continua sendo o do "Paguei".
    r = inbox.accept_inbox([dezembro], recurrence_ids={dezembro: "r"})
    assert r["accepted"] and [d for _, d in _due()] == ["2026-11-28", "2026-12-28"] and _perguntas() == {novembro: (tx, None)}
    inbox.restore_inbox(r["undo_ids"])
    # Dezembro também pago por "Paguei": cada aviso fica com o seu lançamento.
    tx_dez = _paguei_em(hoje, aviso_dez)
    assert _perguntas() == {novembro: (tx, None), dezembro: (tx_dez, None)}


@pytest.mark.parametrize("kind", ["conta_fixa", "renda"])
def test_aviso_de_dezembro_sozinho_nao_e_repetido_do_paguei_de_novembro(hoje, kind):
    _vivo("2026-11-28", kind)
    _paguei_em(hoje, "2026-12-05")
    id = _aviso(hoje, "2026-12-11", kind)                                  # um dia depois da folga
    assert _perguntas() == {id: (None, "2026-12-28")}


@pytest.mark.parametrize("kind, repetido", [("conta_fixa", False), ("renda", True)])
def test_folga_antes_do_vencimento_e_de_5_dias_e_7_para_renda(hoje, kind, repetido):
    _vivo("2026-12-05", kind)
    id = _aviso(hoje, "2026-11-28", kind)
    tx = _paguei_em(hoje, "2026-12-07")
    assert (_perguntas()[id][0] == tx) == repetido


def test_pix_sem_o_nome_da_conta_no_meio_do_caminho_nao_pergunta(hoje):
    """Só o valor igual não basta longe das datas: o Pix para outra pessoa precisa continuar saindo do "livre"."""
    _vivo("2026-11-28", "conta_fixa")
    hoje(2026, 12, 5)
    id = _pix("100,00", texto="Você enviou R$ {} para Fulano")
    _paguei_em(hoje, "2026-12-12")
    assert _perguntas() == {id: (None, None)} and plan.get_month_plan()["inbox_pendente"] == 100.0


# ─── B1: recurring-status respeita tracking_since ────────────────────────────

def test_comeco_no_dia_24_nao_marca_recorrencias_anteriores_como_atrasadas(hoje):
    """Vencimento anterior a tracking_since sai de atrasada/pendente e vira agendada até o mês seguinte."""
    hoje(2026, 12, 24)
    setup.finish_setup(
        renda={"valor": 5000, "dia": 5},
        saldo=1200,
        contas=[
            {"name": "Aluguel", "categoria": "Moradia", "valor": 1500, "dia": 10, "aproximado": False},
            {"name": "Luz", "categoria": "Moradia", "valor": 180, "dia": 28, "aproximado": True},
        ],
        cartoes=[],
    )
    st = tools.get_recurring_status()
    por_nome = {it["name"]: it["cycle_status"] for it in st["items"]}
    assert por_nome == {"Renda": "agendada", "Aluguel": "agendada", "Luz": "pendente"}
    assert st["pendentes_count"] == 1 and st["renda_pendente"] == 0.0 and st["custo_fixo_mensal"] == 1680.0

    # Conta que vence depois de tracking_since continua ficando atrasada normalmente se passar do dia.
    hoje(2026, 12, 29)
    por_nome_29 = {it["name"]: it["cycle_status"] for it in tools.get_recurring_status()["items"]}
    assert por_nome_29 == {"Renda": "agendada", "Aluguel": "agendada", "Luz": "atrasada"}

    # No mês seguinte, todas vencem depois de tracking_since e seguem o ciclo normal.
    hoje(2027, 1, 3)
    assert {it["name"]: it["cycle_status"] for it in tools.get_recurring_status()["items"]} == {
        "Renda": "pendente", "Aluguel": "pendente", "Luz": "pendente"
    }
    hoje(2027, 1, 15)
    assert {it["name"]: it["cycle_status"] for it in tools.get_recurring_status()["items"]} == {
        "Renda": "atrasada", "Aluguel": "atrasada", "Luz": "pendente"
    }


def test_recomecar_tira_atraso_e_desfazer_devolve_inclusive_em_outra_ordem_e_em_paralelo(hoje):
    """Recomeçar de hoje limpa o atraso anterior; desfazer devolve (repetido, fora de ordem ou simultâneo)."""
    hoje(2026, 12, 15)
    t_setup = setup.finish_setup(
        renda={"valor": 5000, "dia": 5},
        contas=[{"name": "Aluguel", "categoria": "Moradia", "valor": 1500, "dia": 10, "aproximado": False},
                {"name": "Internet", "categoria": "Moradia", "valor": 100, "dia": 20, "aproximado": False}],
    )["undo_token"]
    # Internet vence dia 20: no dia 24 já está atrasada em relação ao tracking_since=15/12.
    hoje(2026, 12, 24)
    assert {it["name"]: it["cycle_status"] for it in tools.get_recurring_status()["items"]} == {
        "Renda": "agendada", "Aluguel": "agendada", "Internet": "atrasada"
    }
    # Recomeçar no dia 24: Internet (dia 20 < 24) também deixa de estar atrasada.
    t_restart = setup.restart_tracking()["undo_token"]
    assert {it["name"]: it["cycle_status"] for it in tools.get_recurring_status()["items"]} == {
        "Renda": "agendada", "Aluguel": "agendada", "Internet": "agendada"
    }
    # Desfazer o recomeço em paralelo e repetido volta para tracking_since=15/12 sem duplicar erro.
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: setup.undo_setup(t_restart), range(4)))
    assert all(r["status"] == "ok" for r in rs)
    assert {it["name"]: it["cycle_status"] for it in tools.get_recurring_status()["items"]} == {
        "Renda": "agendada", "Aluguel": "agendada", "Internet": "atrasada"
    }
    # E se o começo e um novo recomeço forem desfeitos em outra ordem (começo primeiro, depois recomeço):
    t_restart2 = setup.restart_tracking()["undo_token"]
    assert setup.undo_setup(t_setup)["status"] == "ok"
    assert setup.undo_setup(t_restart2)["status"] == "ok"
    assert tools.get_recurring_status()["items"] == []


# ─── B2: aviso ignorado antes do "Paguei" não rouba o par do aviso seguinte ──

@pytest.mark.parametrize("valor_pago", [59.90, 60.00])
@pytest.mark.parametrize("titulo_1", ["Pix enviado", "Aviso"])
def test_aviso_ignorado_antes_do_paguei_nao_rouba_par_do_novo_aviso(hoje, valor_pago, titulo_1):
    """Ignorar um aviso antes do 'Paguei' não pode consumir o lançamento: o aviso seguinte vem como repetido."""
    hoje(2026, 12, 24)
    _so(contas=[{"name": "Celular", "valor": 59.90, "dia": 26}])
    sub_id = run_select("SELECT id FROM subscriptions WHERE name = 'Celular'")[0]["id"]

    aviso_1 = inbox.receive_notification(
        "com.nu.production", titulo_1, "Pix de R$ 59,90 para CLARO S.A realizado com sucesso", None,
    )["id"]
    undo_ign = inbox.ignore_inbox([aviso_1])["undo_ids"]

    tx_id = tools.mark_subscription_paid(sub_id, valor_pago)["transaction_id"]
    livre_apos_paguei = plan.get_month_plan()["livre"]

    aviso_2 = inbox.receive_notification(
        "com.nu.production", "Pix enviado", "Você enviou R$ 59,90 para CLARO S.A", None,
    )["id"]

    caixa = inbox.list_inbox(50)
    item_2 = next(i for i in caixa["items"] if i["id"] == aviso_2)
    assert item_2["maybe_duplicate_of"] is not None
    assert item_2["maybe_duplicate_of"]["id"] == tx_id
    assert item_2["maybe_duplicate_of"]["name"] == "Celular (pago)"
    assert item_2["maybe_recurrence"] is None
    assert caixa["total_valor"] == 0.0
    assert plan.get_month_plan()["inbox_pendente"] == 0.0
    assert plan.get_month_plan()["livre"] == livre_apos_paguei

    # "Tá certo" sem force não lança em dobro.
    aceite = inbox.accept_inbox([aviso_2])
    assert aceite["accepted"] == [] and aceite["needs_confirmation"][0]["id"] == aviso_2
    assert len(run_select("SELECT 1 FROM transactions WHERE deleted = FALSE")) == 1

    # Desfazer o "Paguei" e o "Ignorar" em paralelo/repetido funciona e devolve a pergunta da conta fixa.
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: tools.undo_subscription_payment(sub_id, tx_id), range(4)))
    assert all(r["status"] == "ok" for r in rs)
    item_2_sem_paguei = next(i for i in inbox.list_inbox(50)["items"] if i["id"] == aviso_2)
    assert item_2_sem_paguei["maybe_duplicate_of"] is None
    assert item_2_sem_paguei["maybe_recurrence"]["id"] == sub_id

    # Desfazer o "Ignorar" do primeiro aviso também é idempotente em paralelo.
    with ThreadPoolExecutor(4) as ex:
        rs2 = list(ex.map(lambda _: inbox.restore_inbox(undo_ign), range(4)))
    assert all(r["status"] == "ok" for r in rs2)
    assert len(inbox.list_inbox(50)["items"]) == 2


def test_desfazer_b2_em_outra_ordem_ignorar_primeiro_depois_paguei(hoje):
    """Desfazer primeiro o Ignorar do aviso antigo e depois o Paguei mantém consistência sem duplicar."""
    hoje(2026, 12, 24)
    _so(contas=[{"name": "Celular", "valor": 59.90, "dia": 26}])
    sub_id = run_select("SELECT id FROM subscriptions WHERE name = 'Celular'")[0]["id"]

    aviso_1 = inbox.receive_notification(
        "com.nu.production", "Pix enviado", "Pix de R$ 59,90 para CLARO S.A realizado com sucesso", None,
    )["id"]
    undo_ign = inbox.ignore_inbox([aviso_1])["undo_ids"]
    tx_id = tools.mark_subscription_paid(sub_id, 59.90)["transaction_id"]
    aviso_2 = inbox.receive_notification(
        "com.nu.production", "Pix enviado", "Você enviou R$ 59,90 para CLARO S.A", None,
    )["id"]

    # Desfaz primeiro o Ignorar (aviso_1 volta como pending) e depois o Paguei.
    assert inbox.restore_inbox(undo_ign)["restored"][0]["id"] == aviso_1
    assert inbox.restore_inbox(undo_ign)["restored"][0]["id"] == aviso_1  # repetir não duplica
    assert tools.undo_subscription_payment(sub_id, tx_id)["status"] == "ok"
    assert tools.undo_subscription_payment(sub_id, tx_id)["status"] == "ok"
    assert run_select("SELECT 1 FROM transactions WHERE deleted = FALSE") == []
    assert {i["id"] for i in inbox.list_inbox(50)["items"]} == {aviso_1, aviso_2}


# ─── B4: estorno no cartão volta para o livre ────────────────────────────────

def _cartao_setup(closing_day=13, due_day=20):
    run_dml("INSERT INTO accounts (id, name, institution, type, status, balance_inicial) "
            "VALUES ('c', 'NuConta', 'Nubank', 'corrente', 'ativo', 1000)")
    run_dml("INSERT INTO credit_cards (id, name, account_id, limite, closing_day, due_day, last4, status) "
            "VALUES ('card', 'Nubank', 'c', 5000, %(cl)s, %(du)s, '1234', 'ativo')",
            {"cl": closing_day, "du": due_day})
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()


def _estorno(valor="59,90", loja="SPOTIFY", dia="2026-12-24"):
    return inbox.receive_notification(
        "com.nu.production", "Compra estornada", f"A compra de R$ {valor} em {loja} foi estornada", f"{dia}T10:00:00",
    )["id"]


def test_estorno_confirmado_sobe_o_livre_uma_vez_sem_virar_renda_e_desfazer_reverte(hoje):
    """Estorno no cartão (no mês e na estimativa) sobe o livre só após 'Tá certo', sem entrar como renda."""
    hoje(2026, 12, 24)
    setup.finish_setup(
        renda={"valor": 3100, "dia": 5},
        saldo=1000,
        contas=[{"name": "Luz", "categoria": "Moradia", "valor": 310, "dia": 28, "aproximado": False}],
        cartoes=[{"name": "Nubank", "last4": "1234", "due_day": 20}],
    )
    antes = plan.get_month_plan()

    # Enquanto está pendente, estorno não mexe no livre.
    est_id = _estorno("59,90", "SPOTIFY", "2026-12-24")
    pendente = plan.get_month_plan()
    assert pendente["livre"] == antes["livre"] and pendente["inbox_pendente"] == 0.0

    # Ao confirmar "Tá certo", o livre sobe 59,90 uma única vez, sem virar renda nem deixar gasto negativo.
    r = inbox.accept_inbox([est_id])
    assert len(r["accepted"]) == 1
    depois = plan.get_month_plan()
    assert depois["livre"] == pytest.approx(antes["livre"] + 59.90, abs=0.01)
    assert depois["renda_recebida"] == antes["renda_recebida"]
    assert depois["renda_total"] == antes["renda_total"]
    assert depois["gasto"] == 0.0 and depois["barra"]["gasto"] == 0.0

    # Desfazer em paralelo e repetido devolve o livre exatamente ao valor anterior.
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: inbox.restore_inbox(r["undo_ids"]), range(4)))
    assert all(x["status"] == "ok" for x in rs)
    voltou = plan.get_month_plan()
    assert voltou["livre"] == antes["livre"] and voltou["renda_total"] == antes["renda_total"]


def test_estorno_de_compra_em_fatura_fechada_abate_fatura_e_nao_conta_de_novo_ao_pagar(hoje):
    """Compra na fatura já fechada: estorno sobe o livre uma vez, reduz a fatura e pagar o resto não muda o livre."""
    hoje(2026, 12, 24)
    _cartao_setup(closing_day=10, due_day=28)
    gasta(3000, "2026-12-05", tipo="Receita")
    # Compra de R$ 200 feita em 05/12 cai na fatura 2026-12 (fechou em 10/12, vence em 28/12 -> fechada).
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, card_id, data) "
            "VALUES ('c1', 'SPOTIFY', 59.90, 'Despesa', 'Assinaturas', 'Nubank', 'card', '2026-12-05'),"
            "('c2', 'Mercado', 140.10, 'Despesa', 'Supermercado', 'Nubank', 'card', '2026-12-05')")

    antes = plan.get_month_plan()
    assert antes["livre"] == 2800.0 and antes["gasto"] == 200.0
    fatura_antes = next(i for i in tools_credit_cards.get_card_invoices("card")["invoices"] if i["id"] == "2026-12")
    assert fatura_antes["status"] == "fechada" and fatura_antes["restante"] == 200.0

    est_id = _estorno("59,90", "SPOTIFY", "2026-12-24")
    r = inbox.accept_inbox([est_id])
    depois = plan.get_month_plan()
    assert depois["livre"] == pytest.approx(2859.90, abs=0.01)
    assert depois["gasto"] == pytest.approx(140.10, abs=0.01)
    assert depois["renda_recebida"] == 3000.0 and depois["renda_total"] == 3000.0

    # A fatura fechada já cai para R$ 140,10 em `get_card_invoices` e em `a_pagar`.
    fatura_depois = next(i for i in tools_credit_cards.get_card_invoices("card")["invoices"] if i["id"] == "2026-12")
    assert fatura_depois["restante"] == pytest.approx(140.10, abs=0.01)
    assert next(a for a in depois["a_pagar"] if a["kind"] == "fatura")["valor"] == pytest.approx(140.10, abs=0.01)

    # Pagar o restante da fatura (transferência) quita o cartão sem mexer no livre.
    pay = tools_credit_cards.register_card_payment("card", 140.10, data="2026-12-24")
    assert pay["status"] == "ok"
    apos_pagar = plan.get_month_plan()
    assert apos_pagar["livre"] == depois["livre"]
    fatura_paga = next(i for i in tools_credit_cards.get_card_invoices("card")["invoices"] if i["id"] == "2026-12")
    assert fatura_paga["status"] == "paga" and fatura_paga["restante"] == 0.0

    # Desfazer o estorno reverte o livre (volta a 2800) e reabre a diferença na fatura (59,90).
    inbox.restore_inbox(r["undo_ids"])
    assert plan.get_month_plan()["livre"] == 2800.0
    fatura_reaberta = next(i for i in tools_credit_cards.get_card_invoices("card")["invoices"] if i["id"] == "2026-12")
    assert fatura_reaberta["restante"] == pytest.approx(59.90, abs=0.01)


def test_estorno_de_compra_em_fatura_ja_paga_vira_credito_e_desfazer_em_outra_ordem(hoje):
    """Compra em fatura já paga: estorno sobe o livre uma vez, vira crédito na fatura aberta e desfaz em qualquer ordem."""
    hoje(2026, 12, 24)
    _cartao_setup(closing_day=10, due_day=18)
    gasta(3000, "2026-12-05", tipo="Receita")
    # Compra de novembro na fatura 2026-12 (fechou 10/12, venceu 18/12) e já paga em 18/12.
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, card_id, data) "
            "VALUES ('antiga', 'SPOTIFY', 59.90, 'Despesa', 'Assinaturas', 'Nubank', 'card', '2026-11-25')")
    assert tools_credit_cards.register_card_payment("card", 59.90, data="2026-12-18")["status"] == "ok"
    # Compra nova em 20/12 já na fatura aberta 2027-01.
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, card_id, data) "
            "VALUES ('nova', 'Livraria', 100.00, 'Despesa', 'Educacao', 'Nubank', 'card', '2026-12-20')")

    antes = plan.get_month_plan()
    assert antes["livre"] == 2900.0

    est1 = _estorno("59,90", "SPOTIFY", "2026-12-24")
    est2 = _estorno("20,00", "UBER", "2026-12-24")
    r1 = inbox.accept_inbox([est1])
    r2 = inbox.accept_inbox([est2])

    depois = plan.get_month_plan()
    assert depois["livre"] == pytest.approx(2979.90, abs=0.01)
    assert depois["gasto"] == pytest.approx(20.10, abs=0.01)
    assert depois["renda_total"] == 3000.0

    # Fatura 2026-12 segue paga e os estornos abatem a fatura aberta 2027-01 (100 - 79,90 = 20,10).
    invs = {i["id"]: i for i in tools_credit_cards.get_card_invoices("card")["invoices"]}
    assert invs["2026-12"]["status"] == "paga" and invs["2026-12"]["restante"] == 0.0
    assert invs["2027-01"]["status"] == "aberta" and invs["2027-01"]["restante"] == pytest.approx(20.10, abs=0.01)

    # Pagar o restante da fatura aberta não altera o livre, nem no mês seguinte o estorno conta de novo.
    assert tools_credit_cards.register_card_payment("card", 20.10, data="2026-12-24")["status"] == "ok"
    assert plan.get_month_plan()["livre"] == depois["livre"]
    assert plan.get_month_plan("2027-01")["livre"] == 0.0

    # Desfazer fora de ordem (primeiro r1, depois r2) restaura exatamente o livre passo a passo.
    inbox.restore_inbox(r1["undo_ids"])
    assert plan.get_month_plan()["livre"] == pytest.approx(2920.00, abs=0.01)
    inbox.restore_inbox(r2["undo_ids"])
    assert plan.get_month_plan()["livre"] == 2900.0


# ─── A1: estorno de compra parcelada ("perguntar e cancelar") ────────────────

def _compra_parcelada(hoje, valor="600,00", vezes=12, loja="MAGAZINE LUÍZA", dia="2026-12-20"):
    hoje(*map(int, dia.split("-")))
    pid = inbox.receive_notification(
        "com.nu.production", "Compra aprovada",
        f"Compra de R$ {valor} em {vezes}x aprovada em {loja} no cartão final 1234",
        f"{dia}T10:00:00",
    )["id"]
    r = inbox.accept_inbox([pid])
    assert len(r["accepted"]) == 1
    gid = run_select("SELECT installment_group_id FROM nami_inbox WHERE id = %(i)s", {"i": pid})[0]["installment_group_id"]
    return pid, gid, r["undo_ids"]


def _meses_12():
    return ["2026-12"] + [f"2027-{m:02d}" for m in range(1, 12)]


def test_estorno_parcelado_600_em_12x_soma_bate_com_sem_compra_e_nenhum_mes_sobe(hoje):
    """Obrigatório A1: compra 600 em 12x + estorno total -> nenhum mês acima de 'sem compra' e soma igual."""
    hoje(2026, 12, 24)
    _cartao_setup(closing_day=13, due_day=20)
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, conta, account_id) "
            "VALUES ('sal', 'Salário', 3000, 'mensal', '2026-12-05', 5, 'renda', 'ativa', 'NuConta', 'c')")
    gasta(3000, "2026-12-05", tipo="Receita", sub="sal")

    sem_compra = {m: plan.get_month_plan(m)["livre"] for m in _meses_12()}

    _, gid, _ = _compra_parcelada(hoje, "600,00", 12, "MAGAZINE LUÍZA", "2026-12-20")
    hoje(2026, 12, 24)
    com_compra = {m: plan.get_month_plan(m)["livre"] for m in _meses_12()}
    assert all(com_compra[m] == pytest.approx(sem_compra[m] - 50.0, abs=0.01) for m in _meses_12())

    est_id = _estorno("600,00", "MAGAZINE LUÍZA", "2026-12-24")
    item = inbox.list_inbox(50)["items"][0]
    assert item["maybe_installment_refund"] == [{
        "id": gid, "name": "MAGAZINE LUÍZA", "total_valor": 600.0, "num_parcelas": 12,
        "first_due": "2026-12-20", "parcelas_cobradas": 1, "valor_cobrado": 50.0,
        "parcelas_futuras": 11, "valor_futuro": 550.0,
    }]

    # Sem resposta ("Tudo certo") NÃO lança.
    sem_resp = inbox.accept_inbox([est_id])
    assert sem_resp["accepted"] == [] and sem_resp["needs_confirmation"][0]["id"] == est_id

    # "Sim": cancela as 11 parcelas futuras e lança estorno só dos R$ 50,00 já cobrados.
    r = inbox.accept_inbox([est_id], installment_refund_ids={est_id: gid})
    assert len(r["accepted"]) == 1 and r["failed"] == []
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": gid})) == 1
    assert run_select("SELECT deleted FROM installment_groups WHERE id = %(g)s", {"g": gid}) == [{"deleted": True}]

    apos_estorno = {m: plan.get_month_plan(m)["livre"] for m in _meses_12()}
    for m in _meses_12():
        assert apos_estorno[m] <= sem_compra[m] + 0.01, (m, apos_estorno[m], sem_compra[m])
        assert apos_estorno[m] == pytest.approx(sem_compra[m], abs=0.01), (m, apos_estorno[m], sem_compra[m])
    assert sum(apos_estorno.values()) == pytest.approx(sum(sem_compra.values()), abs=0.01)
    assert tools_credit_cards._card_debt("card") == 0.0

    # Desfazer em paralelo e repetido devolve as 11 parcelas, apaga o estorno e volta a pendência.
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: inbox.restore_inbox(r["undo_ids"]), range(4)))
    assert all(x["status"] == "ok" for x in rs)
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": gid})) == 12
    assert run_select("SELECT deleted FROM installment_groups WHERE id = %(g)s", {"g": gid}) == [{"deleted": False}]
    assert {m: plan.get_month_plan(m)["livre"] for m in _meses_12()} == com_compra
    assert inbox.list_inbox(50)["items"][0]["maybe_installment_refund"][0]["id"] == gid


def test_estorno_parcelado_resposta_nao_segue_como_estorno_comum(hoje):
    """Responder 'não' (force_ids) lança estorno comum e mantém todas as parcelas vivas."""
    hoje(2026, 12, 24)
    _cartao_setup(closing_day=13, due_day=20)
    gasta(3000, "2026-12-05", tipo="Receita")
    _, gid, _ = _compra_parcelada(hoje, "600,00", 12, "MAGAZINE LUÍZA", "2026-12-20")
    hoje(2026, 12, 24)
    est_id = _estorno("600,00", "MAGAZINE LUÍZA", "2026-12-24")

    r = inbox.accept_inbox([], force_ids=[est_id])
    assert len(r["accepted"]) == 1
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": gid})) == 12
    tx = run_select("SELECT valor, tipo FROM transactions WHERE id = %(i)s", {"i": r["accepted"][0]["transaction_id"]})[0]
    assert tx == {"valor": 600.0, "tipo": "Receita"}

    inbox.restore_inbox(r["undo_ids"])
    assert inbox.list_inbox(50)["items"][0]["maybe_installment_refund"][0]["id"] == gid


@pytest.mark.parametrize("ordem_desfazer", [(0, 1), (1, 0)])
def test_duas_compras_parceladas_iguais_informa_data_e_parcelas_e_desfaz_em_outra_ordem(hoje, ordem_desfazer):
    """Duas compras iguais: pergunta traz data e parcelas das duas; cancela só a escolhida e desfaz em qualquer ordem."""
    _cartao_setup(closing_day=13, due_day=20)
    _, g1, _ = _compra_parcelada(hoje, "600,00", 12, "MAGAZINE LUÍZA", "2026-10-15")
    _, g2, _ = _compra_parcelada(hoje, "600,00", 12, "MAGAZINE LUÍZA", "2026-12-20")
    hoje(2026, 12, 24)

    est1 = inbox.receive_notification(
        "com.nu.production", "Compra estornada", "A compra de R$ 600,00 em MAGAZINE LUÍZA foi estornada", "2026-12-24T10:00:00",
    )["id"]
    opcoes = inbox.list_inbox(50)["items"][0]["maybe_installment_refund"]
    assert [(o["id"], o["first_due"], o["parcelas_cobradas"], o["valor_cobrado"], o["parcelas_futuras"]) for o in opcoes] == [
        (g2, "2026-12-20", 1, 50.0, 11),
        (g1, "2026-10-15", 3, 150.0, 9),
    ]

    # Pessoa escolhe cancelar a compra mais antiga (g1): só g1 é cancelada e g2 segue intacta.
    r1 = inbox.accept_inbox([est1], installment_refund_ids={est1: g1})
    assert len(r1["accepted"]) == 1
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g1})) == 3
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g2})) == 12
    assert run_select("SELECT valor FROM transactions WHERE id = %(i)s", {"i": r1["accepted"][0]["transaction_id"]}) == [{"valor": 150.0}]

    # Segundo estorno igual (outra hora): pergunta duplicado + oferece apenas g2; com force_ids + installment_refund_ids cancela g2.
    est2 = inbox.receive_notification(
        "com.nu.production", "Compra estornada", "A compra de R$ 600,00 em MAGAZINE LUÍZA foi estornada", "2026-12-24T11:00:00",
    )["id"]
    item2 = inbox.list_inbox(50)["items"][0]
    assert item2["maybe_duplicate_of"] is not None and [o["id"] for o in item2["maybe_installment_refund"]] == [g2]
    assert inbox.accept_inbox([est2], installment_refund_ids={est2: g2})["accepted"] == []  # falta responder o duplicado
    r2 = inbox.accept_inbox([est2], force_ids=[est2], installment_refund_ids={est2: g2})
    assert len(r2["accepted"]) == 1
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g2})) == 1

    # Desfazer em qualquer ordem restaura exatamente o grupo correspondente.
    pares = [(r1["undo_ids"], g1, g2, 1), (r2["undo_ids"], g2, g1, 3)]
    primeiro, segundo = pares[ordem_desfazer[0]], pares[ordem_desfazer[1]]
    inbox.restore_inbox(primeiro[0])
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": primeiro[1]})) == 12
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": primeiro[2]})) == primeiro[3]
    inbox.restore_inbox(segundo[0])
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g1})) == 12
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g2})) == 12


def test_estorno_parcelado_concorrencia_centavos_zero_cobrado_e_ordem_inversa_com_compra(hoje):
    """Cobre disputa simultânea no mesmo grupo, centavos (3x de 100), 0 cobrada e desfazer compra antes do estorno."""
    _cartao_setup(closing_day=13, due_day=20)
    # 1) Centavos: 100 em 3x (33,34 + 33,33 + 33,33) -> estorna 33,34 e cancela 66,66.
    _, g_cem, _ = _compra_parcelada(hoje, "100,00", 3, "LOJA CEM", "2026-12-20")
    hoje(2026, 12, 24)
    e_a = inbox.receive_notification("com.nu.production", "Compra estornada", "A compra de R$ 100,00 em LOJA CEM foi estornada", "2026-12-24T09:00:00")["id"]
    e_b = inbox.receive_notification("com.nu.production", "Compra estornada", "A compra de R$ 100,00 em LOJA CEM foi estornada", "2026-12-24T10:00:00")["id"]
    # Disputa simultânea pelo mesmo grupo: exatamente 1 cancela e o outro falha sem 500 nem duplicação.
    with ThreadPoolExecutor(2) as ex:
        rs = list(ex.map(lambda eid: inbox.accept_inbox([eid], force_ids=[eid], installment_refund_ids={eid: g_cem}), [e_a, e_b]))
    assert sum(len(x["accepted"]) for x in rs) == 1 and sum(len(x["failed"]) for x in rs) == 1
    vencedor = next(x for x in rs if x["accepted"])
    assert run_select("SELECT valor FROM transactions WHERE id = %(i)s", {"i": vencedor["accepted"][0]["transaction_id"]}) == [{"valor": 33.34}]

    # 2) Desfazer compra original antes de desfazer o estorno não ressuscita grupo zumbi.
    p_orig, g_orig, undo_compra = _compra_parcelada(hoje, "600,00", 12, "MAGAZINE LUÍZA", "2026-12-20")
    hoje(2026, 12, 24)
    e_orig = _estorno("600,00", "MAGAZINE LUÍZA", "2026-12-24")
    undo_est = inbox.accept_inbox([e_orig], installment_refund_ids={e_orig: g_orig})["undo_ids"]
    inbox.restore_inbox(undo_compra)   # apaga a compra original primeiro
    inbox.restore_inbox(undo_est)      # desfaz o estorno depois: não pode ressuscitar parcelas da compra desfeita
    assert run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g_orig}) == []
    assert run_select("SELECT deleted FROM installment_groups WHERE id = %(g)s", {"g": g_orig}) == [{"deleted": True}]

    # 3) Compra com 0 parcelas cobradas (1ª parcela ainda futura): cancela todas sem lançar R$ 0,00 e desfaz inteiro.
    hoje(2026, 12, 24)
    from agents.nami import tools_installments as inst
    g_fut = inst.create_installment("LOJA FUTURA", 300.0, 3, "", "Lazer", "2026-12-28", card_id="card")["group_id"]
    e_fut = _estorno("300,00", "LOJA FUTURA", "2026-12-24")
    # Aceitar em paralelo (idempotência) cancela uma vez só sem duplicar nem falhar.
    with ThreadPoolExecutor(6) as ex:
        rs_fut = list(ex.map(lambda _: inbox.accept_inbox([e_fut], installment_refund_ids={e_fut: g_fut}), range(6)))
    assert all(len(x["accepted"]) == 1 and x["accepted"][0]["transaction_id"] is None for x in rs_fut)
    assert len({x["undo_ids"][0] for x in rs_fut}) == 1
    assert run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g_fut}) == []
    inbox.restore_inbox(rs_fut[0]["undo_ids"])
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": g_fut})) == 3


def test_estorno_que_nao_combina_com_parcelado_segue_direto_sem_perguntar(hoje):
    """Outro valor, outra loja, outro cartão ou parcelado sem parcelas futuras: não pergunta."""
    _cartao_setup(closing_day=13, due_day=20)
    run_dml("INSERT INTO credit_cards (id, name, account_id, limite, closing_day, due_day, last4, status) "
            "VALUES ('card2', 'Outro', 'c', 5000, 13, 20, '9999', 'ativo')")
    tools._invalidate_cards_cache()
    _, _, _ = _compra_parcelada(hoje, "600,00", 12, "MAGAZINE LUÍZA", "2026-12-20")
    # Compra já totalmente cobrada (2x em out e nov -> 0 futuras em 24/12).
    _, _, _ = _compra_parcelada(hoje, "200,00", 2, "LOJA TERMINADA", "2026-10-10")
    hoje(2026, 12, 24)

    e_valor = _estorno("500,00", "MAGAZINE LUÍZA", "2026-12-24")
    e_loja = _estorno("600,00", "OUTRA LOJA", "2026-12-24")
    e_fim = _estorno("200,00", "LOJA TERMINADA", "2026-12-24")
    e_card = inbox.receive_notification(
        "com.nu.production", "Compra estornada",
        "A compra de R$ 600,00 em MAGAZINE LUÍZA foi estornada no cartão final 9999", "2026-12-24T12:00:00",
    )["id"]

    por_id = {i["id"]: i for i in inbox.list_inbox(50)["items"]}
    for eid in (e_valor, e_loja, e_fim, e_card):
        assert por_id[eid]["maybe_installment_refund"] is None
    r = inbox.accept_inbox([e_valor, e_loja, e_fim, e_card])
    assert len(r["accepted"]) == 4 and r["needs_confirmation"] == []


# ─── "Livre esta semana" (spec 092, US 4, FR-024..028) ───────────────────────

def _cenario_mensal_basico():
    """Conta corrente + renda de 3000 + conta fixa pendente de 400 no mês 2026-12."""
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('c', 'C', 'corrente', 'ativo', 0)")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status) VALUES "
            "('r', 'Salário', 3000, 'mensal', '2026-12-05', 5, 'renda', 'ativa'),"
            "('l', 'Luz', 400, 'mensal', '2026-12-28', 28, 'conta_fixa', 'ativa')")
    gasta(3000, "2026-12-05", "Receita", "r")


def test_livre_semana_semana_cheia_desconta_conta_fixa_e_pendencia(hoje):
    """25/12 -> 7 dias restantes (1 semana cheia); livre já desconta conta fixa pendente e pendência da caixa."""
    hoje(2026, 12, 25)
    _cenario_mensal_basico()
    gasta(1800, "2026-12-10")                  # gasto realizado
    chega("100,00", "2026-12-25")              # pendência da caixa "Pra conferir"
    # livre = 3000 - 1800 (gasto) - 400 (conta fixa pendente) - 100 (pendência) = 700
    p = plan.get_month_plan()
    assert p["status"] == "ok" and p["dias_restantes"] == 7 and p["semanas_restantes"] == 1
    assert p["pendente"] == 400.0 and p["inbox_pendente"] == 100.0 and p["livre"] == 700.0
    assert p["reservado_metas_semana"] == 0.0
    assert p["livre_semana"] == 700.0 and p["livre_por_dia"] == 100.0
    assert "segurar_por_dia" not in p


def test_livre_semana_ultimo_dia_do_mes_no_azul_e_estourado(hoje):
    """31/12 -> 1 dia restante (mínimo 1 semana); no azul e no vermelho mantém o total do mês."""
    hoje(2026, 12, 31)
    _cenario_mensal_basico()
    gasta(2450, "2026-12-10")                  # livre = 3000 - 2450 - 400 = 150
    p = plan.get_month_plan()
    assert p["dias_restantes"] == 1 and p["semanas_restantes"] == 1
    assert p["livre_semana"] == 150.0 and p["livre_por_dia"] == 150.0

    gasta(300, "2026-12-31")                   # agora livre = -150 no último dia do mês
    p_est = plan.get_month_plan()
    assert p_est["estourou"] is True and p_est["livre_semana"] == -150.0
    assert p_est["livre_por_dia"] == 0.0 and "segurar_por_dia" not in p_est


def test_livre_semana_oito_dias_restantes_fecha_com_por_dia_sem_salto(hoje):
    """Cenário 24/12 -> 8 dias restantes, livre 800: 100/dia e 700 na semana; em 25/12 após gastar 100, segue 700."""
    hoje(2026, 12, 24)
    _cenario_mensal_basico()
    gasta(1800, "2026-12-10")                  # livre = 3000 - 1800 - 400 = 800
    p24 = plan.get_month_plan()
    assert p24["dias_restantes"] == 8 and p24["semanas_restantes"] == 2
    assert p24["livre_semana"] == 700.0 and p24["livre_por_dia"] == 100.0
    assert p24["reservado_metas_semana"] == 0.0

    # Gastando exatamente a cota diária de R$ 100 no dia 24, em 25/12 o livre da semana segue R$ 700 (sem salto).
    gasta(100, "2026-12-24")
    hoje(2026, 12, 25)
    p25 = plan.get_month_plan()
    assert p25["dias_restantes"] == 7 and p25["semanas_restantes"] == 1
    assert p25["livre"] == 700.0 and p25["livre_semana"] == 700.0 and p25["livre_por_dia"] == 100.0


def test_livre_semana_estourado_nao_divide_deficit_pelas_semanas(hoje):
    """22/12 -> 10 dias restantes (2 semanas): estourado devolve o déficit inteiro do mês em livre_semana."""
    hoje(2026, 12, 22)
    _cenario_mensal_basico()
    gasta(2800, "2026-12-10")                  # livre = 3000 - 2800 - 400 = -200
    p = plan.get_month_plan()
    assert p["estourou"] is True and p["dias_restantes"] == 10 and p["semanas_restantes"] == 2
    assert p["livre"] == -200.0 and p["livre_semana"] == -200.0
    assert p["livre_por_dia"] == 0.0 and "segurar_por_dia" not in p


def test_livre_semana_sem_renda(hoje):
    """Sem renda cadastrada: zerado fica em 0; com gasto devolve o total negativo sem dividir."""
    hoje(2026, 12, 22)                         # 10 dias restantes -> 2 semanas
    p_vazio = plan.get_month_plan()
    assert p_vazio["renda_total"] == 0.0 and p_vazio["livre"] == 0.0
    assert p_vazio["livre_semana"] == 0.0 and p_vazio["livre_por_dia"] == 0.0
    assert p_vazio["reservado_metas_semana"] == 0.0

    gasta(200, "2026-12-20")
    p_gasto = plan.get_month_plan()
    assert p_gasto["estourou"] is True and p_gasto["livre"] == -200.0 and p_gasto["livre_semana"] == -200.0


def test_livre_semana_mes_passado_campos_novos_nulos(hoje):
    """Fora do mês corrente (mês passado e futuro), os campos semanais e diários vêm nulos."""
    hoje(2026, 12, 15)
    _cenario_mensal_basico()
    gasta(500, "2026-11-10")
    gasta(2000, "2026-11-05", "Receita")

    passado = plan.get_month_plan("2026-11")
    assert passado["status"] == "ok" and passado["is_current"] is False and passado["livre"] == 1500.0
    for campo in ("livre_semana", "semanas_restantes", "reservado_metas_semana", "livre_por_dia"):
        assert passado[campo] is None

    futuro = plan.get_month_plan("2027-01")
    assert futuro["status"] == "ok" and futuro["is_current"] is False
    for campo in ("livre_semana", "semanas_restantes", "reservado_metas_semana", "livre_por_dia"):
        assert futuro[campo] is None


# ─── Salário no quinto dia útil ──────────────────────────────────────────────

def test_quinto_dia_util_do_comeco_ao_segundo_mes(hoje):
    """A data muda de um mês para o outro, o salário vale uma vez só e o Desfazer devolve a data certa."""
    assert setup.finish_setup(renda={"valor": 3000, "dia_util": 16})["code"] == "invalid"
    setup.finish_setup(renda={"valor": 3000, "dia_util": 5})
    id = run_select("SELECT id FROM subscriptions")[0]["id"]
    assert _vence(id) == date(2027, 1, 7)                                  # dia 1 é feriado, 3 é domingo; o sábado conta
    hoje(2027, 1, 6)
    pendencia = _entra("3.000,00")                                         # o banco avisa um dia antes
    inbox.accept_inbox([pendencia], recurrence_ids={pendencia: id})
    assert _vence(id) == date(2027, 2, 5) and _renda() == (3000.0, 0.0, 3000.0)
    hoje(2027, 1, 9)
    assert _status() == "paga" and _renda() == (3000.0, 0.0, 3000.0)       # passou o dia 7 e ele não é cobrado de novo
    hoje(2027, 2, 5)
    fevereiro = tools.mark_subscription_paid(id, 3000)["transaction_id"]
    assert _vence(id) == date(2027, 3, 5)
    inbox.restore_inbox([pendencia])                                       # desfaz janeiro: fevereiro continua pago
    assert _vence(id) == date(2027, 1, 7)
    tools.undo_subscription_payment(id, fevereiro)
    assert _vence(id) == date(2027, 1, 7)


def test_trocar_para_dia_util_mantem_o_ciclo_e_desfaz(hoje):
    hoje(2027, 1, 6)
    _salario("2027-02-10", 10)                                             # janeiro já foi recebido
    r = tools.update_subscription("r", dia_util=5)
    assert r["next_billing"] == "2027-02-05" and _vence("r") == date(2027, 2, 5)
    assert tools.list_subscriptions()["subscriptions"][0]["dia_util"] == 5
    assert tools.update_subscription(**r["desfazer"])["status"] == "ok"
    linha = run_select("SELECT next_billing::text AS v, next_billing_day AS d, dia_util AS u FROM subscriptions")[0]
    assert linha == {"v": "2027-02-10", "d": 10, "u": None}


def test_job_lanca_no_dia_util_e_nao_repete(hoje, monkeypatch):
    hoje(2027, 1, 2)
    _conta("2027-01-05", 5, auto=True)
    tools.update_subscription("r", dia_util=5)
    assert _roda_job(monkeypatch, 2027, 1, 6)["launched"] == 0
    hoje(2027, 1, 7)
    assert [_roda_job(monkeypatch, 2027, 1, 7)["launched"] for _ in range(2)] == [1, 0]
    assert _vence("r") == date(2027, 2, 5)
