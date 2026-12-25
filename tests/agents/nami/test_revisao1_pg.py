"""Achados da primeira revisão da frente A (spec 092), em PostgreSQL real. O número no nome é o do achado. Dados inventados."""

import csv
import io
import os
import random
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.kaguya import gcal, gcal_sync, tools as kaguya, tools_tasks  # noqa: E402
from agents.nami import (  # noqa: E402
    boleto, drive_boletos, extrato, schema, tools, tools_boletos as bol, tools_email, tools_entradas as ent, tools_importar as imp,
    tools_inbox as inbox,
)
from tests.agents.db_testing import banco_temporario  # noqa: E402
from tests.agents.nami.test_boleto import linha47, pdf  # noqa: E402

AGORA = datetime(2026, 12, 21, 8, 0, tzinfo=timezone(timedelta(hours=-3)))
VENCE = date(2026, 12, 28)
CAB = "date,title,amount\n"


class DriveFalso:
    """Anota o que receberia."""

    def __init__(self):
        self.enviados = []

    def enviar(self, boleto_id, nome, conteudo):
        self.enviados.append(nome)
        return {"id": "arq", "link": "https://drive.exemplo/arq"}

    def para_lixeira(self, file_id):
        pass


@pytest.fixture(scope="module", autouse=True)
def _banco():
    arquivos = ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql", "agents/nami/schema_pg.sql", "agents/lucy/schema_pg.sql"]
    with banco_temporario(f"nami_revisao1_pytest_{os.getpid()}", arquivos):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def drive(monkeypatch):
    for t in ("transactions", "installment_groups", "nami_inbox", "nami_merchant_rules", "nami_comprovantes", "nami_boletos", "nami_valores_esperados",
              "nami_undo", "subscriptions", "credit_cards", "accounts", "tasks", "lucy_emails"):
        run_dml(f"DELETE FROM {t}")
    for m in (inbox, bol, tools_email, imp):
        monkeypatch.setattr(m, "_agora", lambda: AGORA)
    monkeypatch.setattr(tools, "_today_date", lambda: AGORA.date())
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'Itau', 'Itaú', 'corrente', 'ativo')")
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, last4, status) VALUES ('cartao', 'Nubank', 'conta', 3, 10, '1234', 'ativo')")
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()
    falso = DriveFalso()
    monkeypatch.setattr(drive_boletos, "cliente", lambda: falso)
    monkeypatch.setattr(gcal_sync, "push_task", lambda i: None)
    monkeypatch.setattr(gcal_sync, "remove_task_event", lambda i: None)
    return falso


@pytest.fixture
def google(monkeypatch):
    """Google Agenda de mentira, com o espelho de verdade rodando na hora; devolve o que ele receberia."""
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
    monkeypatch.setattr(gcal_sync, "push_project", gcal_sync._push_project_sync)
    return recebidos


def chega(cobrador="Condominio Sol", saude="nao", valor="287.45", ref="e1", dono=True):
    """Criar um boleto; com `dono`, a pessoa já respondeu se é de saúde."""
    lido = {"linha": linha47(valor, VENCE), "valor": Decimal(valor), "vencimento": VENCE, "cobrador": cobrador, "saude": saude}
    with inbox.cursor_dict() as cur:
        bol.chegou_boleto(cur, ref, lido, b"%PDF-" + ref.encode(), "b.pdf", "", AGORA.date())
    run_dml("UPDATE nami_boletos SET created_at = %(d)s", {"d": AGORA - timedelta(days=1)})      # chegou antes do aviso do banco
    id = run_select("SELECT id FROM nami_boletos WHERE email_ref = %(r)s", {"r": ref})[0]["id"]
    if dono:
        bol.edit_boleto(id, saude=saude)
    return id


def tarefa():
    return run_select("SELECT id, title, completed_at FROM tasks WHERE deleted_at IS NULL")[0]


def aviso(valor="287,45", quem="CONDOMINIO SOL", quando=AGORA):
    return inbox.receive_notification("com.itau", "Itaú", f"Pagamento de boleto realizado no valor de R$ {valor} para {quem}", quando.isoformat())["id"]


