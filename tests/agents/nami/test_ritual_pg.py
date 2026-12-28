"""Aviso semanal e "Pagou a luz?" (spec 092, FR-039 e FR-040), em PostgreSQL REAL.

O Firebase é sempre falso: nenhum push sai daqui. Só dados inventados. Sem ``DATABASE_URL`` o módulo é pulado.
"""

import os
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import (  # noqa: E402
    schema, tools, tools_boletos, tools_credit_cards, tools_debts, tools_goals, tools_inbox, tools_loans, tools_personal_loans, tools_plan, tools_ritual as ritual, tools_setup,
)
from notifications import schema as avisos_schema  # noqa: E402
from scheduler import notify_channels as nc  # noqa: E402
from scripts import process_recurring_charges as job  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend import push_actions as tokens  # noqa: E402
from webapp.backend.main import app  # noqa: E402

DOMINGO_19H = datetime(2026, 12, 27, 19, 0, tzinfo=tools._TZ)


@pytest.fixture(scope="module", autouse=True)
def _banco():
    schemas = ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql", "notifications/schema_pg.sql", "webapp/backend/schema_pg.sql"]
    with banco_temporario(f"nami_ritual_pytest_{os.getpid()}", schemas):
        schema.reset_for_tests()
        avisos_schema._READY = False
        yield
    schema.reset_for_tests()
    avisos_schema._READY = False


@pytest.fixture(autouse=True)
def pushes(monkeypatch):
    """Zerar os dados, cadastrar conta, renda e aparelho de mentira, e anotar os pushes em vez de enviar."""
    for t in ("transactions", "nami_inbox", "nami_undo", "nami_notice_log", "subscriptions", "loans", "personal_loans", "nami_boletos",
              "nami_debt_plan_months", "nami_debt_plan", "credit_cards", "accounts",
              "notifications", "notification_prefs", "push_devices"):
        run_dml(f"DELETE FROM {t}")
    run_dml("UPDATE nami_settings SET review_on = TRUE, review_dow = 6, review_time = '19:00', review_changed_at = '2026-01-01', "
            "tracking_since = NULL, setup_done = TRUE")
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'NuConta', 'Nubank', 'corrente', 'ativo')")
    run_dml("INSERT INTO push_devices (id, fcm_token, device_name) VALUES ('a', 'tok', 'Aparelho')")
    tools._invalidate_accounts_cache(); tools._invalidate_cards_cache()
    monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", "{}")
    for env in ("NOTIFY_DEFAULT_CHANNELS", "NOTIFY_INBOX", "HERMES_WEBHOOK_BASE_URL"):
        monkeypatch.delenv(env, raising=False)
    saidas = []

    def falso(tokens_, title, body, data, channel_id, data_only=False):
        saidas.append({"title": title, "body": body, "data": data})
        return len(tokens_), []

    monkeypatch.setattr(nc, "_fcm_multicast", falso)
    return saidas


@pytest.fixture
def hoje(monkeypatch):
    """Trocar o "hoje" da Nami em todos os módulos que o usam."""
    def muda(dia: date):
        for m in (tools, tools_plan, tools_loans, ritual, job, tools_setup):
            if hasattr(m, "_today_date"):
                monkeypatch.setattr(m, "_today_date", lambda: dia)
            if hasattr(m, "_today"):
                monkeypatch.setattr(m, "_today", lambda: dia.isoformat())
    muda(DOMINGO_19H.date())
    return muda


@pytest.fixture
def api():
    return TestClient(app)


def cria(id="luz", nome="Luz", valor=287, vence="2026-12-27", auto=False, kind="conta_fixa"):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, categoria, status, kind, next_billing, next_billing_day, auto_lancar, conta, account_id) "
            "VALUES (%(id)s, %(n)s, %(v)s, 'mensal', 'Moradia', 'ativa', %(k)s, %(d)s, %(dia)s, %(a)s, 'NuConta', 'conta')",
            {"id": id, "n": nome, "v": valor, "k": kind, "d": vence, "dia": int(vence[-2:]), "a": auto})


