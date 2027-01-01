"""Entradas da Nami de ponta a ponta, em PostgreSQL real: e-mail, boletos, importação e conciliação (spec 092, US 2, 9 e 11).

Google Agenda e Drive são de mentira, e todos os dados são inventados. Um teste por regra: os cenários dela ficam juntos.
"""

import csv
import io
import os
import random
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from fastapi.testclient import TestClient  # noqa: E402

from agents.db import run_dml, run_select  # noqa: E402
from agents.kaguya import gcal, gcal_sync, tools as kaguya, tools_tasks, tools_templates  # noqa: E402
from agents.nami import (  # noqa: E402
    drive_boletos, schema, tools, tools_boletos as bol, tools_credit_cards as credit_cards, tools_email, tools_entradas as ent, tools_importar as imp, tools_inbox as inbox,
    tools_installments as installments, tools_ritual,
)
from agents.nami.tools_plan import get_month_plan  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from tests.agents.nami.test_entradas_leitores import FATURA_EXCEL, FATURA_PDF, excel, linha47, pdf  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402

AGORA = datetime(2026, 12, 21, 12, 0, tzinfo=timezone(timedelta(hours=-3)))
HOJE, VENCE = AGORA.date(), date(2026, 12, 28)
FATURA = ["2026-12-20,Padaria Sol,8.50", "2026-12-20,Padaria Sol,8.50", "2026-12-19,Mercado Bom,120.00", "2026-12-18,Renner - Parcela 1/3,100.00",
          "2026-12-17,Notebook - Parcela 4/10,250.00", "2026-12-16,Loja X,-30.00", "2026-12-10,Pagamento recebido,-900.00"]


class DriveFalso:
    """Guarda na memória; `quebrado` imita o Google fora do ar."""

    def __init__(self):
        self.enviados, self.lixeira, self.quebrado = [], [], False

    def enviar(self, boleto_id, nome, conteudo):
        if self.quebrado:
            raise TimeoutError("sem rede")
        self.enviados.append(nome)
        return {"id": f"arq-{boleto_id}", "link": "https://drive.exemplo/arq"}

    def para_lixeira(self, file_id):
        if self.quebrado:
            raise TimeoutError("sem rede")
        self.lixeira.append(file_id)


def zerar():
    """Começar um cenário novo: uma conta do Itaú, um cartão Nubank e mais nada."""
    for t in ("transactions", "installment_groups", "nami_inbox", "nami_merchant_rules", "nami_comprovantes", "nami_boletos", "nami_valores_esperados",
              "nami_undo", "subscriptions", "credit_cards", "accounts", "tasks", "task_templates", "lucy_emails", "nami_bank_arrivals"):
        run_dml(f"DELETE FROM {t}")
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'Itau', 'Itaú', 'corrente', 'ativo')")
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, last4, status) VALUES ('cartao', 'Nubank', 'conta', 3, 10, '1234', 'ativo')")
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()


@pytest.fixture(scope="module", autouse=True)
def _banco():
    arquivos = ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql", "agents/nami/schema_pg.sql", "agents/lucy/schema_pg.sql"]
    with banco_temporario(f"nami_entradas_pytest_{os.getpid()}", arquivos):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def google(monkeypatch):
    """Relógio parado e Google Agenda de mentira, com o espelho de verdade rodando na hora; devolve os títulos que ele receberia."""
    zerar()
    for m in (inbox, bol, tools_email, imp):
        monkeypatch.setattr(m, "_agora", lambda: AGORA)
    monkeypatch.setattr(tools, "_today_date", lambda: HOJE)
    recebidos = []

    def recebe(**k):
        recebidos.append(k.get("summary"))
        return {"id": f"ev{len(recebidos)}", "status": "ok", "event_id": f"ev{len(recebidos)}"}
    for f in ("create_event", "update_event"):
        monkeypatch.setattr(gcal, f, recebe)
    monkeypatch.setattr(gcal, "delete_event", lambda **k: {"status": "ok"})
    for f in [n for n in dir(gcal) if n.startswith("ensure_")]:
        monkeypatch.setattr(gcal, f, lambda *a, **k: "cal")
    monkeypatch.setattr(gcal_sync, "push_task", gcal_sync._push_task_sync)
    monkeypatch.setattr(gcal_sync, "remove_task_event", lambda i: None)
    return recebidos


@pytest.fixture(autouse=True)
def drive(monkeypatch):
    falso = DriveFalso()
    monkeypatch.setattr(drive_boletos, "cliente", lambda: falso)
    return falso


@pytest.fixture
def http():
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


# ─── Apoio ───────────────────────────────────────────────────────────────────

def compra(loja="Padaria Sol", valor="8,50", quando=AGORA):
    """Aviso de compra do Nubank."""
    texto = f"Compra de R$ {valor} aprovada em {loja} no cartão final 1234"
    return inbox.receive_notification("com.nu.production", "Compra aprovada", texto, quando.isoformat() if quando else None)["id"]


def pago(quem="CONDOMINIO SOL", quando=AGORA):
    """Aviso do Itaú de boleto pago."""
    return inbox.receive_notification("com.itau", "Itaú", f"Pagamento de boleto realizado no valor de R$ 287,45 para {quem}", quando.isoformat())["id"]


def email(ref="e1", loja="Padaria Sol", valor=8.5, last4="1234"):
    """Compra que chegou por e-mail; devolve o veredito."""
    lido = {"kind": "gasto", "valor": valor, "merchant": loja, "forma": "credito", "installments": 1, "card_last4": last4}
    with inbox.cursor_dict() as cur:
        return ent.registrar_movimento(cur, lido, source="email", ref=ref, ocorreu=AGORA)


def fatura(linhas, gravar=True):
    r = imp.importar(("date,title,amount\n" + "\n".join(linhas) + "\n").encode(), "f.csv", card_id="cartao", gravar=gravar)
    assert r["status"] == "ok", r
    return r


def nums(r):
    return r["novas"], r["talvez"], r["ja_estavam"], r["fora"]


def pagos():
    """Os dois lados dos pagamentos de fatura: (dia, de quem é o lado, valor)."""
    return [(str(r["data"])[5:], r["conta"], float(r["valor"])) for r in run_select(
        "SELECT data, conta, valor FROM transactions WHERE deleted = FALSE AND tipo = 'Transferencia' AND name LIKE 'Pagamento%%' ORDER BY data, valor")]


def digita(id="digitado"):
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, card_id, data) "
            "VALUES (%(i)s, 'Padaria Sol', 8.5, 'Despesa', 'Comer Fora', 'Nubank', 'cartao', %(d)s)", {"i": id, "d": HOJE})


def fixa(id="luz", nome="Luz", valor=250):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
            "VALUES (%(i)s, %(n)s, %(v)s, 'mensal', '2026-12-28', 28, 'Itau', 'conta', 'Moradia', 'conta_fixa', 'ativa')", {"i": id, "n": nome, "v": valor})


