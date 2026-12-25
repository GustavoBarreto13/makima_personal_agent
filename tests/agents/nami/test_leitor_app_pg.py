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
    # A hora é lida a cada teste: num lote longo, a da importação já teria saído da janela de 2 minutos.
    global AGORA
    AGORA = datetime.now(tools._TZ).replace(microsecond=0)
    for t in ("nami_bank_arrivals", "nami_inbox", "transactions", "subscriptions", "accounts"):
        run_dml(f"DELETE FROM {t}")
    widgets._acessos_do_leitor.clear() if hasattr(widgets, "_acessos_do_leitor") else None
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


def leitor(api, n, quando=None, texto=TEXTO, pacote=NU, titulo="Compra aprovada"):
    r = api.post(f"{W}/bank-notifications", json={"id": hashlib.sha256(str(n).encode()).hexdigest(), "app": pacote, "titulo": titulo,
                                                  "texto": texto, "quando": int((quando or AGORA).timestamp() * 1000)})
    assert r.status_code == 202 and r.json() == {"status": "accepted"}


def macrodroid(api, quando=None, texto=TEXTO, titulo="Compra aprovada"):
    corpo = {"app": NU, "titulo": titulo, "texto": texto, "quando": quando and quando.isoformat()}
    assert api.post("/api/hooks/banco", json=corpo, headers={"X-Hook-Token": "segredo"}).status_code == 202


def total():
    return len(run_select("SELECT id FROM nami_inbox"))


SEM_LOJA = "Movimentação estranha {} de R$ 50,00 em débito"


def test_reenvio_entra_uma_vez_dois_cafes_sao_dois_e_a_hora_e_a_da_compra(api):
    antes = AGORA - timedelta(hours=9)                                 # ficou sem internet: chega horas depois
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda _: leitor(api, 1, antes), range(6)))
    assert total() == len(api.avisados) == 1 and run_select("SELECT occurred_at AS o FROM nami_inbox")[0]["o"] == antes
    leitor(api, 2, antes + timedelta(seconds=20))
    assert total() == 2


@pytest.mark.parametrize("ordem,com_hora,no_app,no_hook", [
    ("app antes", True, TEXTO, TEXTO + " "), ("hook antes", False, TEXTO, TEXTO), ("juntos", True, TEXTO, TEXTO),
    ("app antes", False, SEM_LOJA.format("XYZ"), SEM_LOJA.format("xyz ")),
])
def test_macrodroid_e_leitor_ligados_juntos_nao_duplicam(api, ordem, com_hora, no_app, no_hook):
    passos = [lambda: leitor(api, 1, texto=no_app), lambda: macrodroid(api, AGORA + timedelta(seconds=3) if com_hora else None, no_hook)]
    if ordem == "juntos":
        with ThreadPoolExecutor(2) as ex:
            list(ex.map(lambda f: f(), passos))
    else:
        for f in passos if ordem == "app antes" else reversed(passos):
            f()
    assert total() == len(api.avisados) == 1


def test_compras_diferentes_com_o_mesmo_valor_nunca_se_fundem(api):
    """O leitor toma "débito" por nome de loja: nem com valor, hora e "loja" iguais elas podem virar uma só."""
    leitor(api, 1, texto=SEM_LOJA.format("XYZ")); macrodroid(api, AGORA + timedelta(seconds=10), SEM_LOJA.format("ABC"))
    assert total() == 2
    macrodroid(api, AGORA, SEM_LOJA.format("QWE")); leitor(api, 2, AGORA + timedelta(seconds=10), SEM_LOJA.format("RTY"))
    assert total() == 4
    for no_app, no_hook in ((("Compra na Padaria", "Valor de R$ 50,00 no débito"), ("Compra na Farmácia", "Valor de R$ 50,00 no débito")),
                            (("Compra", "R$ 50,00"), ("Compra", "Compra de R$ 50,00 em Padaria")),
                            (("Compra", "Compra de R$ 50,00 em Bar"), ("Compra", "Compra de R$ 50,00 em Barbearia"))):
        for app_antes in (True, False):
            run_dml("DELETE FROM nami_bank_arrivals"); run_dml("DELETE FROM nami_inbox")
            passos = [lambda: leitor(api, f"{no_app}{app_antes}", texto=no_app[1], titulo=no_app[0]), lambda: macrodroid(api, AGORA, no_hook[1], no_hook[0])]
            for f in passos if app_antes else reversed(passos):
                f()
            assert total() == 2, (no_app, app_antes)
    leitor(api, 3); macrodroid(api); leitor(api, 4, AGORA + timedelta(seconds=30)); macrodroid(api); macrodroid(api)
    assert total() == 4                                                # mais dois cafés iguais, pelos dois caminhos e com reenvio


