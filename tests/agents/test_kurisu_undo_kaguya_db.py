"""Spec 090 — Desfazer das tarefas aceitas no Caderno, contra o schema REAL da Kaguya (PostgreSQL descartável).

Guardrail da re-revisão: funções falsas escondem diferenças de contrato (formato de datas, mensagens de status,
lixeira). Aqui as tools da Kaguya rodam de verdade; as falhas são injetadas POR CIMA delas. O Google Calendar fica
desligado, para o teste nunca sair da máquina.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_undo_kaguya_db.py -v
"""

import os

import pytest

from agents.kaguya import gcal_sync
from agents.kaguya import tools_tasks as K
from agents.kurisu.notes import ai, journal, schema, tools as T, undo as U
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytest.fixture()
def banco(monkeypatch):
    for nome in ("push_task", "remove_task_event"):
        monkeypatch.setattr(gcal_sync, nome, lambda *a, **kw: None)
    with banco_temporario("kurisu_undo_kaguya_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql",
                                                        "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield


def _ok(r):
    assert r["status"] == "ok", r
    return r


def _aceitar():
    """Criar uma nota e aceitar duas tarefas (uma com data, outra sem); devolve ``(nota, undo_id, ids das tarefas)``."""
    nota = _ok(T.create_note("Limites", "", "# Limites\n\ntexto"))["note"]
    r = _ok(ai.accept(nota["id"], "tasks", [{"title": "Revisar limites", "due": "2099-03-01"},
                                            {"title": "Fazer lista", "due": ""}], undo=True))
    with T._cursor() as cur:
        cur.execute("SELECT changes->'tasks'->'items' AS itens FROM kurisu_undo WHERE id = %s", (r["undo_id"],))
        ids = [i["id"] for i in cur.fetchone()["itens"]]
    return nota, r["undo_id"], ids


def _vivas(ids):
    return [K.get_task(i)["status"] == "ok" for i in ids]


def _quebrar(monkeypatch, nome, na_chamada=2, como="excecao"):
    """Fazer a tool ``nome`` da Kaguya falhar da chamada ``na_chamada`` em diante, até ``monkeypatch.undo()``."""
    real, chamadas = getattr(K, nome), []

    def falha(task_id, *args, **kwargs):
        chamadas.append(task_id)
        if len(chamadas) < na_chamada:
            return real(task_id, *args, **kwargs)
        if como == "status":
            return {"status": "error", "message": "Kaguya fora do ar."}
        raise RuntimeError("Kaguya fora do ar")

    monkeypatch.setattr(K, nome, falha)


def test_ida_e_volta_com_o_schema_real(banco):
    _, undo_id, ids = _aceitar()
    d = _ok(U.undo([undo_id]))
    assert _vivas(ids) == [False, False]
    d = _ok(U.undo(d["redo_ids"]))
    assert _vivas(ids) == [True, True]
    _ok(U.undo(d["redo_ids"]))
    assert _vivas(ids) == [False, False]


# ── ressalva 1: a Kaguya falha no meio do lote ──────────────────────────────────────────────────────────────

def test_falha_no_meio_devolve_o_que_ja_tinha_sido_excluido(banco):
    nota, undo_id, ids = _aceitar()
    fixar = _ok(T.update_note(nota["id"], pinned=True, undo=True))["undo_id"]
    with pytest.MonkeyPatch.context() as mp:
        _quebrar(mp, "delete_task")
        r = U.undo([undo_id, fixar])
    assert r["status"] == "conflict" and "Kaguya" in r["message"]
    assert _vivas(ids) == [True, True]
    assert T.get_note(nota["id"])["note"]["pinned"] is True

    d = _ok(U.undo([undo_id, fixar]))
    assert _vivas(ids) == [False, False]
    _ok(U.undo(d["redo_ids"]))
    assert _vivas(ids) == [True, True]


def test_falha_no_meio_do_refazer_devolve_para_a_lixeira(banco):
    _, undo_id, ids = _aceitar()
    d = _ok(U.undo([undo_id]))
    with pytest.MonkeyPatch.context() as mp:
        _quebrar(mp, "restore_task")
        r = U.undo(d["redo_ids"])
    assert r["status"] == "conflict"
    assert _vivas(ids) == [False, False]
    _ok(U.undo(d["redo_ids"]))
    assert _vivas(ids) == [True, True]


@pytest.mark.parametrize("como", ["excecao", "status"])
def test_nem_a_devolucao_funciona_repetir_termina_e_o_refazer_nao_se_perde(banco, como):
    _, undo_id, ids = _aceitar()
    with pytest.MonkeyPatch.context() as mp:
        _quebrar(mp, "delete_task")
        _quebrar(mp, "restore_task", na_chamada=1, como=como)
        r = U.undo([undo_id])
    assert r["status"] == "conflict"
    assert sorted(_vivas(ids)) == [False, True]
    excluida = ids[_vivas(ids).index(False)]
    assert K.get_task(ids[_vivas(ids).index(True)])["title"] not in r["message"]
    assert ("Revisar limites" if excluida == ids[0] else "Fazer lista") in r["message"]

    d = _ok(U.undo([undo_id]))
    assert _vivas(ids) == [False, False]
    _ok(U.undo(d["redo_ids"]))
    assert _vivas(ids) == [True, True]


def test_falha_do_caderno_depois_da_kaguya_tambem_devolve_as_tarefas(banco, monkeypatch):
    _, undo_id, ids = _aceitar()
    monkeypatch.setattr(journal.Recorder, "save", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("falha no banco")))
    with pytest.raises(RuntimeError):
        U.undo([undo_id])
    assert _vivas(ids) == [True, True]


# ── ressalva 2: a compensação do aceite também falha ────────────────────────────────────────────────────────

@pytest.mark.parametrize("como", ["excecao", "status"])
def test_aceite_sem_registro_diz_quais_tarefas_ficaram(banco, monkeypatch, como):
    nota = _ok(T.create_note("Limites"))["note"]
    monkeypatch.setattr(journal.Recorder, "save", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("falha no banco")))
    _quebrar(monkeypatch, "delete_task", como=como)
    r = ai.accept(nota["id"], "tasks", [{"title": "Some daqui", "due": ""}, {"title": "Fica na Kaguya", "due": ""}], undo=True)
    assert r["status"] == "error"
    assert "Fica na Kaguya" in r["message"] and "Some daqui" not in r["message"]
    assert "desmanchei" not in r["message"]


# ── ressalva 3: todo redo_id devolvido muda alguma coisa ────────────────────────────────────────────────────

def test_tarefas_ja_excluidas_na_kaguya_nao_geram_refazer_oco(banco):
    _, undo_id, ids = _aceitar()
    for i in ids:
        _ok(K.delete_task(i))
    d = _ok(U.undo([undo_id]))
    assert d["redo_ids"] == []
    assert U.list_undo()["items"] == [] or all(not i["redo"] for i in U.list_undo()["items"])
    again = _ok(U.undo([undo_id]))
    assert again["duplicate"] and again["redo_ids"] == []
    assert _vivas(ids) == [False, False]
