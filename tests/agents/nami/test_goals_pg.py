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


def _foto() -> tuple:
    """Os dois livres e a reserva de cada meta: o que um par "tirar e gastar" não pode mudar."""
    p = plan.get_month_plan("")
    return p["livre"], p["livre_semana"], [(m["id"], m["valor"]) for m in p["metas_semana"]]


def _confere_sempre(passo: object) -> dict:
    """Cobrar o que é sempre verdade (regras a, e do topo de goal_math) e devolver o plano."""
    p, tela, card = plan.get_month_plan(""), goals.list_goals(), hub._nami()
    assert (tela["livre_mes"], tela["livre_semana"]) == (p["livre"], p["livre_semana"]), passo
    esperado = (hub._brl(abs(p["livre_semana"])), hub._brl(abs(p["livre"])))
    assert (card["stat"]["v"], card["stat2"]["v"]) == esperado, passo
    if p["livre"] >= 0:
        assert 0 <= p["livre_semana"] <= p["livre"], (passo, p["livre"], p["livre_semana"])
    metas, barra = p["metas_mes"], p["barra"]
    assert _perto(p["renda_total"] + metas["saiu"], barra["gasto"] + barra["a_sair"] + metas["guardado"] + p["livre"]), (passo, p)
    for m in tela["metas"]:
        assert m["guardado"] >= 0 and m["usado"] >= 0 and 0 <= m["pct"] <= 100, (passo, m)
    assert _perto(sum(m["sugestao_semana"] for m in tela["metas"]), p["reservado_metas_semana"])
    return p


@pytest.mark.parametrize("semente", [92, 7, 2026])
def test_sorteio_o_que_e_sempre_verdade_e_desfazer_tudo_embaralhado(hoje, semente):
    r, dia = random.Random(semente), date(2026, 12, 9)
    _lanca(6000, "2026-12-01")
    _lanca(6000, "2027-01-01")
    inicial, recibos, feitas = _foto(), [], dict.fromkeys(("sugerido", "par", "usar", "devolver"), 0)
    acoes = ["criar", "separar", "separar", "sugerido", "sugerido", "par", "par", "usar", "devolver", "gastar", "editar", "arquivar", "dia", "dia"]
    for passo in range(45):
        p = _confere_sempre((semente, passo))
        ativas = goals.list_goals()["metas"]
        acao, res = r.choice(acoes), None
        if len(ativas) < 2 or (acao == "criar" and len(ativas) < 5):
            res = _cria(name=f"M{passo}", valor=r.randint(100, 9000), data_alvo=r.choice(["", "2027-03-20", "2027-06-01"]), valor_semanal=r.choice([0, 80, 300]))
            # Metade das metas já chega com dinheiro de outro mês, desta semana ou da passada.
            if r.random() < 0.6:
                recibos.append(goals.add_to_goal(res["meta"]["id"], r.randint(50, 900), r.choice(["2026-11-10", "2026-12-02", ""]))["undo_token"])
        elif acao == "dia":
            dia += timedelta(days=r.choice([1, 1, 3, 6]))
            hoje(dia.year, dia.month, dia.day)
        elif acao == "gastar":
            _gasta(r.randint(1, 400), dia.isoformat())
        else:
            m, foto = r.choice(ativas), _foto()
            parte = round(m["guardado"] * r.choice([0.37, 1]), 2)
            if acao == "sugerido" and m["sugestao_semana"]:
                res = goals.add_to_goal(m["id"], m["sugestao_semana"])
                assert _foto()[:2] == foto[:2], ("b", semente, passo, m)
            elif acao == "separar":
                res = goals.add_to_goal(m["id"], round(r.uniform(1, 300), 2))
            elif acao == "par" and parte > 0:
                primeiro_gasta = r.random() < 0.5
                if primeiro_gasta:
                    _gasta(parte, dia.isoformat())
                res = goals.take_from_goal(m["id"], parte)
                if not primeiro_gasta:
                    _gasta(parte, dia.isoformat())
                assert _foto() == foto, ("c solto", semente, passo, m, parte)
            elif acao == "usar" and parte > 0:
                res = goals.use_goal_money(m["id"], parte, conta="Itau")
                assert _foto() == foto, ("c usei", semente, passo, m, parte)
                assert res["meta"]["pct"] == m["pct"] and res["meta"]["falta"] == m["falta"]
            elif acao == "devolver" and parte > 0:
                res = goals.take_from_goal(m["id"], parte)
                q = plan.get_month_plan("")
                # O que volta pode encher a reserva de outra meta que estava apertada: por isso soma livre e reserva.
                assert _perto(q["livre"] + q["reservado_metas_semana"] - p["livre"] - p["reservado_metas_semana"], parte), ("d", semente, passo)
                if p["livre"] >= 0 and p["livre_semana"] > 0:
                    f = min(7, q["dias_restantes"]) / q["dias_restantes"]
                    subiu = q["livre_semana"] + q["reservado_metas_semana"] - p["livre_semana"] - p["reservado_metas_semana"]
                    assert abs(subiu - parte * f) < 0.021, ("d semana", semente, passo)
            elif acao == "editar":
                res = goals.update_goal(m["id"], valor=r.randint(100, 9000))
            elif acao == "arquivar":
                res = goals.archive_goal(m["id"])
        if res:
            assert res["status"] == "ok", (acao, res)
            recibos.append(res["undo_token"])
            feitas[acao] = feitas.get(acao, 0) + 1
    # Sorte ruim não pode deixar uma regra sem prova.
    assert all(feitas[a] >= 2 for a in ("sugerido", "par", "usar", "devolver")), (semente, feitas)
    # Desfaz em ordem sorteada. Quem depende de dinheiro que já saiu recusa, e o mesmo recibo serve na volta seguinte.
    r.shuffle(recibos)
    while recibos:
        sobrou = []
        for n, token in enumerate(recibos):
            x = goals.undo_goal_action(token)
            if x["status"] == "error":
                assert x["code"] == "conflict" and "antes" in x["message"]
                sobrou.append(token)
            elif n % 4 == 0:
                _confere_sempre(("desfazer", semente))
        assert len(sobrou) < len(recibos)
        recibos = sobrou
    assert goals.list_goals()["metas"] == [] and plan.get_month_plan("")["metas_mes"] == {"guardado": 0, "saiu": 0}
    run_dml("DELETE FROM transactions WHERE name = 'Compra'")
    hoje(2026, 12, 9)
    # Sem os gastos soltos do sorteio, tudo volta ao começo: nenhum lançamento do "Usei" ficou para trás.
    assert _foto() == inicial and run_select("SELECT COUNT(*) AS n FROM transactions WHERE source = 'meta' AND NOT deleted")[0]["n"] == 0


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
    assert yato.get_trip_budget(trip_id)["meta"] == {"id": m["id"], "name": "Férias", "valor": 2000, "juntado": 500, "falta": 1500, "pct": 25}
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


