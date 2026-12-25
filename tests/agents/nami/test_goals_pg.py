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
    run_dml("UPDATE nami_debt_plan SET ativo = FALSE, extra_mensal = 0, gasto_dia_a_dia = NULL, folga_mensal = NULL, cartoes_congelados = '{}'::jsonb")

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

def test_separar_o_sugerido_nao_muda_o_livre_e_alem_dele_baixa_os_dois_igual():
    _lanca(4600, "2026-12-01")
    meta = _cria(data_alvo="2027-07-01")["meta"]
    sugerido = meta["sugestao_semana"]
    antes = _livres()
    assert sugerido == meta["por_semana"] > 0 and _perto(antes[0], 4600 - sugerido) and _perto(antes[1], 1400 - sugerido)
    r = goals.add_to_goal(meta["id"], sugerido)
    assert _livres() == antes == (r["livre_mes"], r["livre_semana"]) and r["meta"]["sugestao_semana"] == 0
    goals.add_to_goal(meta["id"], 100)
    depois = _livres()
    assert _perto(antes[0] - depois[0], 100) and _perto(antes[1] - depois[1], 100)
    # Separar não é gasto e não cria lançamento.
    assert plan.get_month_plan("")["gasto"] == 0 and run_select("SELECT COUNT(*) AS n FROM transactions")[0]["n"] == 1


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


@pytest.mark.parametrize("semente", [92, 7])
def test_sorteio_o_que_e_sempre_verdade_e_desfazer_tudo_embaralhado(hoje, semente):
    r, dia = random.Random(semente), date(2026, 12, 9)
    _lanca(6000, "2026-12-01")
    _lanca(6000, "2027-01-01")
    inicial, recibos, feitas = _foto(), [], dict.fromkeys(("sugerido", "par", "usar", "devolver"), 0)
    # Um baralho em vez de dados: a ordem muda, mas toda regra aparece várias vezes.
    vezes = {"criar": 3, "separar": 5, "sugerido": 7, "par": 7, "usar": 6, "devolver": 5, "gastar": 3, "editar": 3, "arquivar": 2, "dia": 7}
    baralho = [a for a, n in vezes.items() for _ in range(n)]
    r.shuffle(baralho)
    for passo, acao in enumerate(baralho):
        p = _confere_sempre((semente, passo))
        ativas = goals.list_goals()["metas"]
        res = None
        # Tirar pede meta com dinheiro, e "sugerido" pede meta com sugestão; sem nenhuma, serve qualquer uma.
        servem = [m for m in ativas if (m["sugestao_semana"] if acao == "sugerido" else m["guardado"]) > 0]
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
            m, foto = r.choice(servem or ativas), _foto()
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

def test_data_da_meta_passada_nao_reserva_e_data_nova_esquece_o_valor_por_semana(hoje):
    _lanca(4600, "2026-12-01")
    meta = _cria(valor=900, valor_semanal=100)["meta"]
    r = goals.update_goal(meta["id"], data_alvo="2026-12-12")
    assert r["meta"]["valor_semanal"] is None
    hoje(2026, 12, 14)
    v = goals.get_goal(meta["id"])["meta"]
    assert (v["situacao"], v["sugestao_semana"], v["saidas"]) == ("escolher_data", 0, None) and _livres()[0] == 4600.0
    assert goals.update_goal(meta["id"], data_alvo="sem_data")["meta"]["valor_semanal"] is None
    goals.undo_goal_action(r["undo_token"])
    assert goals.get_goal(meta["id"])["meta"]["valor_semanal"] == 100


