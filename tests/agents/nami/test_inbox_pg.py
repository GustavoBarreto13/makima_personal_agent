"""Caixa "Pra conferir" da Nami em PostgreSQL REAL (spec 092): criar, conferir, desfazer e disputar ao mesmo tempo.

Nenhum dado é real. Precisa de um banco descartável; sem ``DATABASE_URL`` o módulo é pulado:
    DATABASE_URL=postgresql://postgres:test@127.0.0.1:55495/makima_test pytest tests/agents/nami/test_inbox_pg.py
"""

import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import schema, tools, tools_inbox as inbox  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402

NU = "com.nu.production"
SP = timezone(timedelta(hours=-3))
AGORA = datetime(2026, 12, 23, 12, 0, tzinfo=SP)
TABELAS = ("transactions", "installment_groups", "nami_inbox", "nami_merchant_rules")


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_inbox_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    """Zerar os dados, congelar o relógio e cadastrar uma conta e um cartão de mentira."""
    for t in (*TABELAS, "nami_undo", "subscriptions", "credit_cards", "accounts"):
        run_dml(f"DELETE FROM {t}")
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA)
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'NuConta', 'Nubank', 'corrente', 'ativo')")
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, last4, status) "
            "VALUES ('cartao', 'Nubank', 'conta', 3, 10, '1234', 'ativo')")
    tools._invalidate_accounts_cache()
    tools._invalidate_cards_cache()


def chega(valor="8,50", loja="Padaria Pão Quente", quando=AGORA, titulo="Compra aprovada", texto=None, final=" no cartão final 1234"):
    """Simular a chegada de uma notificação e devolver o id da pendência (ou None)."""
    texto = texto or f"Compra de R$ {valor} aprovada em {loja}{final}"
    return inbox.receive_notification(NU, titulo, texto, quando.isoformat() if quando else None)["id"]


def um(id):
    return next(i for i in inbox.list_inbox(limit=50)["items"] if i["id"] == id)


def lancamentos():
    return run_select("SELECT * FROM transactions WHERE deleted = FALSE ORDER BY data, id")


def digita(valor=8.5, nome="padaria", dia="2026-12-23", conta_id="conta", card=None, tipo="Despesa"):
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, card_id, data) "
            "VALUES (%(n)s || %(d)s, %(n)s, %(v)s, %(t)s, 'Comer Fora', 'x', %(a)s, %(c)s, %(d)s)",
            {"n": nome, "v": valor, "d": dia, "a": conta_id, "c": card, "t": tipo})


# ─── Chegada ─────────────────────────────────────────────────────────────────

def test_notificacao_vira_pendencia_no_formato_do_contrato_sem_lancar():
    id = chega()
    assert um(id) == {
        "id": id, "kind": "gasto", "source": "banco", "valor": 8.5, "merchant": "Padaria Pão Quente",
        "forma": "credito", "installments": 1, "parcela_inicial": 1, "occurred_at": "2026-12-23T12:00:00-03:00", "data": "2026-12-23",
        "categoria": "Comer Fora", "categoria_origem": "lista", "account_id": None, "card_id": "cartao",
        "origem_nome": "Nubank", "maybe_duplicate_of": None, "maybe_recurrence": None, "maybe_installment_refund": None,
        "maybe_loan": None,
        "raw_text": None, "status": "pending", "transaction_id": None,
    }
    assert lancamentos() == []


def test_propaganda_nao_deixa_rastro():
    assert chega(titulo="Oferta", texto="Ganhe R$ 10,00 de cashback") is None
    assert run_select("SELECT 1 FROM nami_inbox") == []


def test_nao_entendi_guarda_o_texto_original():
    id = chega(titulo="Aviso", texto="Movimento de R$ 45,00 na caixinha")
    assert um(id)["kind"] == "nao_entendi" and "R$ 45,00" in um(id)["raw_text"]


@pytest.mark.parametrize("depois, novas", [
    (timedelta(0), 0), (timedelta(seconds=30), 1), (timedelta(minutes=3), 1), (timedelta(hours=-2), 1)])
def test_com_hora_do_aviso_so_a_mesma_hora_e_repeticao(depois, novas):
    chega()
    assert (chega(quando=AGORA + depois) is not None) == bool(novas)
    assert inbox.list_inbox()["total"] == 1 + novas


def test_ignorada_nao_volta_quando_o_aviso_repete():
    inbox.ignore_inbox([chega()])
    assert chega() is None and inbox.list_inbox()["total"] == 0


def test_mesma_notificacao_ao_mesmo_tempo_cria_uma_pendencia():
    with ThreadPoolExecutor(8) as ex:
        ids = list(ex.map(lambda _: chega(), range(8)))
    assert len([i for i in ids if i]) == 1 and inbox.list_inbox()["total"] == 1


@pytest.mark.parametrize("quando", [None, "lixo", "", "99999999999999999999", "2099-01-01T00:00:00Z"])
def test_quando_invalido_usa_a_hora_da_chegada(quando):
    inbox.receive_notification(NU, "Compra aprovada", "Compra de R$ 5,00 em X", quando)
    assert inbox.list_inbox()["items"][0]["occurred_at"] == "2026-12-23T12:00:00-03:00"


def test_dia_da_compra_e_o_de_sao_paulo_e_nao_o_utc():
    # 01h30 do dia 23 em UTC ainda é 22h30 do dia 22 em São Paulo.
    inbox.receive_notification(NU, "Compra aprovada", "Compra de R$ 5,00 em X", "2026-12-23T01:30:00Z")
    assert inbox.list_inbox()["items"][0]["data"] == "2026-12-22"


