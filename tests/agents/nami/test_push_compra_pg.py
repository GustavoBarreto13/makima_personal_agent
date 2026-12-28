"""Aviso de compra nova no celular e os botões dele (spec 092, T014 e T015), em PostgreSQL REAL.

O Firebase é sempre falso: nenhum push sai daqui. Só dados inventados. Sem ``DATABASE_URL`` o módulo é pulado.
"""

import importlib
import logging
import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import inbox_push, schema, tools, tools_inbox  # noqa: E402
from notifications import prefs  # noqa: E402
from notifications import schema as avisos_schema  # noqa: E402
from scheduler import notify_channels as nc  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.main import app  # noqa: E402
from webapp.backend.push_actions import read_action_token, sign_action_token  # noqa: E402
from webapp.backend.routers import hooks  # noqa: E402

KIND = "nami_compra_detectada"
NU = "com.nu.production"


@pytest.fixture(scope="module", autouse=True)
def _banco():
    schemas = ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql", "notifications/schema_pg.sql", "webapp/backend/schema_pg.sql"]
    with banco_temporario(f"nami_push_pytest_{os.getpid()}", schemas):
        schema.reset_for_tests()
        avisos_schema._READY = False
        yield
    schema.reset_for_tests()
    # A Central de Avisos guarda "tabelas já criadas" na memória. Essas tabelas eram do banco temporário,
    # que acabou de ser apagado: esquecer a marca faz o próximo teste criá-las no banco dele.
    avisos_schema._READY = False


@pytest.fixture(autouse=True)
def pushes(monkeypatch):
    """Zerar os dados, cadastrar conta, cartão e aparelho de mentira, e anotar os pushes em vez de enviar."""
    for t in ("transactions", "nami_inbox", "nami_merchant_rules", "subscriptions", "credit_cards", "accounts",
              "notifications", "notification_prefs", "push_devices"):
        run_dml(f"DELETE FROM {t}")
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'NuConta', 'Nubank', 'corrente', 'ativo')")
    run_dml("INSERT INTO credit_cards (id, name, account_id, closing_day, due_day, last4, status) "
            "VALUES ('cartao', 'Nubank', 'conta', 3, 10, '1234', 'ativo')")
    run_dml("INSERT INTO push_devices (id, fcm_token, device_name) VALUES ('a', 'tok', 'Aparelho')")
    tools._invalidate_accounts_cache(); tools._invalidate_cards_cache()
    hooks._acessos.clear()
    monkeypatch.setenv("HOOK_TOKENS", "banco=segredo")
    monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", "{}")
    for env in ("NOTIFY_DEFAULT_CHANNELS", "NOTIFY_INBOX", "HERMES_WEBHOOK_BASE_URL"):
        monkeypatch.delenv(env, raising=False)
    saidas = []

    def falso(tokens, title, body, data, channel_id, data_only=False):
        saidas.append({"title": title, "body": body, "data": data, "canal": channel_id, "data_only": data_only})
        return len(tokens), []

    monkeypatch.setattr(nc, "_fcm_multicast", falso)
    return saidas


@pytest.fixture
def api():
    return TestClient(app)


def chega(api, valor="32,50", loja="Padaria", texto=None, quando=None, titulo=None):
    corpo = {"app": NU, "titulo": titulo or ("Aviso" if texto else "Compra aprovada"),
             "texto": texto or f"Compra de R$ {valor} aprovada em {loja} no cartão final 1234", "quando": quando}
    r = api.post("/api/hooks/banco", json=corpo, headers={"X-Hook-Token": "segredo"})
    assert r.status_code == 202 and r.json() == {"status": "accepted"}


def toca(api, token, acao):
    return api.post("/api/push/action", json={"token": token, "action": acao})


def lancamentos():
    return run_select("SELECT * FROM transactions WHERE deleted = FALSE ORDER BY data, id")


def situacao_no_banco():
    return run_select("SELECT status FROM nami_inbox ORDER BY created_at LIMIT 1")[0]["status"]