def boleto(cobrador="Condominio Sol", saude="nao", ref="e1", vence=VENCE, dono=True):
    """Boleto que chegou por e-mail; com `dono`, a pessoa já respondeu se é de saúde. Devolve o id."""
    lido = {"linha": linha47("287.45", vence or VENCE), "valor": Decimal("287.45"), "vencimento": vence, "cobrador": cobrador, "saude": saude}
    with inbox.cursor_dict() as cur:
        bol.chegou_boleto(cur, ref, lido, b"%PDF-1", "b.pdf", "", HOJE)
    run_dml("UPDATE nami_boletos SET created_at = %(d)s", {"d": AGORA - timedelta(days=1)})
    id = run_select("SELECT id FROM nami_boletos ORDER BY created_at DESC LIMIT 1")[0]["id"]
    if dono:
        bol.edit_boleto(id, saude=saude)
    return id


def tarefas():
    return run_select("SELECT id, title, description, due_date, completed_at FROM tasks WHERE deleted_at IS NULL ORDER BY id")


def pagar(id):
    return kaguya.complete_payment_task(id, 287.45, "Moradia", "Itau")


def despesas():
    return [float(t["valor"]) for t in run_select("SELECT valor FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa'")]


def caixa():
    return inbox.list_inbox(limit=50)


# ─── Conciliação entre fontes ────────────────────────────────────────────────

def test_aviso_email_e_arquivo_da_mesma_compra_sao_um_gasto_em_qualquer_ordem():
    compra()
    assert email()["veredito"] == "certo" and nums(fatura(["2026-12-21,Padaria Sol,8.50"])) == (0, 0, 1, 0)
    assert email()["veredito"] == "repetido" and caixa()["total"] == 1
    zerar()
    assert email()["veredito"] == "novo"
    # O aviso chega depois, sem hora, e repetido pelo celular.
    assert compra(quando=None) is None and compra(quando=None) is None and caixa()["total"] == 1
    # E-mail, MacroDroid e leitor do app: a 1ª compra é uma só, e a 2ª igual, 30 segundos depois, não some.
    texto = "Compra de R$ 8,50 aprovada em Padaria Sol no cartão final 1234"

    def celular(canal, evento=None, segundos=0):
        quando = (AGORA + timedelta(seconds=segundos)).isoformat() if canal == "app" else None
        return inbox.receive_notification("com.nu.production", "Compra aprovada", texto, quando, canal=canal, evento=evento)["id"]
    for ordem in (("hook", "app"), ("app", "hook")):
        zerar()
        email()
        assert [celular(c, "ev1" if c == "app" else None) for c in ordem] == [None, None] and caixa()["total"] == 1, ordem
        assert celular("app", "ev2", 30) and celular("app", "ev2", 30) is None and caixa()["total"] == 2, ordem
    zerar()
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda n: compra() if n % 2 else email(), range(6)))
    assert caixa()["total"] == 1


def test_dois_cafes_iguais_continuam_dois():
    compra(), compra(quando=AGORA - timedelta(minutes=30))
    assert [email(f"e{i}")["veredito"] for i in range(2)] == ["certo", "certo"] and caixa()["total"] == 2
    zerar()
    fatura(["2026-12-21,Padaria Sol,8.50"] * 2)
    r = caixa()
    assert (r["total"], r["total_valor"]) == (2, 17.0) and not any(i["maybe_duplicate_of"] for i in r["items"])
    # O café de 30/11 não é o de 01/12, mesmo vindo de dois arquivos.
    zerar()
    fatura(["2026-11-30,Padaria Sol,8.50"])
    assert nums(fatura(["2026-12-01,Padaria Sol,8.50"])) == (1, 0, 0, 0)


def test_gasto_digitado_apagado_ou_ignorado():
    digita()
    assert email()["veredito"] == "certo" and caixa()["total"] == 0
    # O aviso do banco contra o digitado continua sendo pergunta (US 1, cenário 7).
    assert inbox.accept_inbox([compra()])["needs_confirmation"][0]["maybe_duplicate_of"]["id"] == "digitado"
    zerar()
    digita()
    run_dml("UPDATE transactions SET deleted = TRUE")
    assert email()["veredito"] == "novo"
    zerar()
    inbox.ignore_inbox([compra()])
    assert email()["veredito"] == "certo" and caixa()["total"] == 0


def test_na_duvida_pergunta_pesa_uma_vez_e_o_desfazer_devolve_a_pergunta():
    compra("Farmacia Azul")
    r = email()
    lista = caixa()
    pergunta = next(i for i in lista["items"] if i["id"] == r["id"])["maybe_duplicate_of"]
    assert (r["veredito"], pergunta["name"], lista["total_valor"]) == ("talvez", "Farmacia Azul", 8.5)
    assert inbox.accept_inbox([r["id"]])["accepted"] == [] and despesas() == []
    feito = inbox.accept_inbox([r["id"]], force_ids=[r["id"]])
    assert despesas() == [8.5]
    assert inbox.restore_inbox(feito["undo_ids"])["restored"][0]["maybe_duplicate_of"]["name"] == "Farmacia Azul" and despesas() == []


def test_origem_so_e_sugerida_quando_da_para_saber():
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, status) VALUES ('itau', 'Itaú Click', 'conta', 3, 10, 'ativo')")
    email(last4=None)
    inbox.receive_notification("com.itau", "Itaú", "Compra aprovada no valor de R$ 20,00 em LOJA AZUL", AGORA.isoformat())
    assert {i["merchant"]: i["card_id"] for i in caixa()["items"]} == {"Padaria Sol": None, "LOJA AZUL": "itau"}


# ─── Importação ──────────────────────────────────────────────────────────────

def test_importar_mostra_antes_grava_uma_vez_e_nao_lanca_nada():
    previa = fatura(FATURA, gravar=False)
    assert nums(previa) == (6, 0, 0, 0) and previa["pagamentos"]["quantos"] == 1 and previa["undo_token"] is None and caixa()["total"] == 0
    assert pagos() == []
    assert nums(fatura(FATURA)) == (6, 0, 0, 0) and nums(fatura(FATURA)) == (0, 0, 6, 1)
    assert {(i["merchant"], i["kind"], i["valor"], i["installments"]) for i in caixa()["items"]} == {
        ("Padaria Sol", "gasto", 8.5, 1), ("Mercado Bom", "gasto", 120.0, 1), ("Renner", "gasto", 300.0, 3), ("Notebook", "gasto", 2500.0, 10),
        ("Loja X", "estorno", 30.0, 1)}
    assert despesas() == []
    for errado in ({}, {"account_id": "conta", "card_id": "cartao"}, {"card_id": "nao-existe"}):
        assert imp.importar(b"date,title,amount\n2026-12-20,X,1\n", "f", gravar=True, **errado)["code"] == "invalid"