def renda():
    cria("sal", "Salário", 5000, "2026-12-05", True, "renda")


def emprestimo(vence="2026-12-27"):
    r = tools_loans.register_loan(name="Carro", tipo="veiculo", sistema_amortizacao="PRICE", valor_original=12000, taxa_juros_mensal=0.015,
                                  num_parcelas=24, parcelas_pagas=0, valor_parcela=599.09, primeiro_vencimento=vence, conta="NuConta")
    assert r["status"] == "ok"


class Queda(BaseException):
    """O processo morreu (kill): nenhum `except Exception` pega."""


def falha_no_envio(monkeypatch, numero, queda=False):
    """Fazer só o envio de número `numero` falhar; com `queda`, o aviso sai e o processo cai logo depois."""
    original, vez = nc._fcm_multicast, []

    def fcm(*a, **k):
        vez.append(1)
        if len(vez) != numero:
            return original(*a, **k)
        if queda:
            original(*a, **k)
            raise Queda()
        return 0, []
    monkeypatch.setattr(nc, "_fcm_multicast", fcm)


def cai(*_, **__):
    raise Queda()


def perguntas(pushes):
    # Aviso comum também tem botões (abrir e "Depois", spec 100): pergunta é a que lança dinheiro.
    return [p for p in pushes if "nami_paid" in p["data"].get("actions", "")]


def proximo_vencimento():
    return run_select("SELECT next_billing::text AS n FROM subscriptions WHERE id = 'luz'")[0]["n"]


def pagos():
    return run_select("SELECT id, valor::numeric(12,2)::text AS valor, source, subscription_due::text AS due FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa'")


def toca(api, token, acao="nami_paid"):
    return api.post("/api/push/action", json={"token": token, "action": acao})


# ─── Aviso semanal ───────────────────────────────────────────────────────────

def test_semana_avisa_uma_vez_mesmo_com_dois_agendadores_e_reinicios(hoje, pushes):
    renda(); cria()
    with ThreadPoolExecutor(8) as ex:
        rs = list(ex.map(lambda _: ritual.run_weekly_review(DOMINGO_19H), range(8)))
    assert sorted(rs) == ["enviado"] + ["ja_foi"] * 7
    for minutos in (5, 50, 1430):
        assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=minutos)) in ("ja_foi", "fora_de_hora")
    [p] = pushes
    assert p["body"] == f"1 pra pagar · {ritual._reais(tools_plan.get_month_plan()['livre_semana'])} livre na semana"


def test_semana_sem_nada_fica_em_silencio_e_mudar_a_hora_no_mesmo_dia_vale(hoje, pushes):
    cria("net", "Internet", auto=True)                                 # a Nami lança sozinha: não pede nada do dono
    assert ritual.run_weekly_review(DOMINGO_19H) == "nada"
    cria()
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=5)) == "ja_foi" and pushes == []
    run_dml("UPDATE nami_settings SET review_time = '20:00'")
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(hours=1)) == "enviado"
    run_dml("UPDATE nami_settings SET review_time = '21:00'")          # já recebeu o desta semana: outro hoje seria repetir
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(hours=2)) == "ja_foi" and len(pushes) == 1


@pytest.mark.parametrize("quando,sai", [
    (datetime(2026, 12, 27, 21, 59, tzinfo=timezone.utc), False), (datetime(2026, 12, 27, 22, 0, tzinfo=timezone.utc), True),   # 19h em São Paulo
    (DOMINGO_19H + timedelta(hours=4), False),                         # 23h: ninguém é acordado; sai na manhã seguinte
    (DOMINGO_19H + timedelta(hours=13), True), (DOMINGO_19H + timedelta(hours=25), False)])
def test_agendador_parado_na_hora_nao_perde_o_aviso_nem_incomoda_a_noite(hoje, quando, sai):
    cria()
    assert ritual.run_weekly_review(quando.astimezone(tools._TZ)) == ("enviado" if sai else "fora_de_hora")