def test_log_nunca_mostra_o_texto_da_notificacao(caplog):
    caplog.set_level(logging.DEBUG)
    inbox.accept_inbox([chega(loja="LojaSecreta")])
    chega(titulo="Aviso", texto="Movimento SEGREDO de R$ 45,00")
    assert "LojaSecreta" not in caplog.text and "SEGREDO" not in caplog.text


def test_texto_com_sql_e_so_texto():
    id = chega(loja="X'); DROP TABLE transactions;--", final="")
    inbox.accept_inbox([id])
    assert lancamentos()[0]["name"].startswith("X'); DROP TABLE")


# ─── Origem e categoria ──────────────────────────────────────────────────────

def test_final_desconhecido_pergunta_o_cartao_e_lembra_na_proxima():
    run_dml("INSERT INTO credit_cards (id, name, status) VALUES ('outro', 'Roxinho', 'ativo')")
    id = chega(final=" no cartão final 9999")
    assert um(id)["card_id"] is None and um(id)["account_id"] is None
    r = inbox.accept_inbox([id])
    assert r["accepted"] == [] and "cartão" in r["failed"][0]["message"]
    inbox.update_inbox_item(id, {"card_id": "outro"})
    assert len(inbox.accept_inbox([id])["accepted"]) == 1
    assert um(chega(loja="Outra", final=" no cartão final 9999"))["card_id"] == "outro"


def test_pix_e_entrada_usam_a_conta_e_nunca_o_cartao():
    id = chega(titulo="Transferência recebida", texto="Você recebeu uma transferência de R$ 100,00 de Ana")
    assert (um(id)["account_id"], um(id)["card_id"], um(id)["categoria"]) == ("conta", None, "Receita")
    inbox.accept_inbox([id])
    tx = lancamentos()[0]
    assert (tx["tipo"], tx["account_id"], tx["card_id"]) == ("Receita", "conta", None)


def test_estorno_vira_credito_no_cartao():
    inbox.accept_inbox([chega(titulo="Compra estornada", texto="A compra de R$ 59,90 em SPOTIFY foi estornada")])
    tx = lancamentos()[0]
    assert (tx["tipo"], tx["card_id"], tx["account_id"], tx["valor"]) == ("Receita", "cartao", None, 59.9)


def test_categoria_corrigida_e_aprendida_para_a_mesma_loja():
    id = chega(loja="ZEBRA 77")
    assert um(id)["categoria"] == "Inbox" and um(id)["categoria_origem"] == "nenhuma"
    inbox.update_inbox_item(id, {"categoria": "Lazer"})
    inbox.accept_inbox([id])
    novo = um(chega(valor="9,00", loja="Zebra 77"))
    assert (novo["categoria"], novo["categoria_origem"]) == ("Lazer", "regra")


def test_lancamento_parecido_sugere_a_categoria_antes_da_lista():
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, data) "
            "VALUES ('t', 'uber', 1, 'Despesa', 'Viagem', 'x', '2026-11-01')")
    novo = um(chega(loja="UBER"))
    assert (novo["categoria"], novo["categoria_origem"]) == ("Viagem", "parecido")


# ─── Aceitar ─────────────────────────────────────────────────────────────────

def test_aceitar_duas_vezes_cria_um_lancamento_e_devolve_o_mesmo_id():
    id = chega()
    a, b = inbox.accept_inbox([id]), inbox.accept_inbox([id, id])
    assert a["accepted"] == b["accepted"] and a["undo_ids"] == b["undo_ids"] and len(a["undo_ids"]) == 1
    assert len(lancamentos()) == 1
    tx = lancamentos()[0]
    assert (tx["name"], tx["valor"], tx["card_id"], tx["account_id"], tx["source"]) == ("Padaria Pão Quente", 8.5, "cartao", None, "banco")


@pytest.mark.parametrize("texto", [None, "Compra de R$ 600,00 em 12x aprovada em TV no cartão final 1234"])
def test_aceitar_ao_mesmo_tempo_cria_um_lancamento_so(texto):
    """Oito conexões reais disputam a mesma pendência; a barreira faz todas largarem juntas."""
    id, largada = chega(texto=texto), threading.Barrier(8)

    def toca(_):
        largada.wait()
        return inbox.accept_inbox([id])

    with ThreadPoolExecutor(8) as ex:
        respostas = list(ex.map(toca, range(8)))
    assert len({r["accepted"][0]["transaction_id"] for r in respostas}) == 1
    assert len(lancamentos()) == (12 if texto else 1)
    assert run_select("SELECT confirmations FROM nami_merchant_rules") == [{"confirmations": 1}]


def test_aceitar_e_ignorar_ao_mesmo_tempo_so_um_vence():
    for i in range(10):
        id = chega(valor=f"{i + 1},00", loja=f"Loja {i}")
        with ThreadPoolExecutor(2) as ex:
            a = ex.submit(inbox.accept_inbox, [id])
            g = ex.submit(inbox.ignore_inbox, [id])
        assert bool(a.result()["accepted"]) != bool(g.result()["ignored"])


def test_parcelada_cria_as_parcelas_somando_o_total():
    r = inbox.accept_inbox([chega(texto="Compra de R$ 100,00 em 3x aprovada em TV no cartão final 1234")])
    txs = lancamentos()
    assert [t["data"].isoformat() for t in txs] == ["2026-12-23", "2027-01-23", "2027-02-23"]
    assert round(sum(t["valor"] for t in txs), 2) == 100.0 and {t["source"] for t in txs} == {"banco"}
    assert r["accepted"][0]["transaction_id"] == txs[0]["id"]