def test_extrato_da_conta_reconhece_transferencia_registrada_e_o_mesmo_mes_em_ofx():
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, data) "
            "VALUES ('t', 'Para a poupança', -500, 'Transferencia', 'Inbox', 'Itau', 'conta', '2026-12-15')")
    itau = "20/12/2026;PIX QRS LOJA AZUL20/12;-33,90\n19/12/2026;SALDO DO DIA;1.000,00\n15/12/2026;TED Fulano;-500,00\n14/12/2026;Salario;3.000,00\n"
    r = imp.importar(itau.encode("cp1252"), "itau.csv", account_id="conta", gravar=True)
    assert nums(r) == (2, 0, 0, 2) and r["fora_motivos"] == {"saldo": 1, "registrada": 1}
    ofx = "<OFX><STMTTRN>\n<DTPOSTED>20261220100000[-3:BRT]\n<TRNAMT>-33.90\n<MEMO>LOJA AZUL\n"
    assert nums(imp.importar(ofx.encode(), "itau.ofx", account_id="conta", gravar=True)) == (0, 0, 1, 0)


def test_compra_parcelada_nem_some_nem_se_repete():
    assert nums(fatura(["2026-12-18,Renner - Parcela 1/3,33.34"] * 2))[0] == 2
    zerar()
    fatura(["2026-10-18,Renner - Parcela 1/3,33.34"])
    inbox.accept_inbox([caixa()["items"][0]["id"]])
    # Em novembro vem a 2ª parcela da compra antiga e uma compra nova igual.
    assert nums(fatura(["2026-11-18,Renner - Parcela 1/3,33.34", "2026-11-18,Renner - Parcela 2/3,33.33"])) == (1, 0, 1, 0)
    assert nums(fatura(["2026-12-18,Renner - Parcela 3/3,33.33"])) == (0, 0, 1, 0)
    # Duas compras iguais em dias próximos: cada linha fica com a de data mais perto, senão a última viraria uma terceira compra.
    zerar()
    for dia in (1, 5):
        inbox.receive_notification("com.nu.production", "Compra aprovada", "Compra de R$ 100,00 em 3x aprovada em Renner no cartão final 1234", f"2026-12-0{dia}T12:00:00-03:00")
    assert nums(fatura(["2026-12-05,Renner - Parcela 1/3,33.34"])) == nums(fatura(["2026-11-29,Renner - Parcela 1/3,33.34"])) == (0, 0, 1, 0)


def test_compra_conhecida_no_meio_traz_as_parcelas_que_faltam_uma_vez_so(monkeypatch):
    """Bug de 31/12/2026: "4 de 6" virava um gasto solto, a 5 e a 6 sumiam e o limite do cartão parecia maior."""
    def parcelas():
        return [(r["name"], float(r["valor"]), str(r["data"])) for r in run_select(
            "SELECT name, valor, data FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa' ORDER BY data, name")]
    monkeypatch.setattr(credit_cards, "_today_date", lambda: HOJE)
    run_dml("UPDATE credit_cards SET limite = 1000, taxa_juros_mensal = 0")
    r = fatura(["2026-12-10,Renner - Parcela 4/6,100.00", "2026-12-09,Loja Azul - Parcela 3/3,50.00"])
    renner = next(i for i in caixa()["items"] if i["merchant"] == "Renner")
    assert (renner["valor"], renner["installments"], renner["parcela_inicial"], caixa()["total_valor"]) == (600.0, 6, 4, 150.0)
    aceite = inbox.accept_inbox([i["id"] for i in caixa()["items"]])
    tres = [("Renner (4/6)", 100.0, "2026-12-10"), ("Renner (5/6)", 100.0, "2027-01-10"), ("Renner (6/6)", 100.0, "2027-02-10")]
    assert parcelas() == [("Loja Azul (3 de 3)", 50.0, "2026-12-09"), *tres]
    # O limite segura as duas que faltam, mas elas ainda não são dívida.
    cartao = credit_cards.get_card_debt_summary()["cards"][0]
    assert (cartao["divida_atual"], cartao["parcelas_a_vencer"], cartao["limite_disponivel"]) == (150.0, 200.0, 650.0)
    assert credit_cards.get_card_invoices("cartao")["card"]["limite_disponivel"] == 650.0
    grupo = installments.list_installments()["installments"][0]
    # A soma não depende do dia em que o teste roda: esta lista usa o relógio do banco.
    assert (grupo["parcelas_pagas"] + grupo["parcelas_pendentes"], grupo["first_due"]) == (6, "2026-09-10")
    assert [p["numero"] for p in installments.get_installment_detail(grupo["id"])["parcelas"]] == [4, 5, 6]
    # A fatura seguinte traz a 5, que já existe. Uma fatura antiga traz só a parcela dela.
    assert nums(fatura(["2027-01-10,Renner - Parcela 5/6,100.00"])) == (0, 0, 1, 0)
    assert nums(fatura(["2026-11-10,Renner - Parcela 3/6,100.00"]))[0] == 1
    assert [(i["merchant"], i["valor"], i["installments"]) for i in caixa()["items"]] == [("Renner (3 de 6)", 100.0, 1)]
    # Estorno da compra inteira: cancela a 5 e a 6 e devolve as quatro já pagas, inclusive as que a Nami não viu.
    fatura(["2026-12-20,Renner,-600.00"])
    estorno = next(i for i in caixa()["items"] if i["kind"] == "estorno")
    opcao = estorno["maybe_installment_refund"][0]
    assert (opcao["parcelas_cobradas"], opcao["valor_cobrado"], opcao["valor_futuro"]) == (4, 400.0, 200.0)
    feito = inbox.accept_inbox([estorno["id"]], installment_refund_ids={estorno["id"]: opcao["id"]})
    assert [float(t["valor"]) for t in run_select("SELECT valor FROM transactions WHERE tipo = 'Receita' AND deleted = FALSE")] == [400.0]
    inbox.restore_inbox(feito["undo_ids"])
    assert parcelas()[1:] == tres
    # Desfazer o "Tá certo" tira as três de uma vez.
    inbox.restore_inbox(aceite["undo_ids"])
    assert parcelas() == [] and r["undo_token"]


def test_fatura_aberta_em_excel_e_depois_fechada_em_pdf_so_traz_a_compra_nova():
    def importa(conteudo, nome):
        return imp.importar(conteudo, nome, card_id="cartao", gravar=True)
    aberta = importa(excel(FATURA_EXCEL), "aberta.xlsx")
    assert nums(aberta) == (4, 0, 0, 1) and aberta["fora_motivos"] == {"futura": 1} and aberta["aviso"] is None
    assert nums(importa(excel(FATURA_EXCEL), "aberta.xlsx")) == (0, 0, 4, 2)
    fechada = importa(pdf(FATURA_PDF), "fechada.pdf")
    assert nums(fechada) == (1, 0, 4, 2)
    ent.desfazer_entrada(fechada["undo_token"])
    assert caixa()["total"] == 4