@pytest.mark.parametrize("onde,depois", [("canal recusou", "enviado"), ("caiu montando o texto", "enviado"), ("caiu depois de sair", "ja_foi")])
def test_falha_no_aviso_da_semana_nao_perde_nem_repete(hoje, pushes, monkeypatch, onde, depois):
    cria()
    with monkeypatch.context() as m:
        if onde == "caiu montando o texto":
            m.setattr(ritual, "get_month_plan", cai)
        else:
            falha_no_envio(m, 1, queda=onde == "caiu depois de sair")
        with pytest.raises((RuntimeError, Queda)):
            ritual.run_weekly_review(DOMINGO_19H)
    run_dml("UPDATE nami_notice_log SET claimed_at = claimed_at - INTERVAL '1 hour'")
    assert [ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=m)) for m in (5, 40)] == [depois, "ja_foi"]
    assert len(pushes) == 1


def test_mudar_o_aviso_vale_para_o_proximo_horario_e_desfaz_fora_de_ordem(hoje):
    cria()
    a = ritual.set_weekly_review(dow=4, time="08:30")["undo_token"]
    run_dml("UPDATE nami_settings SET review_changed_at = '2026-12-26 12:00-03'")    # mudou no sábado: a sexta já passou
    assert ritual.run_weekly_review(datetime(2026, 12, 26, 12, 5, tzinfo=tools._TZ)) == "fora_de_hora"
    b = ritual.set_weekly_review(on=False)["undo_token"]
    assert ritual.run_weekly_review(datetime(2027, 1, 1, 8, 30, tzinfo=tools._TZ)) == "desligado"
    tools_setup.undo_setup(a)
    assert ritual.get_weekly_review() == {"status": "ok", "on": False, "dow": 6, "time": "19:00"}
    for _ in range(2):
        tools_setup.undo_setup(b)
    assert ritual.get_weekly_review()["on"] is True
    assert ritual.set_weekly_review(dow=9)["code"] == ritual.set_weekly_review(time="25:00")["code"] == "invalid"


# ─── "Pagou a luz?" ──────────────────────────────────────────────────────────

def test_no_maximo_dois_avisos_por_vencimento_mesmo_com_dois_agendadores(hoje, pushes):
    cria(vence="2026-12-10")
    saiu = []
    for n in range(20):
        hoje(date(2026, 12, 10) + timedelta(days=n))
        with ThreadPoolExecutor(3) as ex:
            assert list(ex.map(lambda _: job.main(), range(3))) == [0] * 3
        saiu += [n] * (len(pushes) - len(saiu))
    assert saiu == [0, 2]                                              # no dia e dois dias depois, um aviso só de cada vez
    assert [p["body"] for p in pushes] == ["Pagou a luz? R$ 287,00 · vence hoje", "Pagou a luz? R$ 287,00 · vencimento 10/12"]
    assert [a["id"] for a in tools_plan.get_month_plan()["a_pagar"]] == ["luz"]      # no app ela continua à vista


def test_ainda_nao_encerra_so_aquele_vencimento_mesmo_chegando_dias_depois(hoje, pushes, api, monkeypatch):
    cria(vence="2026-12-10"); hoje(date(2026, 12, 10)); job.main()
    token = pushes[0]["data"]["token"]
    with monkeypatch.context() as m:                                   # o celular ficou sem internet até o token vencer
        m.setattr(tokens, "ACTION_MAX_AGE_SECONDS", -1)
        assert toca(api, token).status_code == 401                     # para gravar dinheiro, não vale mais
        assert [toca(api, token, "nami_not_yet").status_code for _ in range(2)] == [200, 200]
    for dia in (date(2026, 12, 12), date(2027, 1, 10)):
        hoje(dia); job.main()
    assert len(pushes) == 2 and "vence hoje" in pushes[1]["body"] and pagos() == []  # só o mês seguinte perguntou