def test_nao_entendi_e_id_desconhecido_voltam_em_failed_sem_travar_os_outros():
    bom, ruim = chega(), chega(titulo="Aviso", texto="Movimento de R$ 45,00 na caixinha")
    r = inbox.accept_inbox([ruim, "nao-existe", bom])
    assert [a["id"] for a in r["accepted"]] == [bom] and {f["id"] for f in r["failed"]} == {ruim, "nao-existe"}
    inbox.update_inbox_item(ruim, {"kind": "gasto", "merchant": "Caixinha", "card_id": "cartao"})
    assert len(inbox.accept_inbox([ruim])["accepted"]) == 1


def test_no_maximo_50_ids():
    assert inbox.accept_inbox([str(i) for i in range(51)])["status"] == "error"


# ─── Possível duplicado ──────────────────────────────────────────────────────

def test_gasto_ja_digitado_pede_confirmacao_e_force_lanca():
    digita()
    id = chega()
    r = inbox.accept_inbox([id])
    assert r["accepted"] == [] and r["needs_confirmation"][0]["maybe_duplicate_of"] == {
        "kind": "transaction", "id": "padaria2026-12-23", "name": "padaria", "valor": 8.5, "data": "2026-12-23"}
    assert len(inbox.accept_inbox([], force_ids=[id])["accepted"]) == 1 and len(lancamentos()) == 2


@pytest.mark.parametrize("dia, valor, tipo, repetido", [
    ("2026-12-21", 8.5, "Despesa", True), ("2026-12-25", 8.5, "Despesa", True),
    ("2026-12-20", 8.5, "Despesa", False), ("2026-12-23", 8.51, "Despesa", False), ("2026-12-23", 8.5, "Receita", False)])
def test_janela_do_duplicado_e_de_dois_dias_e_valor_exato(dia, valor, tipo, repetido):
    digita(dia=dia, valor=valor, tipo=tipo)
    assert bool(um(chega())["maybe_duplicate_of"]) is repetido


def test_dois_cafes_so_o_segundo_e_marcado_e_nao_troca_depois_de_aceito():
    a, b = chega(quando=AGORA - timedelta(hours=2)), chega()
    assert um(a)["maybe_duplicate_of"] is None
    assert um(b)["maybe_duplicate_of"]["kind"] == "inbox" and um(b)["maybe_duplicate_of"]["id"] == a
    assert inbox.list_inbox()["total_valor"] == 8.5          # o possível duplicado conta uma vez só
    inbox.accept_inbox([b], force_ids=[b])                    # "é outro gasto"
    assert um(a)["maybe_duplicate_of"] is None                # o primeiro continua limpo
    assert len(inbox.accept_inbox([a])["accepted"]) == 1 and len(lancamentos()) == 2


def test_ignorar_o_primeiro_libera_o_segundo():
    a, b = chega(quando=AGORA - timedelta(hours=2)), chega()
    inbox.ignore_inbox([a])
    assert um(b)["maybe_duplicate_of"] is None


# ─── Desfazer ────────────────────────────────────────────────────────────────

def foto():
    """Tudo que o dono enxerga: lançamentos vivos, grupos vivos, pendências e regras."""
    return {
        "tx": lancamentos(), "grupos": run_select("SELECT * FROM installment_groups WHERE deleted = FALSE"),
        # action_seq é só o contador dos recibos de Desfazer: ele nunca volta, para um recibo velho não valer de novo.
        "inbox": [{k: v for k, v in r.items() if k != "action_seq"} for r in run_select("SELECT * FROM nami_inbox ORDER BY id")],
        "regras": run_select("SELECT * FROM nami_merchant_rules ORDER BY merchant_norm"),
    }


@pytest.mark.parametrize("texto", [None, "Compra de R$ 100,00 em 3x aprovada em TV no cartão final 1234"])
def test_aceitar_e_desfazer_deixa_tudo_exatamente_como_antes(texto):
    velho = chega(valor="3,00", loja="TV" if texto else "Padaria Pão Quente", quando=AGORA - timedelta(days=9))
    inbox.accept_inbox([velho])                               # já existe uma regra desta loja
    id = chega(texto=texto)
    inbox.update_inbox_item(id, {"categoria": "Lazer"})
    antes = foto()
    inbox.accept_inbox([id])
    assert foto() != antes
    r = inbox.restore_inbox([id])
    assert foto() == antes and r["restored"][0]["status"] == "pending"
    assert inbox.restore_inbox([id])["restored"][0]["id"] == id and foto() == antes    # repetir não muda nada


@pytest.mark.parametrize("ordem", [(0, 1), (1, 0)])
def test_desfazer_duas_confirmacoes_da_mesma_loja_em_qualquer_ordem(ordem):
    ids = [chega(valor="1,00"), chega(valor="2,00")]
    antes = foto()
    for id, cat in zip(ids, ("Lazer", "Presente")):
        inbox.update_inbox_item(id, {"categoria": cat})
    editado = foto()
    inbox.accept_inbox([ids[0]])
    inbox.accept_inbox([ids[1]])
    inbox.restore_inbox([ids[ordem[0]]])
    assert run_select("SELECT categoria, confirmations FROM nami_merchant_rules") == [
        {"categoria": ("Presente", "Lazer")[ordem[0]], "confirmations": 1}]
    inbox.restore_inbox([ids[ordem[1]]])
    assert foto() == editado and antes["regras"] == []


