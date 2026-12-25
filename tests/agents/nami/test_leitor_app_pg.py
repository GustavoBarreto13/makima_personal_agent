"""Leitor do app, junto com o MacroDroid, e o widget da Nami (spec 092), em PostgreSQL REAL e com Firebase falso."""

import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import psycopg2
import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import schema, tools, tools_ritual  # noqa: E402
from notifications import schema as avisos_schema  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402
from webapp.backend.routers import hooks, hub, widgets  # noqa: E402

NU, W = "com.nu.production", "/api/widgets"
TEXTO = "Compra de R$ 8,50 aprovada em Café Bom no cartão final 1234"


@pytest.fixture(scope="module", autouse=True)
def _banco():
    schemas = ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql", "notifications/schema_pg.sql", "webapp/backend/schema_pg.sql"]
    with banco_temporario(f"nami_leitor_pytest_{os.getpid()}", schemas):
        schema.reset_for_tests(); avisos_schema._READY = False
        yield
    schema.reset_for_tests(); avisos_schema._READY = False


@pytest.fixture
def api(monkeypatch):
    for t in ("nami_bank_arrivals", "nami_inbox", "transactions", "subscriptions", "accounts"):
        run_dml(f"DELETE FROM {t}")
    run_dml("INSERT INTO accounts (id, name, institution, type, status) VALUES ('conta', 'NuConta', 'Nubank', 'corrente', 'ativo')")
    tools._invalidate_accounts_cache()
    monkeypatch.setenv("HOOK_TOKENS", "banco=segredo")
    hooks._acessos.clear()
    avisados = []
    monkeypatch.setattr(widgets, "avisar_compra", avisados.append); monkeypatch.setattr(hooks, "avisar_compra", avisados.append)
    app.dependency_overrides[widgets.require_widget] = lambda: {"email": "x", "did": "d"}
    app.dependency_overrides[require_user] = lambda: {"email": "x"}
    c = TestClient(app); c.avisados = avisados
    yield c
    app.dependency_overrides.clear()


AGORA = datetime.now(tools._TZ).replace(microsecond=0)


def leitor(api, n, quando=AGORA, texto=TEXTO, pacote=NU, titulo="Compra aprovada"):
    r = api.post(f"{W}/bank-notifications", json={"id": hashlib.sha256(str(n).encode()).hexdigest(), "app": pacote, "titulo": titulo,
                                                  "texto": texto, "quando": int(quando.timestamp() * 1000)})
    assert r.status_code == 202 and r.json() == {"status": "accepted"}


def macrodroid(api, quando=None, texto=TEXTO):
    corpo = {"app": NU, "titulo": "Compra aprovada", "texto": texto, "quando": quando and quando.isoformat()}
    assert api.post("/api/hooks/banco", json=corpo, headers={"X-Hook-Token": "segredo"}).status_code == 202


def total():
    return len(run_select("SELECT id FROM nami_inbox"))


def test_reenvio_da_mesma_notificacao_entra_uma_vez(api):
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda _: leitor(api, 1), range(6)))
    assert total() == 1 and len(api.avisados) == 1


def test_dois_cafes_iguais_no_mesmo_minuto_sao_dois(api):
    leitor(api, 1); leitor(api, 2, AGORA + timedelta(seconds=20))
    assert total() == 2


@pytest.mark.parametrize("com_hora", [False, True])
@pytest.mark.parametrize("ordem", ["app antes", "hook antes", "juntos"])
def test_macrodroid_e_leitor_ligados_juntos_nao_duplicam(api, ordem, com_hora):
    passos = [lambda: leitor(api, 1), lambda: macrodroid(api, AGORA + timedelta(seconds=3) if com_hora else None, TEXTO + " ")]
    if ordem == "juntos":
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda f: f(), passos))
    else:
        for f in passos if ordem == "app antes" else reversed(passos):
            f()
    assert total() == 1 and len(api.avisados) == 1


def test_dois_cafes_com_os_dois_caminhos_ligados_continuam_dois(api):
    leitor(api, 1); macrodroid(api); leitor(api, 2, AGORA + timedelta(seconds=30)); macrodroid(api)
    assert total() == 2
    macrodroid(api)                 # o MacroDroid repetiu o envio: continua dois
    assert total() == 2


def test_chegou_horas_depois_guarda_a_hora_da_compra(api):
    antes = AGORA - timedelta(hours=9)
    leitor(api, 1, antes)
    assert run_select("SELECT occurred_at FROM nami_inbox")[0]["occurred_at"] == antes


def test_outro_app_ou_mensagem_sem_compra_nao_guarda_nada(api, caplog):
    leitor(api, 1, pacote="com.whatsapp"); leitor(api, 2, texto="Seu código é 123456", titulo="Código")
    assert total() == 0 and run_select("SELECT 1 FROM nami_bank_arrivals") == []
    assert "123456" not in caplog.text and "Café" not in caplog.text


def test_banco_fora_responde_503_sem_texto_no_log(api, monkeypatch, caplog):
    def cai(*a, **k):
        raise psycopg2.OperationalError("falhou com Café Bom dentro")
    monkeypatch.setattr(widgets, "receive_notification", cai)
    r = api.post(f"{W}/bank-notifications", json={"id": "a" * 64, "app": NU, "titulo": "x", "texto": TEXTO, "quando": 1})
    assert r.status_code == 503 and "Café" not in caplog.text


@pytest.mark.parametrize("muda", [{"id": "x"}, {"quando": -1}, {"quando": "ontem"}, {"texto": "a" * 5000}, {"app": None}])
def test_corpo_invalido_e_422(api, muda):
    corpo = {"id": "a" * 64, "app": NU, "titulo": "", "texto": "", "quando": 1, **muda}
    assert api.post(f"{W}/bank-notifications", json=corpo).status_code == 422


def test_sem_token_do_widget_nada_responde(api):
    app.dependency_overrides.clear()
    assert api.get(f"{W}/nami").status_code == 401
    assert api.post(f"{W}/bank-notifications", json={"id": "a" * 64, "app": NU, "quando": 1}).status_code == 401
    assert api.get("/api/finances/review").status_code == 401


def test_widget_mostra_o_mesmo_numero_do_hub(api):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, categoria, status, kind, next_billing, next_billing_day) VALUES "
            "('s', 'Salário', 3000, 'mensal', 'Receita', 'ativa', 'renda', (NOW() AT TIME ZONE 'America/Sao_Paulo')::date, 5)")
    leitor(api, 1)
    r = api.get(f"{W}/nami").json()
    stat = hub._nami_primary_stat(tools_ritual.get_month_plan())
    assert (r["value"], r["label"], r["inbox"]) == (stat["v"], stat["k"], 1)


def test_rotas_do_aviso_semanal_e_da_correcao(api):
    F = "/api/finances"
    r = api.patch(f"{F}/review", json={"dow": 0, "time": "08:00"}).json()
    assert (r["dow"], r["time"]) == (0, "08:00")
    assert api.post(f"{F}/setup/undo", json={"undo_token": r["undo_token"]}).status_code == 200
    assert api.get(f"{F}/review").json()["dow"] == 6
    for ruim in ({"dow": 7}, {"time": "24:00"}, {"time": "8h"}, {"on": "talvez"}):
        assert api.patch(f"{F}/review", json=ruim).status_code == 422
    tx = tools.create_transaction("Luz", 10, "Despesa", "Moradia", conta="NuConta")["id"]
    assert api.get(f"{F}/payments/{tx}").json()["transaction"]["name"] == "Luz"
    assert api.get(f"{F}/payments/nada").status_code == 404
