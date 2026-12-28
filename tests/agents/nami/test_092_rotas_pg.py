"""Rotas da spec 092 de ponta a ponta (HTTP + PostgreSQL REAL): formato do contrato, códigos de erro e schema.

Só dados inventados. Sem ``DATABASE_URL`` (banco descartável) o módulo é pulado.
"""

import os
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida: precisa de um banco descartável.", allow_module_level=True)

from agents.db import run_dml, run_select  # noqa: E402
from agents.nami import schema, tools, tools_inbox, tools_setup  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.main import app  # noqa: E402

F = "/api/finances"
SETUP = {"renda": {"valor": 3000, "dia": 5}, "saldo": 100, "cartoes": [{"name": "Nubank", "last4": "1234", "due_day": 10}],
         "contas": [{"name": "Luz", "categoria": "Moradia", "valor": 200, "dia": 10, "aproximado": True}]}


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario(f"nami_rotas_pytest_{os.getpid()}", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql"]):
        schema.reset_for_tests()
        yield
    schema.reset_for_tests()


@pytest.fixture
def api(monkeypatch):
    for t in ("transactions", "nami_inbox", "nami_merchant_rules", "nami_undo", "subscriptions", "credit_cards", "accounts"):
        run_dml(f"DELETE FROM {t}")
    run_dml("UPDATE nami_settings SET tracking_since = NULL, setup_done = FALSE, setup_skipped = FALSE")
    tools._invalidate_accounts_cache(); tools._invalidate_cards_cache()
    monkeypatch.setenv("HOOK_TOKENS", "banco=segredo")
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    yield TestClient(app)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def chega(api, texto="Compra de R$ 8,50 aprovada em Padaria no cartão final 1234", titulo="Compra aprovada"):
    r = api.post("/api/hooks/banco", json={"app": "com.nu.production", "titulo": titulo, "texto": texto}, headers={"X-Hook-Token": "segredo"})
    assert r.status_code == 202 and r.json() == {"status": "accepted"}
    return run_select("SELECT id FROM nami_inbox ORDER BY created_at DESC LIMIT 1")[0]["id"]


def test_do_comeco_ao_ta_certo_e_de_volta(api):
    s = api.get(f"{F}/setup").json()
    assert s["needs_setup"] is True and set(s["contas_sugeridas"][0]) == {"key", "name", "categoria", "icon"}
    r = api.post(f"{F}/setup", json=SETUP)
    assert r.status_code == 200 and set(r.json()) >= {"undo_token", "tracking_since"}
    id = chega(api)
    caixa = api.get(f"{F}/inbox?limit=3").json()
    assert (caixa["total"], caixa["total_valor"], caixa["items"][0]["id"]) == (1, 8.5, id)
    plano = api.get(f"{F}/plan").json()
    assert plano["inbox_pendente"] == 8.5 and plano["needs_setup"] is False
    assert api.patch(f"{F}/inbox/{id}", json={"categoria": "Lazer"}).json()["item"]["categoria"] == "Lazer"
    feito = api.post(f"{F}/inbox/accept", json={"ids": [id], "force_ids": []}).json()
    assert len(feito["undo_ids"]) == 1 and feito["accepted"][0]["transaction_id"]
    conflito = api.patch(f"{F}/inbox/{id}", json={"categoria": "Pet"})
    assert conflito.status_code == 409 and conflito.json()["detail"] == "Essa já foi resolvida."
    preso = api.post(f"{F}/setup/undo", json={"undo_token": r.json()["undo_token"]})
    assert preso.status_code == 409 and isinstance(preso.json()["detail"], str)
    assert api.post(f"{F}/inbox/restore", json={"ids": feito["undo_ids"]}).json()["restored"][0]["status"] == "pending"
    assert api.post(f"{F}/inbox/ignore", json={"ids": [id]}).json()["ignored"] == [id]
    assert api.post(f"{F}/setup/undo", json={"undo_token": r.json()["undo_token"]}).json()["status"] == "ok"
    assert api.get(f"{F}/categories/top?limit=6").json()["items"][0]


def test_pular_e_recomecar(api):
    t = api.post(f"{F}/setup/skip", json={}).json()["undo_token"]
    assert api.get(f"{F}/setup").json()["needs_setup"] is False
    assert api.post(f"{F}/setup/undo", json={"undo_token": t}).status_code == 200
    assert api.post(f"{F}/setup/restart", json={}).json()["tracking_since"] == tools._today()


def test_recurring_status_depois_do_setup_no_dia_24_nao_tem_atrasada(api, monkeypatch):
    """B1 ponta a ponta: setup no dia 24 com renda dia 5 e conta fixa dia 10 não devolve atrasada."""
    from datetime import date
    monkeypatch.setattr(tools, "_today_date", lambda: date(2026, 12, 24))
    monkeypatch.setattr(tools_setup, "_today_date", lambda: date(2026, 12, 24))
    r = api.post(f"{F}/setup", json={
        "renda": {"valor": 5000, "dia": 5},
        "contas": [{"name": "Aluguel", "categoria": "Moradia", "valor": 1500, "dia": 10, "aproximado": False}],
    })
    assert r.status_code == 200
    rs = api.get(f"{F}/recurring-status")
    assert rs.status_code == 200
    items = {i["name"]: i for i in rs.json()["items"]}
    assert items["Renda"]["next_billing"] == "2027-01-05" and items["Renda"]["cycle_status"] == "agendada"
    assert items["Aluguel"]["next_billing"] == "2027-01-10" and items["Aluguel"]["cycle_status"] == "agendada"
    assert rs.json()["pendentes_count"] == 0 and rs.json()["renda_pendente"] == 0.0


def test_paguei_e_desfazer(api):
    api.post(f"{F}/setup", json=SETUP)
    sub = run_select("SELECT id, next_billing FROM subscriptions WHERE name = 'Luz'")[0]
    tx = api.post(f"{F}/subscriptions/{sub['id']}/pay", json={"valor": 200}).json()["transaction_id"]
    for _ in range(2):
        assert api.post(f"{F}/subscriptions/{sub['id']}/pay/undo", json={"transaction_id": tx}).status_code == 200
    assert run_select("SELECT next_billing FROM subscriptions WHERE name = 'Luz'")[0]["next_billing"] == sub["next_billing"]
    assert api.post(f"{F}/subscriptions/{sub['id']}/pay/undo", json={"transaction_id": "x"}).status_code == 404


@pytest.mark.parametrize("metodo, rota, corpo, codigo", [
    ("patch", "/inbox/nada", {"valor": 1}, 404), ("patch", "/inbox/a%00b", {"valor": 1}, 404), ("patch", "/inbox/x", {"valor": "abc"}, 422),
    ("post", "/inbox/accept", {"ids": ["x"] * 51}, 422), ("post", "/inbox/accept", {"ids": "x"}, 422),
    ("post", "/inbox/ignore", {"ids": ["a\x00"]}, 200), ("post", "/inbox/restore", {"ids": ["\ud800"]}, 200),
    ("post", "/setup/undo", {"undo_token": "a\x00"}, 404), ("post", "/setup", {**SETUP, "cartoes": [{"name": "A", "last4": "x", "due_day": 5}]}, 400),
    ("post", "/setup", {"renda": {"valor": 1}}, 422), ("get", "/inbox?limit=0", None, 422)])
def test_pedido_invalido_nunca_vira_500(api, metodo, rota, corpo, codigo):
    import json
    kw = {} if corpo is None else {"content": json.dumps(corpo), "headers": {"content-type": "application/json"}}
    r = api.request(metodo, F + rota, **kw)
    assert r.status_code == codigo, r.text


def test_banco_fora_do_ar_da_503_sem_citar_o_erro(api, monkeypatch):
    import psycopg2

    def cai():
        raise psycopg2.OperationalError("SEGREDO")
    monkeypatch.setattr(tools_inbox, "get_conn", cai)
    r = api.get(f"{F}/inbox")
    assert r.status_code == 503 and "SEGREDO" not in r.text


def test_paguei_e_desfazer_do_comeco_ao_mesmo_tempo_nao_deixam_lancamento_solto(api):
    """Ou o pagamento entra e o começo não desfaz, ou o começo desfaz e o pagamento é recusado."""
    for _ in range(8):
        token = tools_setup.finish_setup(**SETUP)["undo_token"]
        sub = run_select("SELECT id FROM subscriptions WHERE name = 'Luz'")[0]["id"]
        with ThreadPoolExecutor(2) as ex:
            pago, desfeito = ex.submit(tools.mark_subscription_paid, sub, 200), ex.submit(tools_setup.undo_setup, token)
        assert (pago.result()["status"] == "ok") != (desfeito.result()["status"] == "ok")
        if pago.result()["status"] == "ok":
            tools.undo_subscription_payment(sub, pago.result()["transaction_id"])
            assert tools_setup.undo_setup(token)["status"] == "ok"
    assert run_select("SELECT 1 FROM transactions WHERE deleted = FALSE") == []


def test_dois_paguei_ao_mesmo_tempo_andam_dois_ciclos_e_desfazem(api):
    tools_setup.finish_setup(**SETUP)
    sub = run_select("SELECT id, next_billing FROM subscriptions WHERE name = 'Luz'")[0]
    with ThreadPoolExecutor(2) as ex:
        txs = [r["transaction_id"] for r in ex.map(lambda _: tools.mark_subscription_paid(sub["id"], 200), range(2))]
    for tx in txs:
        tools.undo_subscription_payment(sub["id"], tx)
    assert run_select("SELECT next_billing FROM subscriptions WHERE name = 'Luz'")[0]["next_billing"] == sub["next_billing"]


def test_schema_cria_tabelas_e_o_final_do_cartao_num_banco_antigo(api):
    """Simula o banco de antes da spec: sem as tabelas novas e sem `last4`; `ensure_schema` completa, e repetir não quebra."""
    run_dml("DROP TABLE nami_inbox, nami_merchant_rules, nami_settings, nami_undo")
    run_dml("ALTER TABLE credit_cards DROP COLUMN last4")
    schema.reset_for_tests()
    assert schema.ensure_schema() is True and schema.ensure_schema(force=True) is True
    tem = {r["table_name"] for r in run_select("SELECT table_name FROM information_schema.tables WHERE table_name LIKE 'nami_%%'")}
    assert tem >= {"nami_inbox", "nami_merchant_rules", "nami_settings", "nami_undo"}
    assert run_select("SELECT character_maximum_length AS n FROM information_schema.columns "
                      "WHERE table_name = 'credit_cards' AND column_name = 'last4'") == [{"n": 4}]
    assert api.get(f"{F}/setup").json()["needs_setup"] is True


def test_chat_edita_so_o_que_foi_dito(api):
    tools_setup.finish_setup(**SETUP)
    id = chega(api)
    item = tools_inbox.edit_inbox_item(id, categoria="Lazer")["item"]
    assert (item["categoria"], item["valor"], item["merchant"]) == ("Lazer", 8.5, "Padaria")
    assert tools_inbox.edit_inbox_item(id)["code"] == "invalid"


def test_e_esse_pela_api(api):
    dia = tools._today_date().day
    api.post(f"{F}/setup", json={"contas": [{"name": "Aluguel", "categoria": "Moradia", "valor": 1000, "dia": dia}]})
    id = chega(api, "Você enviou R$ 1.000,00 para Imobiliária", "Pix enviado")
    r = api.post(f"{F}/inbox/accept", json={"ids": [id]}).json()
    rec = r["needs_confirmation"][0]["maybe_recurrence"]
    assert set(rec) == {"id", "name", "categoria", "valor", "due"} and rec["name"] == "Aluguel"
    feito = api.post(f"{F}/inbox/accept", json={"ids": [id], "recurrence_ids": {id: rec["id"]}}).json()
    assert feito["accepted"] and api.post(f"{F}/inbox/restore", json={"ids": feito["undo_ids"]}).json()["restored"]
    assert api.post(f"{F}/inbox/accept", json={"recurrence_ids": {str(i): "x" for i in range(51)}}).status_code in (400, 422)
    assert api.post(f"{F}/inbox/accept", json={"recurrence_ids": {id: 5}}).status_code == 422


def test_estorno_parcelado_pela_api(api, monkeypatch):
    """A1 ponta a ponta via HTTP: pergunta, sim cancela futuras, desfazer restaura e entrada inválida nunca dá 500."""
    from datetime import date, datetime
    monkeypatch.setattr(tools, "_today_date", lambda: date(2026, 12, 24))
    monkeypatch.setattr(tools_setup, "_today_date", lambda: date(2026, 12, 24))
    monkeypatch.setattr(tools_inbox, "_agora", lambda: datetime(2026, 12, 24, 12, tzinfo=tools._TZ))
    api.post(f"{F}/setup", json=SETUP)
    compra = chega(api, "Compra de R$ 600,00 em 12x aprovada em MAGAZINE LUÍZA no cartão final 1234", "Compra aprovada")
    assert api.post(f"{F}/inbox/accept", json={"ids": [compra]}).json()["accepted"]
    gid = run_select("SELECT id FROM installment_groups WHERE deleted = FALSE")[0]["id"]
    est = chega(api, "A compra de R$ 600,00 em MAGAZINE LUÍZA foi estornada", "Compra estornada")

    # Sem resposta: volta em needs_confirmation com maybe_installment_refund.
    r = api.post(f"{F}/inbox/accept", json={"ids": [est]}).json()
    assert r["accepted"] == [] and r["needs_confirmation"][0]["maybe_installment_refund"][0]["id"] == gid

    # Grupo inexistente ou nulo não dá 500; volta em failed.
    assert api.post(f"{F}/inbox/accept", json={"ids": [est], "installment_refund_ids": {est: "nao-existe"}}).json()["failed"]
    assert api.post(f"{F}/inbox/accept", json={"installment_refund_ids": {str(i): "x" for i in range(51)}}).status_code in (400, 422)
    assert api.post(f"{F}/inbox/accept", json={"installment_refund_ids": {est: 5}}).status_code == 422

    # "Sim": cancela as 11 futuras e lança R$ 50,00; desfazer restaura as 12.
    feito = api.post(f"{F}/inbox/accept", json={"ids": [est], "installment_refund_ids": {est: gid}}).json()
    assert len(feito["accepted"]) == 1
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": gid})) == 1
    assert api.post(f"{F}/inbox/restore", json={"ids": feito["undo_ids"]}).json()["restored"]
    assert len(run_select("SELECT 1 FROM transactions WHERE installment_group_id = %(g)s AND deleted = FALSE", {"g": gid})) == 12


@pytest.mark.parametrize("metodo, rota, corpo", [
    ("get", "/inbox", None), ("patch", "/inbox/x", {"valor": 1}), ("post", "/inbox/accept", {"ids": ["x"]}), ("post", "/inbox/ignore", {"ids": ["x"]}),
    ("post", "/inbox/restore", {"ids": ["x"]}), ("get", "/categories/top", None), ("get", "/setup", None), ("post", "/setup", SETUP),
    ("post", "/setup/skip", {}), ("post", "/setup/restart", {}), ("post", "/setup/undo", {"undo_token": "x"}), ("get", "/plan", None),
    ("post", "/subscriptions/x/pay", {"valor": 1}), ("post", "/subscriptions/x/pay/undo", {"transaction_id": "x"})])
def test_banco_fora_do_ar_da_503_amigavel_em_todas_as_rotas(api, monkeypatch, caplog, metodo, rota, corpo):
    """Derruba a conexão na raiz (`agents.db`), como numa queda de verdade, e confere que nada do erro cru aparece."""
    import agents.db as db
    import psycopg2

    def cai(*a, **k):
        raise psycopg2.OperationalError("SEGREDO host=interno")
    monkeypatch.setattr(db, "_checkout", cai)
    monkeypatch.setattr(db, "_connect", cai)
    schema.reset_for_tests()
    kw = {} if corpo is None else {"json": corpo}
    r = api.request(metodo, F + rota, **kw)
    schema.reset_for_tests()
    assert r.status_code == 503 and "banco de dados" in r.json()["detail"] and "SEGREDO" not in r.text


def test_passeio_visto_fica_guardado_e_repetir_nao_muda_nada(api):
    run_dml("UPDATE nami_settings SET tour_visto = FALSE")
    assert api.get(f"{F}/guide").json()["tour_visto"] is False
    for _ in range(2):
        assert api.post(f"{F}/guide/tour-seen").status_code == 200
    assert api.get(f"{F}/guide").json()["tour_visto"] is True