def test_ignorar_e_desfazer_e_repetir():
    id = chega()
    antes = foto()
    assert inbox.ignore_inbox([id])["undo_ids"] == inbox.ignore_inbox([id])["undo_ids"]
    inbox.restore_inbox([id])
    assert foto() == antes


def test_aceitar_desfazer_e_aceitar_de_novo_deixa_um_lancamento():
    id = chega()
    for _ in range(3):
        inbox.accept_inbox([id])
        inbox.restore_inbox([id])
    inbox.accept_inbox([id])
    assert len(lancamentos()) == 1


def test_se_o_lancamento_falha_nada_muda(monkeypatch):
    id, antes = chega(), None
    antes = foto()
    monkeypatch.setattr(inbox, "_atualizar_regra", lambda *a: 1 / 0)
    r = inbox.accept_inbox([id])
    assert r["accepted"] == [] and "division" not in r["failed"][0]["message"] and foto() == antes


# ─── Editar ──────────────────────────────────────────────────────────────────

def test_editar_troca_origem_mantendo_so_uma_e_da_para_voltar():
    id = chega()
    antes = foto()
    r = inbox.update_inbox_item(id, {"account_id": "conta", "categoria": "Lazer"})
    assert (r["item"]["account_id"], r["item"]["card_id"], r["item"]["categoria_origem"]) == ("conta", None, "regra")
    inbox.update_inbox_item(id, {"card_id": "cartao", "categoria": "Comer Fora"})
    assert foto() == antes


def test_mudar_o_tipo_nao_apaga_a_categoria_que_o_dono_escolheu():
    id = chega()
    inbox.update_inbox_item(id, {"categoria": "Lazer"})
    assert inbox.update_inbox_item(id, {"kind": "estorno"})["item"]["categoria"] == "Lazer"
    assert inbox.update_inbox_item(id, {"kind": "entrada"})["item"]["categoria"] == "Receita"


@pytest.mark.parametrize("campos", [
    {}, {"valor": 0}, {"valor": -1}, {"valor": float("nan")}, {"valor": 1e12}, {"kind": "x"}, {"categoria": "Nada"},
    {"card_id": "nao-existe"}, {"account_id": "nao-existe"}, {"data": "2026-02-30"}, {"card_id": "cartao", "account_id": "conta"},
    {"status": "accepted"}])
def test_edicao_invalida_e_recusada(campos):
    assert inbox.update_inbox_item(chega(), campos)["code"] == "invalid"


def test_editar_resolvida_da_conflito():
    id = chega()
    r_aceite = inbox.accept_inbox([id])
    conflito = inbox.update_inbox_item(id, {"valor": 1})
    assert conflito["code"] == "conflict" and conflito["message"] == "Essa já foi resolvida."
    # Depois de desfazer (inclusive repetido), volta a editar; se ignorada, também devolve o mesmo 409.
    assert inbox.restore_inbox(r_aceite["undo_ids"])["restored"][0]["status"] == "pending"
    assert inbox.restore_inbox(r_aceite["undo_ids"])["restored"][0]["status"] == "pending"
    inbox.ignore_inbox([id])
    conflito_ign = inbox.update_inbox_item(id, {"valor": 2})
    assert conflito_ign["code"] == "conflict" and conflito_ign["message"] == "Essa já foi resolvida."
    assert inbox.update_inbox_item("nao-existe", {"valor": 1})["code"] == "not_found"


# ─── Quanto desconta do "livre" ──────────────────────────────────────────────

def test_total_valor_e_so_o_que_desconta_do_livre():
    chega(valor="10,00")
    chega(texto="Compra de R$ 100,00 em 3x aprovada em TV no cartão final 1234")               # só a parcela do mês: 33,34
    chega(titulo="Transferência recebida", texto="Você recebeu uma transferência de R$ 500,00 de Ana")   # entrada não muda
    chega(titulo="Compra estornada", texto="A compra de R$ 59,90 em SPOTIFY foi estornada")     # estorno não muda
    r = inbox.list_inbox(limit=2)
    assert (len(r["items"]), r["total"], r["total_valor"]) == (2, 4, 43.34)
    chega(titulo="Crédito", texto="R$ 5.000,00 pré-aprovado para você")                        # não entendi: só depois de completado
    assert inbox.list_inbox()["total_valor"] == 43.34
    assert inbox.pending_effect(2027, 1)["inbox"] == 33.33 and inbox.pending_effect(2027, 4)["inbox"] == 0.0
    assert inbox.pending_effect(2026, 12, since=date(2026, 12, 24))["inbox"] == 0.0


def test_categorias_mais_usadas_completadas_com_a_lista_padrao():
    digita(nome="a"); digita(nome="b"); digita(nome="velha", dia="2026-01-01")
    run_dml("UPDATE transactions SET categoria = 'Pet' WHERE name IN ('a', 'b')")
    top = inbox.top_categories(6)["items"]
    assert top[0] == "Pet" and len(top) == len(set(top)) == 6 and "Inbox" not in top


def test_caracteres_que_o_postgres_recusa_sao_limpos():
    id = chega(loja="Lo\x00ja\ud800 Boa", final="")
    assert um(id)["merchant"] == "Loja Boa"
    assert inbox.update_inbox_item(id, {"merchant": "A\x00\ud800"})["item"]["merchant"] == "A"


# ─── M1: duas compras iguais em menos de 2 minutos ───────────────────────────

def test_duas_compras_iguais_em_um_minuto_sao_duas_e_a_segunda_pergunta():
    a, b = chega(quando=AGORA - timedelta(seconds=40)), chega()
    assert um(a)["maybe_duplicate_of"] is None and um(b)["maybe_duplicate_of"]["id"] == a


