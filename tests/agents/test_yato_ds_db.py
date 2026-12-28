"""Spec 107: desfazer, gasto com a Nami e estatísticas do Yato, com PostgreSQL de verdade e pelas rotas do app.

Rodar com um banco descartável em ``DATABASE_URL`` (sem ele, o arquivo é pulado).
"""

import os

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida", allow_module_level=True)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from agents.db import get_conn, run_dml, run_select  # noqa: E402
from agents.yato import tools as yato  # noqa: E402
from agents.yato.undo import _photo  # noqa: E402
from scripts import migrate_yato_ds  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.routers import travel  # noqa: E402

_app = FastAPI()
_app.include_router(travel.router, prefix="/api/travel")
_app.dependency_overrides[require_user] = lambda: {"email": "teste"}
http = TestClient(_app)
API = "/api/travel"


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario("yato_ds_pytest", ["agents/komi/schema_pg.sql", "agents/nami/schema_pg.sql", "agents/yato/schema_pg.sql"]):
        yield


@pytest.fixture
def viagem(monkeypatch) -> str:
    """Viagem de 5 dias com um lugar no primeiro e outro no último dia."""
    import agents.nami.tools as nami

    monkeypatch.setattr(nami, "_accounts_cache", [{"id": "acc-test", "name": "Generico"}])
    monkeypatch.setattr(yato, "_today", lambda: "2026-07-03")
    for t in ("trip_budget_items", "trip_checklist_items", "trip_mobility_snapshots", "trip_items", "trips", "mobility_checks", "mobility_dossiers", "transactions"):
        run_dml(f"DELETE FROM {t}")
    run_dml("INSERT INTO accounts (id, name) VALUES ('acc-test', 'Generico') ON CONFLICT DO NOTHING")
    trip = yato.create_trip("Cidade", "MG", "2026-07-01", "2026-07-05")["trip"]["id"]
    yato.add_itinerary_item(trip, "2026-07-01", "manha", "Igreja")
    yato.add_itinerary_item(trip, "2026-07-05", "noite", "Jantar", start_time="20:00")
    return trip


def _foto(trip: str) -> dict:
    with get_conn() as conn:
        with conn.cursor() as cur:
            return _photo(cur, trip)


def _item(trip: str, titulo: str) -> str:
    return run_select("SELECT id FROM trip_items WHERE trip_id = %s AND title = %s", (trip, titulo))[0]["id"]


def test_toda_gravacao_da_viagem_volta_atras(viagem):
    jantar = _item(viagem, "Jantar")
    check = yato.add_checklist_item(viagem, "Mala")["item"]["id"]
    trip = f"{API}/trips/{viagem}"
    datas = {"start_date": "2026-07-01", "end_date": "2026-07-03"}
    for metodo, rota, corpo in (
        ("patch", trip, {"title": "Férias", "status": "confirmada"}),
        ("patch", trip, {**datas, "orphan_action": "move"}),
        ("patch", trip, {**datas, "orphan_action": "unschedule"}),
        ("patch", trip, {**datas, "orphan_action": "remove"}),
        ("post", f"{trip}/itinerary", {"title": "Só o nome"}),
        ("patch", f"{API}/itinerary/{jantar}", {"day_date": "2026-07-02", "period": "tarde", "start_time": None}),
        ("patch", f"{API}/itinerary/{jantar}", {"day_date": None}),
        ("post", f"{trip}/checklist", {"label": "Passaporte"}),
        ("patch", f"{API}/checklist/{check}", {"done": True}),
        ("post", f"{trip}/checklist/regenerate", None),
        ("put", f"{trip}/budget", {"items": [{"category": "passeios", "estimated": 300}]}),
    ):
        antes = _foto(viagem)
        feito = getattr(http, metodo)(rota, json=corpo)
        assert feito.status_code < 300, feito.text
        assert _foto(viagem) != antes
        assert http.post(f"{trip}/undo", json={"previous": feito.json()["previous"]}).status_code == 200
        depois = _foto(viagem)
        # O orçamento criado agora fica com planejado zero, em vez de sumir: a linha pode ganhar gasto no meio.
        depois["budget"] = {k: v for k, v in depois["budget"].items() if v}
        assert depois == antes, rota


def test_desfazer_nao_passa_por_cima_do_que_mudou_depois(viagem):
    jantar = _item(viagem, "Jantar")
    feito = http.patch(f"{API}/itinerary/{jantar}", json={"title": "Pizza"}).json()
    # Mudança em outro lugar da viagem não atrapalha; no mesmo item, trava.
    yato.update_itinerary_item(_item(viagem, "Igreja"), title="Museu")
    yato.update_itinerary_item(jantar, title="Sushi")
    assert http.post(f"{API}/trips/{viagem}/undo", json={"previous": feito["previous"]}).status_code == 409
    assert _item(viagem, "Sushi") == jantar


