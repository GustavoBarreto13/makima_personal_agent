"""Notificação, e-mail e arquivo na mesma conciliação, em PostgreSQL real (spec 092, FR-016 a FR-018). Dados inventados."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import schema, tools, tools_entradas as ent, tools_inbox as inbox  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402

NU = "com.nu.production"
AGORA = datetime(2026, 12, 23, 12, 0, tzinfo=timezone(timedelta(hours=-3)))


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_entradas_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    for t in ("transactions", "installment_groups", "nami_inbox", "nami_merchant_rules", "nami_comprovantes", "credit_cards", "accounts"):
        run_dml(f"DELETE FROM {t}")
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA)
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'NuConta', 'Nubank', 'corrente', 'ativo')")
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, last4, status) "
            "VALUES ('cartao', 'Nubank', 'conta', 3, 10, '1234', 'ativo')")
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()


def aviso(valor="8,50", loja="Padaria Sol", minutos=0):
    texto = f"Compra de R$ {valor} aprovada em {loja} no cartão final 1234"
    return inbox.receive_notification(NU, "Compra aprovada", texto, (AGORA + timedelta(minutes=minutos)).isoformat())["id"]


def email(ref, valor=8.5, loja="Padaria Sol", source="email", last4="1234"):
    lido = {"kind": "gasto", "valor": valor, "merchant": loja, "forma": "credito", "installments": 1, "card_last4": last4}
    with inbox.cursor_dict() as cur:
        return ent.registrar_movimento(cur, lido, source=source, ref=ref, ocorreu=AGORA)


def digita(valor=8.5, nome="Padaria Sol", id="digitado"):
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, card_id, data) "
            "VALUES (%(i)s, %(n)s, %(v)s, 'Despesa', 'Comer Fora', 'Nubank', 'cartao', '2026-12-23')", {"i": id, "n": nome, "v": valor})


def total():
    return inbox.list_inbox(limit=50)["total"]


def test_aviso_email_e_arquivo_da_mesma_compra_sao_um_gasto():
    aviso()
    assert email("e1")["veredito"] == "certo" and email("l1", source="import")["veredito"] == "certo"
    assert total() == 1 and len(run_select("SELECT 1 FROM nami_comprovantes")) == 3


def test_o_aviso_que_chega_depois_do_email_vira_comprovante():
    assert email("e1")["veredito"] == "novo"
    assert aviso() is None and total() == 1


def test_dois_cafes_com_dois_avisos_e_dois_emails_continuam_dois():
    aviso(), aviso(minutos=30)
    assert [email(f"e{i}")["veredito"] for i in range(2)] == ["certo", "certo"]
    assert total() == 2


def test_dois_cafes_iguais_no_extrato_nao_viram_pergunta():
    email("l1", source="import"), email("l2", source="import")
    r = inbox.list_inbox(limit=50)
    assert r["total"] == 2 and r["total_valor"] == 17.0 and not any(i["maybe_duplicate_of"] for i in r["items"])


def test_o_mesmo_email_duas_vezes_nao_muda_nada():
    email("e1")
    assert email("e1") == {"veredito": "repetido", "id": None} and total() == 1


def test_email_de_gasto_ja_digitado_so_guarda_o_comprovante():
    digita()
    assert email("e1")["veredito"] == "certo" and total() == 0
    assert run_select("SELECT transaction_id FROM nami_comprovantes")[0]["transaction_id"] == "digitado"


def test_aviso_de_gasto_ja_digitado_continua_perguntando():
    digita()
    id = aviso()
    assert inbox.accept_inbox([id])["needs_confirmation"][0]["maybe_duplicate_of"]["id"] == "digitado"


def test_loja_diferente_pergunta_pesa_uma_vez_e_e_outro_lanca():
    aviso(loja="Farmacia Azul")
    r = email("e1")
    assert r["veredito"] == "talvez"
    lista = inbox.list_inbox(limit=50)
    item = next(i for i in lista["items"] if i["id"] == r["id"])
    assert item["maybe_duplicate_of"]["name"] == "Farmacia Azul" and lista["total_valor"] == 8.5
    assert inbox.accept_inbox([r["id"]])["accepted"] == []
    feito = inbox.accept_inbox([r["id"]], force_ids=[r["id"]])
    assert len(feito["accepted"]) == 1
    # Desfazer devolve a pergunta como estava.
    assert inbox.restore_inbox(feito["undo_ids"])["restored"][0]["maybe_duplicate_of"]["name"] == "Farmacia Azul"


def test_gasto_apagado_nao_explica_mais_nada():
    digita()
    run_dml("UPDATE transactions SET deleted = TRUE")
    assert email("e1")["veredito"] == "novo"


def test_ignorada_nao_volta_pelo_email():
    inbox.ignore_inbox([aviso()])
    assert email("e1")["veredito"] == "certo" and total() == 0


def test_aviso_e_email_ao_mesmo_tempo_criam_uma_pendencia():
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda n: aviso() if n % 2 else email("e1"), range(6)))
    assert total() == 1


def test_email_sem_cartao_e_com_mais_de_um_banco_nao_chuta_a_origem():
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, status) VALUES ('itau', 'Itaucard', 'conta', 3, 10, 'ativo')")
    email("e1", last4=None)
    assert inbox.list_inbox()["items"][0]["card_id"] is None


def test_aviso_do_itau_vai_para_o_cartao_do_itau():
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, status) VALUES ('itau', 'Itaú Click', 'conta', 3, 10, 'ativo')")
    inbox.receive_notification("com.itau", "Itaú", "Compra aprovada no valor de R$ 20,00 em LOJA AZUL", AGORA.isoformat())
    item = inbox.list_inbox()["items"][0]
    assert (item["card_id"], item["merchant"]) == ("itau", "LOJA AZUL")


def test_aviso_sem_hora_repetido_depois_do_email_nao_cria_pendencia():
    email("e1")
    for _ in range(2):
        assert inbox.receive_notification(NU, "Compra aprovada", "Compra de R$ 8,50 aprovada em Padaria Sol no cartão final 1234")["id"] is None
    assert total() == 1