# ─── Correção 1: usar o dinheiro, desfazer sem negativo e o que é sempre verdade ──────────────

def _gasta(valor: float, dia: str) -> str:
    """Lançar um gasto comum pela conta e devolver o id."""
    r = tools.create_transaction("Compra", valor, "Despesa", "Lazer", conta="Itau", data=dia)
    assert r["status"] == "ok", r
    return r["id"]


def _reservas() -> dict[str, float]:
    return {m["name"]: m["valor"] for m in plan.get_month_plan("")["metas_semana"]}


@pytest.mark.parametrize("quando", ["2026-11-10", "2026-12-02", "2026-12-08"])
@pytest.mark.parametrize("ordem", ["tira_antes", "gasta_antes"])
def test_tirar_e_gastar_deixa_os_livres_e_as_outras_reservas_como_estavam(quando, ordem):
    _lanca(4600, "2026-12-01")
    grande = _cria(name="Moto", valor=6000)["meta"]
    _cria(name="Outra", valor=5000, valor_semanal=200)
    goals.add_to_goal(grande["id"], 1000, quando)
    antes, reservas = _livres(), _reservas()
    passos = [lambda: goals.take_from_goal(grande["id"], 1000), lambda: _gasta(1000, "2026-12-09")]
    for passo in passos if ordem == "tira_antes" else reversed(passos):
        passo()
    assert _livres() == antes and _reservas() == reservas == {"Outra": 200.0}


def test_tirar_sem_gastar_devolve_tudo_ao_mes_e_so_a_proporcao_a_semana():
    _lanca(4600, "2026-12-01")
    m = _cria(valor=6000)["meta"]
    goals.add_to_goal(m["id"], 460, "2026-11-10")
    goals.take_from_goal(m["id"], 460)
    livre, semana = _livres()
    assert (livre, semana) == (5060.0, 1540.0) and semana <= livre


def test_tirar_da_meta_nao_abate_conta_pendente_e_a_barra_soma():
    _lanca(4600, "2026-12-01")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) VALUES "
            "('l', 'Luz', 300, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')")
    m = _cria(valor=6000)["meta"]
    goals.add_to_goal(m["id"], 1000, "2026-11-10")
    goals.take_from_goal(m["id"], 200)
    assert plan.get_month_plan("")["barra"]["a_sair"] == 300.0


