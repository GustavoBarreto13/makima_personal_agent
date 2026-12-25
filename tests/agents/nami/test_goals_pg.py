"""Testes das metas em PostgreSQL REAL (spec 092, US 5): a conta do "Separei", dívida, viagem, chat e Desfazer.

Só dados inventados. Sem ``DATABASE_URL`` (banco descartável) o módulo é pulado.
"""

import os
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import (  # noqa: E402
    schema, tools, tools_credit_cards as cc, tools_debts as debts, tools_goals as goals, tools_inbox as inbox,
    tools_loans as loans, tools_personal_loans as ploans, tools_plan as plan, tools_setup as setup,
)
from agents.yato import tools as yato  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402
from webapp.backend.routers import hub  # noqa: E402

G = "/api/finances/goals"


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_goals_pytest_{os.getpid()}",
                          ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql", "agents/yato/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    """Esvaziar tudo e parar o relógio na quarta-feira 2026-12-09 (faltam 23 dias no mês)."""
    schema.ensure_schema(force=True)
    for t in ("nami_goal_entries", "nami_goals", "transactions", "nami_inbox", "nami_undo", "nami_debt_plan_months", "subscriptions",
              "credit_cards", "loans", "personal_loans", "accounts", "trip_budget_items", "trips"):
        run_dml(f"DELETE FROM {t}")
    run_dml("UPDATE nami_settings SET tracking_since = NULL, setup_done = FALSE, setup_skipped = FALSE")
    run_dml("UPDATE nami_debt_plan SET ativo = FALSE, extra_mensal = 0, gasto_dia_a_dia = NULL, cartoes_congelados = '{}'::jsonb")

    def muda(a: int, m: int, d: int):
        alvo = date(a, m, d)
        for mod in (tools, plan, setup, cc, loans, ploans, debts, goals):
            monkeypatch.setattr(mod, "_today_date", lambda alvo=alvo: alvo)
            if hasattr(mod, "_today"):
                monkeypatch.setattr(mod, "_today", lambda alvo=alvo: alvo.isoformat())
        monkeypatch.setattr(inbox, "_agora", lambda alvo=alvo: datetime(a, m, d, 12, tzinfo=tools._TZ))
        tools._invalidate_accounts_cache()
        tools._invalidate_cards_cache()

    muda(2026, 12, 9)
    run_dml("INSERT INTO accounts (id, name, type, status, balance_inicial) VALUES ('acc1', 'Itau', 'corrente', 'ativo', 2000)")
    tools._invalidate_accounts_cache()
    return muda


@pytest.fixture
def api():
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    yield TestClient(app)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def _lanca(valor: float, dia: str, tipo: str = "Receita"):
    run_dml("INSERT INTO transactions (id, name, valor, data, categoria, conta, account_id, tipo, deleted) "
            "VALUES (gen_random_uuid()::text, 'x', %s, %s, 'Lazer', 'Itau', 'acc1', %s, FALSE)", (valor, dia, tipo))


def _livres() -> tuple[float, float]:
    p = plan.get_month_plan("")
    assert p["status"] == "ok", p
    return p["livre"], p["livre_semana"]


def _cria(**k) -> dict:
    r = goals.create_goal(**{"name": "Viagem", "valor": 6000, **k})
    assert r["status"] == "ok", r
    return r


def _perto(a: float, b: float) -> bool:
    return abs(a - b) < 0.011


# ─── A conta do "Separei" ────────────────────────────────────────────────────

def test_reserva_ja_desconta_e_separar_o_sugerido_nao_mexe_no_livre():
    _lanca(4600, "2026-12-01")
    assert _livres() == (4600.0, 1400.0)
    meta = _cria(data_alvo="2027-07-01")["meta"]
    sugerido = meta["sugestao_semana"]
    assert sugerido == meta["por_semana"] > 0
    antes = _livres()
    assert _perto(antes[0], 4600 - sugerido) and _perto(antes[1], 1400 - sugerido)
    r = goals.add_to_goal(meta["id"], sugerido)
    assert _livres() == antes == (r["livre_mes"], r["livre_semana"]) and r["meta"]["guardado"] == sugerido
    assert r["meta"]["sugestao_semana"] == 0 and r["meta"]["por_semana"] == sugerido
    # Além do sugerido: os dois caem no mesmo valor.
    goals.add_to_goal(meta["id"], 100)
    depois = _livres()
    assert _perto(antes[0] - depois[0], 100) and _perto(antes[1] - depois[1], 100)