def compra(loja, valor="8,50", quando=AGORA):
    return inbox.receive_notification("com.nu.production", "Compra aprovada", f"Compra de R$ {valor} aprovada em {loja} no cartão final 1234", quando.isoformat())["id"]


def despesas():
    return [float(t["valor"]) for t in run_select("SELECT valor FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa'")]


def fatura(linhas, gravar=True):
    r = imp.importar((CAB + "\n".join(linhas) + "\n").encode(), "f.csv", card_id="cartao", gravar=gravar)
    assert r["status"] == "ok", r
    return r


def pagar(id):
    return kaguya.complete_payment_task(id, 287.45, "Moradia", "Itau")


# ─── 1. Saúde e Google Agenda ────────────────────────────────────────────────

@pytest.mark.parametrize("saude", ["sim", "duvida"])
def test_01_lembrete_de_saude_nunca_chega_ao_google(google, saude):
    bol.accept_boleto(chega("Clinica X", saude))
    t = tarefa()["id"]
    projeto = run_select("SELECT project_id FROM tasks WHERE id = %(i)s", {"i": t})[0]["project_id"]
    tools_tasks.update_task(t, title="Pagar clinica", due_date="2026-12-29")
    tools_tasks.create_task("Ligar antes", parent_id=t, due_date="2026-12-27")
    tools_tasks.complete_task(t, cascade=True)
    tools_tasks.reopen_task(t)
    gcal_sync._push_project_sync(projeto)
    tools_tasks.delete_task(t)
    tools_tasks.restore_task(t)
    assert google == []


def test_01_a_proxima_ocorrencia_e_a_copia_tambem_ficam_privadas(google):
    from agents.kaguya import tools_templates
    bol.accept_boleto(chega("Clinica X", "sim"))
    t = tarefa()["id"]
    tools_tasks.set_recurrence(t, "FREQ=MONTHLY")
    tools_tasks.complete_task(t)
    tools_templates.duplicate_task(tarefa()["id"])
    assert len(run_select("SELECT 1 FROM tasks WHERE due_date IS NOT NULL")) >= 2
    for r in run_select("SELECT id FROM tasks"):
        gcal_sync._push_task_sync(r["id"])
    assert google == []


def test_01_o_modelo_salvo_a_partir_do_lembrete_tambem_fica_privado(google):
    from agents.kaguya import tools_templates
    bol.accept_boleto(chega("Clinica X", "sim"))
    modelo = tools_templates.create_task_template(tarefa()["id"], "Pagar clinica")["id"]
    assert tools_templates.apply_template(modelo)["status"] == "ok"
    assert len(run_select("SELECT 1 FROM tasks WHERE due_date IS NOT NULL")) == 2 and google == []


def test_01_lembrete_comum_continua_indo(google):
    bol.accept_boleto(chega())
    assert google and "Condominio Sol" in google[0]


# ─── 2. Saúde e Drive ────────────────────────────────────────────────────────

@pytest.mark.parametrize("nome", ["Clinicas Net", "Claro Diagnostico", "Light Lab", "Prefeitura - Taxa Hospitalar", "Condominio Med.", "Instituto Aguas Claras",
                                  "Drogasil", "Vivo Saude", "Enel e Hospital", "Dr. Net", "", None])
def test_02_so_empresa_conhecida_pelo_nome_inteiro_nao_e_saude(nome):
    assert boleto.e_de_saude(nome) != "nao"


@pytest.mark.parametrize("nome", ["Enel", "ENEL DISTRIBUICAO SAO PAULO S.A.", "Sabesp", "Telefonica Brasil S/A", "CPFL Paulista", "Vivo"])
def test_02_empresa_conhecida_pelo_nome_inteiro(nome):
    assert boleto.e_de_saude(nome) == "nao"


@pytest.mark.parametrize("texto", ["Taxa hospitalar", "Hospitais", "Clinicas", "Paciente: Fulano", "Diagnósticos", "convênio médico"])
def test_02_texto_que_sugere_saude_vira_duvida(texto):
    assert boleto.e_de_saude("Enel", texto=texto) != "nao"