def test_sobra_sem_historico_e_com_historico_nao_promete_duas_vezes(hoje):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) VALUES "
            "('r', 'Salário', 5000, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Receita', 'renda', 'ativa'), "
            "('l', 'Luz', 300, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')")
    # Sem escolha do dono, a folga é 10% da renda: a mesma que o plano de dívidas já guarda.
    assert goals.list_goals()["sobra"] == {"valor": 4200.0, "origem": "cadastro", "meses": 0, "por_semana": 969.23}
    run_dml("UPDATE nami_debt_plan SET folga_mensal = 0")
    assert goals.list_goals()["sobra"]["valor"] == 4700.0
    for mes, gasto in (("2026-10", 4000), ("2026-11", 4400)):
        _lanca(5000, f"{mes}-05")
        _lanca(gasto, f"{mes}-10", "Despesa")
    sobra = goals.list_goals()["sobra"]
    assert (sobra["valor"], sobra["origem"], sobra["meses"]) == (800.0, "historico", 2)
    # Compra paga com dinheiro de meta não é o gasto de todo mês: a sobra não cai.
    _cria(name="Moto", valor=3000)
    goals.add_to_goal("moto", 3000, "2026-09-10")
    goals.use_goal_money("moto", conta="Itau", data="2026-11-20")
    assert goals.list_goals()["sobra"]["valor"] == 800.0
    # Dívida com parcela combinada sai da sobra; a segunda meta enxerga só o que a primeira deixou.
    run_dml("INSERT INTO personal_loans (id, direction, person_name, total_amount, installments, next_due_day, monthly_amount) "
            "VALUES ('p1', 'borrowed', 'Ana', 1000, 5, 20, 200)")
    assert goals.list_goals()["sobra"]["valor"] == 600.0
    _cria(name="A", valor=5000, valor_semanal=100)
    b = _cria(name="B", valor=5000, valor_semanal=100)["meta"]
    assert b["cabe"] is False and _perto(b["cabe_por_semana"], (600 - 433.33) * 12 / 52)


@pytest.mark.parametrize("com_historico", [False, True])
def test_o_plano_de_dividas_e_as_metas_dividem_a_mesma_conta(hoje, com_historico):
    """Folga, gasto do dia a dia e gasto protegido apertam os dois juntos, e a soma nunca passa do que cabe"""
    from agents.nami import tools_debts as debts, tools_instructions as regras

    hoje(2026, 12, 14)
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) VALUES "
            "('r', 'Salário', 6000, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Receita', 'renda', 'ativa')")
    if com_historico:
        for mes in ("2026-10", "2026-11"):
            _lanca(6000, f"{mes}-05")
            _lanca(1000, f"{mes}-10", "Despesa")
    run_dml("INSERT INTO personal_loans (id, direction, person_name, total_amount, installments, next_due_day, monthly_amount) "
            "VALUES ('p1', 'borrowed', 'Ana', 90000, 450, 20, 200)")
    assert debts.save_debt_plan(ritmo="equilibrado", gasto_dia_a_dia=1000, folga_mensal=300)["status"] == "ok"

    def os_dois() -> tuple[float, float]:
        plano = run_select("SELECT extra_mensal FROM nami_debt_plan")[0]
        return float(plano["extra_mensal"]), goals.list_goals()["sobra"]["valor"]

    livre_de_regras = 6000 - 200 - 1000 - 300
    extra, sobra = os_dois()
    assert extra + sobra == pytest.approx(livre_de_regras) and sobra > 0
    recibos, aperto = [], 0
    for regra, mudanca in ((("gasto_protegido", "Academia", 1500), 500), (("folga", "", 700), 400), (("gasto_dia_a_dia", "", 1600), 100)):
        recibos.append(regras.save_instruction(*regra)["undo_token"])
        aperto += mudanca
        novo = os_dois()
        assert novo[0] < extra and novo[1] < sobra, regra   # antes a sobra das metas SUBIA
        assert sum(novo) == pytest.approx(livre_de_regras - aperto), regra
        extra, sobra = novo
    for token in recibos:
        regras.undo_instruction(token)
    assert sum(os_dois()) == pytest.approx(livre_de_regras)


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
    # Apagar o cadastro não é pagar.
    run_dml("INSERT INTO personal_loans (id, direction, person_name, total_amount) VALUES ('p2', 'borrowed', 'Bia', 100)")
    b = _cria(name="", valor=0, tipo="divida", divida="p2")["meta"]
    ploans.delete_personal_loan("p2")
    v = goals.get_goal(b["id"])["meta"]
    assert (v["situacao"], v["comemorar"]) == ("sem_divida", False)