def test_teto_de_tres_perguntas_vale_para_o_dia_inteiro(hoje, pushes, monkeypatch):
    for i in range(3):
        cria(f"c{i}", f"Conta {i}")
    emprestimo()
    with monkeypatch.context() as m:
        falha_no_envio(m, 3)
        assert job.main() == 1
    for _ in range(3):
        assert job.main() == 0                                         # a que falhou volta; vaga nova não abre
    assert ritual.ja_avisados(["x"]) == set()
    run_dml("INSERT INTO nami_notice_log (key, day, status, attempts) VALUES ('x', '2026-12-27', 'failed', 6)")
    assert ritual.ja_avisados(["x"]) == {"x"}                          # esgotou as tentativas: não ocupa a vaga de outra conta
    assert len(perguntas(pushes)) == 3 and len({p["body"] for p in pushes}) == 4     # a quarta foi uma linha do resumo


@pytest.mark.parametrize("numero", [1, 2, 3, "erro"])
def test_queda_no_meio_nao_repete_quem_saiu_nem_cala_quem_faltava(hoje, pushes, monkeypatch, numero):
    for i in range(3):
        cria(f"c{i}", f"Conta {i}")
    original = job.perguntar_vencimento
    with monkeypatch.context() as m:
        if numero == "erro":                                           # uma pergunta com defeito não impede as outras
            m.setattr(job, "perguntar_vencimento", lambda tipo, id, *a: 1 / 0 if id == "c1" else original(tipo, id, *a))
            assert job.main() == 1
        else:
            falha_no_envio(m, numero, queda=True)
            with pytest.raises(Queda):
                job.main()
    assert [job.main(), job.main()] == [0, 0]
    corpos = [p["body"] for p in perguntas(pushes)]
    assert len(corpos) == len(set(corpos)) == (2 if numero == "erro" else 3)


@pytest.mark.parametrize("onde", ["canal recusou", "caiu antes do resumo", "caiu depois do resumo"])
def test_resumo_volta_uma_vez_e_o_lancamento_automatico_nunca_se_repete(hoje, pushes, monkeypatch, onde):
    cria("net", "Internet", 100, "2026-12-30"); cria("fixa", "Aluguel", 1500, "2026-12-27", auto=True)
    with monkeypatch.context() as m:
        if onde == "caiu antes do resumo":
            m.setattr(job, "_resumir", cai)
        else:
            falha_no_envio(m, 1, queda=onde == "caiu depois do resumo")
        if onde == "canal recusou":
            assert job.main() == 1
        else:
            with pytest.raises(Queda):
                job.main()
    assert [job.main() for _ in range(3)] == [0] * 3
    [p] = pushes
    assert "Internet" in p["body"] and "Aluguel" in p["body"] and len(pagos()) == 1


def test_lancamento_automatico_e_paguei_no_app_ao_mesmo_tempo_lancam_uma_vez(hoje, monkeypatch):
    """A pessoa paga no app depois de o job ler as contas e antes de ele lançar."""
    cria("fixa", "Aluguel", 1500, "2026-12-27", auto=True)
    original = job.vencimento_a_lancar

    def paga_no_meio(sub, dia):
        vence = original(sub, dia)
        tools.mark_subscription_paid("fixa", 1500)
        return vence
    monkeypatch.setattr(job, "vencimento_a_lancar", paga_no_meio)
    job.main()
    assert len(pagos()) == 1