def test_sem_hora_do_aviso_vale_a_janela_de_dois_minutos(monkeypatch):
    assert chega(quando=None) and chega(quando=None) is None
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA + timedelta(seconds=119))
    assert chega(quando=None) is None and chega(quando=AGORA) is None     # só um dos dois tem hora: janela
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA + timedelta(seconds=121))
    assert chega(quando=None) is not None


# ─── A3: "parece repetido" é um para um ──────────────────────────────────────

def test_lojas_diferentes_com_o_mesmo_valor_nao_sao_repetidas():
    chega(valor="20,00", loja="Uber", quando=AGORA - timedelta(hours=1))
    b = chega(valor="20,00", loja="Farmácia")
    assert um(b)["maybe_duplicate_of"] is None and inbox.list_inbox()["total_valor"] == 40.0


@pytest.mark.parametrize("digitados, chegam, desconta", [(1, 1, 0), (1, 3, 40), (2, 3, 20), (3, 2, 0)])
def test_um_lancamento_digitado_absorve_no_maximo_uma_pendencia(digitados, chegam, desconta):
    for i in range(digitados):
        digita(valor=20, nome=f"gasto{i}")
    for i in range(chegam):
        chega(valor="20,00", loja=f"Loja {i}", quando=AGORA - timedelta(hours=i))
    assert inbox.list_inbox(50)["total_valor"] == desconta == inbox.pending_effect(2026, 12)["inbox"]
    marcadas = [i["maybe_duplicate_of"]["id"] for i in inbox.list_inbox(50)["items"] if i["maybe_duplicate_of"]]
    assert len(marcadas) == len(set(marcadas)) == min(digitados, chegam)


def test_o_par_escolhe_a_loja_parecida_e_acha_todos_os_pares_possiveis():
    digita(valor=20, nome="uber")
    a, b = chega(valor="20,00", loja="Farmácia", quando=AGORA - timedelta(hours=1)), chega(valor="20,00", loja="Uber")
    assert um(a)["maybe_duplicate_of"] is None and um(b)["maybe_duplicate_of"]["name"] == "uber"
    digita(valor=20, nome="z", dia="2026-12-25")
    c = chega(valor="20,00", loja="Outra", quando=AGORA + timedelta(minutes=4))
    assert sum(bool(um(i)["maybe_duplicate_of"]) for i in (a, b, c)) == 2


def test_tres_iguais_na_mesma_loja_formam_um_par_e_a_marca_nao_anda_ao_aceitar():
    ids = [chega(quando=AGORA - timedelta(hours=h)) for h in (3, 2, 1)]
    def marcas():
        return [bool(um(i)["maybe_duplicate_of"]) for i in ids if any(x["id"] == i for x in inbox.list_inbox(50)["items"])]
    assert marcas() == [False, True, False] and inbox.list_inbox()["total_valor"] == 17.0
    inbox.accept_inbox([], force_ids=[ids[1]])
    assert marcas() == [False, False]
    assert len(inbox.accept_inbox([ids[0], ids[2]])["accepted"]) == 2


def test_loja_desconhecida_em_uma_delas_pode_ser_repetida():
    chega(valor="20,00", loja="Uber", quando=AGORA - timedelta(hours=1))
    b = chega(titulo="Pagamento", texto="Pagamento de R$ 20,00 realizado")
    assert um(b)["kind"] == "nao_entendi" and um(b)["maybe_duplicate_of"]["kind"] == "inbox"


def test_ignorar_o_repetido_gasta_o_par_e_o_proximo_igual_conta():
    digita()
    a = chega(quando=AGORA - timedelta(hours=1))
    inbox.ignore_inbox([a])                                   # "é o mesmo que já lancei"
    assert um(chega())["maybe_duplicate_of"] is None and inbox.list_inbox()["total_valor"] == 8.5


# ─── A2: recorrência cadastrada ──────────────────────────────────────────────

def recorrente(nome="Aluguel", valor=1000, dia=23, kind="conta_fixa", id="rec", vence=None, **extra):
    vence = vence or f"2026-12-{dia:02d}"
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, kind, status, categoria, conta, account_id) VALUES "
            "(%(i)s, %(n)s, %(v)s, %(c)s, %(b)s, %(d)s, %(k)s, %(s)s, 'Moradia', 'NuConta', 'conta')",
            {"i": id, "n": nome, "v": valor, "c": extra.get("ciclo", "mensal"), "b": vence, "d": dia, "k": kind, "s": extra.get("status", "ativa")})


def pix(valor="1.000,00", para="Imobiliária Sol", **kw):
    return chega(titulo="Pix enviado", texto=f"Você enviou R$ {valor} para {para}", **kw)


def recebe(valor="3.000,00", de="Empresa X", **kw):
    return chega(titulo="Transferência recebida", texto=f"Você recebeu uma transferência de R$ {valor} de {de}", **kw)


@pytest.mark.parametrize("rec, valor, para, sugere", [
    # Pix sem nome parecido: valor até 5% e vencimento a até 5 dias
    ({}, "1.000,00", "Imobiliária Sol", True), ({}, "1.050,00", "Imobiliária Sol", True), ({}, "950,00", "Imobiliária Sol", True),
    ({}, "1.050,01", "Imobiliária Sol", False), ({}, "949,99", "Imobiliária Sol", False), ({"dia": 28}, "1.000,00", "X", True), ({"dia": 29}, "1.000,00", "X", False),
    ({"dia": 5}, "300,00", "Aluguel do Sol", False),            # nome comum, com valor e data longe
    ({"dia": 5}, "300,00", "Padaria", False), ({"kind": "renda"}, "1.000,00", "X", False), ({"status": "cancelada"}, "1.000,00", "X", False),
    ({"dia": 27, "ciclo": "anual", "vence": "2027-05-27"}, "1.000,00", "X", False)])