def test_meta_de_cartao_ignora_compra_nova_e_encerrar_nao_e_pagar():
    def compra(card_id: str, nome: str, valor: float, dia: str):
        run_dml("INSERT INTO transactions (id, name, valor, data, categoria, conta, card_id, tipo, deleted) "
                "VALUES (gen_random_uuid()::text, %s, %s, %s, 'Lazer', 'x', %s, 'Despesa', FALSE)", (nome, valor, dia, card_id))

    metas = {}
    for nome in ("Nubank", "Inter"):
        c = cc.register_credit_card(name=nome, account_name="Itau", limite=5000, taxa_juros_mensal=0.14, closing_day=6, due_day=13, current_debt=0)["id"]
        compra(c, "velha", 1000, "2026-10-20")
        metas[c] = _cria(name="", valor=0, tipo="divida", divida=nome)["meta"]["id"]
    nubank, inter = metas
    compra(nubank, "nova", 300, "2026-12-09")
    assert goals.get_goal(metas[nubank])["meta"]["falta"] == 1000
    assert cc.register_card_payment(nubank, 400)["status"] == "ok"
    assert goals.get_goal(metas[nubank])["meta"]["guardado"] == 400
    # Fatura que o banco parcelou continua sendo dívida, também com o cartão encerrado.
    assert debts.create_invoice_installment_plan(inter, "2026-11", 10, 110)["status"] == "ok"
    for c, deve in ((nubank, 600), (inter, 1100)):
        assert cc.delete_credit_card(c)["status"] == "ok"
        v = goals.get_goal(metas[c])["meta"]
        assert (v["situacao"], v["comemorar"], v["falta"]) == ("sem_divida", False, deve)
    assert debts.get_debts_overview()["dividas"] == []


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


def test_nome_parecido_com_duas_metas_pergunta_e_nao_grava(api):
    _cria(name="Viagem"), _cria(name="Viagem de julho")
    r = goals.add_to_goal("pra viagem", 200)
    assert r["status"] == "needs_choice" and len(r["options"]) == 2
    # Na rota, 201 faria o cliente achar que gravou.
    r = api.post(f"{G}/viagem/entries", json={"valor": 10})
    assert r.status_code == 409 and len(r.json()["options"]) == 2
    assert run_select("SELECT COUNT(*) AS n FROM nami_goal_entries")[0]["n"] == 0
    assert goals.add_to_goal("julho", 200)["meta"]["guardado"] == 200 and goals.add_to_goal("carro", 200)["code"] == "not_found"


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
             ("/simulate", {"divida": "x", "pagamentos": [1, -2]}), ("/undo", {"undo_token": "\u0000"}), ("/nada/entries", {"valor": 5}),
             ("", {"name": "x", "tipo": "comprar", "valor": 10, "parcelas": 3}), (f"/{mid}/use", {"valor": 5}), ("/restore-purchase", {"transaction_id": "x"})]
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


def test_dinheiro_que_sai_da_meta_nao_infla_a_semana_nem_mexe_nas_outras():
    """O caso que o Neon reproduziu, com dinheiro de outro mês; o sorteio cobre as demais combinações."""
    _lanca(4600, "2026-12-01")
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) VALUES "
            "('l', 'Luz', 300, 'mensal', '2026-12-20', 20, 'Itau', 'acc1', 'Moradia', 'conta_fixa', 'ativa')")
    grande = _cria(name="Moto", valor=6000)["meta"]
    _cria(name="Outra", valor=5000, valor_semanal=200)
    goals.add_to_goal(grande["id"], 1460, "2026-11-10")
    antes = _foto()
    goals.take_from_goal(grande["id"], 1000)
    _gasta(1000, "2026-12-09")
    assert _foto() == antes and antes[2][0][1] == 200
    # Sem gasto, volta tudo para o mês e só a fração de 7 em 23 dias para a semana. A conta de luz não encolhe.
    goals.take_from_goal(grande["id"], 460)
    depois = _foto()
    assert _perto(depois[0] - antes[0], 460) and _perto(depois[1] - antes[1], 140) and depois[1] <= depois[0]
    assert plan.get_month_plan("")["barra"]["a_sair"] == 300.0