def test_pagamento_da_fatura_sai_da_conta_e_so_abate_o_que_a_nami_conhece():
    """Bug de 31/12/2026: a importação ignorava os pagamentos, e a dívida e o saldo ficavam maiores do que eram."""
    def itau():
        return excel([["Data", "Lançamento", "Parcelamento", "Valor"], [None, "Valor da fatura anterior", None, 900],
                      ["02/12/2026", "BAR DO SOL", None, 4.9], ["04/12/2026", "PAGAMENTO COM SALDO", None, -50], ["05/12/2026", "PAGAMENTO COM SALDO", None, -850],
                      ["06/12/2026", "PAGAMENTO COM SALDO", None, -100], ["15/12/2026", "LOJA AZUL", None, 400]])
    def importa(gravar=True):
        return imp.importar(itau(), "f.xlsx", card_id="cartao", gravar=gravar)
    # 50 + 850 pagaram a fatura de antes da Nami; os 100 adiantaram a de agora, mesmo antes do vencimento.
    r = importa()
    assert (r["pagamentos"], r["fora_motivos"]) == ({"quantos": 3, "total": 1000.0, "conta": "Itau", "abateu": 100.0}, {"saldo": 1})
    esperado = [("12-04", "Itau", -50.0), ("12-05", "Itau", -850.0), ("12-06", "Itau", -100.0), ("12-06", "Nubank", 100.0)]
    assert pagos() == esperado and despesas() == []
    # De novo, pelo mesmo arquivo ou pelo extrato da conta, nada se repete.
    assert (importa()["pagamentos"]["quantos"], pagos()) == (0, esperado)
    extrato = b"05/12/2026;PAGTO FATURA CARTAO NUBANK;-850,00\n06/12/2026;PAGTO FATURA CARTAO NUBANK;-100,00\n07/12/2026;PAGTO FATURA CARTAO SANTANDER;-70,00\n"
    r2 = imp.importar(extrato, "e.csv", account_id="conta", gravar=True)
    assert (r2["pagamentos"]["quantos"], r2["fora_motivos"], pagos()) == (0, {"fatura": 1, "registrada": 2}, esperado)
    # A fatura seguinte paga compras que ainda esperam em Pra conferir: abate por inteiro.
    seguinte = fatura(["2027-01-08,Pagamento recebido,-304.90"])
    assert seguinte["pagamentos"]["abateu"] == 304.9
    for token in (seguinte["undo_token"], r["undo_token"]):
        ent.desfazer_entrada(token)
    assert pagos() == [] and caixa()["total"] == 0
    # O dono já acertou o saldo depois dos pagamentos: a conta não desconta outra vez, mas a dívida ainda cai.
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, data, source, transfer_id) "
            "VALUES ('a', 'Ajuste de saldo', -900, 'Transferencia', 'Transferencia', 'Itau', 'conta', '2026-12-31', 'ajuste_saldo', 'aj')")
    r = importa()
    assert (pagos(), r["fora_motivos"]) == ([("12-06", "Nubank", 100.0)], {"saldo": 1, "no_saldo": 2})
    # Excluir o ajuste, que tem um lado só, também se desfaz.
    tools.delete_transfer("aj")
    assert tools.restore_transfer("aj")["status"] == tools.restore_transfer("aj")["status"] == "ok"
    assert run_select("SELECT deleted FROM transactions WHERE id = 'a'")[0]["deleted"] is False and tools.restore_transfer("x")["status"] == "error"


def test_compra_internacional_do_email_e_da_fatura_e_uma_so_com_o_valor_cobrado():
    """O recibo traz o preço da loja; a fatura, o convertido. Com a linha de IOF é certo; sem ela, pergunta; e compra de outro tanto é outra."""
    gastos = lambda: sorted((c["name"], float(c["valor"])) for c in run_select("SELECT name, valor FROM transactions WHERE NOT deleted"))  # noqa: E731
    compra_fora, iof = "2026-12-20,PAYPAL *STREAMINTER,10.60", "2026-12-20,IOF INTERNACIONAL - PAYPAL *STREAMINTER,0.37"
    # E-mail primeiro, já confirmado: a fatura não cria outra, corrige o valor, e o Desfazer volta ao de antes.
    email(loja="Stream", valor=10)
    inbox.accept_inbox([caixa()["items"][0]["id"]])
    assert gastos() == [("Stream", 10.0)]
    previa = fatura([compra_fora, iof], gravar=False)
    assert nums(previa) == (1, 0, 1, 0) and previa["corrigidas"] == [{"nome": "Stream", "antes": 10.0, "depois": 10.6}] and gastos() == [("Stream", 10.0)]
    feita = fatura([compra_fora, iof])
    assert gastos() == [("Stream", 10.6)] and caixa()["total"] == 1        # na caixa, só o IOF
    assert nums(fatura([compra_fora, iof])) == (0, 0, 2, 0)
    assert ent.desfazer_entrada(feita["undo_token"])["changed"] and gastos() == [("Stream", 10.0)] and caixa()["total"] == 0
    # Valor corrigido à mão no extrato vale mais que o da fatura.
    run_dml("UPDATE transactions SET valor = 10.55")
    assert fatura([compra_fora, iof])["corrigidas"] == [] and gastos() == [("Stream", 10.55)]
    # Fatura primeiro: o e-mail que chega depois não cria nada.
    zerar()
    fatura([compra_fora, iof])
    assert email(loja="Stream", valor=10)["veredito"] == "certo" and caixa()["total"] == 2
    # Sem o IOF pode ser outra compra: pergunta. Com valor distante, de outra loja ou de outro dia, nem isso.
    for linha, esperado in ((compra_fora, (0, 1, 0, 0)), ("2026-12-20,PAYPAL *STREAMINTER,13.00", (1, 0, 0, 0)),
                            ("2026-12-20,PAYPAL *JOGOS,10.60", (1, 0, 0, 0)), ("2026-12-10,PAYPAL *STREAMINTER,10.60", (1, 0, 0, 0))):
        zerar()
        email(loja="Stream", valor=10)
        assert nums(fatura([linha])) == esperado, linha
    # Duas compras na fatura e um recibo só: junta a do mesmo dia, e a outra continua existindo.
    zerar()
    email(loja="Stream", valor=10)
    assert nums(fatura(["2026-12-21,PAYPAL *STREAMINTER,10.50", "2026-12-19,PAYPAL *STREAMINTER,10.60", iof])) == (2, 0, 1, 0)