def test_sem_reserva_separar_baixa_os_dois_igual_e_nao_e_gasto():
    _lanca(4600, "2026-12-01")
    meta = _cria()["meta"]
    assert meta["situacao"] == "sem_ritmo" and _livres() == (4600.0, 1400.0)
    goals.add_to_goal("viagem", 200)
    p = plan.get_month_plan("")
    assert (p["livre"], p["livre_semana"], p["gasto"]) == (4400.0, 1200.0, 0.0)
    assert run_select("SELECT COUNT(*) AS n FROM transactions")[0]["n"] == 1


def test_virada_de_semana_solta_a_reserva_e_a_de_mes_recomeca(hoje):
    _lanca(4600, "2026-12-01")
    meta = _cria(valor=1000, valor_semanal=100)["meta"]
    assert _livres() == (4500.0, 1300.0)
    hoje(2026, 12, 14)  # segunda, sem ter separado: uma reserva só, não duas
    assert _livres()[0] == 4500.0
    goals.add_to_goal(meta["id"], 100)
    hoje(2026, 12, 21)  # separou na semana passada: o separado fica e a semana nova pede de novo
    assert _livres()[0] == 4400.0
    hoje(2027, 1, 1)  # sexta da semana de 28/12: janeiro só conta o que é de janeiro
    _lanca(3100, "2027-01-01")
    assert _livres()[0] == 3000.0
    goals.add_to_goal(meta["id"], 100)
    assert _livres()[0] == 3000.0
    assert plan.get_month_plan("2026-12")["livre"] == 4500.0


def test_metas_maiores_que_o_livre_nunca_deixam_o_mes_no_vermelho():
    _lanca(1000, "2026-12-01")
    for i, alvo in enumerate(("2027-02-01", "2027-01-10", "2027-03-01")):
        _cria(name=f"Meta {i}", valor=3000, data_alvo=alvo)
    p = plan.get_month_plan("")
    assert p["livre_semana"] == 0.0 and p["livre"] >= 0 and not p["estourou"]
    # A de data mais perto recebe primeiro, e o livre explica de onde sai.
    assert [m["name"] for m in p["metas_semana"]] == ["Meta 1"]
    assert _perto(p["reservado_metas_semana"], 1000 * 7 / 23)
    lista = goals.list_goals()
    assert not any(m["cabe"] for m in lista["metas"]) and all(m["saidas"]["valor_necessario"] for m in lista["metas"])


def test_mes_do_recomeco_so_conta_o_separado_depois_dele():
    _lanca(4600, "2026-12-01")
    meta = _cria()["meta"]
    goals.add_to_goal(meta["id"], 300, "2026-12-02")
    antes = plan.get_month_plan("")
    assert antes["metas_separado_mes"] == 300
    run_dml("UPDATE nami_settings SET tracking_since = '2026-12-09', setup_done = TRUE")
    p = plan.get_month_plan("")
    assert p["metas_separado_mes"] == 0 and goals.list_goals()["metas"][0]["guardado"] == 300