def test_02_trocar_enel_por_drogasil_bloqueia_o_drive(drive):
    id = chega("Enel", "nao", dono=False)
    bol.edit_boleto(id, cobrador="Drogasil")
    bol.accept_boleto(id)
    assert drive.enviados == []


def test_02_o_aceite_confere_de_novo_mesmo_se_o_banco_diz_que_nao(drive):
    id = chega("Clinicas Net", "nao", dono=False)
    bol.accept_boleto(id)
    assert drive.enviados == [] and "Clinicas" not in tarefa()["title"]


def test_02_o_toque_do_dono_libera_e_trocar_o_nome_tira_a_liberacao(drive):
    bol.accept_boleto(chega("Condominio Sol", "nao"))
    assert len(drive.enviados) == 1
    id = chega("Condominio Sol", "nao", ref="e2", valor="10.00")
    bol.edit_boleto(id, cobrador="Condominio Med")
    bol.accept_boleto(id)
    assert len(drive.enviados) == 1


# ─── 3. Saúde e Gemini ───────────────────────────────────────────────────────

def carta(assunto, nome, pdfs=(), texto="", de="x@y.com"):
    return {"imap_uid": "1", "gmail_msgid": "g1", "from_addr": de, "from_name": nome, "subject": assunto, "texto": texto, "category": "Finance",
            "pdfs": [{"nome": "b.pdf", "conteudo": c} for c in pdfs], "date": "Sun, 20 Dec 2026 10:00:00 -0300"}


def test_03_boleto_que_fala_em_fatura_e_cartao_nao_vai_ao_gemini_nem_some():
    pytest.importorskip("pypdf")
    e = carta("Boleto Unimed", "Unimed", [pdf(f"Beneficiario: UNIMED\nSua fatura. Pague no boleto ou cartao de credito\n{linha47()}")])
    locais = tools_email.separar_boletos([e])
    tools_email.processar_emails([e], locais)
    assert "1" in locais and bol.list_boletos()["items"][0]["saude"] == "sim"


@pytest.mark.parametrize("conteudo", [b"%PDF-1.4 so imagem", None], ids=["ilegivel", "grande-demais"])
def test_03_pdf_que_nao_deu_para_ler_vira_pendencia_em_branco(conteudo):
    e = carta("Sua fatura da Clinica Vida chegou", "Clinica Vida", [conteudo])
    locais = tools_email.separar_boletos([e])
    tools_email.processar_emails([e], locais)
    [b] = bol.list_boletos()["items"]
    assert "1" in locais and b["valor"] is None and b["vencimento"] is None and b["saude"] != "nao"


def test_03_falha_inesperada_com_pdf_tambem_nao_libera_o_gemini(monkeypatch):
    monkeypatch.setattr(tools_email, "extrair_texto", lambda c: 1 / 0)
    assert "1" in tools_email.separar_boletos([carta("Oi", "Alguem", [b"%PDF-1"])])


def test_03_comprovante_com_linha_digitavel_fica_local_e_nao_vira_boleto_a_pagar():
    e = carta("Comprovante de pagamento", "Itau", texto=f"Beneficiário: Clinica Vida\n{linha47()}")
    locais = tools_email.separar_boletos([e])
    tools_email.processar_emails([e], locais)
    assert "1" in locais and bol.list_boletos()["total"] == 0 and inbox.list_inbox()["items"][0]["valor"] == 287.45


def test_03_fatura_do_cartao_do_banco_continua_sem_virar_lembrete():
    e = carta("Sua fatura fechou", "Nubank", texto=f"Fatura do cartão de crédito\n{linha47()}", de="todomundo@nubank.com.br")
    locais = tools_email.separar_boletos([e])
    tools_email.processar_emails([e], locais)
    assert "1" in locais and bol.list_boletos()["total"] == 0


def test_03_email_sem_pdf_nem_boleto_segue_para_a_classificacao():
    assert tools_email.separar_boletos([carta("Oi", "Amiga", texto="Vamos jantar?")]) == {}


# ─── 4. O que fica de fora do extrato ────────────────────────────────────────