def test_embaralhar_o_arquivo_nao_muda_o_que_a_pessoa_ve():
    lojas = ["Padaria Sol", "Farmacia Azul", "Mercado Bom"]
    for semente in range(6):
        sorte = random.Random(semente)
        avisos = [(sorte.choice(lojas), sorte.choice(["8,50", "12,00"]), sorte.randint(0, 3)) for _ in range(6)]
        linhas = [f"2026-12-{21 - sorte.randint(0, 3)},{sorte.choice(lojas)},{sorte.choice(['8.50', '12.00'])}" for _ in range(9)]
        linhas += [f"2026-12-{18 + n % 2},Renner - Parcela {n % 2 + 1}/3,33.34" for n in range(4)]
        vistos = []
        for _ in range(3):
            zerar()
            for n, (loja, valor, dias) in enumerate(avisos):
                compra(loja, valor, AGORA - timedelta(days=dias, minutes=n))
            sorte.shuffle(linhas)
            r, lista = fatura(linhas), caixa()
            vistos.append((nums(r), lista["total_valor"], Counter((i["merchant"], i["valor"], i["data"], (i["maybe_duplicate_of"] or {}).get("name")) for i in lista["items"])))
        assert vistos[0] == vistos[1] == vistos[2], semente
    # O caso do Neon: a dúvida não pode ficar presa a um gasto que outra linha já explicou.
    for ordem in (1, -1):
        zerar()
        compra("Farmacia Azul")
        assert nums(fatura(["2026-12-21,Padaria Sol,8.50", "2026-12-21,Farmacia Azul,8.50"][::ordem])) == (1, 0, 1, 0) and caixa()["total_valor"] == 17.0


def test_desfazer_a_importacao_tira_tudo_menos_o_que_outra_fonte_confirmou():
    r = fatura(FATURA)
    ids = [i["id"] for i in caixa()["items"]]
    inbox.accept_inbox(ids[:3]), inbox.ignore_inbox(ids[3:4])
    assert ent.desfazer_entrada(r["undo_token"])["changed"] and not ent.desfazer_entrada(r["undo_token"])["changed"]
    assert caixa()["total"] == 0 and not run_select("SELECT 1 FROM transactions WHERE deleted = FALSE") and not run_select("SELECT 1 FROM nami_merchant_rules")
    token = fatura(FATURA)["undo_token"]
    compra("Mercado Bom", "120,00", AGORA - timedelta(days=2))
    assert "Mantive 1" in ent.desfazer_entrada(token)["message"] and caixa()["total"] == 1


def test_desfazer_a_importacao_junto_com_um_aceite_nao_deixa_gasto_orfao(monkeypatch):
    original, no_meio = inbox._lancar, threading.Event()

    def devagar(*a, **k):
        feito = original(*a, **k)
        no_meio.set()
        time.sleep(0.4)      # segura aberta a transação do aceite
        return feito
    for rodada in range(5):
        zerar()
        no_meio.clear()
        token = fatura([f"2026-12-21,Loja {rodada}{n},{10 + n}.00" for n in range(4)])["undo_token"]
        aceites = [threading.Thread(target=inbox.accept_inbox, args=([i["id"]],)) for i in caixa()["items"]]
        volta = threading.Thread(target=ent.desfazer_entrada, args=(token,))
        if rodada == 0:
            # O aceite já lançou, mas ainda não terminou, quando o Desfazer chega.
            monkeypatch.setattr(inbox, "_lancar", devagar)
            aceites[0].start()
            assert no_meio.wait(5)
            ts = [volta]
        else:
            monkeypatch.setattr(inbox, "_lancar", original)
            ts = random.Random(rodada).sample([*aceites, volta], 5)
        [t.start() for t in ts], [t.join() for t in ts]
        aceites[0].join()
        assert despesas() == [] and caixa()["total"] == 0, rodada


def test_ignorar_as_antigas_e_desfazer_mesmo_com_a_caixa_cheia():
    linhas = "\n".join(f"2026-{1 + n % 11:02d}-{1 + n % 27:02d},Loja {n % 300},{10 + n % 50}.00" for n in range(1200))
    fatura([linhas])
    inicio = time.monotonic()
    assert caixa()["total"] == 1200 and time.monotonic() - inicio < 5      # um arquivo grande não pode travar a caixa
    r = imp.ignore_old_inbox("2026-06-01")
    assert 0 < r["ignored"] == 1200 - caixa()["total"]
    assert ent.desfazer_entrada(r["undo_token"])["changed"] and caixa()["total"] == 1200


# ─── Boletos ─────────────────────────────────────────────────────────────────

def test_boleto_so_sai_da_makima_depois_do_toque_e_o_desfazer_traz_de_volta(drive):
    id = boleto()
    assert not drive.enviados and not tarefas()
    # Esperando, ele conta no aviso da semana e no widget, como na tela.
    assert tools_ritual.pra_conferir(get_month_plan()) == 1
    with ThreadPoolExecutor(5) as ex:
        [r, *_] = ex.map(lambda _: bol.accept_boleto(id), range(5))
    [t] = tarefas()
    assert (t["title"], t["due_date"]) == ("Pagar Condominio Sol", VENCE) and "https://drive.exemplo/arq" in t["description"] and linha47() in t["description"]
    assert len(drive.enviados) == 1
    assert bol.undo_boleto(r["undo_id"])["changed"] and not tarefas() and drive.lixeira == [f"arq-{id}"] and bol.list_boletos()["total"] == 1
    # Repetir não muda nada, e o recibo velho não desfaz um aceite novo.
    assert not bol.undo_boleto(r["undo_id"])["changed"] and bol.accept_boleto(id)["status"] == "ok"
    assert not bol.undo_boleto(r["undo_id"])["changed"] and len(tarefas()) == 1


def test_sem_drive_ou_com_ele_fora_do_ar_o_lembrete_e_o_pdf_ficam(drive, monkeypatch):
    drive.quebrado = True
    bol.accept_boleto(boleto())
    assert len(tarefas()) == 1
    zerar()
    monkeypatch.setattr(drive_boletos, "cliente", lambda: None)
    monkeypatch.setenv("WEBAPP_PUBLIC_URL", "https://makima.exemplo/")
    id = boleto()
    bol.accept_boleto(id)
    assert f"https://makima.exemplo/api/finances/boletos/{id}/pdf" in tarefas()[0]["description"] and bol.get_boleto_pdf(id)["pdf"] == b"%PDF-1"


def test_boleto_reenviado_ignorado_ou_sem_data():
    id = boleto()
    boleto(ref="e2")
    assert bol.list_boletos()["total"] == 1
    r = bol.ignore_boleto(id)
    boleto(ref="e3", dono=False)
    assert bol.list_boletos()["total"] == 0 and bol.undo_boleto(r["undo_id"])["changed"] and bol.list_boletos()["total"] == 1
    zerar()
    id = boleto(vence=None)
    assert bol.accept_boleto(id)["code"] == "invalid" and not tarefas()
    bol.edit_boleto(id, vencimento="2026-12-30")
    assert bol.accept_boleto(id)["status"] == "ok"