def test_sorteio_inicio_hub_e_metas_mostram_o_mesmo_e_desfazer_volta_tudo(hoje):
    r = random.Random(92)
    dia = date(2026, 12, 9)
    _lanca(6000, "2026-12-01")
    inicial, recibos = _livres(), []
    for passo in range(50):
        ativas = [m for m in goals.list_goals()["metas"]]
        acao = r.choice(["criar", "separar", "sugerido", "tirar", "editar", "arquivar", "dia"])
        antes = _livres()
        res = None
        if acao == "criar" and len(ativas) < 5:
            res = _cria(name=f"M{passo}", valor=r.randint(100, 9000), data_alvo=r.choice(["", "2027-01-20", "2027-06-01"]), valor_semanal=r.choice([0, 80]))
        elif acao == "dia" and dia < date(2026, 12, 28):
            dia += timedelta(days=1)
            hoje(dia.year, dia.month, dia.day)
        elif ativas:
            m = r.choice(ativas)
            if acao == "sugerido" and m["sugestao_semana"]:
                res = goals.add_to_goal(m["id"], m["sugestao_semana"])
                assert _livres() == antes, (passo, m)
            elif acao == "separar":
                valor = round(r.uniform(1, 200), 2)
                res = goals.add_to_goal(m["id"], valor)
            elif acao == "tirar" and m["guardado"] > 0:
                res = goals.take_from_goal(m["id"], round(m["guardado"] / 2 + 0.01, 2))
            elif acao == "editar":
                res = goals.update_goal(m["id"], valor=r.randint(100, 9000))
            elif acao == "arquivar":
                res = goals.archive_goal(m["id"])
        if res:
            assert res["status"] == "ok", res
            recibos.append(res["undo_token"])
        p, tela = plan.get_month_plan(""), goals.list_goals()
        assert (tela["livre_mes"], tela["livre_semana"]) == (p["livre"], p["livre_semana"])
        card = hub._nami()
        assert (card["stat"]["v"], card["stat2"]["v"]) == (hub._brl(abs(tela["livre_semana"])), hub._brl(abs(tela["livre_mes"]))), passo
        if p["livre"] >= 0:
            assert 0 <= p["livre_semana"] <= p["livre"] + 0.01
        assert _perto(sum(m["sugestao_semana"] for m in tela["metas"]), p["reservado_metas_semana"])
    r.shuffle(recibos)
    for token in recibos:
        assert goals.undo_goal_action(token)["status"] == "ok"
        assert goals.undo_goal_action(token)["changed"] is False
    hoje(2026, 12, 9)
    assert _livres() == inicial and goals.list_goals()["metas"] == []
    assert run_select("SELECT COUNT(*) AS n FROM nami_goal_entries WHERE NOT deleted AND goal_id IN (SELECT id FROM nami_goals WHERE NOT deleted)")[0]["n"] == 0


# ─── Datas, sobra e saídas ───────────────────────────────────────────────────

def test_data_passada_vira_escolha_sem_reserva(hoje):
    _lanca(4600, "2026-12-01")
    meta = _cria(valor=900, data_alvo="2026-12-12")["meta"]
    hoje(2026, 12, 14)
    v = goals.get_goal(meta["id"])["meta"]
    assert v["situacao"] == "escolher_data" and v["sugestao_semana"] == 0 and v["saidas"] is None
    assert _livres()[0] == 4600.0
    assert goals.create_goal(name="x", valor=10, data_alvo="2026-12-01")["code"] == "invalid"


def test_sobra_sem_historico_e_com_historico_nao_promete_duas_vezes(hoje):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) VALUES "
            "('r', 'Salário', 5000, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Receita', 'renda', 'ativa'), "
            "('l', 'Luz', 300, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')")
    assert goals.list_goals()["sobra"] == {"valor": 4700.0, "origem": "cadastro", "meses": 0, "por_semana": 1084.62}
    for mes, gasto in (("2026-10", 4000), ("2026-11", 4400)):
        _lanca(5000, f"{mes}-05")
        _lanca(gasto, f"{mes}-10", "Despesa")
    sobra = goals.list_goals()["sobra"]
    assert (sobra["valor"], sobra["origem"], sobra["meses"]) == (800.0, "historico", 2)
    # Dívida com parcela combinada sai da sobra; a segunda meta enxerga só o que a primeira deixou.
    run_dml("INSERT INTO personal_loans (id, direction, person_name, total_amount, installments, next_due_day, monthly_amount) "
            "VALUES ('p1', 'borrowed', 'Ana', 1000, 5, 20, 200)")
    assert goals.list_goals()["sobra"]["valor"] == 600.0
    _cria(name="A", valor=5000, valor_semanal=100)
    b = _cria(name="B", valor=5000, valor_semanal=100)["meta"]
    assert b["cabe"] is False and _perto(b["cabe_por_semana"], (600 - 433.33) * 12 / 52)


def test_compra_compara_a_vista_e_parcelado():
    m = _cria(name="Notebook", tipo="comprar", valor=3000, parcelas=12, valor_parcela=289.9)["meta"]
    assert m["compra"]["avista"]["total"] == 3000 and m["compra"]["parcelado"]["total"] == 3478.8 and m["compra"]["diferenca"] == 478.8
    assert goals.create_goal(name="x", tipo="comprar", valor=10, parcelas=3)["code"] == "invalid"


# ─── Dívida real ─────────────────────────────────────────────────────────────