def test_vencimento_anterior_ao_recomeco_nao_e_cobrado_nem_lancado(hoje, pushes, monkeypatch):
    cria(vence="2026-12-26"); cria("fixa", "Aluguel", 1500, "2026-12-26", auto=True); emprestimo("2026-12-26")
    # No mesmo dia, na virada do mês e no dia 1: o plano trata esses recomeços de outro jeito, mas a regra é uma só.
    for recomeco, dia in ((date(2026, 12, 27), date(2026, 12, 27)), (date(2026, 12, 28), date(2026, 12, 28)),
                          (date(2026, 12, 31), date(2027, 1, 1)), (date(2027, 1, 1), date(2027, 1, 1))):
        run_dml("UPDATE loans SET primeiro_vencimento = %(v)s", {"v": min(recomeco - timedelta(days=1), date(2026, 12, 30))})
        run_dml("UPDATE nami_settings SET tracking_since = %(d)s", {"d": recomeco})
        hoje(dia)
        assert job.main() == 0 and pushes == [] and pagos() == [], recomeco
        plano = tools_plan.get_month_plan()
        assert ritual.texto_da_semana(plano, dia, set()) is None, recomeco
        assert [x for x in plano["a_pagar"] if x["due"] < recomeco.isoformat()] == [], recomeco   # o Início também não cobra
    # O banco debita atrasado a parcela que venceu antes do recomeço: ela pesa inteira, e a do outro empréstimo segue reservada.
    run_dml("DELETE FROM loans"); run_dml("DELETE FROM subscriptions")
    run_dml("UPDATE nami_settings SET tracking_since = '2026-12-12'")
    hoje(date(2026, 12, 13))
    monkeypatch.setattr(tools_inbox, "_agora", lambda: datetime(2026, 12, 13, 12, tzinfo=tools._TZ))
    for nome, valor, vence in (("Carro", 500, "2026-12-10"), ("Moto", 400, "2026-12-20")):
        r = tools_loans.register_loan(name=nome, tipo="veiculo", sistema_amortizacao="PRICE", valor_original=valor * 12, taxa_juros_mensal=0.01,
                                      num_parcelas=12, parcelas_pagas=0, valor_parcela=valor, primeiro_vencimento=vence, conta="NuConta")
        assert r["status"] == "ok", r
    antes = tools_plan.get_month_plan()["livre"]
    tools_inbox.receive_notification("com.nu.production", "Pix enviado", "Você enviou um Pix de R$ 500,00 para Carro Financeira", "2026-12-13T10:00:00-03:00")
    [item] = tools_inbox.list_inbox()["items"]
    assert item["maybe_loan"]["name"] == "Carro", item
    assert tools_plan.get_month_plan()["livre"] == pytest.approx(antes - 500)


def _mundo_do_recomeco(monkeypatch, r: random.Random):
    """Uma renda, duas contas, um empréstimo e uma pessoa com parcelas esquecidas, um cartão no plano e um boleto"""
    run_dml("INSERT INTO nami_debt_plan (id) VALUES (1)")

    def hoje(dia: date) -> None:
        for m in (tools, tools_plan, tools_loans, ritual, tools_setup, tools_debts, tools_personal_loans, tools_credit_cards, tools_goals):
            if hasattr(m, "_today_date"):
                monkeypatch.setattr(m, "_today_date", lambda: dia)
            if hasattr(m, "_today"):
                monkeypatch.setattr(m, "_today", dia.isoformat)

    hoje(date(2026, 12, 1))
    dia = lambda: r.randint(1, 28)
    for id, kind, valor in (("sal", "renda", 9000), ("luz", "conta_fixa", 300), ("aluguel", "conta_fixa", 1500)):
        d = dia()
        run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, next_billing_day, conta, account_id, categoria, kind, status) "
                "VALUES (%(i)s, %(i)s, %(v)s, 'mensal', %(n)s, %(d)s, 'NuConta', 'conta', 'Moradia', %(k)s, 'ativa')",
                {"i": id, "v": valor, "n": date(2026, 12, d), "d": d, "k": kind})
    # Duas parcelas do carro venceram e ficaram para trás; a de dezembro pode ter vencido ou não.
    carro = tools_loans.register_loan(name="Carro", tipo="veiculo", sistema_amortizacao="PRICE", valor_original=12000, taxa_juros_mensal=0.01,
                                      num_parcelas=24, parcelas_pagas=8, valor_parcela=500, primeiro_vencimento=f"2026-02-{dia():02d}", conta="NuConta")
    assert carro["status"] == "ok", carro
    # SAC: cada parcela tem um valor, e a cobrada depois do recomeço não é a primeira em aberto.
    moto = tools_loans.register_loan(name="Moto", tipo="veiculo", sistema_amortizacao="SAC", valor_original=12000, taxa_juros_mensal=0.01,
                                     num_parcelas=12, parcelas_pagas=0, valor_parcela=1120, primeiro_vencimento=f"2026-10-{dia():02d}", conta="NuConta")
    assert moto["status"] == "ok", moto
    ana = tools_personal_loans.create_personal_loan(direction="borrowed", person_name="Ana", total_amount=2000, installments=10, next_due_day=dia())
    assert ana["status"] == "ok", ana
    roxo = tools_credit_cards.register_credit_card(name="Roxo", account_name="NuConta", limite=9000, taxa_juros_mensal=0.03, closing_day=6, due_day=13,
                                                   current_debt=0)["id"]
    assert tools.create_transaction("Antiga", 6000, "Despesa", "Lazer", conta="Roxo", card_id=roxo, data="2026-08-10")["status"] == "ok"
    hoje(date(2026, 12, 2))
    assert tools_debts.save_debt_plan(ritmo="equilibrado", gasto_dia_a_dia=1000)["status"] == "ok"
    run_dml("INSERT INTO nami_boletos (id, chave, email_ref, cobrador, valor, vencimento, saude) VALUES ('b', 'b', 'b', 'Escola', 90, %(v)s, 'nao')",
            {"v": (boleto := date(2026, 12, dia()))})
    return hoje, carro["id"], boleto