def test_quando_uma_recorrencia_e_sugerida(rec, valor, para, sugere):
    recorrente(**rec)
    assert bool(um(pix(valor, para))["maybe_recurrence"]) is sugere


def test_sugestao_tem_o_formato_do_contrato_e_escolhe_a_mais_proxima():
    recorrente(id="longe", dia=27)
    recorrente(nome="Aluguel novo", id="perto", dia=24, valor=1020)
    assert um(pix())["maybe_recurrence"] == {"id": "perto", "name": "Aluguel novo", "categoria": "Moradia", "valor": 1020.0, "due": "2026-12-24"}


def test_vencimento_no_comeco_do_mes_seguinte_tambem_conta(monkeypatch):
    monkeypatch.setattr(inbox, "_agora", lambda: AGORA + timedelta(days=7))
    recorrente(dia=1, vence="2027-01-01")
    digita(valor=1000, nome="Aluguel de dezembro", dia="2026-12-01")
    run_dml("UPDATE transactions SET subscription_id = 'rec'")
    assert um(pix(quando=AGORA + timedelta(days=7)))["maybe_recurrence"]["due"] == "2027-01-01"


def test_recorrencia_ja_paga_no_ciclo_nao_e_sugerida():
    recorrente()
    tools.mark_subscription_paid("rec", 990, data="2026-12-10")
    assert um(pix())["maybe_recurrence"] is None


def test_uma_recorrencia_absorve_uma_pendencia_so():
    recorrente()
    ids = [pix(para="A", quando=AGORA - timedelta(hours=1)), pix(para="B")]
    assert sum(bool(um(i)["maybe_recurrence"]) for i in ids) == 1


def test_aceite_sem_decisao_pergunta_e_e_outro_lanca_avulso():
    recorrente()
    id = pix()
    r = inbox.accept_inbox([id])
    assert r["accepted"] == [] and r["needs_confirmation"][0]["maybe_recurrence"]["id"] == "rec" and lancamentos() == []
    inbox.accept_inbox([], force_ids=[id])
    assert lancamentos()[0]["subscription_id"] is None
    assert str(run_select("SELECT next_billing FROM subscriptions")[0]["next_billing"]) == "2026-12-23"


@pytest.mark.parametrize("kind, faz, tipo", [("conta_fixa", pix, "Despesa"), ("renda", recebe, "Receita")])
def test_e_esse_liga_avanca_o_vencimento_e_desfazer_devolve_tudo(kind, faz, tipo):
    recorrente(kind=kind, valor=1000 if kind != "renda" else 3000)
    id = faz()
    def tudo():
        return {**foto(), "subs": [{k: v for k, v in s.items() if k != "updated_at"} for s in run_select("SELECT * FROM subscriptions")]}
    antes = tudo()
    r = inbox.accept_inbox([id], recurrence_ids={id: "rec"})
    assert inbox.accept_inbox([id], recurrence_ids={id: "rec"})["accepted"] == r["accepted"]
    tx = lancamentos()
    assert len(tx) == 1 and (tx[0]["subscription_id"], tx[0]["tipo"], tx[0]["source"]) == ("rec", tipo, "banco")
    assert str(run_select("SELECT next_billing FROM subscriptions")[0]["next_billing"]) == "2027-01-23"
    for _ in range(2):
        inbox.restore_inbox(r["undo_ids"])
        assert tudo() == antes


def test_e_esse_so_com_o_id_no_mapa_e_ao_mesmo_tempo_lanca_uma_vez():
    recorrente()
    id = pix()
    with ThreadPoolExecutor(8) as ex:
        rs = list(ex.map(lambda _: inbox.accept_inbox([], recurrence_ids={id: "rec"}), range(8)))
    assert len({r["accepted"][0]["transaction_id"] for r in rs}) == 1 == len(lancamentos())
    assert str(run_select("SELECT next_billing FROM subscriptions")[0]["next_billing"]) == "2027-01-23"


def test_duas_pendencias_na_mesma_recorrencia_so_uma_entra_e_a_outra_explica():
    recorrente()
    ids = [pix(para="A", quando=AGORA - timedelta(hours=1)), pix(para="B")]
    with ThreadPoolExecutor(2) as ex:
        rs = list(ex.map(lambda i: inbox.accept_inbox([i], recurrence_ids={i: "rec"}), ids))
    assert sum(len(r["accepted"]) for r in rs) == 1 and sum(len(r["failed"]) for r in rs) == 1
    falhou = next(r["failed"][0] for r in rs if r["failed"])
    assert "Aluguel" in falhou["message"] and len(inbox.accept_inbox([falhou["id"]], force_ids=[falhou["id"]])["accepted"]) == 1


@pytest.mark.parametrize("rec", ["nao-existe", "renda", "a\x00"])
def test_e_esse_com_recorrencia_errada_nao_lanca(rec):
    recorrente(nome="Salário", kind="renda", id="renda")
    id = pix()
    assert inbox.accept_inbox([id], recurrence_ids={id: rec})["failed"] and lancamentos() == []