def test_meta_de_divida_anda_com_o_pagamento_real_e_comemora_uma_vez():
    _lanca(5000, "2026-12-01")
    run_dml("INSERT INTO personal_loans (id, direction, person_name, total_amount, installments, next_due_day, monthly_amount) "
            "VALUES ('p1', 'borrowed', 'Ana', 600, 3, 20, 200)")
    antes = _livres()
    m = _cria(name="", valor=0, tipo="divida", divida="ana")["meta"]
    assert (m["name"], m["valor"], m["guardado"], m["sugestao_semana"]) == ("Quitar Ana", 600, 0, 0) and _livres() == antes
    menor, maior = m["divida"]["caminhos"]["opcoes"]
    assert menor["por_mes"] == 200 and menor["mes"] and maior["meses"] < menor["meses"]
    assert goals.add_to_goal(m["id"], 50)["code"] == "invalid"
    assert goals.create_goal(tipo="divida", divida="p1")["code"] == "conflict"
    pagos = [ploans.register_personal_loan_payment("p1") for _ in range(3)]
    v = goals.get_goal(m["id"])["meta"]
    assert (v["guardado"], v["falta"], v["pct"], v["situacao"], v["comemorar"]) == (600, 0, 100, "pronta", True), pagos
    assert goals.mark_goal_celebrated(m["id"])["primeira"] is True and goals.mark_goal_celebrated(divida_id="p1")["primeira"] is False
    assert goals.get_goal(m["id"])["meta"]["comemorar"] is False


def test_meta_de_cartao_ignora_compra_nova_e_divida_apagada_nao_comemora():
    c = cc.register_credit_card(name="Nubank", account_name="Itau", limite=5000, taxa_juros_mensal=0.14, closing_day=6, due_day=13, current_debt=0)["id"]
    run_dml("INSERT INTO transactions (id, name, valor, data, categoria, conta, card_id, tipo, deleted) "
            "VALUES ('t1', 'velha', 1000, '2026-11-20', 'Lazer', 'Nubank', %s, 'Despesa', FALSE)", (c,))
    m = _cria(name="", valor=0, tipo="divida", divida="nubank")["meta"]
    assert m["valor"] == 1000 and m["divida"]["caminhos"]["economia"] > 0
    run_dml("INSERT INTO transactions (id, name, valor, data, categoria, conta, card_id, tipo, deleted) "
            "VALUES ('t2', 'nova', 300, '2026-12-09', 'Lazer', 'Nubank', %s, 'Despesa', FALSE)", (c,))
    assert goals.get_goal(m["id"])["meta"]["falta"] == 1000
    assert cc.register_card_payment(c, 400)["status"] == "ok"
    assert goals.get_goal(m["id"])["meta"]["guardado"] == 400
    run_dml("INSERT INTO personal_loans (id, direction, person_name, total_amount) VALUES ('p2', 'borrowed', 'Bia', 100)")
    b = _cria(name="", valor=0, tipo="divida", divida="p2")["meta"]
    ploans.delete_personal_loan("p2")
    v = goals.get_goal(b["id"])["meta"]
    assert v["situacao"] == "sem_divida" and v["comemorar"] is False


# ─── Viagem, chat, Desfazer e rotas ──────────────────────────────────────────

def test_viagem_da_yato_vira_meta_e_mostra_o_que_ja_foi_juntado():
    trip = yato.create_trip("Salvador", "BA", "2027-07-01", "2027-07-08", title="Férias")
    trip_id = trip.get("id") or trip["trip"]["id"]
    assert goals.create_goal(trip_id=trip_id)["code"] == "invalid"
    yato.set_trip_budget(trip_id, [{"category": "hospedagem", "estimated": 2000}])
    assert yato.get_trip_budget(trip_id)["meta"] is None
    m = _cria(name="", valor=0, trip_id=trip_id)["meta"]
    assert (m["name"], m["valor"], m["data_alvo"]) == ("Férias", 2000, "2027-07-01")
    goals.add_to_goal("férias", 500)
    assert yato.get_trip_budget(trip_id)["meta"] == {"id": m["id"], "name": "Férias", "valor": 2000, "guardado": 500, "falta": 1500, "pct": 25}
    assert goals.create_goal(trip_id=trip_id)["code"] == "conflict"
    assert goals.get_goal(m["id"])["orcamento_viagem"] == 2000