def digita(valor, nome):
    run_dml("INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, data) VALUES (%(n)s, %(n)s, %(v)s, "
            "'Despesa', 'Comer Fora', 'x', 'conta', (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)", {"n": nome, "v": valor})


# ─── O aviso ─────────────────────────────────────────────────────────────────

def test_compra_nova_sai_com_texto_curto_e_dois_botoes(api, pushes):
    chega(api)
    [p] = pushes
    id = run_select("SELECT id FROM nami_inbox")[0]["id"]
    assert (p["title"], p["body"], p["canal"], p["data_only"]) == ("Nami · Gasto novo", "R$ 32,50 · Padaria · Comer Fora", "nami", True)
    d = p["data"]
    assert (d["inbox_id"], d["actions"], d["link"]) == (id, "nami_accept,nami_ignore", "makima://nami")
    assert read_action_token(d["token"]) == ("nami_inbox", id)


def test_app_antigo_reconhece_o_envelope_e_cada_compra_tem_o_seu_numero(api, pushes):
    """O app já instalado só desenha `task_actions` e usa `task_id` (inteiro do Java) como número da notificação."""
    chega(api, "10,00", "Padaria"); chega(api, "20,00", "Farmacia")
    numeros = [int(p["data"]["task_id"]) for p in pushes]
    assert [p["data"]["kind"] for p in pushes] == ["task_actions"] * 2
    assert len(set(numeros)) == 2 and all(1_000_000_000 <= n < 2**31 for n in numeros)   # longe dos ids de tarefa


def test_fica_gravado_na_central_com_o_tipo_da_nami(api):
    chega(api)
    [n] = run_select("SELECT kind, agent, title, summary, link FROM notifications")
    assert n == {"kind": KIND, "agent": "nami", "title": "Nami · Gasto novo", "summary": "R$ 32,50 · Padaria · Comer Fora", "link": "makima://nami"}


def test_nome_de_loja_e_so_texto(api, pushes):
    chega(api, loja="C&A <b>Modas</b>")
    assert pushes[0]["body"].startswith("R$ 32,50 · C&A <b>Modas</b>")
    assert "<b>" not in run_select("SELECT body FROM notifications")[0]["body"]


def test_parcelada_sem_categoria_e_pix_recebido(api, pushes):
    chega(api, titulo="Compra aprovada", texto="Compra de R$ 1.200,00 em 12x aprovada em Zyx Qwe no cartão final 1234")
    chega(api, texto="Você recebeu um Pix de R$ 50,00 de Fulano")
    # Loja desconhecida e sem categoria pode ser de saúde: o aviso sai sem o nome dela.
    assert pushes[0]["body"] == "Compra de R$ 1.200,00 em 12x pra conferir"
    assert pushes[1]["title"] == "Nami · Entrada nova" and pushes[1]["body"].startswith("R$ 50,00 · Fulano")


def test_aviso_repetido_do_banco_nao_gera_segundo_push(api, pushes):
    chega(api); chega(api)
    assert len(pushes) == 1 and len(run_select("SELECT 1 FROM notifications")) == 1
    inbox_push.avisar_compra(run_select("SELECT id FROM nami_inbox")[0]["id"])      # nem se o aviso for pedido de novo
    assert len(pushes) == 1


def test_o_que_nao_e_compra_nao_avisa(api, pushes):
    chega(api, texto="Sua fatura fechou. Limite disponível")
    assert pushes == []


# ─── Pergunta se responde na tela ────────────────────────────────────────────

def sem_botao(p):
    """Só abre o app ou lembra depois (spec 100): nada que lance ou ignore a compra."""
    return p["data"].get("actions") in (None, "open,snooze_notice") and p["data"]["link"] == "makima://nami"


def test_parece_repetido_so_abre_o_app(api, pushes):
    digita(32.5, "padaria")
    chega(api)
    assert sem_botao(pushes[0]) and pushes[0]["body"] == "R$ 32,50 · Padaria · Parece repetido. Toque para conferir."


