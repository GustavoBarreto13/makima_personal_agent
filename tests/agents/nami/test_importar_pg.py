"""Importar fatura e extrato, em PostgreSQL real (spec 092, FR-048). Todos os arquivos são inventados."""

import os
import time
from datetime import datetime, timedelta, timezone

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import extrato, schema, tools, tools_entradas as ent, tools_importar as imp, tools_inbox as inbox  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402

AGORA = datetime(2026, 12, 23, 12, 0, tzinfo=timezone(timedelta(hours=-3)))
FATURA = """date,title,amount
2026-12-20,Padaria Sol,8.50
2026-12-20,Padaria Sol,8.50
2026-12-19,Mercado Bom,120.00
2026-12-18,Renner - Parcela 1/3,100.00
2026-12-17,Notebook - Parcela 4/10,250.00
2026-12-16,Loja X,-30.00
2026-12-10,Pagamento recebido,-900.00
""".encode()
EXTRATO = """Data,Valor,Identificador,Descrição
20/12/2026,-45.00,a1,Transferência enviada pelo Pix - Ana Lima - •••.1 - NU
19/12/2026,3000.00,a2,Transferência Recebida - Empresa Y - 00.000
18/12/2026,-900.00,a3,Pagamento de fatura
17/12/2026,-200.00,a4,Aplicação RDB
16/12/2026,-70.00,a5,Compra no débito - Posto Z
15/12/2026,-500.00,a6,TED Fulano
""".encode()


def ofx(*linhas):
    """Montar um OFX como os bancos exportam, sem fechar as etiquetas."""
    return ("OFXHEADER:100\n<OFX><BANKTRANLIST>" + "".join(
        f"<STMTTRN>\n<TRNTYPE>DEBIT\n<DTPOSTED>{d}100000[-3:BRT]\n<TRNAMT>{v}\n<FITID>{i}\n<MEMO>{m}\n</STMTTRN>\n" for i, (d, v, m) in enumerate(linhas))
        + "</BANKTRANLIST></OFX>").encode("cp1252")


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_importar_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    for t in ("transactions", "installment_groups", "nami_inbox", "nami_merchant_rules", "nami_comprovantes", "nami_undo", "credit_cards", "accounts"):
        run_dml(f"DELETE FROM {t}")
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA)
    monkeypatch.setattr(imp, "_agora", lambda: AGORA)
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'NuConta', 'Nubank', 'corrente', 'ativo')")
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, last4, status) VALUES ('cartao', 'Nubank', 'conta', 3, 10, '1234', 'ativo')")
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()


def numeros(r):
    assert r["status"] == "ok", r
    return r["novas"], r["talvez"], r["ja_estavam"], r["fora"]


def fatura(conteudo=FATURA, gravar=True):
    return imp.importar(conteudo, "fatura.csv", card_id="cartao", gravar=gravar)


def itens():
    return {(i["merchant"], i["kind"], i["valor"], i["installments"]) for i in inbox.list_inbox(limit=50)["items"]}


def test_previa_nao_grava_e_diz_o_que_vai_acontecer():
    previa = fatura(gravar=False)
    assert numeros(previa) == (6, 0, 0, 1) and len(previa["amostra"]) == 3 and previa["undo_token"] is None
    assert inbox.list_inbox()["total"] == 0 and not run_select("SELECT 1 FROM nami_comprovantes")
    assert numeros(fatura()) == (6, 0, 0, 1)


def test_fatura_vira_pendencias_e_dois_cafes_sao_dois():
    fatura()
    assert itens() == {("Padaria Sol", "gasto", 8.5, 1), ("Mercado Bom", "gasto", 120.0, 1), ("Renner", "gasto", 300.0, 3),
                       ("Notebook (4 de 10)", "gasto", 250.0, 1), ("Loja X", "estorno", 30.0, 1)}
    assert inbox.list_inbox()["total"] == 6 and not run_select("SELECT 1 FROM transactions")


def test_reimportar_nao_cria_nada():
    fatura()
    r = fatura()
    assert numeros(r) == (0, 0, 6, 1) and r["undo_token"] is None and inbox.list_inbox()["total"] == 6


def test_extrato_separa_o_que_nao_e_gasto():
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, data) VALUES ('t', 'Para a poupança', -500, 'Transferencia', 'Inbox', 'NuConta', 'conta', '2026-12-15')")
    r = imp.importar(EXTRATO, "extrato.csv", account_id="conta", gravar=True)
    assert numeros(r) == (3, 0, 0, 3)
    assert itens() == {("Ana Lima", "gasto", 45.0, 1), ("Empresa Y", "entrada", 3000.0, 1), ("Posto Z", "gasto", 70.0, 1)}


