"""Modo sem internet (spec 102): a lista do que vai para o aparelho e o pedido em lote."""

import os

import pytest
from fastapi.testclient import TestClient

from webapp.backend import offline_catalog as cat
from webapp.backend.deps import require_user
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="precisa do Postgres de teste")


@pytest.fixture
def client():
    app.dependency_overrides[require_user] = lambda: {"email": "a@b.c", "name": "A"}
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def task():
    """Uma tarefa de teste, apagada no fim."""
    from agents.db import get_conn
    from agents.kaguya.tools_tasks import create_task

    made = create_task(title="Comprar pilhas sem internet")
    yield made["id"]
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM task_activity WHERE task_id = %s", (made["id"],))
        cur.execute("DELETE FROM tasks WHERE id = %s", (made["id"],))


def test_indice_traz_todos_os_agentes_e_so_o_item_mudado_troca_de_versao(client, task):
    from agents.kaguya.tools_tasks import update_task

    before = client.get("/api/offline/manifest").json()["agents"]
    assert set(before) == set(cat.CATALOG)
    assert [a for a, v in before.items() if v.get("error")] == []
    update_task(task_id=task, title="Comprar pilhas AA")
    after = client.get("/api/offline/manifest").json()["agents"]
    item = f"/api/tasks/{task}"
    assert before["kaguya"]["entries"][item] != after["kaguya"]["entries"][item]
    assert before["kaguya"]["entries"]["/api/tasks/sidebar"] != after["kaguya"]["entries"]["/api/tasks/sidebar"]
    assert before["frieren"] == after["frieren"]


def test_lote_responde_igual_a_tela(client, task):
    paths = [f"/api/tasks/{task}", "/api/tasks/sidebar", "/api/finances/accounts", "/api/maomao/bottles"]
    got = client.post("/api/offline/batch", json={"paths": paths}).json()
    assert {e["path"] for e in got["entries"]} == set(paths) and got["gone"] == []
    for e in got["entries"]:
        assert e["data"] == client.get(e["path"]).json()


def test_lote_recusa_o_que_nao_esta_na_lista(client):
    for path in ("/api/devices", "/api/chat/sessions", "/api/offline/manifest", "/auth/me", "//outro.site/api/tasks", "/api/tasks/../devices",
                 "/api/finances/transactions?start_date=2001-01-01"):
        assert client.post("/api/offline/batch", json={"paths": [path]}).status_code == 400, path


def test_agente_com_erro_nao_derruba_os_outros(client, monkeypatch):
    def broken(_today):
        raise RuntimeError("tabela sumiu")

    monkeypatch.setitem(cat.CATALOG, "frieren", (cat.Group("books", broken),))
    agents = client.get("/api/offline/manifest").json()["agents"]
    assert agents["frieren"] == {"error": True} and agents["kaguya"]["entries"]


def test_todos_os_enderecos_da_lista_abrem(client):
    """Erro de digitação num endereço só apareceria no celular, sem internet: aqui cada um é aberto de verdade."""
    agents = client.get("/api/offline/manifest").json()["agents"]
    bad = {}
    for found in agents.values():
        for path in found["entries"]:
            status = client.get(path).status_code
            if status != 200:
                bad[path] = status
    assert bad == {}


def test_busca_sem_internet_segue_as_exclusoes_de_hoje(client, task):
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE tasks SET privada = TRUE WHERE id = %s", (task,))
    items = client.get("/api/offline/index").json()["items"]
    assert not [i for i in items if i["kind"] == "task" and i["ref_id"] == str(task)]
    assert not [i for i in items if i["agent"] in ("violet", "maomao")]
    assert not [i for i in client.get("/api/offline/index?hide=kaguya").json()["items"] if i["agent"] == "kaguya"]