def test_parece_conta_fixa_so_abre_o_app(api, pushes):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, categoria, status, kind, next_billing) VALUES "
            "('s', 'Netflix', 40, 'mensal', 'Assinaturas', 'ativa', 'assinatura', (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)")
    chega(api, "40,00", "Netflix")
    assert sem_botao(pushes[0]) and "Pode ser Netflix. Toque para conferir." in pushes[0]["body"]


def test_estorno_de_parcelado_so_abre_o_app(api, pushes):
    chega(api, titulo="Compra aprovada", texto="Compra de R$ 600,00 em 12x aprovada em MAGAZINE LUÍZA no cartão final 1234")
    compra_id = run_select("SELECT id FROM nami_inbox ORDER BY created_at DESC LIMIT 1")[0]["id"]
    tools_inbox.accept_inbox([compra_id])
    pushes.clear()
    chega(api, titulo="Compra estornada", texto="A compra de R$ 600,00 em MAGAZINE LUÍZA foi estornada")
    assert sem_botao(pushes[0]) and "Pode ser estorno de parcelado. Toque para conferir." in pushes[0]["body"]
    est_id = run_select("SELECT id FROM nami_inbox WHERE kind = 'estorno' LIMIT 1")[0]["id"]
    r = toca(api, sign_action_token(est_id, "nami_inbox"), "nami_accept")
    assert r.status_code == 409 and "Confira no app" in r.json()["detail"]


def test_nao_entendi_so_abre_o_app_e_nao_mostra_o_texto_do_banco(api, pushes):
    chega(api, texto="Movimentação estranha SEGREDO de R$ 10,00 em débito")
    assert run_select("SELECT kind FROM nami_inbox")[0]["kind"] == "nao_entendi"
    assert sem_botao(pushes[0]) and "Não entendi bem" in pushes[0]["body"] and "SEGREDO" not in str(pushes)


def test_sem_cartao_nem_conta_so_abre_o_app(api, pushes):
    run_dml("DELETE FROM credit_cards")
    chega(api)
    assert sem_botao(pushes[0]) and "Falta o cartão ou a conta" in pushes[0]["body"]


# ─── Enxurrada, preferências e falhas ────────────────────────────────────────

def test_varias_compras_seguidas_viram_um_aviso_so_a_partir_da_terceira(api, pushes):
    for i in range(6):
        chega(api, f"{i + 1},00", f"Loja {i}")
    assert [p["body"] for p in pushes[:2]] == ["Compra de R$ 1,00 pra conferir", "Compra de R$ 2,00 pra conferir"]
    assert len(pushes) == 3 and pushes[2]["body"] == "Chegaram mais compras. Estão em Pra conferir quando você quiser." and sem_botao(pushes[2])
    assert len(run_select("SELECT 1 FROM notifications")) == 6      # na central, cada compra tem a sua linha


def test_depois_da_rajada_volta_ao_normal(api, pushes):
    for i in range(4):
        chega(api, f"{i + 1},00", f"Loja {i}")
    run_dml("UPDATE nami_inbox SET created_at = created_at - INTERVAL '11 minutes'")
    chega(api, "9,00", "Farmacia")
    assert len(pushes) == 4 and pushes[3]["data"]["actions"] == "nami_accept,nami_ignore"


def passa(minutos):
    """Fingir que o tempo passou, empurrando para trás tudo o que já chegou."""
    run_dml("UPDATE nami_inbox SET created_at = created_at - make_interval(mins => %(m)s)", {"m": minutos})


def resumos(pushes):
    return [p for p in pushes if p["body"] == inbox_push.TEXTO_RAJADA]


@pytest.mark.parametrize("reinicia", [False, True])
def test_rajada_espalhada_tem_no_maximo_um_resumo(api, pushes, monkeypatch, reinicia):
    """Compras em 0, 5, 9, 14, 18 e 27 min: nunca há 10 min de pausa, então é uma sequência só."""
    for i, pausa in enumerate([0, 5, 4, 5, 4, 9]):
        passa(pausa)
        if reinicia:    # módulo carregado do zero, como num processo novo: nada pode depender da memória
            monkeypatch.setattr(hooks, "avisar_compra", importlib.reload(inbox_push).avisar_compra)
        chega(api, f"{i + 1},00", f"Loja {i}")
    assert len(pushes) == 3 and len(resumos(pushes)) == 1
    passa(10)           # 10 min sem compra: volta ao normal, com direito a um novo resumo
    for i in range(4):
        chega(api, f"{i + 20},00", f"Outra {i}")
    assert [("actions" in p["data"]) for p in pushes[3:]] == [True, True, False] and len(resumos(pushes)) == 2


