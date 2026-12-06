"""Spec 080 · fatia 3 — tool `anotar_no_item` do Hermes (acrescenta texto à nota de um item).

As validações rodam sem banco; o caminho feliz roda contra um PostgreSQL descartável:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_item_note_tools.py -v
"""

import os
import uuid

import pytest

from agents.kurisu import item_note_tools as N


# ── validações (sem banco) ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("agente,tipo", [("nami", "transaction"), ("frieren", "movie"), ("", ""), ("akane", "book")])
def test_tipo_sem_nota_e_recusado(agente, tipo):
    r = N.anotar_no_item(agente, tipo, "1", "oi")
    assert r["status"] == "error" and "Combinações válidas" in r["message"]


def test_exige_id_e_texto():
    assert N.anotar_no_item("frieren", "book", " ", "oi")["status"] == "error"
    assert N.anotar_no_item("frieren", "book", "1", "  ")["status"] == "error"


def test_secao_invalida_para_o_tipo():
    r = N.anotar_no_item("akane", "movie", "1", "oi", secao="resenha")   # filme não tem resenha
    assert r["status"] == "error" and "anotacoes" in r["message"]
    assert N.anotar_no_item("komi", "person", "1", "oi", secao="sessao")["status"] == "error"
    assert N.anotar_no_item("frieren", "book", "1", "oi", secao="marcacoes")["status"] == "error"


def test_data_so_vale_para_sessao():
    r = N.anotar_no_item("frieren", "book", "1", "oi", secao="resenha", data="2026-01-02")
    assert r["status"] == "error" and "sessao" in r["message"]


def test_komi_ganha_marcador_de_lista():
    # A Komi só lê itens de lista (`- …`) da seção; parágrafo solto ficaria só na nota.
    assert N._as_list_items("gosta de café\n\n  - sem açúcar\nodeia fila") == "- gosta de café\n- sem açúcar\n- odeia fila"
    assert N._as_list_items("* já é item") == "* já é item"


def test_registrada_so_no_host_mcp():
    from agents.kurisu.toolset import TOOLS as ADK_TOOLS
    from mcp_servers.makima.registry import DOMAINS
    assert N.anotar_no_item in DOMAINS["kurisu"]
    assert N.anotar_no_item not in ADK_TOOLS     # a Kurisu legada continua somente leitura


# ── contra o banco ──────────────────────────────────────────────────────────────────────────────────────────

db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    from agents.kurisu.notes import schema
    from tests.agents.db_testing import banco_temporario
    with banco_temporario("kurisu_item_note_tools_pytest", ["agents/frieren/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _sql(sql, params=()):
    from agents.db import get_conn
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:  # noqa: BLE001 — comando sem resultado
            return []


@db
def test_acrescenta_na_resenha_sem_apagar_e_espelha_no_livro(banco):
    bid = str(uuid.uuid4())
    _sql("INSERT INTO books (id, title, status, notes) VALUES (%s, 'Duna', 'lendo', 'Primeira.')", (bid,))
    r = N.anotar_no_item("frieren", "book", bid, "Segunda.")
    assert r["status"] == "ok" and r["section"] == "Resenha"
    assert r["text"] == "Primeira.\n\nSegunda."
    assert _sql("SELECT notes FROM books WHERE id = %s", (bid,))[0][0] == "Primeira.\n\nSegunda."
    N.anotar_no_item("frieren", "book", bid, "Terceira.")
    assert _sql("SELECT notes FROM books WHERE id = %s", (bid,))[0][0] == "Primeira.\n\nSegunda.\n\nTerceira."


@db
def test_item_inexistente_devolve_erro(banco):
    r = N.anotar_no_item("frieren", "book", str(uuid.uuid4()), "oi")
    assert r["status"] == "error"


@db
def test_sessao_sem_leitura_no_dia_fica_na_nota_e_avisa(banco):
    bid = str(uuid.uuid4())
    _sql("INSERT INTO books (id, title, status) VALUES (%s, 'Duna', 'lendo')", (bid,))
    r = N.anotar_no_item("frieren", "book", bid, "Capítulo bom.", secao="sessao", data="2026-03-04")
    assert r["status"] == "ok"
    assert r["warnings"], "devia avisar que não há leitura nesse dia"
    assert _sql("SELECT COUNT(*) FROM reading_logs WHERE book_id = %s", (bid,))[0][0] == 0   # nada criado no agente