def _pagar_item(a: dict, caminho: str) -> dict:
    """Pagar um item de "A pagar" pelo aviso ou pelo app, com o vencimento que a tela mostrou"""
    if a["kind"] in ("conta", "assinatura") and caminho == "app":
        return tools.mark_subscription_paid(a["id"], a["valor"], vencimento=a["due"])
    if a["kind"] in ("conta", "assinatura", "emprestimo") and caminho == "aviso":
        tipo = "emprestimo" if a["kind"] == "emprestimo" else "conta"
        return ritual.pay_due(f"{tipo}|{a['id']}|{a['due']}|{round(a['valor'] * 100)}")
    if a["kind"] == "fatura":
        return tools_debts.pay_debt_plan_part("cartao", a["id"], a["valor"])
    if a["kind"] == "emprestimo":   # pela tela Empréstimos: o valor sai da lista ou fica por conta do servidor
        [e] = [x for x in tools_loans.list_loans()["loans"] if x["id"] == a["id"]]
        if e["proximo_vencimento"] == a["due"]:
            assert e["proxima_parcela"] == a["valor"], (e, a)
            return tools_loans.register_loan_payment(a["id"])
    return tools_debts.pay_debt_plan_part(a["kind"], a["id"], a["valor"], vencimento=a["due"])


def _desfazer_item(a: dict, r: dict) -> None:
    if "undo_id" in r:
        assert ritual.undo_due(r["undo_id"])["status"] == "ok"
    elif a["kind"] in ("conta", "assinatura"):
        assert tools.undo_subscription_payment(a["id"], r["transaction_id"])["status"] == "ok"
    else:
        assert tools_debts.undo_debt_action(r["undo_token"])["status"] == "ok"


