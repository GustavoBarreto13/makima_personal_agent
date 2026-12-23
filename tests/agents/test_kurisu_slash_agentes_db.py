"""Spec 090 — ``/agente item`` no Caderno contra as tabelas REAIS dos outros agentes (PostgreSQL descartável).

O caminho inteiro da tela: buscar o item (``/akane matr``), pôr a menção na nota, ver a nota em "Citado em", ligar uma
nota ao item, escrever nela e conferir no agente, e desfazer a ligação.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_slash_agentes_db.py -v
"""

import logging
import os
import uuid

import pytest

from agents.komi import schema as komi_schema
from agents.kurisu.notes import entities as E, schema, tools as T
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

# Os agentes sem `ensure_schema` próprio têm o schema neste arquivo, o mesmo que a produção aplica.
SCHEMAS = [f"agents/{a}/schema_pg.sql" for a in ("nami", "akane", "frieren", "marin", "mai", "yato")] + [
    "agents/kaguya/schema_tasks_pg.sql"]

# agente → (tipo do item, tabela, seção livre da nota, campo do agente que a espelha)
AGENTES = {
    "akane": ("movie", "movies", "Anotações", "notes"),
    "frieren": ("book", "books", "Resenha", "review"),
    "marin": ("anime", "anime", "Resenha", "review"),
    "mai": ("series", "series", "Resenha", "review"),
}


@pytest.fixture()
def api():
    from fastapi.testclient import TestClient
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    with banco_temporario("kurisu_slash_pytest", ["agents/komi/schema_pg.sql", *SCHEMAS]):
        assert komi_schema.ensure_schema(force=True)
        schema.reset_for_tests()
        assert schema.ensure_schema(force=True)
        app.dependency_overrides[require_user] = lambda: {"email": "t@example.invalid"}
        yield TestClient(app)
        app.dependency_overrides.pop(require_user, None)


def _pedir(api, metodo, rota, **kw):
    r = api.request(metodo, f"/api{rota}", **kw)
    assert r.status_code < 300, r.text
    return r.json()


def _item(agente, titulo):
    """Cadastrar o item direto na tabela do agente (as tools buscariam capa e dados na internet)."""
    tabela = AGENTES[agente][1]
    campos = {"id": str(uuid.uuid4()), "title": titulo}
    if tabela == "books":
        campos["status"] = "lendo"
    else:
        campos["normalizado"] = titulo.lower()
    with T._cursor() as cur:
        cur.execute(f"INSERT INTO {tabela} ({', '.join(campos)}) VALUES ({', '.join(['%s'] * len(campos))})", list(campos.values()))
    return campos["id"]


def _nota(api, titulo, corpo):
    return _pedir(api, "POST", "/kurisu/notes", json={"title": titulo, "body": corpo})["note"]


def _no_agente(agente, item):
    """O que o agente guarda hoje, lido das tabelas dele."""
    tipo, _, _, campo = AGENTES[agente]
    with T._cursor() as cur:
        return E._bridge(agente, tipo).snapshot(cur, item)[campo]


@pytest.mark.parametrize("agente", sorted(AGENTES))
def test_mencao_aparece_no_item_e_some_com_a_nota(api, agente):
    tipo = AGENTES[agente][0]
    item, outro = _item(agente, "Matrix"), _item(agente, "Outra coisa")
    [achado] = _pedir(api, "GET", f"/journal/refs/search?agent={agente}&q=matr")["results"]
    assert (achado["entity_type"], achado["entity_id"], achado["label"]) == (tipo, item, "Matrix")
    assert achado["token"] == f"[Matrix]({agente}:{tipo}:{item})"
    rota = f"/kurisu/items/{agente}/{tipo}/{item}"
    nota = _nota(api, "Lista", f"# Lista\n\nrever {achado['token']} hoje\n")
    assert [m["id"] for m in _pedir(api, "GET", f"{rota}/mentions")["items"]] == [nota["id"]]
    assert _pedir(api, "GET", f"/kurisu/items/{agente}/{tipo}/{outro}/mentions")["items"] == []
    # Citar a NOTA do item com [[ ]] também conta, e a própria nota do item não se cita.
    do_item = _pedir(api, "POST", f"{rota}/note")["note"]
    citou = _nota(api, "Diário", f"# Diário\n\nli [[{do_item['path'].removesuffix('.md')}]]\n")
    assert {m["id"] for m in _pedir(api, "GET", f"{rota}/mentions")["items"]} == {nota["id"], citou["id"]}
    _pedir(api, "DELETE", f"/kurisu/notes/{nota['id']}")
    assert [m["id"] for m in _pedir(api, "GET", f"{rota}/mentions")["items"]] == [citou["id"]]


@pytest.mark.parametrize("agente", sorted(AGENTES))
def test_ligar_a_nota_leva_o_texto_ao_agente_e_a_ligacao_se_desfaz(api, agente):
    tipo, _, secao, _ = AGENTES[agente]
    item = _item(agente, "Matrix")
    antes = "# Meu Matrix\n\ntexto livre\n"
    nota = _nota(api, "Meu Matrix", antes)
    r = _pedir(api, "POST", f"/kurisu/notes/{nota['id']}/entity", json={"agent": agente, "entity_type": tipo, "entity_id": item})
    assert (r["entity"]["agent"], r["entity"]["id"]) == (agente, item) and "texto livre" in r["note"]["body_md"]
    corpo = r["note"]["body_md"].rstrip() + f"\n\n## {secao}\n\nGostei muito.\n"
    _pedir(api, "PATCH", f"/kurisu/notes/{nota['id']}", json={"body_md": corpo, "base_hash": r["note"]["content_hash"]})
    assert _no_agente(agente, item).strip() == "Gostei muito."
    with T._cursor() as cur:
        cur.execute("SELECT direction, message FROM kurisu_entity_sync_log WHERE NOT ok")
        assert cur.fetchall() == []
    # Desfazer a ligação solta a nota sem apagar o que o agente já guardou nem o que foi escrito depois.
    _pedir(api, "POST", "/kurisu/undo", json={"ids": [r["undo_id"]]})
    assert _pedir(api, "GET", f"/kurisu/notes/{nota['id']}/entity")["entity"] is None
    assert "Gostei muito." in _pedir(api, "GET", f"/kurisu/notes/{nota['id']}")["body_md"]
    assert _no_agente(agente, item).strip() == "Gostei muito."


def test_busca_de_todos_os_agentes_funciona_no_schema_real(api, caplog):
    from agents.journal.references import PROVIDERS

    with caplog.at_level(logging.WARNING):
        for p in PROVIDERS:
            assert _pedir(api, "GET", f"/journal/refs/search?agent={p.key}&q=nada")["results"] == []
    # A busca engole erro de SQL e só avisa no log: sem esta linha, uma coluna errada passaria por "nada encontrado".
    assert [r.getMessage() for r in caplog.records if r.getMessage().startswith("refs ")] == []