@pytest.mark.parametrize("nome, valor, kind", [
    ("Pagamento efetuado - Enel", "-90.00", "gasto"), ("Pagamento recebido - Cliente ABC", "500.00", "entrada"),
    ("Pagamento cartao de debito - Padaria", "-8.00", "gasto"), ("Resgate Modas", "-50.00", "gasto"), ("Pagamento de fatura Vivo", "-70.00", "gasto"),
    ("Pagamento de fatura", "-900.00", "fora"), ("Pagamento fatura cartao Nubank", "-900.00", "fora"), ("Aplicação RDB", "-200.00", "fora")])
def test_04_so_fica_de_fora_o_que_e_mesmo_da_fatura_ou_da_propria_pessoa(nome, valor, kind):
    [li] = extrato.ler_arquivo(f"Data,Valor,Identificador,Descrição\n20/12/2026,{valor},a,{nome}\n".encode(), cartao=False)
    assert li["kind"] == kind


def test_04_na_fatura_so_o_credito_de_pagamento_fica_de_fora():
    ls = extrato.ler_arquivo(f"{CAB}2026-12-10,Pagamento recebido,-900.00\n2026-12-11,Pagamento Escola,80.00\n".encode(), cartao=True)
    assert [li["kind"] for li in ls] == ["fora", "gasto"]


def test_04_a_previa_diz_quantas_ficaram_de_fora_e_por_que():
    r = fatura(["2026-12-10,Pagamento recebido,-900.00", "2026-12-11,Padaria,8.50", "sem data,Loja,9.00"], gravar=False)
    assert r["fora"] == 2 and r["fora_motivos"] == {"fatura": 1, "ilegivel": 1}


# ─── 5 e 9. Casar por conjunto ───────────────────────────────────────────────

def test_05_duas_compras_parceladas_iguais_sao_duas():
    assert fatura(["2026-12-18,Renner - Parcela 1/3,33.34"] * 2)["novas"] == 2


def test_05_compra_nova_igual_a_do_mes_passado_e_nova():
    fatura(["2026-10-18,Renner - Parcela 1/3,33.34"])
    r = fatura(["2026-11-18,Renner - Parcela 1/3,33.34", "2026-11-18,Renner - Parcela 2/3,33.33"])
    assert (r["novas"], r["ja_estavam"]) == (1, 1)


@pytest.mark.parametrize("ordem", [0, 1])
def test_09_a_ordem_do_arquivo_nao_muda_o_livre(ordem):
    compra("Farmacia Azul")
    linhas = ["2026-12-21,Padaria Sol,8.50", "2026-12-21,Farmacia Azul,8.50"]
    r = fatura(linhas[::-1] if ordem else linhas)
    assert (r["novas"], r["talvez"], r["ja_estavam"]) == (1, 0, 1) and inbox.list_inbox()["total_valor"] == 17.0


def test_09_cafe_do_mes_seguinte_nao_e_o_do_arquivo_anterior():
    fatura(["2026-11-30,Padaria Sol,8.50"])
    assert fatura(["2026-12-01,Padaria Sol,8.50"])["novas"] == 1


def foto():
    """O que a pessoa vê, sem ids: serve para comparar duas ordens."""
    r = inbox.list_inbox(limit=50)
    return r["total_valor"], Counter((i["merchant"], i["valor"], i["installments"], i["data"], (i["maybe_duplicate_of"] or {}).get("name")) for i in r["items"])