def test_chat_acha_pelo_nome_e_pergunta_quando_ha_dois():
    _cria(name="Viagem"), _cria(name="Viagem de julho")
    r = goals.add_to_goal("pra viagem", 200)
    assert r["status"] == "needs_choice" and len(r["options"]) == 2
    assert run_select("SELECT COUNT(*) AS n FROM nami_goal_entries")[0]["n"] == 0
    assert goals.add_to_goal("julho", 200)["meta"]["guardado"] == 200
    assert goals.add_to_goal("carro", 200)["code"] == "not_found"


def test_desfazer_fora_de_ordem_na_edicao_e_no_arquivar():
    m = _cria(name="A", valor=100)["meta"]
    e1, e2 = goals.update_goal(m["id"], valor=200)["undo_token"], goals.update_goal(m["id"], valor=300, name="B")["undo_token"]
    goals.undo_goal_action(e1)
    assert goals.get_goal(m["id"])["meta"]["valor"] == 300
    goals.undo_goal_action(e2)
    v = goals.get_goal(m["id"])["meta"]
    assert (v["valor"], v["name"]) == (100, "A")
    a = goals.archive_goal(m["id"])
    assert goals.archive_goal(m["id"])["undo_token"] == a["undo_token"]
    goals.undo_goal_action(a["undo_token"])
    assert goals.get_goal(m["id"])["meta"]["arquivada"] is False


def test_pedidos_ao_mesmo_tempo_nao_duplicam():
    _lanca(4600, "2026-12-01")
    m = _cria()["meta"]
    with ThreadPoolExecutor(4) as fila:
        rs = list(fila.map(lambda _: goals.add_to_goal(m["id"], 50, request_id="r1"), range(4)))
        assert {r["undo_token"] for r in rs} == {rs[0]["undo_token"]}
        assert goals.get_goal(m["id"])["meta"]["guardado"] == 50
        assert sorted(r["changed"] for r in fila.map(goals.undo_goal_action, [rs[0]["undo_token"]] * 4)) == [False, False, False, True]
        criadas = list(fila.map(lambda _: goals.create_goal(name="C", valor=10, request_id="c1"), range(4)))
    assert len({c["meta"]["id"] for c in criadas}) == 1


def test_rotas_pedem_login_validam_e_desfazem(api):
    r = api.post(G, json={"name": "Moto", "valor": 900})
    assert r.status_code == 201
    mid = r.json()["meta"]["id"]
    assert api.post(f"{G}/{mid}/entries", json={"valor": 90}).status_code == 201
    assert api.patch(f"{G}/{mid}", json={"data_alvo": "2027-02-01"}).json()["meta"]["data_alvo"] == "2027-02-01"
    assert api.patch(f"{G}/{mid}", json={"data_alvo": None}).json()["meta"]["data_alvo"] is None
    t = api.post(f"{G}/{mid}/take", json={"encerrar": True}).json()
    assert t["meta"]["arquivada"] and t["meta"]["guardado"] == 0
    assert api.post(f"{G}/undo", json={"undo_token": t["undo_token"]}).json()["changed"] is True
    v = api.get(f"{G}/{mid}").json()
    assert v["meta"]["guardado"] == 90 and not v["meta"]["arquivada"] and len(v["movimentos"]) == 1
    assert api.get(G).json()["metas"][0]["pct"] == 10
    assert api.post(f"{G}/simulate", json={"valor": 500, "data_alvo": "2027-01-15"}).json()["por_semana"] > 0
    ruins = [("", {"name": "x", "valor": -1}), ("", {"name": "", "valor": 5}), ("", {"name": "x", "valor": 5, "data_alvo": "2026-99-99"}),
             ("", {"name": "x", "valor": 1e12}), (f"/{mid}/entries", {"valor": 0}), (f"/{mid}/entries", {"valor": 0.001}),
             (f"/{mid}/entries", {"valor": 5, "data": "2030-01-01"}), (f"/{mid}/take", {"valor": 9999}), ("/simulate", {"valor": 0}),
             ("/simulate", {"divida": "x", "pagamentos": [1, -2]}), ("/undo", {"undo_token": "\u0000"}), ("/nada/entries", {"valor": 5})]
    for caminho, corpo in ruins:
        assert api.post(G + caminho, json=corpo).status_code in (400, 404, 422), (caminho, corpo)
    app.dependency_overrides.clear()
    assert api.get(G).status_code == 401