@pytest.mark.parametrize("semente", range(int(os.environ.get("NAMI_SORTEIOS", "12"))))
def test_sorteio_do_recomeco_nada_antigo_e_cobrado_e_pagar_nao_muda_o_livre(monkeypatch, semente):
    """Recomeçar num dia qualquer, virar dois meses, pagar pelos dois caminhos e desfazer"""
    r = random.Random(semente)
    hoje, carro, boleto = _mundo_do_recomeco(monkeypatch, r)
    recomeco = date(2026, 12, r.randint(3, 31))
    hoje(recomeco)
    devido = lambda: tools_debts.get_debts_overview()["total_devido"]
    antes_de_recomecar = devido()
    tools_setup.restart_tracking()
    assert devido() == antes_de_recomecar   # a dívida continua inteira
    dias = sorted({recomeco, *(recomeco + timedelta(days=r.randint(1, 62)) for _ in range(5))})
    pagos_ate_aqui = 0
    for dia in dias:
        hoje(dia)
        plano = tools_plan.get_month_plan()
        assert all(a["due"] >= recomeco.isoformat() for a in plano["a_pagar"]), (recomeco, dia, plano["a_pagar"])
        # O boleto novo aparece e o antigo não: conferir só a ausência deixaria passar uma lista sempre vazia.
        assert [b["id"] for b in tools_boletos.list_boletos()["items"]] == (["b"] if boleto >= recomeco else []), (recomeco, boleto)
        visao = tools_debts.get_debts_overview()
        if dia.month == 12:   # tudo que está atrasado venceu antes: ninguém é chamado de atrasado
            assert all(d["proximo_vencimento"] and d["proximo_vencimento"] >= recomeco.isoformat() for d in visao["dividas"] if d["atrasada"] and d["tipo"] != "cartao")
        for a in r.sample(plano["a_pagar"], min(len(plano["a_pagar"]), 3)):
            livre = tools_plan.get_month_plan()["livre"]
            primeiro, segundo = r.sample(["app", "aviso"], 2)
            pago = _pagar_item(a, primeiro)
            assert pago["status"] == "ok" and not pago.get("already"), (a, pago)
            depois = tools_plan.get_month_plan()
            chave = lambda x: (x["kind"], x["id"], x["due"])
            assert depois["livre"] == pytest.approx(livre, abs=0.01), (recomeco, dia, a)
            assert chave(a) not in map(chave, depois["a_pagar"]), (recomeco, dia, a)
            if a["kind"] != "fatura":   # aba velha, ou o outro caminho: não lança de novo
                quantos = run_select("SELECT count(*) AS n FROM transactions WHERE NOT deleted")
                de_novo = _pagar_item(a, segundo)
                assert (de_novo["already"], de_novo["message"]) == (True, "Já estava pago")
                assert run_select("SELECT count(*) AS n FROM transactions WHERE NOT deleted") == quantos
                assert tools_plan.get_month_plan()["livre"] == depois["livre"]
            if r.random() < 0.4:
                _desfazer_item(a, pago)
                volta = tools_plan.get_month_plan()
                assert volta["livre"] == pytest.approx(livre, abs=0.01) and chave(a) in map(chave, volta["a_pagar"])
            else:
                pagos_ate_aqui += 1
        # Pagar de propósito a parcela antiga do carro: sai do livre uma vez, e a do mês continua como estava.
        antiga = next((d["parcela_antiga"] for d in tools_debts.get_debts_overview()["dividas"] if d["id"] == carro), None)
        if antiga and r.random() < 0.4:
            assert antiga["vencimento"] < recomeco.isoformat()
            antes = tools_plan.get_month_plan()
            for vezes in range(2):
                p = tools_debts.pay_debt_plan_part("emprestimo", carro, 500, vencimento=antiga["vencimento"])
                assert p["status"] == "ok" and bool(p.get("already")) == bool(vezes)
            depois = tools_plan.get_month_plan()
            assert depois["livre"] == pytest.approx(antes["livre"] - 500, abs=0.01) and depois["a_pagar"] == antes["a_pagar"]
    assert pagos_ate_aqui or len(dias) < 6


def test_valor_do_mes_vale_na_pergunta_no_automatico_e_no_paguei(hoje, pushes, api, monkeypatch):
    cria(); cria("fixa", "Aluguel", 1500, "2026-12-27", auto=True)
    monkeypatch.setattr(job, "valores_do_mes", lambda dia: {"luz": 301.45, "fixa": 1620.0} if dia.month == 12 else {})
    assert job.main() == 0
    [p] = perguntas(pushes)
    assert "R$ 301,45" in p["body"] and [t["valor"] for t in pagos()] == ["1620.00"]
    run_dml("UPDATE subscriptions SET valor = 310.10 WHERE id = 'luz'")               # mudou depois do aviso: vale "A pagar" agora
    toca(api, p["data"]["token"])
    assert sorted(t["valor"] for t in pagos()) == ["1620.00", "310.10"]