@pytest.mark.parametrize("semente", range(12))
def test_05_e_09_embaralhar_o_arquivo_da_sempre_o_mesmo(semente):
    sorte = random.Random(semente)
    lojas = ["Padaria Sol", "Farmacia Azul", "Mercado Bom"]
    avisos = [(sorte.choice(lojas), sorte.choice(["8,50", "12,00"]), sorte.randint(0, 3)) for _ in range(6)]
    linhas = [f"2026-12-{21 - sorte.randint(0, 3)},{sorte.choice(lojas)},{sorte.choice(['8.50', '12.00'])}" for _ in range(9)]
    linhas += [f"2026-12-{18 + n % 2},Renner - Parcela {n % 2 + 1}/3,33.34" for n in range(4)]
    vistos = []
    for _ in range(3):
        for t in ("nami_comprovantes", "nami_inbox"):
            run_dml(f"DELETE FROM {t}")
        for n, (loja, valor, dias) in enumerate(avisos):
            compra(loja, valor, AGORA - timedelta(days=dias, minutes=n))
        sorte.shuffle(linhas)
        r = fatura(linhas)
        vistos.append((r["novas"], r["talvez"], r["ja_estavam"], foto()))
        # Cada gasto que já existia explica no máximo uma linha do arquivo.
        usos = Counter(c["inbox_id"] for c in run_select("SELECT inbox_id FROM nami_comprovantes c WHERE source = 'import' AND NOT criou AND to_jsonb(c)->>'parcela' IS NULL AND merchant <> 'Renner'"))
        assert not usos or max(usos.values()) == 1
    assert vistos[0] == vistos[1] == vistos[2]


@pytest.mark.parametrize("n", [1, 2, 5])
def test_05_n_compras_iguais_continuam_n(n):
    for i in range(n):
        compra("Padaria Sol", quando=AGORA - timedelta(minutes=i))
    r = fatura(["2026-12-21,Padaria Sol,8.50"] * n)
    assert r["ja_estavam"] == n and inbox.list_inbox()["total"] == n
    assert fatura(["2026-12-21,Padaria Sol,8.50"] * (n + 1))["novas"] == 1


# ─── 6. Desfazer e aceitar ao mesmo tempo ────────────────────────────────────

@pytest.mark.parametrize("quem_primeiro", ["aceite", "desfazer"])
def test_06_desfazer_a_importacao_com_um_aceite_no_meio_nao_deixa_gasto_orfao(monkeypatch, quem_primeiro):
    token = fatura(["2026-12-21,Loja Um,85.00", "2026-12-21,Loja Dois,15.00"])["undo_token"]
    id = inbox.list_inbox()["items"][0]["id"]
    no_meio, original = threading.Event(), inbox._lancar

    def devagar(*a, **k):
        feito = original(*a, **k)
        no_meio.set()
        time.sleep(0.6)      # segura a transação do aceite aberta
        return feito
    monkeypatch.setattr(inbox, "_lancar", devagar)
    aceite = threading.Thread(target=inbox.accept_inbox, args=([id],))
    if quem_primeiro == "aceite":
        aceite.start()
        no_meio.wait(5)
        assert ent.desfazer_entrada(token)["changed"]
    else:
        volta = threading.Thread(target=ent.desfazer_entrada, args=(token,))
        volta.start()
        aceite.start()
        volta.join()
    aceite.join()
    assert despesas() == [] and inbox.list_inbox()["total"] == 0


def test_06_muitas_disputas_seguidas():
    for rodada in range(6):
        token = fatura([f"2026-12-21,Loja {rodada}{n},{10 + n}.00" for n in range(4)])["undo_token"]
        ids = [i["id"] for i in inbox.list_inbox(limit=50)["items"]]
        ts = [threading.Thread(target=inbox.accept_inbox, args=([i],)) for i in ids] + [threading.Thread(target=ent.desfazer_entrada, args=(token,))]
        random.Random(rodada).shuffle(ts)
        [t.start() for t in ts], [t.join() for t in ts]
        assert despesas() == [] and inbox.list_inbox()["total"] == 0


# ─── 7 e 8. Um boleto, um gasto ──────────────────────────────────────────────

def ja_tinha_lembrete():
    tools_tasks.create_task("Pagar Condominio Sol", due_date=VENCE.isoformat())
    bol.accept_boleto(chega())
    assert len(run_select("SELECT 1 FROM tasks WHERE deleted_at IS NULL")) == 1


def test_07a_lembrete_que_ja_existia_tambem_fecha_com_o_aviso():
    ja_tinha_lembrete()
    inbox.accept_inbox([aviso()])
    pagar(tarefa()["id"])
    assert tarefa()["completed_at"] and despesas() == [287.45]


def test_07a_na_outra_ordem():
    ja_tinha_lembrete()
    pagar(tarefa()["id"])
    assert inbox.accept_inbox([aviso()])["needs_confirmation"] and despesas() == [287.45]