def test_apagado_some_de_toda_leitura_e_volta_no_lugar(viagem):
    igreja, check = _item(viagem, "Igreja"), yato.add_checklist_item(viagem, "Mala")["item"]["id"]
    antes = (yato.list_itinerary(viagem), yato.list_checklist(viagem))
    assert http.delete(f"{API}/itinerary/{igreja}").status_code == http.delete(f"{API}/checklist/{check}").status_code == 200
    assert [d["day_date"] for d in yato.list_itinerary(viagem)["days"]] == ["2026-07-05"]
    assert yato.list_checklist(viagem)["items"] == [] and yato.get_trip_readiness(viagem)["checklist_total"] == 0
    assert yato.update_itinerary_item(igreja, title="x")["status"] == yato.update_checklist_item(check, done=True)["status"] == "error"
    # Item na lixeira não conta como sobra ao encurtar a viagem pelo começo.
    assert yato.update_trip(viagem, start_date="2026-07-02")["status"] == "ok"
    yato.update_trip(viagem, start_date="2026-07-01")
    assert http.post(f"{API}/itinerary/{igreja}/restore").status_code == http.post(f"{API}/checklist/{check}/restore").status_code == 200
    assert (yato.list_itinerary(viagem), yato.list_checklist(viagem)) == antes
    assert http.post(f"{API}/itinerary/{igreja}/restore").status_code == 400
    http.delete(f"{API}/trips/{viagem}")
    assert yato.list_trips()["total"] == 0
    assert http.post(f"{API}/trips/{viagem}/restore").status_code == 200 and yato.list_trips()["total"] == 1


def test_gasto_entra_sai_e_volta_nos_dois_lados(viagem, monkeypatch):
    tx = yato.log_trip_expense(viagem, "passeios", 80, "Museu", "Generico", "2026-07-02")["nami_transaction_id"]

    def lados() -> tuple:
        """Quanto a viagem mostra e se o lançamento vale na Nami."""
        return yato.get_trip_budget(viagem)["total_actual"], not run_select("SELECT deleted FROM transactions WHERE id = %s", (tx,))[0]["deleted"]

    assert lados() == (80, True)
    corpo = http.delete(f"{API}/trips/{viagem}/expenses/{tx}").json()
    assert lados() == (0, False)
    volta = {"nami_transaction_id": tx, "category": corpo["category"]}

    # Falha no meio: nada muda em nenhum dos lados.
    original = yato._sync_actual
    monkeypatch.setattr(yato, "_sync_actual", lambda *a: 1 / 0)
    assert http.post(f"{API}/trips/{viagem}/expenses/restore", json=volta).status_code == 400
    assert lados() == (0, False) and yato.list_trip_expenses(viagem)["expenses"] == []
    monkeypatch.setattr(yato, "_sync_actual", original)

    assert http.post(f"{API}/trips/{viagem}/expenses/restore", json=volta).status_code == 200
    assert lados() == (80, True)
    assert http.post(f"{API}/trips/{viagem}/expenses/restore", json=volta).status_code == 400
    # Lançamento corrigido na Nami aparece certo na viagem.
    run_dml("UPDATE transactions SET valor = 95 WHERE id = %s", (tx,))
    assert lados() == (95, True)


def test_passo_da_mobilidade_volta_a_pendente(viagem):
    rota = f"{API}/dossiers/MG/Cidade"
    feito = http.put(f"{rota}/checks/uber", json={"verdict": "confirmado", "source": "outro"}).json()
    corpo = {"previous": feito["previous"], "expected_checked_at": feito["check"]["checked_at"]}
    assert http.post(f"{rota}/checks/uber/undo", json=corpo).status_code == 200
    d = http.get(rota).json()
    assert next(c for c in d["checks"] if c["check_key"] == "uber")["verdict"] == "pendente" and d["dossier"]["last_checked_at"] is None
    assert http.post(f"{rota}/checks/uber/undo", json=corpo).status_code == 409


def test_estatisticas_contam_so_o_que_ja_aconteceu(viagem):
    yato.set_trip_budget(viagem, [{"category": "hospedagem", "estimated": 500}])
    yato.log_trip_expense(viagem, "alimentacao", 90, "Almoço", "Generico", "2026-07-02")
    yato.create_trip("Futura", "SP", "2026-08-01", "2026-08-03")
    yato.update_trip(yato.create_trip("Cancelada", "SP", "2026-02-01", "2026-02-03")["trip"]["id"], status="cancelada")
    p = http.get(f"{API}/stats?year=2026").json()
    # Hoje é o 3º dos 5 dias: 90 gastos em 3 dias, 500 planejados para 5.
    assert {k["key"]: k["value"] for k in p["kpis"]} == {"trips": 1, "days": 3, "cities": 1, "states": 1, "per_day": 30, "planned_per_day": 100}
    assert p["rankings"]["categories"]["items"] == [{"label": "Alimentação", "count": 90}]
    assert p["previous"] is None and p["first_year"] == 2026
    assert http.get(f"{API}/stats?year=2025").json()["kpis"][0]["value"] == 0
    assert http.get(f"{API}/stats?month=13").status_code == 400


def test_migracao_ensaia_antes_e_nao_perde_nada(viagem):
    # Volta ao banco de antes da spec.
    for sql in ("ALTER TABLE trip_items DROP COLUMN deleted_at", "ALTER TABLE trip_checklist_items DROP COLUMN deleted_at",
                "ALTER TABLE trip_items ALTER COLUMN day_date SET NOT NULL", "ALTER TABLE trip_items ALTER COLUMN period SET NOT NULL"):
        run_dml(sql)
    falta = {"trash_missing": ["trip_checklist_items", "trip_items"], "still_required": ["day_date", "period"]}
    assert migrate_yato_ds.main() == migrate_yato_ds.main() == {**falta, "applied": False}
    assert migrate_yato_ds.main(apply=True) == {**falta, "applied": True}
    assert migrate_yato_ds.main() == {"trash_missing": [], "still_required": [], "applied": False}
    assert len(yato.list_itinerary(viagem)["days"]) == 2