def test_itau_sem_cabecalho_e_ofx_do_mesmo_periodo_sao_o_mesmo_gasto():
    csv_itau = "20/12/2026;PIX QRS LOJA AZUL20/12;-33,90\n19/12/2026;SALDO DO DIA;1.000,00\n".encode("cp1252")
    assert numeros(imp.importar(csv_itau, "itau.csv", account_id="conta", gravar=True)) == (1, 0, 0, 1)
    r = imp.importar(ofx(("20261220", "-33.90", "LOJA AZUL")), "itau.ofx", account_id="conta", gravar=True)
    assert numeros(r) == (0, 0, 1, 0)


def test_ofx_de_cartao_le_o_sinal_ao_contrario():
    imp.importar(ofx(("20261220", "-10.00", "CAFÉ"), ("20261220", "4.00", "LOJA")), "f.ofx", card_id="cartao", gravar=True)
    assert itens() == {("CAFÉ", "gasto", 10.0, 1), ("LOJA", "estorno", 4.0, 1)}


def test_aviso_email_e_fatura_da_mesma_compra_sao_um():
    inbox.receive_notification("com.nu.production", "Compra aprovada", "Compra de R$ 120,00 aprovada em Mercado Bom no cartão final 1234", "2026-12-19T10:00:00-03:00")
    with inbox.cursor_dict() as cur:
        ent.registrar_movimento(cur, {"kind": "gasto", "valor": 120, "merchant": "Mercado Bom", "forma": "credito", "installments": 1, "card_last4": "1234"},
                                source="email", ref="e1", ocorreu=AGORA - timedelta(days=4))
    assert numeros(fatura())[2] == 1 and len([i for i in inbox.list_inbox(limit=50)["items"] if i["valor"] == 120]) == 1


def test_parcelas_dos_meses_seguintes_reconhecem_a_compra():
    fatura(b"date,title,amount\n2026-10-18,Renner - Parcela 1/3,33.34\n")
    id = inbox.list_inbox()["items"][0]["id"]
    inbox.accept_inbox([id])
    assert numeros(fatura(b"date,title,amount\n2026-11-18,Renner - Parcela 2/3,33.33\n2026-12-18,Renner - Parcela 3/3,33.33\n")) == (0, 0, 2, 0)


def test_desfazer_tira_tudo_ate_o_ja_confirmado_e_deixa_importar_de_novo():
    r = fatura()
    todos = [i["id"] for i in inbox.list_inbox(limit=50)["items"]]
    inbox.accept_inbox(todos[:3])
    inbox.ignore_inbox(todos[3:4])
    assert ent.desfazer_entrada(r["undo_token"])["changed"] and not ent.desfazer_entrada(r["undo_token"])["changed"]
    assert inbox.list_inbox()["total"] == 0 and not run_select("SELECT 1 FROM transactions WHERE deleted = FALSE")
    assert not run_select("SELECT 1 FROM nami_merchant_rules") and numeros(fatura()) == (6, 0, 0, 1)


def test_desfazer_mantem_o_que_outra_fonte_confirmou():
    r = fatura(b"date,title,amount\n2026-12-19,Mercado Bom,120.00\n")
    inbox.receive_notification("com.nu.production", "Compra aprovada", "Compra de R$ 120,00 aprovada em Mercado Bom no cartão final 1234", "2026-12-19T10:00:00-03:00")
    assert "Mantive 1" in ent.desfazer_entrada(r["undo_token"])["message"] and inbox.list_inbox()["total"] == 1


def test_ignorar_as_antigas_e_desfazer():
    fatura()
    r = imp.ignore_old_inbox("2026-12-18")
    assert r["ignored"] == 2 and inbox.list_inbox()["total"] == 4
    assert ent.desfazer_entrada(r["undo_token"])["changed"] and inbox.list_inbox()["total"] == 6
    assert imp.ignore_old_inbox("ontem")["code"] == "invalid"


def test_arquivo_grande_nao_trava_a_caixa():
    linhas = "\n".join(f"2026-{1 + n % 11:02d}-{1 + n % 27:02d},Loja {n % 300},{10 + n % 50}.00" for n in range(1500))
    t = time.monotonic()
    assert sum(numeros(fatura(f"date,title,amount\n{linhas}".encode()))) == 1500
    meio = time.monotonic()
    r = inbox.list_inbox()
    print("importar", round(meio - t, 1), "listar", round(time.monotonic() - meio, 1))
    assert len(r["items"]) == 3 and time.monotonic() - meio < 5


@pytest.mark.parametrize("conteudo", [b"", b"%PDF-1.4", b"PK\x03\x04", b"oi", b"a;b\n1;2", b"date,title,amount\n", b"\xff\xfe\x00"])
def test_arquivo_errado_da_uma_mensagem(conteudo):
    r = fatura(conteudo)
    assert r["status"] == "error" and r["code"] == "invalid" and r["message"]


def test_exige_uma_origem_so():
    assert imp.importar(FATURA, "f", gravar=True)["code"] == "invalid"
    assert imp.importar(FATURA, "f", account_id="conta", card_id="cartao")["code"] == "invalid"
    assert imp.importar(FATURA, "f", card_id="nao-existe")["code"] == "invalid"
