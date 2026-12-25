"""Boletos, conta que chegou e digest, em PostgreSQL real com um Drive de mentira (spec 092, US 2 e 11). Dados inventados."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.kaguya import gcal_sync, tools as kaguya  # noqa: E402
from agents.nami import drive_boletos, schema, tools, tools_boletos as bol, tools_email, tools_entradas as ent, tools_inbox as inbox  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from tests.agents.nami.test_boleto import linha47, pdf  # noqa: E402

AGORA = datetime(2026, 12, 23, 8, 0, tzinfo=timezone(timedelta(hours=-3)))
VENCE = date(2026, 12, 28)


class DriveFalso:
    """Guarda os arquivos na memória; `quebrado` imita o Google fora do ar."""

    def __init__(self):
        self.arquivos, self.lixeira, self.quebrado = {}, [], False

    def enviar(self, boleto_id, nome, conteudo):
        if self.quebrado:
            raise TimeoutError("sem rede")
        self.arquivos[boleto_id] = (nome, conteudo)
        return {"id": f"arq-{boleto_id}", "link": "https://drive.exemplo/arq"}

    def para_lixeira(self, file_id):
        if self.quebrado:
            raise TimeoutError("sem rede")
        self.lixeira.append(file_id)


@pytest.fixture(scope="module", autouse=True)
def _banco():
    arquivos = ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql", "agents/nami/schema_pg.sql", "agents/lucy/schema_pg.sql"]
    with banco_temporario(f"nami_boletos_pytest_{os.getpid()}", arquivos):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def drive(monkeypatch):
    for t in ("transactions", "nami_inbox", "nami_merchant_rules", "nami_comprovantes", "nami_boletos", "nami_valores_esperados", "nami_undo",
              "subscriptions", "credit_cards", "accounts", "tasks", "lucy_emails"):
        run_dml(f"DELETE FROM {t}")
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA)
    monkeypatch.setattr(bol, "_agora", lambda: AGORA)
    monkeypatch.setattr(tools_email, "_agora", lambda: AGORA)
    monkeypatch.setattr(tools, "_today_date", lambda: AGORA.date())
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'Itau', 'Itaú', 'corrente', 'ativo')")
    tools._invalidate_accounts_cache()
    # Uma tarefa nova é espelhada no Google Agenda: aqui ninguém fala com o Google.
    for f in ("push_task", "remove_task_event"):
        monkeypatch.setattr(gcal_sync, f, lambda *a, **k: None)
    falso = DriveFalso()
    monkeypatch.setattr(drive_boletos, "cliente", lambda: falso)
    return falso


def luz(valor=250, dia=28):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
            "VALUES ('luz', 'Luz', %(v)s, 'mensal', %(d)s, %(n)s, 'Itau', 'conta', 'Moradia', 'conta_fixa', 'ativa')",
            {"v": valor, "d": date(2026, 12, dia), "n": dia})


def chega(cobrador="Condominio Sol", saude="nao", valor="287.45", vence=VENCE, ref="e1", linha=None, conteudo=b"%PDF-1"):
    lido = {"linha": linha or linha47(valor, vence or VENCE), "valor": Decimal(valor), "vencimento": vence, "cobrador": cobrador, "saude": saude}
    with inbox.cursor_dict() as cur:
        r = bol.chegou_boleto(cur, ref, lido, conteudo, "boleto.pdf", "Seu boleto", AGORA.date())
    if r == "boleto" and saude == "nao":
        # Um condomínio não é empresa conhecida: quem diz que não é de saúde é a pessoa, com um toque.
        bol.edit_boleto(run_select("SELECT id FROM nami_boletos WHERE email_ref = %(r)s", {"r": ref})[0]["id"], saude="nao")
    return r, bol.list_boletos()["items"]


def tarefas():
    return run_select("SELECT id, title, description, due_date, completed_at FROM tasks WHERE deleted_at IS NULL")


def aviso(valor="287,45", quem="CONDOMINIO SOL", quando=AGORA):
    return inbox.receive_notification("com.itau", "Itaú", f"Pagamento de boleto realizado no valor de R$ {valor} para {quem}", quando.isoformat())["id"]


def despesas():
    return [float(t["valor"]) for t in run_select("SELECT valor FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa'")]


# ─── Aceitar e desfazer ──────────────────────────────────────────────────────

def test_antes_do_toque_nada_sai_nem_e_lembrado(drive):
    _, [b] = chega()
    assert (b["valor"], b["vencimento"], b["cobrador"]) == (287.45, "2026-12-28", "Condominio Sol")
    assert not drive.arquivos and not tarefas()


def test_aceitar_guarda_lembra_e_desfazer_tira_os_dois(drive):
    _, [b] = chega()
    r = bol.accept_boleto(b["id"])
    [t] = tarefas()
    assert t["title"] == "Pagar Condominio Sol" and t["due_date"] == VENCE and "https://drive.exemplo/arq" in t["description"]
    assert len(drive.arquivos) == 1 and bol.accept_boleto(b["id"])["undo_id"] == r["undo_id"] and len(tarefas()) == 1
    assert bol.undo_boleto(r["undo_id"])["changed"] and not tarefas() and drive.lixeira == [f"arq-{b['id']}"]
    assert not bol.undo_boleto(r["undo_id"])["changed"] and bol.list_boletos()["total"] == 1
    # Aceitar outra vez depois de desfazer funciona, e o recibo velho não desfaz a ação nova.
    assert bol.accept_boleto(b["id"])["status"] == "ok" and not bol.undo_boleto(r["undo_id"])["changed"] and len(tarefas()) == 1


def test_sem_drive_ligado_tudo_funciona_e_a_tela_diz(monkeypatch):
    monkeypatch.setattr(drive_boletos, "cliente", lambda: None)
    _, [b] = chega()
    r = bol.accept_boleto(b["id"])
    assert "ainda não está ligado" in r["message"] and len(tarefas()) == 1 and bol.get_boleto_pdf(b["id"])["pdf"] == b"%PDF-1"


def test_drive_fora_do_ar_nao_impede_o_lembrete_nem_o_desfazer(drive):
    drive.quebrado = True
    _, [b] = chega()
    assert "Não consegui falar com o Drive" in bol.accept_boleto(b["id"])["message"] and len(tarefas()) == 1
    drive.quebrado = False
    _, [c] = chega(ref="e2", valor="10.00")
    r = bol.accept_boleto(c["id"])
    drive.quebrado = True
    assert "continua no Drive" in bol.undo_boleto(r["undo_id"])["message"]


def test_lembrete_leva_o_link_da_makima_e_a_linha_digitavel(monkeypatch):
    monkeypatch.setattr(drive_boletos, "cliente", lambda: None)
    monkeypatch.setenv("WEBAPP_PUBLIC_URL", "https://makima.exemplo/")
    _, [b] = chega()
    bol.accept_boleto(b["id"])
    texto = tarefas()[0]["description"]
    assert f"https://makima.exemplo/api/finances/boletos/{b['id']}/pdf" in texto and linha47() in texto


@pytest.mark.parametrize("saude", ["sim", "duvida"])
def test_saude_ou_duvida_nunca_vai_ao_drive_nem_no_titulo(drive, saude):
    _, [b] = chega(cobrador="Clinica Gastro", saude=saude)
    bol.accept_boleto(b["id"])
    [t] = tarefas()
    assert not drive.arquivos and linha47() not in t["description"] and "Gastro" not in f"{t['title']}{t['description']}" and "287" not in t["description"]


def test_pessoa_corrige_que_nao_e_saude_e_desfaz_a_edicao(drive):
    _, [b] = chega(cobrador="Zé", saude="duvida")
    r = bol.edit_boleto(b["id"], saude="nao")
    assert r["antes"] == {"saude": "duvida"}
    bol.accept_boleto(b["id"])
    assert drive.arquivos


def test_trocar_o_nome_nao_libera_o_drive():
    _, [b] = chega(cobrador="Zé", saude="duvida")
    assert bol.edit_boleto(b["id"], cobrador="Enel")["item"]["saude"] == "duvida"
    assert bol.edit_boleto(b["id"], cobrador="Hospital X")["item"]["saude"] == "sim"


def test_sem_vencimento_pede_a_data():
    _, [b] = chega(vence=None)
    assert bol.accept_boleto(b["id"])["code"] == "invalid" and not tarefas()
    bol.edit_boleto(b["id"], vencimento="2026-12-30")
    assert bol.accept_boleto(b["id"])["status"] == "ok"


def test_boleto_reenviado_nao_repete_nem_depois_de_ignorado():
    _, [b] = chega()
    assert chega(ref="e2")[0] == "repetido"
    r = bol.ignore_boleto(b["id"])
    assert chega(ref="e3")[0] == "repetido" and bol.list_boletos()["total"] == 0
    assert bol.undo_boleto(r["undo_id"])["changed"] and bol.list_boletos()["total"] == 1


def test_varios_toques_juntos_criam_um_lembrete(drive):
    _, [b] = chega()
    with ThreadPoolExecutor(5) as ex:
        assert {r["status"] for r in ex.map(lambda _: bol.accept_boleto(b["id"]), range(5))} == {"ok"}
    assert len(tarefas()) == 1


# ─── Conta fixa: valor só deste mês ──────────────────────────────────────────

def test_boleto_de_conta_fixa_so_muda_o_valor_do_mes(drive):
    luz()
    _, [b] = chega(cobrador="Enel SP")
    assert b["conta_fixa"]["name"] == "Luz"
    r = bol.accept_boleto(b["id"])
    assert not tarefas() and tools.get_recurring_status()["items"][0]["valor"] == 287.45
    assert tools.valores_esperados(date(2027, 1, 5)) == {}
    bol.undo_boleto(r["undo_id"])
    assert float(tools.get_recurring_status()["items"][0]["valor"]) == 250.0


def test_conta_que_chega_muda_livre_e_a_pagar_e_desfaz():
    from agents.nami.tools_plan import get_month_plan
    luz()
    antes = get_month_plan()
    with inbox.cursor_dict() as cur:
        assert ent.registrar_conta(cur, "e1", "Enel", "Sua conta chegou", 287.45, VENCE, AGORA.date()) == "conta"
    depois = get_month_plan()
    assert round(antes["livre"] - depois["livre"], 2) == 37.45 and depois["a_pagar"][0]["valor"] == 287.45 and despesas() == []
    token = run_select("SELECT token FROM nami_undo WHERE action = 'valor_esperado'")[0]["token"]
    assert ent.desfazer_entrada(token)["changed"] and not ent.desfazer_entrada(token)["changed"]
    assert get_month_plan()["livre"] == antes["livre"]


def test_valor_absurdo_ou_duas_contas_possiveis_nao_mudam_nada():
    luz()
    with inbox.cursor_dict() as cur:
        assert ent.registrar_conta(cur, "e1", "Enel", "", 9999, VENCE, AGORA.date()) == "duvida"
        run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status) "
                "VALUES ('luz2', 'Luz da praia', 90, 'mensal', '2026-12-28', 28, 'conta_fixa', 'ativa')")
        assert ent.registrar_conta(cur, "e2", "Enel", "", 100, VENCE, AGORA.date()) == "nova"
    assert tools.valores_esperados(AGORA.date()) == {}


# ─── Pagar uma vez só ────────────────────────────────────────────────────────

def test_aviso_do_banco_fecha_o_lembrete_e_pagar_de_novo_nao_lanca():
    _, [b] = chega()
    bol.accept_boleto(b["id"])
    id = aviso()
    r = inbox.accept_inbox([id])
    [t] = tarefas()
    assert t["completed_at"] and despesas() == [287.45]
    assert bol.list_boletos("accepted")["total"] == 0      # pago: sai dos guardados
    assert kaguya.complete_payment_task(t["id"], 287.45, "Moradia", "Itau")["tx_id"] is None and despesas() == [287.45]
    inbox.restore_inbox(r["undo_ids"])
    assert not tarefas()[0]["completed_at"] and despesas() == []


def test_lembrete_pago_antes_faz_o_aviso_perguntar():
    _, [b] = chega()
    bol.accept_boleto(b["id"])
    id = aviso(quando=AGORA - timedelta(days=5))
    assert kaguya.complete_payment_task(tarefas()[0]["id"], 287.45, "Moradia", "Itau")["status"] == "ok"
    run_dml("UPDATE transactions SET data = '2026-12-23'")
    run_dml("UPDATE tasks SET completed_at = '2026-12-23 12:00-03'")
    assert inbox.accept_inbox([id])["needs_confirmation"][0]["maybe_duplicate_of"] and despesas() == [287.45]


def test_boleto_de_conta_fixa_mais_aviso_e_um_gasto():
    luz()
    _, [b] = chega(cobrador="Enel SP")
    bol.accept_boleto(b["id"])
    id = aviso(quem="ENEL SP")
    item = inbox.list_inbox()["items"][0]
    assert item["maybe_recurrence"]["valor"] == 287.45
    inbox.accept_inbox([id], recurrence_ids={id: "luz"})
    assert despesas() == [287.45] and tools.get_recurring_status()["items"][0]["cycle_status"] == "paga"


# ─── Digest ──────────────────────────────────────────────────────────────────

def carta(uid, assunto, de="x@loja.com", nome="Loja", texto="", pdfs=(), fin=None, cat="Finance"):
    return {"imap_uid": uid, "gmail_msgid": f"g{uid}", "from_addr": de, "from_name": nome, "subject": assunto, "texto": texto, "category": cat,
            "pdfs": [{"nome": "b.pdf", "conteudo": c} for c in pdfs], "date": "Tue, 22 Dec 2026 10:00:00 -0300", **({"financeiro": fin} if fin else {})}


def test_digest_duas_vezes_da_a_mesma_frase_e_um_anexo_ruim_nao_derruba():
    luz()
    fin = {"tipo": "gasto", "valor": 39.9, "loja": "App", "forma": "credito", "data": None, "final": None, "parcelas": 1}
    emails = [carta("1", "Recibo", fin=fin), carta("2", "Conta", nome="Enel", fin={**fin, "tipo": "conta", "valor": 287.45, "loja": "Enel", "data": VENCE}),
              carta("3", "Seu boleto", nome="Condominio Sol", pdfs=[b"%PDF-1.4 lixo"]), carta("4", "Oi", cat="Personal"),
              carta("5", "Comprovante do boleto", texto=linha47())]
    for e in emails:
        run_dml("INSERT INTO lucy_emails (id, gmail_uid, category, received_date) VALUES (%(i)s, %(i)s, 'Finance', '2026-12-22')", {"i": e["gmail_msgid"]})
    frases = []
    for _ in range(2):
        boletos = tools_email.separar_boletos(emails)
        assert list(boletos) == ["3", "5"] and boletos["5"]["tipo"] == "pago"      # o comprovante também não vai à IA
        tools_email.processar_emails(emails, boletos)
        frases.append(tools_email.linha_da_nami("2026-12-22"))
    assert frases == ["Nami: 2 novos pra conferir, Luz veio R$ 287,45, 1 boleto esperando você."] * 2
    assert inbox.list_inbox()["total"] == 2 and bol.list_boletos()["items"][0]["valor"] is None


def test_boleto_em_pdf_de_verdade_e_lido_inteiro():
    pytest.importorskip("pypdf")
    e = carta("9", "Cobranca", nome="Enel", pdfs=[pdf(f"Beneficiario: ENEL SP\n{linha47()}")])
    [b] = tools_email.separar_boletos([e])["9"]["itens"]
    assert (b["lido"]["valor"], b["lido"]["vencimento"], b["lido"]["cobrador"], b["lido"]["saude"]) == (Decimal("287.45"), VENCE, "ENEL SP", "nao")