def test_desfazer_entrada_ja_usada_recusa_explica_e_nao_gasta_o_recibo(api):
    _lanca(4600, "2026-12-01")
    m = _cria(valor=1000)["meta"]
    entrou = goals.add_to_goal(m["id"], 200)["undo_token"]
    saiu = goals.take_from_goal(m["id"], 200)["undo_token"]
    antes = _livres()
    r = api.post(f"{G}/undo", json={"undo_token": entrou})
    assert r.status_code == 409 and "200,00" in r.json()["detail"] and "antes" in r.json()["detail"]
    v = goals.get_goal(m["id"])["meta"]
    assert (v["guardado"], v["pct"]) == (0, 0) and _livres() == antes
    assert goals.undo_goal_action(saiu)["changed"] is True and goals.undo_goal_action(entrou)["changed"] is True


def test_semana_resolvida_vem_do_que_esta_vivo():
    _lanca(4600, "2026-12-01")
    m = _cria(valor=6000, valor_semanal=200)["meta"]
    primeiro = goals.add_to_goal(m["id"], 100)["undo_token"]
    assert goals.add_to_goal(m["id"], 100)["meta"]["sugestao_semana"] == 0
    goals.undo_goal_action(primeiro)
    assert goals.get_goal(m["id"])["meta"]["sugestao_semana"] == 100 and _livres()[0] == 4400.0


@pytest.mark.parametrize("parcelada", [False, True])
def test_cartao_encerrado_segue_minhas_dividas_e_nao_comemora(parcelada):
    c = cc.register_credit_card(name="Nubank", account_name="Itau", limite=5000, taxa_juros_mensal=0.14, closing_day=6, due_day=13, current_debt=0)["id"]
    run_dml("INSERT INTO transactions (id, name, valor, data, categoria, conta, card_id, tipo, deleted) "
            "VALUES ('t1', 'velha', 1000, '2026-10-20', 'Lazer', 'Nubank', %s, 'Despesa', FALSE)", (c,))
    m = _cria(name="", valor=0, tipo="divida", divida="nubank")["meta"]
    if parcelada:
        assert debts.create_invoice_installment_plan(c, "2026-11", 10, 110)["status"] == "ok"
    deve = goals.get_goal(m["id"])["meta"]["falta"]
    assert deve > 0 and cc.delete_credit_card(c)["status"] == "ok"
    assert debts.get_debts_overview()["dividas"] == []
    v = goals.get_goal(m["id"])["meta"]
    # Encerrar não paga: a dívida continua com o mesmo valor, só saiu de Minhas dívidas.
    assert (v["situacao"], v["comemorar"], v["falta"]) == ("sem_divida", False, deve) and v["pct"] < 100


def test_por_data_na_meta_esquece_o_valor_por_semana():
    m = _cria(valor=6000, valor_semanal=100)["meta"]
    r = goals.update_goal(m["id"], data_alvo="2027-07-01")
    assert r["meta"]["valor_semanal"] is None
    assert goals.update_goal(m["id"], data_alvo="sem_data")["meta"]["valor_semanal"] is None
    goals.undo_goal_action(r["undo_token"])
    assert goals.get_goal(m["id"])["meta"]["valor_semanal"] == 100


def test_nome_ambiguo_na_rota_nao_responde_criado(api):
    _cria(name="Viagem"), _cria(name="Viagem de julho")
    r = api.post(f"{G}/viagem/entries", json={"valor": 10})
    assert r.status_code == 409 and len(r.json()["options"]) == 2 and "Qual" in r.json()["detail"]


# ─── "Usei o dinheiro da meta" ───────────────────────────────────────────────

def test_usei_lanca_o_gasto_tira_da_meta_e_um_desfazer_volta_os_dois():
    _lanca(4600, "2026-12-01")
    m = _cria(name="Notebook", valor=1000, valor_semanal=200)["meta"]
    goals.add_to_goal(m["id"], 1000, "2026-11-10")
    antes = _foto()
    r = goals.use_goal_money("notebook", 700, conta="Itau", request_id="u1")
    v = r["meta"]
    assert (v["guardado"], v["usado"], v["falta"], v["pct"], v["situacao"]) == (300, 700, 0, 100, "pronta") and _foto() == antes
    assert goals.use_goal_money("notebook", 700, conta="Itau", request_id="u1")["undo_token"] == r["undo_token"]
    gastos = run_select("SELECT name, valor, account_id FROM transactions WHERE tipo = 'Despesa' AND NOT deleted")
    assert [(g["name"], float(g["valor"]), g["account_id"]) for g in gastos] == [("Notebook", 700.0, "acc1")]
    # O dinheiro usado não é pedido de novo na semana seguinte.
    assert goals.get_goal(m["id"])["meta"]["por_semana"] == 0
    assert goals.undo_goal_action(r["undo_token"])["changed"] is True
    v = goals.get_goal(m["id"])["meta"]
    assert (v["guardado"], v["usado"]) == (1000, 0) and _foto() == antes
    assert run_select("SELECT COUNT(*) AS n FROM transactions WHERE tipo = 'Despesa' AND NOT deleted")[0]["n"] == 0