def test_avisos_ao_mesmo_tempo_mandam_um_resumo_so(api, pushes, monkeypatch):
    monkeypatch.setattr(hooks, "avisar_compra", lambda id: None)
    for i in range(8):
        chega(api, f"{i + 1},00", f"Loja {i}")
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(inbox_push.avisar_compra, [r["id"] for r in run_select("SELECT id FROM nami_inbox")]))
    assert len(resumos(pushes)) == 1 and len(pushes) == 3


def test_central_fora_nao_poe_valor_nem_loja_no_log(api, pushes, caplog):
    """O erro do Postgres cita a linha inteira ("Failing row contains ..."): ele não pode chegar ao log."""
    run_dml(f"ALTER TABLE notifications ADD CONSTRAINT falha_de_teste CHECK (kind <> '{KIND}')")
    try:
        with caplog.at_level(logging.DEBUG):
            chega(api, "32,50", "Padaria")
    finally:
        run_dml("ALTER TABLE notifications DROP CONSTRAINT falha_de_teste")
    assert len(pushes) == 1 and situacao_no_banco() == "pending"
    assert "CheckViolation" in caplog.text and KIND in caplog.text      # dá para investigar sem ver a compra
    assert "32,50" not in caplog.text and "Padaria" not in caplog.text


def test_canal_desligado_na_tela_de_canais_cala_o_push_mas_grava(api, pushes):
    prefs.set_channels(KIND, [])
    for i in range(4):
        chega(api, f"{i + 1},00", f"Loja {i}")
    assert pushes == [] and len(run_select("SELECT 1 FROM notifications")) == 4


@pytest.mark.parametrize("onde", ["fcm", "central", "tudo"])
def test_falha_no_aviso_nao_muda_a_resposta_nem_perde_a_pendencia(api, monkeypatch, caplog, onde):
    def cai(*a, **k):
        raise RuntimeError("falhou com Padaria dentro")
    if onde == "fcm":
        monkeypatch.setattr(nc, "_fcm_multicast", cai)
    elif onde == "central":
        monkeypatch.setattr("notifications.store.record", cai)
    else:
        monkeypatch.setattr(nc, "send_notification", cai)
    with caplog.at_level(logging.INFO):
        chega(api)
    assert situacao_no_banco() == "pending"
    if onde == "tudo":
        assert "Padaria" not in caplog.text


# ─── Os botões ───────────────────────────────────────────────────────────────

def test_ta_certo_lanca_e_desfazer_volta(api, pushes):
    chega(api)
    token = pushes[0]["data"]["token"]
    r = toca(api, token, "nami_accept")
    assert r.status_code == 200 and {k: r.json()[k] for k in ("status", "message", "undo")} == {"status": "ok", "message": "Lançado", "undo": True}
    assert len(lancamentos()) == 1
    for _ in range(2):      # repetir o Desfazer (resposta perdida) não muda nada
        d = toca(api, r.json()["undo_token"], "nami_undo")
        assert d.status_code == 200 and d.json() == {"status": "ok", "message": "Voltou para Pra conferir", "undo": False, "undo_token": None, "undo_action": None}
        assert lancamentos() == [] and situacao_no_banco() == "pending"
    assert toca(api, token, "nami_accept").status_code == 200 and len(lancamentos()) == 1       # e dá para confirmar de novo


def test_ignorar_e_desfazer(api, pushes):
    chega(api)
    r = toca(api, pushes[0]["data"]["token"], "nami_ignore").json()
    assert (r["message"], r["undo"], situacao_no_banco()) == ("Ignorado", True, "ignored")
    assert toca(api, r["undo_token"], "nami_undo").status_code == 200 and situacao_no_banco() == "pending"