@pytest.mark.parametrize("forca, liga, lanca, ligado_a", [
    (False, False, False, None),     # sem resposta: pergunta
    (False, True, False, None),      # só "é esse": o repetido ainda precisa de resposta
    (True, False, True, None),       # só "é outro": separado dos dois
    (True, True, True, "rec"),       # "é outro gasto" e "é essa conta": liga à recorrência
])
def test_repetido_e_recorrencia_juntos_os_quatro_casos(forca, liga, lanca, ligado_a):
    recorrente()
    digita(valor=1000, nome="aluguel")
    id = pix()
    assert um(id)["maybe_duplicate_of"] and um(id)["maybe_recurrence"]
    r = inbox.accept_inbox([id], force_ids=[id] if forca else [], recurrence_ids={id: "rec"} if liga else {})
    assert bool(r["accepted"]) is lanca is not bool(r["needs_confirmation"])
    if not lanca:
        assert r["needs_confirmation"][0]["maybe_duplicate_of"] and r["needs_confirmation"][0]["maybe_recurrence"]
    assert [t["subscription_id"] for t in lancamentos() if t["source"] == "banco"] == ([ligado_a] if lanca else [])
    vence = str(run_select("SELECT next_billing FROM subscriptions")[0]["next_billing"])
    assert vence == ("2027-01-23" if ligado_a else "2026-12-23")


def test_desfazer_em_ordem_cruzada_com_o_paguei():
    recorrente()
    id = pix()
    r = inbox.accept_inbox([id], recurrence_ids={id: "rec"})
    tx = tools.mark_subscription_paid("rec", 1000)["transaction_id"]
    inbox.restore_inbox(r["undo_ids"])
    assert str(run_select("SELECT next_billing FROM subscriptions")[0]["next_billing"]) == "2026-12-23"   # dezembro reabriu; janeiro segue pago
    tools.undo_subscription_payment("rec", tx)
    assert str(run_select("SELECT next_billing FROM subscriptions")[0]["next_billing"]) == "2026-12-23"


# ─── B1: datas extremas ──────────────────────────────────────────────────────

@pytest.mark.parametrize("quando", ["9999-12-31T23:59:59Z", "0001-01-01T00:00:00+14:00", "9999-12-31", "-1", "253402300799", 1e300, True,
                                    (AGORA - timedelta(days=367)).isoformat(), (AGORA + timedelta(days=2)).isoformat()])
def test_quando_extremo_usa_a_hora_da_chegada(quando):
    assert inbox.receive_notification(NU, "Compra aprovada", "Compra de R$ 5,00 em X", quando)["id"]
    assert inbox.list_inbox()["items"][0]["data"] == "2026-12-23"


@pytest.mark.parametrize("quando, dia", [(AGORA - timedelta(days=364), "2025-12-24"), (AGORA + timedelta(hours=20), "2026-12-24")])
def test_quando_ate_um_ano_atras_ou_ate_amanha_vale(quando, dia):
    assert um(chega(quando=quando))["data"] == dia


@pytest.mark.parametrize("data", ["9999-12-31", "0001-01-01", "2025-12-22", "2026-12-25"])
def test_editar_para_data_fora_da_faixa_e_recusado(data):
    id = chega()
    assert inbox.update_inbox_item(id, {"data": data})["code"] == "invalid" and inbox.list_inbox()["status"] == "ok"


# ─── B3: o Desfazer vale só para a ação que o gerou ──────────────────────────

@pytest.mark.parametrize("acao", ["accept_inbox", "ignore_inbox"])
def test_recibo_velho_nao_desfaz_o_aceite_novo(acao):
    id = chega()
    velho = getattr(inbox, acao)([id])["undo_ids"]
    assert inbox.restore_inbox(velho)["restored"][0]["id"] == id == inbox.restore_inbox(velho)["restored"][0]["id"]
    novo = inbox.accept_inbox([id])["undo_ids"]
    assert novo != velho and inbox.restore_inbox(velho) == {"status": "ok", "restored": []} and len(lancamentos()) == 1
    assert inbox.restore_inbox(novo)["restored"][0]["status"] == "pending" and lancamentos() == []


def test_id_puro_continua_desfazendo_e_recibo_estranho_nao_quebra():
    id = chega()
    inbox.accept_inbox([id])
    assert inbox.restore_inbox([f"{id}~x", f"{id}~", "~1", f"{id}~99999999999999999999"])["restored"] == [] and len(lancamentos()) == 1
    assert inbox.restore_inbox([id])["restored"] and lancamentos() == []


# ─── M3: o chat desfaz também o campo que era vazio ──────────────────────────

def test_chat_desfaz_edicao_de_campo_que_era_vazio():
    id = chega(titulo="Pagamento", texto="Pagamento realizado: R$ 45,00 e R$ 10,00")
    antes = foto()
    r = inbox.edit_inbox_item(id, valor=45, merchant="Loja", kind="gasto", card_id="cartao", categoria="Lazer")
    assert (r["item"]["valor"], r["item"]["merchant"]) == (45.0, "Loja") and foto() != antes
    inbox.edit_inbox_item(id, **r["desfazer"])
    assert foto() == antes


def test_chat_desfaz_troca_de_cartao_por_conta():
    id = chega()
    antes = foto()
    r = inbox.edit_inbox_item(id, account_id="conta")
    inbox.edit_inbox_item(id, **r["desfazer"])
    assert foto() == antes
    assert inbox.edit_inbox_item(id, limpar=["status"])["code"] == "invalid"


# ─── R1 da revisão: palpite fraco pergunta, mas não mexe no "livre" ──────────

