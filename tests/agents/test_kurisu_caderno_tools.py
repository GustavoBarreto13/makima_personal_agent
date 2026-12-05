"""Spec 080 · fatia 6 — tools do Caderno para o Hermes e o exporter `caderno` do RAG.

As validações rodam sem banco; o resto roda contra um PostgreSQL descartável:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_caderno_tools.py -v
"""

import os

import pytest

from agents.kurisu import caderno_tools as C


def test_registrada_so_no_host_mcp():
    from agents.kurisu.toolset import TOOLS as ADK_TOOLS
    from mcp_servers.makima.registry import DOMAINS
    for t in C.CADERNO_TOOLS:
        assert t in DOMAINS["kurisu"]
        assert t not in ADK_TOOLS            # a Kurisu legada (ADK) continua somente leitura


def test_nomes_unicos_no_dominio_kurisu():
    from mcp_servers.makima.registry import DOMAINS
    nomes = [t.__name__ for t in DOMAINS["kurisu"]]
    assert len(nomes) == len(set(nomes))


def test_validacoes_sem_banco():
    assert C.buscar_notas("  ")["status"] == "error"
    assert C.criar_nota("  ")["status"] == "error"
    assert C.anexar_na_nota("x", " ")["status"] == "error"
    assert C.anexar_na_nota_do_dia(" ")["status"] == "error"


db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    from agents.kurisu.notes import schema
    from tests.agents.db_testing import banco_temporario
    with banco_temporario("kurisu_caderno_tools_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


@db
def test_criar_buscar_ler_e_anexar(banco):
    from agents.kurisu.notes import tools as T
    c = C.criar_nota("Reunião com o contador", "Falar do imposto de renda.", "Trabalho")
    assert c["status"] == "ok" and c["path"] == "Trabalho/Reunião com o contador.md"

    achou = C.buscar_notas("imposto")
    assert [i["id"] for i in achou["items"]] == [c["id"]]

    por_nome = C.ler_nota("Reunião com o contador")
    assert por_nome["status"] == "ok" and "imposto de renda" in por_nome["text"] and por_nome["id"] == c["id"]
    assert C.ler_nota(c["path"])["id"] == c["id"]
    assert C.ler_nota("nota que não existe")["status"] == "error"

    a = C.anexar_na_nota(c["id"], "- ligar sexta")
    assert a["status"] == "ok"
    corpo = T.get_note(c["id"])["note"]["body_md"]
    assert corpo.startswith("# Reunião com o contador") and corpo.rstrip().endswith("- ligar sexta")      # só acrescentou


@db
def test_nome_repetido_nao_sobrescreve(banco):
    a = C.criar_nota("Ideia", "um")
    b = C.criar_nota("Ideia", "dois")
    assert a["path"] != b["path"] and b["path"].endswith("(2).md")


@db
def test_nota_do_dia_cria_e_acrescenta(banco):
    r1 = C.anexar_na_nota_do_dia("primeira ideia", "2026-12-05")
    r2 = C.anexar_na_nota_do_dia("segunda ideia", "2026-12-05")
    assert r1["status"] == "ok" and r1["id"] == r2["id"] and r1["path"] == "Notas do dia/2026-12-05.md"
    texto = C.ler_nota(r1["id"])["text"]
    assert texto.index("primeira ideia") < texto.index("segunda ideia")


@db
def test_exporter_caderno_filtra_e_nomeia_pelo_id(banco):
    from agents.db import get_conn
    from agents.kurisu.memory.exporters import export_caderno
    from agents.kurisu.notes import tools as T
    n = T.create_note(title="Foco", body="# Foco\n\nFoco vem de treino diário e de dormir bem, sempre.\n")["note"]
    T.create_note(title="Curta", body="# Curta\n\nx\n")
    T.create_note(title="Modelo X", folder="Modelos", body="# Modelo X\n\nTexto longo o bastante para entrar no corpus.\n")
    apagada = T.create_note(title="Lixo", body="# Lixo\n\nTexto longo o bastante para entrar no corpus, mas apagada.\n")["note"]
    T.delete_note(apagada["id"])
    with get_conn() as conn, conn.cursor() as cur:
        docs = export_caderno(cur, None)
    assert [d.source_ref for d in docs] == [f"note:{n['id']}"]
    assert docs[0].domain == "caderno" and "Foco vem de treino" in docs[0].texto and docs[0].texto.startswith("Nota do Caderno: Foco")
