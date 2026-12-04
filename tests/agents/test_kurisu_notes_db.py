"""Spec 080 · fatia 1 — tools do Caderno contra um PostgreSQL descartável.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_notes_db.py -v
"""

import os
from datetime import timedelta

import pytest

from agents.kurisu.notes import rules, schema, tools as T
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco():
    with banco_temporario("kurisu_notes_pytest", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _nova(titulo="Limites", pasta="Faculdade/Cálculo", corpo=None):
    r = T.create_note(titulo, pasta, corpo)
    assert r["status"] == "ok", r
    return r["note"]


def test_criar_ler_listar(banco):
    n = _nova(corpo="# Limites\n\nAula de #cálculo sobre limites")
    assert n["path"] == "Faculdade/Cálculo/Limites.md" and n["tags"] == ["cálculo"] and n["title"] == "Limites"
    assert T.get_note(n["id"])["note"]["body_md"].startswith("# Limites")
    assert [i["id"] for i in T.list_notes(folder="Faculdade")["items"]] == [n["id"]]      # inclui subpastas
    assert [i["id"] for i in T.list_notes(tag="cálculo")["items"]] == [n["id"]]
    assert T.list_notes(untagged=True)["items"] == []


def test_caminho_unico_ganha_numero(banco):
    a, b = _nova(), _nova()
    assert a["path"] != b["path"] and b["path"].endswith("Limites (2).md")


def test_conflito_nao_sobrescreve_e_cria_copia(banco):
    n = _nova(corpo="# Aulas\n\nbase")
    ok = T.update_note(n["id"], "# Aulas\n\nA", n["content_hash"])
    assert ok["status"] == "ok"
    conflito = T.update_note(n["id"], "# Aulas\n\nB (de outra aba)", n["content_hash"])     # hash velho
    assert conflito["status"] == "conflict"
    assert "(conflito " in conflito["copy"]["path"]
    assert T.get_note(n["id"])["note"]["body_md"].endswith("A")                           # original intacta
    assert T.get_note(conflito["copy"]["id"])["note"]["body_md"].endswith("B (de outra aba)")


def test_escrever_sem_base_hash_e_erro(banco):
    assert T.update_note(_nova()["id"], "x")["status"] == "error"


def test_versoes_snapshot_por_regra_e_restaurar(banco):
    n = _nova(corpo="# V\n\num")
    r1 = T.update_note(n["id"], "# V\n\ndois", n["content_hash"])["note"]
    assert len(T.list_versions(n["id"])["items"]) == 1                                    # 1ª edição guarda o inicial
    r2 = T.update_note(n["id"], "# V\n\ntrês", r1["content_hash"])["note"]
    assert len(T.list_versions(n["id"])["items"]) == 1                                    # < 10 min, mesma origem
    r3 = T.update_note(n["id"], "# V\n\nquatro", r2["content_hash"], source="hermes")["note"]
    assert len(T.list_versions(n["id"])["items"]) == 2                                    # origem mudou
    primeira = T.list_versions(n["id"])["items"][-1]["id"]
    volta = T.restore_version(n["id"], primeira, r3["content_hash"])
    assert volta["status"] == "ok" and volta["note"]["body_md"].endswith("um")
    assert len(T.list_versions(n["id"])["items"]) == 3                                    # o texto atual não se perdeu
    assert T.restore_version(n["id"], primeira, "hash-errado")["status"] == "error"


def test_lixeira_restaurar_e_purge(banco):
    n = _nova()
    assert T.delete_note(n["id"])["status"] == "ok"
    assert T.get_note(n["id"])["status"] == "error"
    assert [i["id"] for i in T.list_trash()["items"]] == [n["id"]]
    assert T.purge_note(_nova("Outra")["id"])["status"] == "error"                        # só na lixeira
    ocupante = _nova()                                                                    # ocupa o caminho liberado
    back = T.restore_note(n["id"])
    assert back["status"] == "ok" and back["note"]["path"] != ocupante["path"]
    T.delete_note(n["id"])
    assert T.purge_note(n["id"])["status"] == "ok" and T.list_trash()["items"] == []


def test_renomear_pasta_atualiza_caminhos_e_recusa_colisao(banco):
    a = _nova("A", "Velha/Sub")
    _nova("B", "Nova")
    assert T.rename_folder("Velha", "Nova/Dentro")["status"] == "ok"
    assert T.get_note(a["id"])["note"]["path"] == "Nova/Dentro/Sub/A.md"
    assert T.rename_folder("Nova", "Nova/Dentro/Sub")["status"] == "error"                # para dentro de si mesma
    _nova("A", "X")
    _nova("A", "Y")
    assert T.rename_folder("X", "Y")["status"] == "error"                                 # colide com Y/A.md


def test_apagar_pasta_com_notas_exige_confirmacao(banco):
    n = _nova()
    assert T.delete_folder("Faculdade")["status"] == "error"
    assert T.delete_folder("Faculdade", confirm=True)["trashed"] == 1
    assert [i["id"] for i in T.list_trash()["items"]] == [n["id"]]


def test_busca_sem_acento_e_por_prefixo(banco):
    n = _nova(corpo="# Aula\n\nO cálculo diferencial estuda derivadas")
    assert [i["note"]["id"] for i in T.search_notes("calculo")["items"]] == [n["id"]]
    assert [i["note"]["id"] for i in T.search_notes("deriv")["items"]] == [n["id"]]
    assert T.search_notes("zzzz")["items"] == []
    assert [i["id"] for i in T.quick_find("aul")["items"]] == [n["id"]]


def test_arvore_e_contagens(banco):
    _nova("A", "Faculdade/Cálculo", "# A\n\n#projetos/editor")
    _nova("B", "Faculdade", "# B\n\nsem tag")
    t = T.get_tree()
    assert t["counts"] == {"all": 2, "untagged": 1, "trash": 0}
    assert t["folders"][0]["count"] == 2 and t["tags"][0]["path"] == "projetos"


def test_mover_e_fixar(banco):
    n = _nova()
    m = T.move_note(n["id"], "Outra/Pasta", "Novo nome")
    assert m["note"]["path"] == "Outra/Pasta/Novo nome.md"
    assert T.update_note(n["id"], pinned=True)["note"]["pinned"] is True
    assert T.list_notes()["items"][0]["pinned"] is True