def test_desfazer_a_edicao_devolve_tambem_o_que_estava_em_branco():
    with inbox.cursor_dict() as cur:
        bol.chegou_boleto(cur, "e9", {"linha": None, "valor": None, "vencimento": None, "cobrador": "Enel", "saude": "duvida"}, b"%PDF-9", "b", "", HOJE)
    [antes] = bol.list_boletos()["items"]
    mudou = bol.edit_boleto(antes["id"], valor=10, vencimento="2026-12-30", saude="nao")["antes"]
    bol.edit_boleto(antes["id"], **{c: v for c, v in mudou.items() if v is not None}, limpar=[c for c, v in mudou.items() if v is None])
    assert bol.list_boletos()["items"] == [antes]


# ─── Saúde não sai da Makima ─────────────────────────────────────────────────

def test_pdf_de_saude_nunca_vai_ao_drive(drive):
    for cobrador, saude, dono, troca in (("Clinica Gastro", "sim", True, None), ("Clinica Gastro", "duvida", True, None), ("Clinicas Net", "nao", False, None),
                                         ("Enel", "nao", False, "Drogasil"), ("Condominio Sol", "nao", True, "Condominio Med")):
        zerar()
        id = boleto(cobrador, saude, dono=dono)
        if troca:
            bol.edit_boleto(id, cobrador=troca)
        bol.accept_boleto(id)
        [t] = tarefas()
        texto = f"{t['title']} {t['description']}"
        assert drive.enviados == [] and not any(x in texto for x in (cobrador, troca or cobrador, "287", linha47())), (cobrador, saude, troca)
    zerar()
    bol.accept_boleto(boleto("Condominio Sol", "nao"))       # só o toque do dono libera um nome desconhecido
    assert len(drive.enviados) == 1


def test_lembrete_de_saude_nunca_chega_ao_google_por_nenhum_caminho(google):
    for saude in ("sim", "duvida"):
        zerar()
        bol.accept_boleto(boleto("Clinica X", saude))
        t = tarefas()[0]["id"]
        tools_tasks.update_task(t, title="Pagar clinica", due_date="2026-12-29")
        tools_tasks.create_task("Ligar antes", parent_id=t, due_date="2026-12-27")
        modelo = tools_templates.create_task_template(t, "Pagar clinica")["id"]
        assert tools_templates.apply_template(modelo)["status"] == "ok" and tools_templates.duplicate_task(t)["status"] == "ok"
        # Tarefa comum que foi posta debaixo da privada: o modelo feito só dela também não pode escapar.
        filha = tools_tasks.create_task("Levar exame")["id"]
        run_dml("UPDATE tasks SET parent_id = %(t)s, due_date = '2026-12-27' WHERE id = %(f)s", {"t": t, "f": filha})
        assert tools_templates.apply_template(tools_templates.create_task_template(filha, "Exame")["id"])["status"] == "ok"
        tools_tasks.set_recurrence(t, "FREQ=MONTHLY")
        tools_tasks.complete_task(t, cascade=True)
        tools_tasks.reopen_task(t), tools_tasks.delete_task(t), tools_tasks.restore_task(t)
        assert len(run_select("SELECT 1 FROM tasks WHERE parent_id IS NULL AND due_date IS NOT NULL")) >= 4
        for p in run_select("SELECT DISTINCT project_id AS id FROM tasks"):
            gcal_sync._push_project_sync(p["id"])
        assert google == [], saude
    zerar()
    bol.accept_boleto(boleto())
    assert google and "Condominio Sol" in google[0]          # o comum continua indo


def carta(uid, assunto, nome="Loja", pdfs=(), texto="", de="x@loja.com", fin=None):
    return {"imap_uid": uid, "gmail_msgid": f"g{uid}", "from_addr": de, "from_name": nome, "subject": assunto, "texto": texto, "category": "Finance",
            "pdfs": [{"nome": "b.pdf", "conteudo": c} for c in pdfs], "date": "Sun, 20 Dec 2026 10:00:00 -0300", **({"financeiro": fin} if fin else {})}


def test_email_com_boleto_ou_pdf_ilegivel_nao_vai_a_ia(monkeypatch):
    unimed = pdf(f"Beneficiario: UNIMED\nSua fatura. Pague no boleto ou cartao de credito\n{linha47()}")
    casos = [  # e-mail, boletos que devem ficar esperando
        (carta("1", "Boleto Unimed", "Unimed", [unimed]), 1), (carta("1", "Sua fatura da Clinica Vida chegou", "Clinica Vida", [b"%PDF-1.4 so imagem"]), 1),
        (carta("1", "Fatura", "Clinica Vida", [None]), 1), (carta("1", "Comprovante de pagamento", "Itau", texto=f"Beneficiário: Clinica\n{linha47()}"), 0),
        (carta("1", "Sua fatura fechou", "Nubank", texto=f"Fatura do cartão de crédito\n{linha47()}"), 0)]
    for e, esperados in casos:
        zerar()
        locais = tools_email.separar_boletos([e])
        tools_email.processar_emails([e], locais)
        guardados = bol.list_boletos()["items"]
        assert list(locais) == ["1"] and len(guardados) == esperados and all(b["saude"] != "nao" for b in guardados), e["subject"]
    assert tools_email.separar_boletos([carta("1", "Oi", texto="Vamos jantar?")]) == {}
    monkeypatch.setattr(tools_email, "extrair_texto", lambda c: 1 / 0)
    assert list(tools_email.separar_boletos([carta("1", "Oi", pdfs=[b"%PDF-1"])])) == ["1"]      # na falha, tranca