def test_usei_no_cartao_e_o_que_ele_recusa():
    c = cc.register_credit_card(name="Nubank", account_name="Itau", limite=5000, taxa_juros_mensal=0.1, closing_day=6, due_day=13, current_debt=0)["id"]
    m = _cria(name="Moto", valor=1000)["meta"]
    goals.add_to_goal(m["id"], 300)
    antes = _foto()
    for ruim in ({"valor": 100}, {"valor": 400, "conta": "Itau"}, {"valor": 100, "conta": "Banco que não existe"}, {"valor": 100, "card_id": "x"},
                 {"valor": 100, "conta": "Itau", "categoria": "Nada disso"}, {"valor": 100, "conta": "Itau", "data": "2030-01-01"}):
        assert goals.use_goal_money(m["id"], **ruim)["code"] == "invalid", ruim
    assert _foto() == antes and run_select("SELECT COUNT(*) AS n FROM nami_goal_entries")[0]["n"] == 1
    r = goals.use_goal_money(m["id"], card_id=c, encerrar=True)
    assert r["meta"]["arquivada"] and r["meta"]["guardado"] == 0 and _foto()[:2] == antes[:2]
    assert run_select("SELECT card_id, account_id FROM transactions WHERE source = 'meta'")[0] == {"card_id": c, "account_id": None}


def test_apagar_a_compra_no_extrato_devolve_a_meta_e_o_desfazer_refaz_a_ligacao(api):
    _lanca(4600, "2026-12-01")
    m = _cria(valor=1000)["meta"]
    goals.add_to_goal(m["id"], 500, "2026-11-10")
    usou = goals.use_goal_money(m["id"], 500, conta="Itau")
    tx = run_select("SELECT id FROM transactions WHERE source = 'meta'")[0]["id"]
    antes = _foto()
    assert tools.delete_transaction(tx)["status"] == "ok"
    assert goals.get_goal(m["id"])["meta"]["guardado"] == 500 and _foto() == antes
    assert api.post(f"{G}/restore-purchase", json={"transaction_id": tx}).json()["changed"] is True
    assert goals.get_goal(m["id"])["meta"]["usado"] == 500 and _foto() == antes
    # Apagou, e o dinheiro que voltou já foi embora: refazer a compra deixaria a meta devendo.
    tools.delete_transaction(tx)
    goals.take_from_goal(m["id"], 500)
    r = api.post(f"{G}/restore-purchase", json={"transaction_id": tx})
    assert r.status_code == 409 and "retirada" in r.json()["detail"]
    assert run_select("SELECT deleted FROM transactions WHERE id = %s", (tx,))[0]["deleted"] is True
    assert goals.undo_goal_action(usou["undo_token"])["status"] == "ok"
    assert api.post(f"{G}/restore-purchase", json={"transaction_id": "nada"}).status_code == 404


def test_desfazer_a_criacao_recusa_se_a_meta_ja_pagou_uma_compra():
    r = _cria(valor=1000)
    goals.add_to_goal(r["meta"]["id"], 500)
    usou = goals.use_goal_money(r["meta"]["id"], 500, conta="Itau")
    x = goals.undo_goal_action(r["undo_token"])
    assert x["code"] == "conflict" and "compra de R$ 500,00" in x["message"]
    goals.undo_goal_action(usou["undo_token"])
    assert goals.undo_goal_action(r["undo_token"])["changed"] is True


def test_compra_paga_pela_meta_nao_baixa_o_que_costuma_sobrar():
    _lanca(5000, "2026-11-05")
    _lanca(4000, "2026-11-10", "Despesa")
    m = _cria(valor=3000)["meta"]
    goals.add_to_goal(m["id"], 3000, "2026-10-10")
    antes = goals.list_goals()["sobra"]["valor"]
    goals.use_goal_money(m["id"], 3000, conta="Itau", data="2026-11-20")
    assert goals.list_goals()["sobra"]["valor"] == antes == 1000


def test_rota_do_usei(api):
    m = _cria(valor=1000)["meta"]
    goals.add_to_goal(m["id"], 100)
    assert api.post(f"{G}/{m['id']}/use", json={"valor": 40}).status_code == 400
    r = api.post(f"{G}/{m['id']}/use", json={"valor": 40, "conta": "Itau", "name": "Capacete"})
    assert r.status_code == 201 and r.json()["meta"]["usado"] == 40
    assert [x["tipo"] for x in api.get(f"{G}/{m['id']}").json()["movimentos"]] == ["usar", "separar"]
