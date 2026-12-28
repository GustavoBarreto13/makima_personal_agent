"""Caixa de entrada (spec 099) contra um PostgreSQL descartável: envio único, repetido, desfazer com conflito e saúde.

Execute com:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
    pytest tests/test_inbox.py -v
"""

import os

import pytest
from fastapi.testclient import TestClient

from agents.db import run_dml, run_select
from tests.agents.db_testing import banco_temporario
from tests.agents.komi_testing import SCHEMAS_COMPLETOS
from webapp.backend import inbox_store
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

client = TestClient(app, raise_server_exceptions=True)
BASE = "/api/inbox"
LINK = {"kind": "link", "title": "Um artigo", "url": "https://www.exemplo.com/artigo/?utm_source=app", "source": "exemplo.com"}


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco temporário com as tabelas dos agentes que recebem itens"""
    from agents.kurisu.notes import schema as kurisu

    with banco_temporario("inbox_pytest", [*SCHEMAS_COMPLETOS, "agents/kurisu/notes/schema_pg.sql", "webapp/backend/schema_pg.sql"]):
        kurisu.reset_for_tests()
        inbox_store._READY = False
        yield
    kurisu.reset_for_tests()
    inbox_store._READY = False


@pytest.fixture(autouse=True)
def limpo():
    """Cada teste começa com a caixa vazia"""
    for tabela in ("inbox_items", "idempotency_keys", "tasks", "kurisu_notes"):
        run_dml(f"DELETE FROM {tabela}")


def guardar(chave: str, **mudancas) -> dict:
    """Guarda um item e devolve a resposta"""
    r = client.post(BASE, json={**LINK, **mudancas}, headers={"Idempotency-Key": chave})
    assert r.status_code in (200, 201), r.text
    return r.json()


def abertos() -> list[dict]:
    """O que está na caixa agora"""
    return client.get(BASE).json()["items"]


def test_reenvio_e_link_repetido_viram_um_item_so():
    guardar("a")
    guardar("a")  # a resposta se perdeu e o aparelho mandou de novo
    outro = guardar("b", url="https://exemplo.com/artigo", title="Outro nome")
    assert outro["existing"]["id"] == "a"
    assert len(abertos()) == 1


def test_encaminhar_desfazer_e_conflito():
    guardar("a")
    r = client.post(f"{BASE}/a/send", json={"to": "task", "fields": {"title": "Ler o artigo"}})
    assert r.status_code == 200, r.text
    tarefa = r.json()["ref"]
    assert client.post(f"{BASE}/a/send", json={"to": "task"}).status_code == 409  # toque duplo não cria outra
    assert run_select("SELECT COUNT(*) AS n FROM tasks")[0]["n"] == 1
    # A tarefa mudou depois: desfazer pergunta antes de apagar o que a pessoa fez.
    run_dml("UPDATE tasks SET title = 'Ler e resumir' WHERE id = %(id)s", {"id": int(tarefa)})
    assert client.post(f"{BASE}/a/undo").status_code == 409
    assert client.post(f"{BASE}/a/undo", json={"force": True}).status_code == 200
    assert [i["id"] for i in abertos()] == ["a"]
    assert run_select("SELECT 1 FROM tasks WHERE deleted_at IS NULL") == []


def test_saude_nao_aparece_e_so_vai_para_lugar_privado():
    # O aparelho não marcou como saúde, mas o título diz que é: o servidor protege mesmo assim.
    guardar("s", kind="text", url=None, title="Laudo da colonoscopia", body="texto do laudo")
    item = abertos()[0]
    assert item["private"] and item["title"] == "Item protegido" and "laudo" not in str(item).lower()
    assert client.post(f"{BASE}/s/send", json={"to": "task"}).status_code == 400
    r = client.post(f"{BASE}/s/send", json={"to": "note"})
    assert r.status_code == 200, r.text
    assert run_select("SELECT folder FROM kurisu_notes")[0]["folder"] == "Privado"


def test_arquivar_apagar_e_formulario_do_agente():
    guardar("a")
    for passo in ("archive", "delete"):
        assert client.post(f"{BASE}/a/{passo}").status_code == 200
        assert abertos() == []
        client.post(f"{BASE}/a/undo")
        assert len(abertos()) == 1
    # Livro termina no formulário da Frieren: nada é criado aqui.
    r = client.post(f"{BASE}/a/send", json={"to": "book", "fields": {"search": "O Hobbit"}}).json()
    assert r == {"ref": None, "href": "/frieren/compartilhar/o-hobbit"}


def test_item_de_outra_conta_nao_existe():
    inbox_store.add("outra@example.com", "x", {"kind": "text", "body": "ideia"})
    assert abertos() == []
    assert client.post(f"{BASE}/x/delete").status_code == 404