@pytest.mark.parametrize("app_antes", [True, False])
def test_compra_que_veio_antes_por_email_continua_uma_com_os_dois_caminhos_ligados(api, app_antes):
    from agents.nami.bank_parse import parse_notification
    from agents.nami.tools_entradas import registrar_movimento
    from agents.nami.tools_inbox import cursor_dict

    lido = parse_notification(NU, "Compra aprovada", TEXTO)
    with cursor_dict() as cur:
        assert registrar_movimento(cur, lido, source="email", ref="e1", ocorreu=AGORA)["veredito"] == "novo"
    passos = [lambda: leitor(api, 1), lambda: macrodroid(api, AGORA + timedelta(seconds=3))]
    for f in passos if app_antes else reversed(passos):
        f()
    assert total() == 1
    leitor(api, 1)                                                     # reenvio do mesmo aviso
    assert total() == 1
    leitor(api, 2, AGORA + timedelta(minutes=30))                      # outro café igual, mais tarde
    assert total() == 2


def test_leitor_tem_os_mesmos_limites_dos_hooks(api, monkeypatch):
    corpo = {"id": "a" * 64, "app": NU, "titulo": "", "texto": "nada", "quando": 1}
    codigos = [api.post(f"{W}/bank-notifications", json=corpo).status_code for _ in range(40)]
    assert codigos == [202] * 30 + [429] * 10
    widgets._acessos_do_leitor.clear()
    monkeypatch.setattr(widgets, "receive_notification", lambda *a, **k: pytest.fail("não devia chegar aqui"))
    assert api.post(f"{W}/bank-notifications", json={**corpo, "extra": "z" * 200_000}).status_code == 413


def test_relogio_errado_nao_perde_a_compra(api):
    for n, quando in enumerate([-5, 0, 10**15]):
        r = api.post(f"{W}/bank-notifications", json={"id": str(n) * 64, "app": NU, "titulo": "Compra", "texto": TEXTO, "quando": quando})
        assert r.status_code == 202 and total() == n + 1
    horas = [r["o"] for r in run_select("SELECT occurred_at AS o FROM nami_inbox")]
    assert all(abs(h - datetime.now(tools._TZ)) < timedelta(minutes=5) for h in horas)


def test_so_o_banco_e_guardado_e_nada_do_texto_vai_para_o_log(api, monkeypatch, caplog):
    leitor(api, 1, pacote="com.whatsapp"); leitor(api, 2, texto="Seu código é 123456", titulo="Código")
    assert total() == 0 and run_select("SELECT 1 FROM nami_bank_arrivals") == []

    def fora_do_ar(*a, **k):
        raise psycopg2.OperationalError("falhou com Café Bom dentro")
    monkeypatch.setattr(widgets, "receive_notification", fora_do_ar)
    r = api.post(f"{W}/bank-notifications", json={"id": "a" * 64, "app": NU, "titulo": "x", "texto": TEXTO, "quando": 1})
    assert r.status_code == 503 and "123456" not in caplog.text and "Café" not in caplog.text


def test_sem_token_ou_com_corpo_invalido_nada_entra(api):
    corpo = {"id": "a" * 64, "app": NU, "titulo": "", "texto": TEXTO, "quando": 1}
    for ruim in ({"id": "x"}, {"quando": "ontem"}, {"texto": "a" * 5000}, {"app": None}):
        assert api.post(f"{W}/bank-notifications", json={**corpo, **ruim}).status_code == 422
    app.dependency_overrides.clear()
    assert api.get(f"{W}/nami").status_code == api.get("/api/finances/review").status_code == 401
    assert api.post(f"{W}/bank-notifications", json=corpo).status_code == 401 and total() == 0


def test_widget_mostra_o_numero_do_inicio_com_centavos_e_o_discreto_nao_recebe_valor(api):
    run_dml("INSERT INTO subscriptions (id, name, valor, ciclo, categoria, status, kind, next_billing, next_billing_day) VALUES "
            "('s', 'Salário', 3000.37, 'mensal', 'Receita', 'ativa', 'renda', (NOW() AT TIME ZONE 'America/Sao_Paulo')::date, 5)")
    for gasto in (12.89, 9000):                                        # no azul e no mês estourado
        tools.create_transaction("Mercado", gasto, "Despesa", "Supermercado", conta="NuConta")
        r, plano = api.get(f"{W}/nami").json(), tools_ritual.get_month_plan()
        numero = -plano["livre"] if plano["livre"] < 0 else plano["livre_semana"]     # a regra de `freeView`, no Início
        assert r["value"] == f"R$ {numero:,.2f}".translate(str.maketrans(",.", ".,")) and r["label"] == hub._nami_primary_stat(plano)["k"]
    discreto = api.get(f"{W}/nami?discreet=true").json()
    assert (discreto["value"], discreto["label"]) == (None, None) and "R$" not in str(discreto)


def test_rotas_do_aviso_semanal_desfazem_e_recusam_dado_ruim(api):
    F = "/api/finances"
    r = api.patch(f"{F}/review", json={"dow": 0, "time": "08:00"}).json()
    assert (r["dow"], r["time"]) == (0, "08:00")
    assert api.post(f"{F}/setup/undo", json={"undo_token": r["undo_token"]}).status_code == 200
    assert api.get(f"{F}/review").json()["dow"] == 6
    for ruim in ({"dow": 7}, {"time": "24:00"}, {"on": "talvez"}):
        assert api.patch(f"{F}/review", json=ruim).status_code == 422
    assert api.get(f"{F}/payments/nada").status_code == 404
