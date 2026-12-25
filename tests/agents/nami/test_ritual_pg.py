"""Aviso semanal e "Pagou a luz?" (spec 092, FR-039 e FR-040), em PostgreSQL REAL.

O Firebase é sempre falso: nenhum push sai daqui. Só dados inventados. Sem ``DATABASE_URL`` o módulo é pulado.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import schema, tools, tools_loans, tools_plan, tools_ritual as ritual, tools_setup  # noqa: E402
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
    for t in ("transactions", "nami_inbox", "nami_undo", "nami_notice_log", "subscriptions", "loans", "accounts",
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


def pagos():
    return run_select("SELECT id, valor::numeric(12,2)::text AS valor, source, subscription_due::text AS due FROM transactions WHERE deleted = FALSE AND tipo = 'Despesa'")


def toca(api, token, acao="nami_paid"):
    return api.post("/api/push/action", json={"token": token, "action": acao})


# ─── Aviso semanal ───────────────────────────────────────────────────────────

def test_semana_com_conta_vencendo_avisa_uma_vez_com_os_numeros_do_inicio(hoje, pushes):
    renda(); cria()
    plano = tools_plan.get_month_plan()
    assert ritual.run_weekly_review(DOMINGO_19H) == "enviado"
    assert pushes[0]["title"] == "Nami · Sua semana"
    assert pushes[0]["body"] == f"1 pra pagar · {ritual._reais(plano['livre_semana'])} livre na semana"
    for minutos in (0, 5, 50, 600, 1430):       # reiniciar o agendador, ou rodar de novo, não repete
        assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=minutos)) in ("ja_foi", "fora_de_hora")
    assert len(pushes) == 1 and len(run_select("SELECT 1 FROM notifications")) == 1


def test_nada_a_conferir_nem_vencendo_fica_em_silencio(hoje, pushes):
    renda(); cria(auto=True)                    # conta que a Nami lança sozinha não pede nada do dono
    assert ritual.run_weekly_review(DOMINGO_19H) == "nada"
    cria("gas", "Gás")                          # apareceu depois: não chama a pessoa fora da hora combinada
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=5)) == "ja_foi" and pushes == []


def test_dois_agendadores_ao_mesmo_tempo_mandam_um_aviso(hoje, pushes):
    cria()
    with ThreadPoolExecutor(8) as ex:
        rs = list(ex.map(lambda _: ritual.run_weekly_review(DOMINGO_19H), range(8)))
    assert sorted(rs) == ["enviado"] + ["ja_foi"] * 7 and len(pushes) == 1


@pytest.mark.parametrize("quando,sai", [
    (DOMINGO_19H - timedelta(minutes=1), False), (DOMINGO_19H + timedelta(minutes=59), True),
    (DOMINGO_19H + timedelta(hours=4), False),   # 23h: ninguém é acordado; sai na manhã seguinte
    (DOMINGO_19H + timedelta(hours=13), True), (DOMINGO_19H + timedelta(hours=25), False)])
def test_agendador_parado_na_hora_nao_perde_o_aviso_nem_incomoda_a_noite(hoje, quando, sai):
    cria()
    assert ritual.run_weekly_review(quando) == ("enviado" if sai else "fora_de_hora")


def test_horario_e_o_de_sao_paulo_mesmo_com_o_relogio_em_utc(hoje):
    cria()
    from datetime import timezone
    utc = datetime(2026, 12, 27, 21, 59, tzinfo=timezone.utc)       # 18h59 em São Paulo
    assert ritual.run_weekly_review(utc.astimezone(tools._TZ)) == "fora_de_hora"
    assert ritual.run_weekly_review((utc + timedelta(minutes=1)).astimezone(tools._TZ)) == "enviado"


def test_falha_no_envio_tenta_de_novo_na_rodada_seguinte(hoje, pushes, monkeypatch):
    cria()
    with monkeypatch.context() as m:
        m.setattr(nc, "_fcm_multicast", lambda *a, **k: (0, []))
        with pytest.raises(RuntimeError):
            ritual.run_weekly_review(DOMINGO_19H)
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=5)) == "enviado" and len(pushes) == 1


def test_mudar_dia_e_hora_vale_para_o_proximo_horario_e_tem_desfazer(hoje, pushes):
    cria()
    r = ritual.set_weekly_review(dow=4, time="08:30")
    assert (r["dow"], r["time"], r["on"]) == (4, "08:30", True)
    run_dml("UPDATE nami_settings SET review_changed_at = '2026-12-26 12:00-03'")    # mudou no sábado: a sexta já passou
    assert ritual.run_weekly_review(datetime(2026, 12, 26, 12, 5, tzinfo=tools._TZ)) == "fora_de_hora"
    assert ritual.run_weekly_review(datetime(2027, 1, 1, 8, 30, tzinfo=tools._TZ)) == "enviado"
    assert tools_setup.undo_setup(r["undo_token"])["status"] == "ok"
    assert {k: ritual.get_weekly_review()[k] for k in ("dow", "time")} == {"dow": 6, "time": "19:00"}


def test_desfazer_fora_de_ordem_e_opcao_invalida(hoje):
    a = ritual.set_weekly_review(dow=2)["undo_token"]
    b = ritual.set_weekly_review(on=False)["undo_token"]
    tools_setup.undo_setup(a)
    assert ritual.get_weekly_review() == {"status": "ok", "on": False, "dow": 6, "time": "19:00"}
    for _ in range(2):
        tools_setup.undo_setup(b)
    assert ritual.get_weekly_review()["on"] is True
    assert ritual.set_weekly_review(dow=6)["undo_token"] is None          # nada mudou: nada a desfazer
    assert ritual.set_weekly_review(dow=9)["code"] == ritual.set_weekly_review(time="25:00")["code"] == "invalid"


def test_desligado_nao_avisa(hoje, pushes):
    cria(); ritual.set_weekly_review(on=False)
    assert ritual.run_weekly_review(DOMINGO_19H) == "desligado" and pushes == []


# ─── "Pagou a luz?" ──────────────────────────────────────────────────────────

def test_vencimento_vira_pergunta_no_lugar_da_linha_do_resumo(hoje, pushes):
    cria()
    assert job.main() == 0
    [p] = pushes                                                    # um aviso só: a pergunta entrou no lugar do resumo
    assert (p["title"], p["body"]) == ("Nami · Conta do dia", "Pagou a luz? R$ 287,00 · vence hoje")
    assert p["data"]["actions"] == "nami_paid,nami_not_yet"
    assert job.main() == 0 and len(pushes) == 1                      # rodar de novo no mesmo dia não insiste


def roda_dias(hoje, inicio, dias):
    """Rodar o job uma vez por dia, como em produção, e devolver em que dias saiu pergunta."""
    for n in range(dias):
        hoje(inicio + timedelta(days=n))
        yield n, job.main()


def perguntas(pushes):
    return [p for p in pushes if "actions" in p["data"]]


def test_no_maximo_dois_avisos_por_vencimento_no_dia_e_dois_dias_depois(hoje, pushes):
    cria(vence="2026-12-10")
    saiu = []
    for n, codigo in roda_dias(hoje, date(2026, 12, 10), 20):
        assert codigo == 0
        saiu += [n] * (len(pushes) - len(saiu))
    assert saiu == [0, 2]
    assert [p["body"] for p in pushes] == ["Pagou a luz? R$ 287,00 · vence hoje", "Pagou a luz? R$ 287,00 · vencimento 10/12"]
    assert [a["id"] for a in tools_plan.get_month_plan()["a_pagar"]] == ["luz"]      # no app ela continua à vista


def test_ainda_nao_encerra_os_avisos_so_daquele_vencimento(hoje, pushes, api):
    cria(vence="2026-12-10"); hoje(date(2026, 12, 10)); job.main()
    for _ in range(2):      # repetir (o celular reenviou) não muda nada
        assert toca(api, pushes[0]["data"]["token"], "nami_not_yet").status_code == 200
    list(roda_dias(hoje, date(2026, 12, 10), 10))
    assert len(pushes) == 1 and pagos() == []
    assert [a["id"] for a in tools_plan.get_month_plan()["a_pagar"]] == ["luz"]
    list(roda_dias(hoje, date(2027, 1, 10), 1))
    assert len(pushes) == 2                                          # o mês seguinte pergunta de novo


def test_ainda_nao_mandado_dias_depois_ainda_vale_mas_paguei_nao(hoje, pushes, api, monkeypatch):
    """O celular ficou sem internet: o "Ainda não" chega com o token já vencido para gravar dinheiro."""
    cria(); job.main()
    token = pushes[0]["data"]["token"]
    monkeypatch.setattr(tokens, "ACTION_MAX_AGE_SECONDS", -1)
    assert toca(api, token).status_code == 401
    assert toca(api, token, "nami_not_yet").status_code == 200
    assert toca(api, token[:-3] + "abc", "nami_not_yet").status_code == 401


# ─── Revisão 1: quedas e reexecução ──────────────────────────────────────────

def emprestimo(vence="2026-12-27"):
    r = tools_loans.register_loan(name="Carro", tipo="veiculo", sistema_amortizacao="PRICE", valor_original=12000, taxa_juros_mensal=0.015,
                                  num_parcelas=24, parcelas_pagas=0, valor_parcela=599.09, primeiro_vencimento=vence, conta="NuConta")
    assert r["status"] == "ok"


def falha_no_envio(monkeypatch, numero, erro=None):
    """Fazer só o envio de número `numero` (contado aqui) falhar; `erro` = o processo cai DEPOIS de o aviso sair."""
    original, vez = nc._fcm_multicast, []

    def fcm(*a, **k):
        vez.append(1)
        if len(vez) != numero:
            return original(*a, **k)
        if erro:
            original(*a, **k)
            raise erro
        return 0, []
    monkeypatch.setattr(nc, "_fcm_multicast", fcm)


class Queda(BaseException):
    """O processo morreu (kill): nenhum `except Exception` pega."""


def test_teto_de_tres_perguntas_vale_para_o_dia_inteiro(hoje, pushes, monkeypatch):
    for i in range(3):
        cria(f"c{i}", f"Conta {i}")
    emprestimo()
    with monkeypatch.context() as m:
        falha_no_envio(m, 3)
        assert job.main() == 1
    for _ in range(3):
        job.main()
    assert len(perguntas(pushes)) == 3


@pytest.mark.parametrize("numero", [1, 2, 3])
def test_queda_no_meio_nao_repete_quem_saiu_nem_cala_quem_faltava(hoje, pushes, monkeypatch, numero):
    for i in range(3):
        cria(f"c{i}", f"Conta {i}")
    with monkeypatch.context() as m:
        falha_no_envio(m, numero, Queda())
        with pytest.raises(Queda):
            job.main()
    assert job.main() == 0 and job.main() == 0
    corpos = [p["body"] for p in perguntas(pushes)]
    assert len(corpos) == len(set(corpos)) == 3


def test_erro_numa_pergunta_nao_impede_as_outras(hoje, pushes, monkeypatch):
    for i in range(3):
        cria(f"c{i}", f"Conta {i}")
    original = job.perguntar_vencimento
    with monkeypatch.context() as m:
        m.setattr(job, "perguntar_vencimento", lambda tipo, id, *a: (_ for _ in ()).throw(RuntimeError()) if id == "c1" else original(tipo, id, *a))
        assert job.main() == 1
    assert len(perguntas(pushes)) == 2


def test_resumo_que_falhou_volta_na_reexecucao_uma_vez(hoje, pushes, monkeypatch):
    cria("net", "Internet", 100, "2026-12-30"); cria("fixa", "Aluguel", 1500, "2026-12-27", auto=True)
    with monkeypatch.context() as m:
        falha_no_envio(m, 1)
        assert job.main() == 1
    for _ in range(3):
        assert job.main() == 0
    [p] = pushes
    assert "Internet" in p["body"] and "Aluguel" in p["body"]
    assert len(pagos()) == 1                                         # o aviso repetiu a tentativa; o lançamento, não


@pytest.mark.parametrize("quando", ["antes do resumo", "depois do resumo"])
def test_queda_em_volta_do_resumo_nunca_lanca_duas_vezes(hoje, pushes, monkeypatch, quando):
    cria("fixa", "Aluguel", 1500, "2026-12-27", auto=True)
    with monkeypatch.context() as m:
        if quando == "antes do resumo":
            m.setattr(job, "_resumir", lambda *a: (_ for _ in ()).throw(Queda()))
        else:
            falha_no_envio(m, 1, Queda())
        with pytest.raises(Queda):
            job.main()
    assert job.main() == 0 and job.main() == 0
    assert len(pagos()) == 1 and len(pushes) == 1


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


@pytest.mark.parametrize("auto", [False, True])
def test_vencimento_anterior_ao_recomeco_nao_e_cobrado_nem_lancado(hoje, pushes, auto):
    cria(vence="2026-12-26", auto=auto)
    run_dml("UPDATE nami_settings SET tracking_since = '2026-12-27'")
    assert job.main() == 0 and pushes == [] and pagos() == []


def test_valor_do_mes_vale_na_pergunta_e_no_lancamento_automatico(hoje, pushes, monkeypatch):
    cria(); cria("fixa", "Aluguel", 1500, "2026-12-27", auto=True)
    monkeypatch.setattr(job, "valores_do_mes", lambda dia: {"luz": 301.45, "fixa": 1620.0} if dia.month == 12 else {})
    assert job.main() == 0
    assert "R$ 301,45" in perguntas(pushes)[0]["body"] and [p["valor"] for p in pagos()] == ["1620.00"]


def test_emprestimo_que_virou_desconto_em_folha_responde_em_portugues_simples(hoje, pushes, api):
    emprestimo(); job.main()
    run_dml("UPDATE loans SET desconto_folha = TRUE, conta = 'Folha de pagamento', account_id = NULL")
    r = toca(api, pushes[0]["data"]["token"])
    assert r.status_code == 409 and r.json()["detail"] == "Essa parcela agora sai direto do salário. Não precisa lançar."
    assert pagos() == []


def test_erro_de_dentro_da_nami_nunca_aparece_no_aviso(hoje, pushes, api):
    emprestimo(); job.main()
    run_dml("UPDATE loans SET conta = 'Conta que sumiu', account_id = NULL")
    r = toca(api, pushes[0]["data"]["token"])
    assert r.status_code == 409 and r.json()["detail"] == "Não consegui lançar. Confira no app."


def test_queda_logo_depois_do_aviso_da_semana_nao_repete(hoje, pushes, monkeypatch):
    cria()
    with monkeypatch.context() as m:
        falha_no_envio(m, 1, Queda())
        with pytest.raises(Queda):
            ritual.run_weekly_review(DOMINGO_19H)
    run_dml("UPDATE nami_notice_log SET claimed_at = claimed_at - INTERVAL '1 hour'")
    for minutos in (5, 11, 40):
        assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=minutos)) == "ja_foi"
    assert len(pushes) == 1


def test_queda_montando_o_texto_da_semana_nao_perde_o_aviso(hoje, pushes, monkeypatch):
    cria()
    with monkeypatch.context() as m:
        m.setattr(ritual, "get_month_plan", lambda: (_ for _ in ()).throw(Queda()))
        with pytest.raises(Queda):
            ritual.run_weekly_review(DOMINGO_19H)
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(minutes=5)) == "enviado" and len(pushes) == 1


def test_mudar_a_hora_no_mesmo_dia_vale_se_antes_nao_havia_nada(hoje, pushes):
    assert ritual.run_weekly_review(DOMINGO_19H) == "nada"
    cria(); run_dml("UPDATE nami_settings SET review_time = '20:00'")
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(hours=1)) == "enviado"
    run_dml("UPDATE nami_settings SET review_time = '21:00'")        # já recebeu o desta semana: outro hoje seria repetir
    assert ritual.run_weekly_review(DOMINGO_19H + timedelta(hours=2)) == "ja_foi" and len(pushes) == 1


def test_job_em_dois_agendadores_pergunta_uma_vez(hoje, pushes):
    cria()
    with ThreadPoolExecutor(4) as ex:
        assert list(ex.map(lambda _: job.main(), range(4))) == [0] * 4
    assert len(pushes) == 1


def test_no_maximo_tres_perguntas_e_o_resto_no_resumo(hoje, pushes):
    for i in range(5):
        cria(f"c{i}", f"Conta {i}")
    assert job.main() == 0
    assert len([p for p in pushes if "actions" in p["data"]]) == 3 and len(pushes) == 4


def test_push_que_falhou_pode_ser_perguntado_de_novo(hoje, pushes, monkeypatch):
    cria()
    with monkeypatch.context() as m:
        m.setattr(nc, "_fcm_multicast", lambda *a, **k: (0, []))
        assert job.main() == 1
    assert job.main() == 0 and len(pushes) == 1


def test_paguei_lanca_uma_vez_com_toques_juntos_e_desfaz(hoje, pushes, api):
    cria(); job.main()
    token = pushes[0]["data"]["token"]
    with ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: toca(api, token), range(6)))
    assert {r.status_code for r in rs} == {200}
    [tx] = pagos()
    assert (tx["valor"], tx["due"]) == ("287.00", "2026-12-27")
    assert {r.json()["link"] for r in rs} == {f"makima://nami/corrigir/{tx['id']}"}
    assert run_select("SELECT next_billing::text AS n FROM subscriptions")[0]["n"] == "2027-01-27"
    for _ in range(2):
        assert toca(api, rs[0].json()["undo_token"], "nami_undo").status_code == 200
        assert pagos() == [] and run_select("SELECT next_billing::text AS n FROM subscriptions")[0]["n"] == "2026-12-27"


def test_ja_pago_pelo_app_nao_lanca_outro_nem_oferece_desfazer_do_que_nao_fez(hoje, pushes, api):
    cria(); job.main()
    tools.mark_subscription_paid("luz", 300)
    r = toca(api, pushes[0]["data"]["token"]).json()
    assert (r["message"], r["undo"]) == ("Já estava pago", False) and [p["valor"] for p in pagos()] == ["300.00"]


def test_paguei_e_app_ao_mesmo_tempo_nao_pagam_o_mes_seguinte(hoje, pushes, api):
    cria(); job.main()
    token = pushes[0]["data"]["token"]
    tools.mark_subscription_paid("luz", 287)
    hoje(date(2026, 12, 28))                                         # aviso de ontem, tocado depois da virada do dia
    assert toca(api, token).json()["message"] == "Já estava pago" and len(pagos()) == 1


def test_paguei_usa_o_valor_atual_de_a_pagar(hoje, pushes, api):
    cria(); job.main()
    run_dml("UPDATE subscriptions SET valor = 301.45")
    assert toca(api, pushes[0]["data"]["token"]).json()["message"] == "Lançado: R$ 301,45"


def test_paguei_depois_da_virada_do_mes_quita_o_mes_perguntado(hoje, pushes, api):
    cria(vence="2026-12-31"); hoje(date(2026, 12, 31)); job.main()
    hoje(date(2027, 1, 1))
    assert toca(api, pushes[0]["data"]["token"]).status_code == 200
    assert [(p["valor"], p["due"]) for p in pagos()] == [("287.00", "2026-12-31")]


def test_parcela_de_emprestimo_pergunta_lanca_uma_vez_e_desfaz(hoje, pushes, api):
    r = tools_loans.register_loan(name="Carro", tipo="veiculo", sistema_amortizacao="PRICE", valor_original=12000, taxa_juros_mensal=0.015,
                                  num_parcelas=24, parcelas_pagas=0, valor_parcela=599.09, primeiro_vencimento="2026-12-27", conta="NuConta")
    assert r["status"] == "ok" and job.main() == 0
    [p] = pushes
    assert p["body"].startswith("Pagou Carro? R$ 599,09")
    with ThreadPoolExecutor(4) as ex:
        rs = [r.json() for r in ex.map(lambda _: toca(api, p["data"]["token"]), range(4))]
    assert len(pagos()) == 1 and run_select("SELECT parcelas_pagas FROM loans")[0]["parcelas_pagas"] == 1
    assert toca(api, rs[0]["undo_token"], "nami_undo").status_code == 200
    assert pagos() == [] and run_select("SELECT parcelas_pagas FROM loans")[0]["parcelas_pagas"] == 0


# ─── Tokens ──────────────────────────────────────────────────────────────────

def test_token_vencido_trocado_ou_de_outra_acao_nao_grava(hoje, pushes, api, monkeypatch):
    cria(); job.main()
    token = pushes[0]["data"]["token"]
    assert toca(api, token[:-3] + "abc").status_code == 401                              # mexido
    assert toca(api, token, "nami_accept").status_code == 403                            # ação de outro tipo
    assert toca(api, tokens.sign_action_token("luz", "nami_inbox"), "nami_paid").status_code == 403
    assert toca(api, tokens.sign_action_token("x", "nami_due")).status_code in (400, 404, 409)
    assert toca(api, tokens.sign_action_token("luz", "nami_inbox"), "nami_not_yet").status_code == 403
    monkeypatch.setattr(tokens, "ACTION_MAX_AGE_SECONDS", -1)
    assert toca(api, token).status_code == 401
    assert pagos() == []


def test_token_antigo_de_tarefa_continua_valendo():
    velho = tokens._serializer.dumps({"task_id": 7})
    tipo, id = tokens.read_action_token(velho)
    assert (tipo, str(id)) == ("task", "7")