def test_desfazer_que_deixaria_a_meta_devendo_recusa_e_guarda_o_recibo(api):
    _lanca(4600, "2026-12-01")
    criou = _cria(valor=1000)
    m = criou["meta"]
    entrou = goals.add_to_goal(m["id"], 200)["undo_token"]
    usou = goals.use_goal_money(m["id"], 200, conta="Itau")["undo_token"]
    antes = _foto()
    for token in (entrou, criou["undo_token"]):
        r = api.post(f"{G}/undo", json={"undo_token": token})
        assert r.status_code == 409 and "antes a compra de R$ 200,00" in r.json()["detail"]
    assert goals.get_goal(m["id"])["meta"]["guardado"] == 0 and _foto() == antes
    assert [goals.undo_goal_action(t)["changed"] for t in (usou, entrou, criou["undo_token"])] == [True] * 3


def test_semana_resolvida_vem_do_que_esta_vivo():
    _lanca(4600, "2026-12-01")
    m = _cria(valor=6000, valor_semanal=200)["meta"]
    primeiro = goals.add_to_goal(m["id"], 100)["undo_token"]
    assert goals.add_to_goal(m["id"], 100)["meta"]["sugestao_semana"] == 0
    goals.undo_goal_action(primeiro)
    assert goals.get_goal(m["id"])["meta"]["sugestao_semana"] == 100 and _livres()[0] == 4400.0


# ─── "Usei o dinheiro da meta" ───────────────────────────────────────────────

def test_usei_grava_gasto_e_retirada_juntos_ou_nada():
    _lanca(4600, "2026-12-01")
    c = cc.register_credit_card(name="Nubank", account_name="Itau", limite=5000, taxa_juros_mensal=0.1, closing_day=6, due_day=13, current_debt=0)["id"]
    m = _cria(name="Notebook", valor=1000, valor_semanal=200)["meta"]
    goals.add_to_goal(m["id"], 1000, "2026-11-10")
    antes = _foto()
    for ruim in ({"valor": 100}, {"valor": 1400, "conta": "Itau"}, {"valor": 100, "conta": "Banco que não existe"}, {"valor": 100, "card_id": "x"},
                 {"valor": 100, "conta": "Itau", "categoria": "Nada disso"}):
        assert goals.use_goal_money(m["id"], **ruim)["code"] == "invalid", ruim
    r = goals.use_goal_money("notebook", 700, conta="Itau", request_id="u1")
    assert goals.use_goal_money("notebook", 700, conta="Itau", request_id="u1")["undo_token"] == r["undo_token"]
    v = r["meta"]
    # O que virou compra conta como caminho andado: a meta não pede esse dinheiro de novo.
    assert (v["guardado"], v["usado"], v["falta"], v["pct"], v["por_semana"]) == (300, 700, 0, 100, 0) and _foto() == antes
    goals.use_goal_money("notebook", card_id=c, encerrar=True)
    gastos = run_select("SELECT valor::float AS valor, account_id, card_id FROM transactions WHERE tipo = 'Despesa' AND NOT deleted ORDER BY valor")
    assert gastos == [{"valor": 300.0, "account_id": None, "card_id": c}, {"valor": 700.0, "account_id": "acc1", "card_id": None}] and _foto() == antes
    goals.undo_goal_action(r["undo_token"])
    v = goals.get_goal(m["id"])["meta"]
    assert (v["guardado"], v["usado"]) == (700, 300) and _foto() == antes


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
    assert r.status_code == 409 and "não está mais na meta" in r.json()["detail"]
    assert run_select("SELECT deleted FROM transactions WHERE id = %s", (tx,))[0]["deleted"] is True
    assert goals.undo_goal_action(usou["undo_token"])["status"] == "ok"
    assert api.post(f"{G}/restore-purchase", json={"transaction_id": "nada"}).status_code == 404
    # Meta desfeita: a compra não volta sozinha, senão pesaria inteira no livre.
    n = _cria(name="Outra", valor=300)
    goals.add_to_goal(n["meta"]["id"], 300, "2026-11-10")
    goals.use_goal_money(n["meta"]["id"], 300, conta="Itau")
    tx = run_select("SELECT id FROM transactions WHERE source = 'meta' AND NOT deleted")[0]["id"]
    tools.delete_transaction(tx)
    assert goals.undo_goal_action(n["undo_token"])["status"] == "ok"
    livres = _livres()
    assert api.post(f"{G}/restore-purchase", json={"transaction_id": tx}).status_code == 409 and _livres() == livres