@pytest.mark.parametrize("dias", [-5, -3, 0, 3, 5])
def test_07b_aviso_que_compensa_antes_ou_depois_pergunta(dias):
    bol.accept_boleto(chega())
    pagar(tarefa()["id"])
    r = inbox.accept_inbox([aviso(quando=AGORA)]) if dias == 0 else None
    if r is None:
        run_dml("UPDATE transactions SET data = %(d)s", {"d": AGORA.date() - timedelta(days=dias)})
        run_dml("UPDATE tasks SET completed_at = %(d)s", {"d": AGORA - timedelta(days=dias)})
        r = inbox.accept_inbox([aviso(quando=AGORA)])
    assert r["needs_confirmation"] and despesas() == [287.45]


def test_08_despesa_apagada_e_tarefa_reaberta_lanca_de_verdade():
    bol.accept_boleto(chega())
    tx = inbox.accept_inbox([aviso()])["accepted"][0]["transaction_id"]
    tools.delete_transaction(tx)
    tools_tasks.reopen_task(tarefa()["id"])
    r = pagar(tarefa()["id"])
    assert r["status"] == "ok" and r["tx_id"] and tarefa()["completed_at"] and despesas() == [287.45]


def test_08_so_a_tarefa_reaberta_conclui_sem_lancar_de_novo():
    bol.accept_boleto(chega())
    inbox.accept_inbox([aviso()])
    tools_tasks.reopen_task(tarefa()["id"])
    assert pagar(tarefa()["id"])["status"] == "ok" and tarefa()["completed_at"] and despesas() == [287.45]


# ─── 10, 12 e 14 ─────────────────────────────────────────────────────────────

def test_10_desfazer_a_edicao_devolve_tambem_o_que_estava_em_branco():
    lido = {"linha": None, "valor": None, "vencimento": None, "cobrador": "Enel", "saude": "duvida"}
    with inbox.cursor_dict() as cur:
        bol.chegou_boleto(cur, "e9", lido, b"%PDF-9", "b.pdf", "", AGORA.date())
    antes = bol.list_boletos()["items"][0]
    r = bol.edit_boleto(antes["id"], valor=10, vencimento="2026-12-30", saude="nao")
    volta = {c: v for c, v in r["antes"].items() if v is not None}
    bol.edit_boleto(antes["id"], **volta, limpar=[c for c, v in r["antes"].items() if v is None])
    assert bol.list_boletos()["items"][0] == antes


@pytest.mark.parametrize("valor, resultado", [(0.01, "duvida"), (83.0, "duvida"), (84.0, "conta"), (750.0, "conta"), (751.0, "duvida")])
def test_12_valor_muito_baixo_ou_muito_alto_nao_muda_nada_sozinho(valor, resultado):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status) VALUES ('luz', 'Luz', 250, 'mensal', '2026-12-28', 28, 'conta_fixa', 'ativa')")
    with inbox.cursor_dict() as cur:
        assert ent.registrar_conta(cur, "e1", "Enel", "", valor, VENCE, AGORA.date()) == resultado
    assert bool(tools.valores_esperados(VENCE)) == (resultado == "conta")


def test_14_formula_vinda_do_banco_sai_como_texto_no_csv():
    from fastapi.testclient import TestClient
    from webapp.backend.deps import require_user
    from webapp.backend.main import app
    id = run_select("SELECT 1 AS x") and fatura(["2026-12-20,=cmd|'/c calc'!A1,5.00", "2026-12-20,+55 Loja,6.00", "2026-12-20,Loja-1,7.00"]) and None
    assert id is None
    inbox.accept_inbox([i["id"] for i in inbox.list_inbox(limit=50)["items"]])
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    try:
        rota = next(r.path for r in app.routes if "export" in getattr(r, "path", "") and "finances" in r.path)
        r = TestClient(app).get(rota, params={"start_date": "2026-12-01", "end_date": "2026-12-31"})
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(antes)
    nomes = {linha[1] for linha in csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";")} - {"Descrição"}
    assert nomes == {"'=cmd|'/c calc'!A1", "'+55 Loja", "Loja-1"}