def test_dois_toques_ao_mesmo_tempo_lancam_uma_vez(api, pushes):
    chega(api)
    token = pushes[0]["data"]["token"]
    with ThreadPoolExecutor(6) as ex:
        rs = list(ex.map(lambda _: toca(api, token, "nami_accept"), range(6)))
    assert {r.status_code for r in rs} == {200} and len(lancamentos()) == 1
    assert {read_action_token(r.json()["undo_token"]) for r in rs} == {read_action_token(rs[0].json()["undo_token"])}


def test_os_dois_botoes_ao_mesmo_tempo_dizem_a_verdade(api, pushes):
    """Um dos dois ganha; o outro responde o que de fato aconteceu, com o Desfazer certo."""
    chega(api)
    token = pushes[0]["data"]["token"]
    with ThreadPoolExecutor(2) as ex:
        a, i = ex.map(lambda acao: toca(api, token, acao), ["nami_accept", "nami_ignore"])
    aceita = situacao_no_banco() == "accepted"
    assert len(lancamentos()) == int(aceita)
    esperado = ("Lançado", "Já estava lançado") if aceita else ("Já estava ignorado", "Ignorado")
    assert (a.json()["message"], i.json()["message"]) == esperado
    assert toca(api, (i if aceita else a).json()["undo_token"], "nami_undo").status_code == 200
    assert situacao_no_banco() == "pending" and lancamentos() == []


def test_desfazer_de_um_aviso_velho_nao_desfaz_um_aceite_novo(api, pushes):
    chega(api)
    token = pushes[0]["data"]["token"]
    velho = toca(api, token, "nami_accept").json()["undo_token"]
    toca(api, velho, "nami_undo")
    id = run_select("SELECT id FROM nami_inbox")[0]["id"]
    tools_inbox.accept_inbox([id])                                  # confirmou de novo, pelo app
    r = toca(api, velho, "nami_undo")
    assert r.status_code == 409 and r.json()["detail"] == "Isso já mudou. Confira no app." and len(lancamentos()) == 1


@pytest.mark.parametrize("vira", ["repetido", "conta", "nao_entendi", "sem_origem"])
def test_virou_pergunta_entre_o_envio_e_o_toque(api, pushes, vira):
    chega(api, "40,00", "Netflix")
    if vira == "repetido":
        digita(40, "netflix")
    elif vira == "conta":
        run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, categoria, status, kind, next_billing) VALUES "
                "('s', 'Netflix', 40, 'mensal', 'Assinaturas', 'ativa', 'assinatura', (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)")
    elif vira == "nao_entendi":
        run_dml("UPDATE nami_inbox SET kind = 'nao_entendi'")
    else:
        run_dml("UPDATE credit_cards SET status = 'inativo'")
    antes = len(lancamentos())
    r = toca(api, pushes[0]["data"]["token"], "nami_accept")
    assert r.status_code == 409 and "Confira no app" in r.json()["detail"]
    assert len(lancamentos()) == antes and situacao_no_banco() == "pending"


def test_pendencia_que_nao_existe_mais(api):
    for acao in ("nami_accept", "nami_ignore"):
        assert toca(api, sign_action_token("nao-existe", "nami_inbox"), acao).status_code == 404


def test_falha_passageira_pede_para_tentar_de_novo(api, pushes, monkeypatch):
    chega(api)
    def cai(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(tools_inbox, "_lancar", cai)
    r = toca(api, pushes[0]["data"]["token"], "nami_accept")
    assert r.status_code == 503 and "Tente de novo" in r.json()["detail"] and situacao_no_banco() == "pending"


def test_banco_fora_do_ar_da_503(api, monkeypatch):
    import psycopg2
    def cai(*a, **k):
        raise psycopg2.OperationalError("fora")
    monkeypatch.setattr(tools_inbox, "get_conn", cai)
    for kind, acao in (("nami_inbox", "nami_accept"), ("nami_inbox", "nami_ignore"), ("nami_undo", "nami_undo")):
        assert toca(api, sign_action_token("x~1", kind), acao).status_code == 503