def test_hermes_so_sabe_quantos_emails_de_saude_chegaram(monkeypatch):
    from agents.lucy import digest_hermes, gmail_imap, tools as lucy

    def chegou(uid, assunto, nome, de, boletim=False, pdfs=()):
        return {**carta(uid, assunto, nome, pdfs, de=de), "has_list_headers": boletim, "snippet": "corpo secreto"}
    emails = [
        chegou("1", "Resultado do seu exame de colonoscopia", "Fleury", "x@fleury.com.br", True), chegou("2", "Confirmação", "Dr. Silva", "x@y.com"),
        chegou("3", "Seu boleto", "Unimed Paulistana", "x@unimed.com.br", pdfs=[b"%PDF-1.4 lixo"]), chegou("4", "Documento", "Alguem", "a@b.com", pdfs=[pdf("Laudo medico")]),
        chegou("5", "5 dicas de saude para dormir melhor", "Boletim", "n@boletim.com", True), chegou("6", "Reuniao amanha", "Chefe", "c@empresa.com")]
    locais = tools_email.separar_boletos(emails)
    assert set(locais) == {"1", "2", "3", "4"}                      # nada disso vai ao Gemini; o boletim que só fala de saúde vai
    lucy.persist_classified([{**e, "gmail_uid": e["gmail_msgid"], "summary": "corpo secreto", "category": "Work", "received_date": "2026-12-20",
                              **(tools_email.classificar_boleto(e["imap_uid"], locais[e["imap_uid"]]) if e["imap_uid"] in locais else {})} for e in emails])
    digest = digest_hermes.preparar_digest_lucy("2026-12-20")
    monkeypatch.setattr(gmail_imap, "fetch_emails", lambda *a, **k: emails)
    monkeypatch.setattr(gmail_imap, "get_email_full", lambda uid: {**emails[int(uid) - 1], "body": "corpo", "_conferir": {}})
    respostas = [digest, lucy.fetch_recent_emails(), lucy.search_emails("unimed"), *(lucy.get_email(u) for u in "1234")]
    for r in respostas:
        assert not [x for x in ("Fleury", "colonoscopia", "Silva", "Unimed", "Alguem") if x.lower() in str(r).lower()], r
    assert digest["reservados"] == 4 and {e["de"] for e in digest["emails"]} == {"Boletim", "Chefe"} and lucy.search_emails("x")["reservados"] == 4
    # Todo envio automático traz cabeçalho de lista: ele não prova que é divulgação.
    from agents.nami.sigilo import email_de_saude
    for de, assunto in (("Fleury", "Seu resultado chegou"), ("Unimed Paulistana", "Aviso sobre sua internação"), ("Drogasil", "Pedido #12345 entregue"),
                        ("Psicologia Viva", "Sua sessão de amanhã às 15h"), ("Laudos Online", "Seu resultado está pronto")):
        assert email_de_saude(de, "x@envio.com", assunto, boletim=True), (de, assunto)
    assert not email_de_saude("Loja Azul", "x@envio.com", "Seu pedido foi entregue", boletim=True)
    # Se a pessoa pedir na conversa, aí pode.
    assert lucy.get_email("1", usuario_pediu_saude=True)["email"]["from_name"] == "Fleury"


def test_saude_sai_sem_nome_no_celular_no_telegram_e_nos_resumos(monkeypatch):
    from agents.nami import inbox_push
    from scheduler import notify_channels
    from scripts import process_recurring_charges as contas, send_budget_alert as orcamento, send_monthly_report as relatorio

    def item(loja, categoria):
        return {"valor": 189.9, "merchant": loja, "categoria": categoria, "kind": "gasto", "installments": 1, "maybe_duplicate_of": None, "maybe_recurrence": None,
                "account_id": None, "card_id": "c"}
    neutro = "Compra de R$ 189,90 pra conferir"
    lojas = [("Drogasil", "Farmacia"), ("Unimed Paulistana", "Inbox"), ("Instituto Vida", "Inbox"), ("Instituto Vida", "Saude"), ("Padaria Sol", "Comer Fora")]
    assert [inbox_push.montar_texto(item(*x))[1] for x in lojas] == [neutro] * 4 + ["R$ 189,90 · Padaria Sol · Comer Fora"]
    # A conta cadastrada é de saúde, mesmo que a compra tenha recebido outra categoria.
    parece = {**item("Padaria Sol", "Lazer"), "maybe_recurrence": {"name": "Zenklub", "categoria": "Saude"}}
    assert "Zenklub" not in inbox_push.montar_texto(parece)[1] and "uma conta sua" in inbox_push.montar_texto(parece)[1]

    saiu = []
    monkeypatch.setattr(notify_channels, "send_notification", lambda texto, **k: saiu.append(f"{texto} {k}") or True)
    monkeypatch.setenv("SESSION_SECRET", "teste")
    fixa("plano", "Unimed", 650), fixa()
    for id, nome in (("plano", "Unimed"), ("luz", "Luz")):
        tools_ritual.perguntar_vencimento("conta", id, nome, HOJE, 650, HOJE)
    assert "Uma conta de R$ 650,00 vence hoje. Pagou?" in saiu[0] and "Pagou a luz?" in saiu[1]
    monkeypatch.setattr(contas, "_today_date", lambda: VENCE - timedelta(days=3))
    saiu.append(contas.process()["html"])
    assert "Luz" in saiu[-1] and saiu[-1].count("Uma conta") == 1
    envelope = {"estourado": True, "gasto": 90.0, "limite": 50.0, "pct_usado": 180}
    saiu.append(orcamento._build_message([{**envelope, "categoria": c} for c in ("Farmacia", "Lazer")], today=HOJE))
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, data) VALUES ('x', 'Drogasil', 90, 'Despesa', 'Farmacia', 'Itau', 'conta', '2026-11-10')")
    monkeypatch.setattr(relatorio, "_last_closed_month", lambda: "2026-11")
    saiu.append(relatorio.build_report())
    assert "Outra categoria" in saiu[-1] and "Lazer" in saiu[-2]
    assert not [t for t in saiu if any(x in t for x in ("Unimed", "Drogasil", "Farmacia"))]


# ─── Um boleto, um gasto ─────────────────────────────────────────────────────

def test_aviso_do_banco_fecha_o_lembrete_e_pagar_de_novo_nao_lanca():
    for ja_existia in (False, True):
        zerar()
        if ja_existia:
            tools_tasks.create_task("Pagar Condominio Sol", due_date=VENCE.isoformat())
        bol.accept_boleto(boleto())
        [t] = tarefas()
        r = inbox.accept_inbox([pago()])
        assert tarefas()[0]["completed_at"] and pagar(t["id"])["tx_id"] is None and despesas() == [287.45], ja_existia
        # Reaberta à mão, a tarefa conclui sem lançar outra vez.
        tools_tasks.reopen_task(t["id"])
        assert pagar(t["id"])["status"] == "ok" and tarefas()[0]["completed_at"] and despesas() == [287.45]
        inbox.restore_inbox(r["undo_ids"])
        assert not tarefas()[0]["completed_at"] and despesas() == []


def test_lembrete_pago_antes_faz_o_aviso_perguntar_ate_cinco_dias_depois():
    for dias in (-5, 0, 3, 5):       # dias entre o pagamento anotado e o aviso do banco
        zerar()
        bol.accept_boleto(boleto())
        pagar(tarefas()[0]["id"])
        quando = AGORA - timedelta(days=dias)
        run_dml("UPDATE transactions SET data = %(d)s", {"d": quando.date()})
        run_dml("UPDATE tasks SET completed_at = %(d)s", {"d": quando})
        assert inbox.accept_inbox([pago()])["needs_confirmation"] and despesas() == [287.45], dias


def test_despesa_apagada_volta_a_ser_lancada_ao_pagar():
    bol.accept_boleto(boleto())
    tools.delete_transaction(inbox.accept_inbox([pago()])["accepted"][0]["transaction_id"])
    t = tarefas()[0]["id"]
    tools_tasks.reopen_task(t)
    assert pagar(t)["tx_id"] and tarefas()[0]["completed_at"] and despesas() == [287.45]