def _forca(id):
    """O tipo de par que o "livre" usou: forte, fraco ou nenhum."""
    with inbox.cursor_dict() as cur:
        rec = inbox._completa(cur, id)["rec"]
    return None if rec is None else "forte" if rec["forte"] else "fraco"


@pytest.mark.parametrize("nome, loja, valor, dia, par", [
    ("Netflix", "NETFLIX.COM", "50,00", 23, "forte"), ("Netflix", "Netflix", "60,00", 28, "forte"),
    ("Netflix", "NETFLIX.COM", "60,01", 23, "fraco"),              # nome bate, valor não
    ("Netflix", "NETFLIX.COM", "50,00", 29, "fraco"),              # nome bate, data não
    ("Smart Fit", "SMARTFIT PAULISTA", "50,00", 23, "forte"), ("SmartFit", "Smart Fit", "50,00", 23, "forte"),
    ("Aluguel", "Aluguel de Carro", "50,00", 23, "fraco"),         # palavra genérica sozinha
    ("Conta de Luz", "CONTA DE LUZ", "50,00", 23, "fraco"),
    # Nome comum: precisa também do valor (até 20%) ou do vencimento (até 5 dias)
    ("Luz", "Posto Luz", "60,00", 29, "fraco"), ("Luz", "Posto Luz", "30,00", 28, "fraco"),
    ("Luz", "Posto Luz", "60,01", 29, None), ("Luz", "Posto Luz", "30,00", 29, None),
    ("Netflix", "NETFLIX.COM", "30,00", 29, "fraco"),              # nome próprio continua bastando
    ("Internet Vivo", "VIVO", "50,00", 23, None),                  # falta parte do nome
    ("Luz", "LUZIA MODAS", "50,00", 23, None), ("Netflix", "PADARIA", "50,00", 23, None),
])
def test_compra_no_cartao_so_pergunta_com_o_nome_inteiro(nome, loja, valor, dia, par):
    recorrente(nome=nome, valor=50, dia=dia, vence=f"2026-12-{dia}")
    assert _forca(chega(valor=valor, loja=loja)) == par
    assert _forca(chega(valor=valor, loja=loja, titulo="Compra no débito aprovada", quando=AGORA - timedelta(hours=3))) in (par, None)


def test_quatro_compras_comuns_com_assinaturas_cadastradas_nao_perguntam_nada():
    recorrente(nome="Spotify", valor=21.9, id="spotify", kind="assinatura")
    recorrente(nome="Netflix", valor=44.9, id="netflix", kind="assinatura", dia=25)
    ids = [chega(valor=v, loja=loja) for v, loja in (("21,90", "Padaria"), ("22,00", "Uber"), ("44,90", "Farmácia"), ("45,00", "Mercado"))]
    assert not any(um(i)["maybe_recurrence"] for i in ids)
    r = inbox.accept_inbox(ids)
    assert len(r["accepted"]) == 4 and r["needs_confirmation"] == [] == r["failed"]


def test_par_forte_ganha_do_fraco_mesmo_chegando_depois():
    recorrente(nome="Imobiliária Sol")
    fraco, forte = pix(para="Fulano", quando=AGORA - timedelta(hours=1)), pix(para="Imobiliária Sol", valor="1.100,00")
    assert (_forca(fraco), _forca(forte)) == (None, "forte")


def test_debito_em_conta_completado_pelo_dono_pode_perguntar_e_no_cartao_nao():
    recorrente()
    id = chega(titulo="Débito automático", texto="Débito automático de R$ 1.000,00")
    assert um(id)["kind"] == "nao_entendi" and um(id)["maybe_recurrence"] is None and inbox.list_inbox()["total_valor"] == 0
    inbox.update_inbox_item(id, {"kind": "gasto", "account_id": "conta"})
    assert _forca(id) == "fraco" and inbox.list_inbox()["total_valor"] == 1000.0
    inbox.update_inbox_item(id, {"card_id": "cartao"})
    assert _forca(id) is None


@pytest.mark.parametrize("antes", [True, False])
def test_gasto_parecido_com_um_nao_entendi_continua_pesando(antes):
    """O "não entendi" não desconta; então o gasto que parece repetido dele não pode sumir da conta."""
    hora = AGORA - timedelta(hours=1)
    duvida = lambda q: chega(titulo="Pagamento", texto="Pagamento de R$ 20,00 realizado", quando=q)
    gasto = lambda q: chega(valor="20,00", loja="Uber", quando=q)
    (duvida if antes else gasto)(hora)
    (gasto if antes else duvida)(AGORA)
    assert inbox.list_inbox()["total_valor"] == 20.0


def test_nao_entendi_nao_gasta_o_lancamento_que_explica_um_gasto_claro():
    digita(valor=20, nome="almoço")
    chega(titulo="Pagamento", texto="Pagamento de R$ 20,00 realizado", quando=AGORA - timedelta(hours=1))
    assert um(chega(valor="20,00", loja="Uber"))["maybe_duplicate_of"]["kind"] == "transaction"
    assert inbox.list_inbox()["total_valor"] == 0


@pytest.mark.parametrize("kind, faz, dia, sugere", [
    ("renda", recebe, 30, True), ("renda", recebe, 31, False), ("conta_fixa", pix, 28, True), ("conta_fixa", pix, 29, False)])
def test_sugestao_alcanca_sete_dias_so_para_renda(kind, faz, dia, sugere):
    recorrente(kind=kind, dia=dia, valor=1000, vence=f"2026-12-{dia}")
    assert bool(um(faz(valor="1.000,00"))["maybe_recurrence"]) is sugere