def test_paguei_lanca_uma_vez_com_toques_juntos_e_desfaz(hoje, pushes, api):
    cria(); job.main()
    token = pushes[0]["data"]["token"]
    with ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: toca(api, token), range(6)))
    [tx] = pagos()
    assert {r.status_code for r in rs} == {200} and (tx["valor"], tx["due"]) == ("287.00", "2026-12-27")
    assert {r.json()["link"] for r in rs} == {f"makima://nami/corrigir/{tx['id']}"} and proximo_vencimento() == "2027-01-27"
    for _ in range(2):
        assert toca(api, rs[0].json()["undo_token"], "nami_undo").status_code == 200
        assert pagos() == [] and proximo_vencimento() == "2026-12-27"


def test_ja_pago_pelo_app_nao_lanca_outro_nem_paga_o_mes_seguinte(hoje, pushes, api):
    cria(); job.main()
    tools.mark_subscription_paid("luz", 300)
    for dia in (date(2026, 12, 27), date(2026, 12, 28)):               # no dia, e no aviso de ontem tocado depois da virada
        hoje(dia)
        r = toca(api, pushes[0]["data"]["token"]).json()
        assert (r["message"], r["undo"]) == ("Já estava pago", False) and [p["valor"] for p in pagos()] == ["300.00"]


def test_paguei_depois_da_virada_do_mes_quita_o_mes_perguntado(hoje, pushes, api):
    cria(vence="2026-12-31"); hoje(date(2026, 12, 31)); job.main()
    hoje(date(2027, 1, 1))
    assert toca(api, pushes[0]["data"]["token"]).status_code == 200
    assert [(p["valor"], p["due"]) for p in pagos()] == [("287.00", "2026-12-31")]


def test_parcela_de_emprestimo_lanca_uma_vez_desfaz_e_nunca_mostra_erro_interno(hoje, pushes, api):
    emprestimo(); job.main()
    token = pushes[0]["data"]["token"]
    parcelas = lambda: run_select("SELECT parcelas_pagas AS n FROM loans")[0]["n"]
    with ThreadPoolExecutor(4) as ex:
        rs = [r.json() for r in ex.map(lambda _: toca(api, token), range(4))]
    assert len(pagos()) == 1 and parcelas() == 1
    assert toca(api, rs[0]["undo_token"], "nami_undo").status_code == 200 and pagos() == [] and parcelas() == 0
    for mudou, resposta in (("conta = 'Conta que sumiu'", "Não consegui lançar. Confira no app."),
                            ("desconto_folha = TRUE", "Essa parcela agora sai direto do salário. Não precisa lançar.")):
        run_dml(f"UPDATE loans SET account_id = NULL, {mudou}")
        r = toca(api, token)
        assert (r.status_code, r.json()["detail"]) == (409, resposta) and pagos() == []


def test_token_vencido_trocado_ou_de_outra_acao_nao_grava(hoje, pushes, api, monkeypatch):
    cria(); job.main()
    token = pushes[0]["data"]["token"]
    outro = tokens.sign_action_token("luz", "nami_inbox")
    assert toca(api, token[:-3] + "abc").status_code == toca(api, token[:-3] + "abc", "nami_not_yet").status_code == 401     # mexido
    assert toca(api, token, "nami_accept").status_code == toca(api, outro, "nami_paid").status_code == 403                  # de outra ação
    assert toca(api, tokens.sign_action_token("x", "nami_due")).status_code in (400, 404, 409)
    tipo, id = tokens.read_action_token(tokens._serializer.dumps({"task_id": 7}))                                           # token antigo vale
    assert (tipo, str(id)) == ("task", "7")
    monkeypatch.setattr(tokens, "ACTION_MAX_AGE_SECONDS", -1)
    assert toca(api, token).status_code == 401 and pagos() == []