def test_boleto_de_conta_fixa_muda_so_o_mes_e_paga_uma_vez():
    fixa()
    livre = get_month_plan()["livre"]
    r = bol.accept_boleto(boleto("Enel SP"))
    plano = get_month_plan()
    assert not tarefas() and round(livre - plano["livre"], 2) == 37.45 and plano["a_pagar"][0]["valor"] == 287.45
    assert tools.valores_esperados(date(2027, 1, 5)) == {}
    bol.undo_boleto(r["undo_id"])
    assert get_month_plan()["livre"] == livre
    bol.accept_boleto(r["item"]["id"])
    id = pago("ENEL SP")
    assert caixa()["items"][0]["maybe_recurrence"]["valor"] == 287.45
    inbox.accept_inbox([id], recurrence_ids={id: "luz"})
    assert despesas() == [287.45] and tools.get_recurring_status()["items"][0]["cycle_status"] == "paga"


def test_conta_que_chega_por_email_muda_o_mes_e_so_com_valor_plausivel():
    fixa()

    def chega(valor, ref):
        with inbox.cursor_dict() as cur:
            return ent.registrar_conta(cur, ref, "Enel", "Sua conta chegou", valor, VENCE, HOJE)
    assert [chega(v, f"x{v}") for v in (0.01, 83.0, 751.0)] == ["duvida"] * 3 and tools.valores_esperados(VENCE) == {}
    assert chega(287.45, "e1") == "conta" and tools.valores_esperados(VENCE) == {"luz": 287.45} and despesas() == []
    [c] = ent.list_contas_atualizadas()["items"]
    assert ent.desfazer_entrada(c["undo_token"])["changed"] and not ent.desfazer_entrada(c["undo_token"])["changed"]
    assert tools.valores_esperados(VENCE) == {}
    fixa("luz2", "Luz da praia", 90)
    assert chega(100, "e2") == "nova" and tools.valores_esperados(VENCE) == {}      # duas possíveis: não escolhe


def test_digest_rodado_duas_vezes_da_a_mesma_frase():
    fixa()
    fin = {"tipo": "gasto", "valor": 39.9, "loja": "App", "forma": "credito", "data": None, "final": None, "parcelas": 1}
    emails = [carta("1", "Recibo", fin=fin), carta("2", "Conta", "Enel", fin={**fin, "tipo": "conta", "valor": 287.45, "loja": "Enel", "data": VENCE}),
              carta("3", "Seu boleto", "Condominio Sol", [b"%PDF-1.4 lixo"])]
    for e in emails:
        run_dml("INSERT INTO lucy_emails (id, gmail_uid, category, received_date) VALUES (%(i)s, %(i)s, 'Finance', '2026-12-20')", {"i": e["gmail_msgid"]})
    frases = []
    for _ in range(2):
        tools_email.processar_emails(emails, tools_email.separar_boletos(emails))
        frases.append(tools_email.linha_da_nami("2026-12-20"))
    assert frases == ["Nami: 1 novo pra conferir, Luz veio R$ 287,45, 1 boleto esperando você."] * 2 and caixa()["total"] == 1


# ─── Rotas ───────────────────────────────────────────────────────────────────

def test_rotas_exigem_login_e_dado_invalido_nunca_da_500(http):
    api, csv_ok = "/api/finances", b"date,title,amount\n2026-12-20,X,1\n"
    casos = [("post", "/inbox/ignore-old", {"antes_de": "ontem"}, 422), ("post", "/entradas/undo", {"undo_token": "x"}, 404), ("post", "/boletos/undo", {"undo_token": "x~1"}, 404),
             ("patch", "/boletos/x", {"valor": -1}, 422), ("patch", "/boletos/x", {}, 400), ("patch", "/boletos/x", {"valor": 5}, 404),
             ("post", "/boletos/a%00b/accept", None, 404), ("get", "/boletos/x/pdf", None, 404), ("get", "/boletos?status=x", None, 422)]
    assert [http.request(m, api + r, json=c).status_code for m, r, c, _ in casos] == [cod for *_, cod in casos]
    for conteudo, dados, codigo in ((b"lixo", {"card_id": "cartao"}, 400), (csv_ok, {}, 400), (b"0" * (5 * 1024 * 1024 + 1), {"card_id": "cartao"}, 413)):
        assert http.post(f"{api}/importar", files={"arquivo": ("f.csv", conteudo)}, data=dados).status_code == codigo
    app.dependency_overrides.pop(require_user)
    rotas = [("get", "/entradas"), ("get", "/boletos"), ("post", "/importar"), ("get", "/boletos/x/pdf"), ("post", "/boletos/x/accept"), ("post", "/inbox/ignore-old")]
    assert {http.request(m, api + r).status_code for m, r in rotas} == {401}


def test_formula_vinda_do_banco_sai_como_texto_no_csv(http):
    fatura(["2026-12-20,=cmd|'/c calc'!A1,5.00", "2026-12-20,+55 Loja,6.00", "2026-12-20,Loja-1,7.00"])
    inbox.accept_inbox([i["id"] for i in caixa()["items"]])
    rota = next(r.path for r in app.routes if "export" in getattr(r, "path", "") and "finances" in r.path)
    r = http.get(rota, params={"start_date": "2026-12-01", "end_date": "2026-12-31"})
    nomes = {linha[1] for linha in csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";")} - {"Descrição"}
    assert nomes == {"'=cmd|'/c calc'!A1", "'+55 Loja", "Loja-1"}


def test_gasto_parecido_com_o_recibo_so_acha_o_mesmo_valor_em_dias_vizinhos(http):
    """O recibo fotografado (spec 099) pergunta antes de lançar de novo o que já está lá."""
    for nome, valor, dia in (("Loja Sem Nada a Ver", 42.90, "2026-12-20"), ("Padaria Sol", 42.90, "2026-12-19"), ("Padaria Sol", 42.90, "2026-10-01"), ("Mercado Bom", 80, "2026-12-20")):
        assert tools.create_transaction(nome, valor, "Despesa", "Alimentação", data=dia, conta="Itau")["status"] == "ok"

    def pergunta(nome, valor):
        return http.post("/api/finances/transactions/similar", json={"name": nome, "valor": valor, "data": "2026-12-20"}).json()["similar"]

    achado = pergunta("PADARIA SOL LTDA", 42.90)
    assert (achado["name"], achado["valor"], achado["data"]) == ("Padaria Sol", 42.9, "2026-12-19")     # o nome parecido ganha do dia igual
    assert pergunta("Farmácia", 42.90)["name"] == "Loja Sem Nada a Ver"                                 # sem nome parecido, o dia mais perto
    assert pergunta("Padaria Sol", 42.91) is None
    run_dml("UPDATE transactions SET deleted = TRUE")
    assert pergunta("Padaria Sol", 42.90) is None                                                       # o que foi apagado não conta
