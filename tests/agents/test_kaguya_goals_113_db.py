"""Metas e experimentos no banco (spec 113): gravação, Desfazer e o que não pode sair da Makima.

Como rodar (banco descartável, nunca produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_kaguya_goals_113_db.py -v
"""

import os
from datetime import timedelta

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Kaguya pulados.", allow_module_level=True)

from agents.db import get_conn, run_select  # noqa: E402
from agents.kaguya import hermes_goals as H  # noqa: E402
from agents.kaguya import tools_experiments as E  # noqa: E402
from agents.kaguya import tools_goals as G  # noqa: E402
from agents.kaguya.experiment_adherence import monday_of  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario("kaguya_goals_113_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql",
                                                      "agents/kaguya/schema_tasks_pg.sql"]):  # 2x: pode rodar de novo
        yield


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    monkeypatch.setenv("GCAL_SYNC_ENABLED", "false")
    E._last_close_day = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("TRUNCATE goals, tiny_experiments, tasks RESTART IDENTITY CASCADE")


def _dia(n):
    return (today_sp() + timedelta(days=n)).isoformat()


def _meta(**kw):
    res = G.create_goal(**{"title": "ler 3 vezes por semana", "deadline": _dia(90), **kw})
    assert res["status"] == "ok", res
    return res["id"]


def _experimento(inicio=-1, fim=3, **kw):
    res = E.create_experiment(title="Eu vou ler", start_date=_dia(inicio), end_date=_dia(fim), **kw)
    assert res["status"] == "ok", res
    return res["id"], res.get("task_id")


def test_o_texto_fica_igual_e_editar_volta_atras():
    texto = "  Ler 3x, sem pressa…  "
    gid = _meta(title=texto, value_area="educacao", weekly_target=3, minimum_text="1 página")
    assert G.get_goal(gid)["title"] == texto
    antes = G.update_goal(gid, title="outra", weekly_target=None, deadline=_dia(10))["previous"]
    assert G.get_goal(gid)["weekly_target"] is None
    G.update_goal(gid, **antes)
    meta = G.get_goal(gid)
    assert (meta["title"], meta["weekly_target"], meta["deadline"]) == (texto, 3, _dia(90))
    assert G.update_goal(gid, value_area="inventada")["status"] == "error"


def test_excluir_e_restaurar_traz_tudo():
    gid = _meta()
    G.add_milestone(gid, "primeiro livro")
    G.log_goal(gid)
    eid, _ = _experimento(goal_id=gid)
    G.delete_goal(gid)
    assert G.list_goals(True, True) == [] and E.get_experiment(eid)["goal_id"] is None
    assert G.restore_goal(gid)["status"] == "ok"
    meta = G.get_goal(gid)
    assert (len(meta["milestones"]), meta["total_done"], len(meta["movements"]["experiments"])) == (1, 1, 1)


def test_registro_do_dia_e_desfazer():
    gid = _meta()
    assert G.log_goal(gid, kind="minimum")["previous"] is None
    res = G.log_goal(gid)                       # fez o completo no mesmo dia
    assert res["previous"] == "minimum"
    G.log_goal(gid, kind="minimum")             # o mínimo não rebaixa o completo
    assert (G.get_goal(gid)["total_done"], G.get_goal(gid)["logged_today"]) == (1, "normal")
    G.remove_goal_log(gid, _dia(0), restore=res["previous"])
    assert G.get_goal(gid)["logged_today"] == "minimum"
    G.remove_goal_log(gid, _dia(0))
    assert G.get_goal(gid)["total_done"] == 0
    assert G.log_goal(gid, _dia(1))["status"] == "error"


def test_semana_dificil_so_na_atual_e_na_passada():
    gid, segunda = _meta(weekly_target=3), monday_of(today_sp())
    res = G.set_goal_week(gid, segunda.isoformat(), hard=True)
    assert res["previous"] == {"hard": False, "note": None}
    G.log_goal(gid)
    assert G.get_goal(gid)["week"]["cared"] is True
    G.set_goal_week(gid, segunda.isoformat(), **res["previous"])
    assert G.get_goal(gid)["week"]["hard"] is False
    assert G.set_goal_week(gid, (segunda - timedelta(days=7)).isoformat(), note="viagem")["status"] == "ok"
    assert G.set_goal_week(gid, (segunda - timedelta(days=14)).isoformat(), hard=True)["status"] == "error"


def test_deixar_ir_dispensar_e_desfazer():
    gid = _meta()
    dispensa = G.review_goal(gid)
    G.update_goal(gid, deadline=_dia(30))
    G.undo_goal_review(gid, dispensa["review_id"])
    assert G.get_goal(gid)["deadline"] == _dia(30)      # desfazer a dispensa não mexe no prazo
    primeira = G.review_goal(gid, decision="continue", new_deadline=_dia(60))
    ultima = G.review_goal(gid, decision="let_go", note="já deu o que tinha que dar")
    assert G.list_goals() == []
    assert G.undo_goal_review(gid, primeira["review_id"])["status"] == "error"
    G.undo_goal_review(gid, ultima["review_id"])
    G.undo_goal_review(gid, primeira["review_id"])
    meta = G.get_goal(gid)
    assert (meta["status"], meta["outcome"], meta["deadline"]) == ("active", None, _dia(30))


def test_encerrar_sem_escrever_e_reabrir_com_a_tarefa():
    eid, tid = _experimento(inicio=0, create_task=True)
    assert E.log_experiment(eid, _dia(0), True, feeling=4)["status"] == "ok"
    viva = E.get_experiment(eid)["task"]["id"]
    assert E.review_experiment(eid, "pivot")["status"] == "ok"
    assert run_select("SELECT deleted_at IS NOT NULL AS fora FROM tasks WHERE id = %(i)s", {"i": viva})[0]["fora"]
    assert E.reopen_experiment(eid)["status"] == "ok"
    exp = E.get_experiment(eid)
    assert (exp["status"], exp["verdict"], exp["periods_done"], exp["task"]["id"]) == ("active", None, 1, viva)
    assert run_select("SELECT active FROM task_recurrences WHERE task_id = %(i)s", {"i": viva})[0]["active"]


def test_rascunho_e_saude_ficam_fora_do_que_sai():
    _meta(title="rascunho", value_area="lazer", draft=True)
    aberta = _meta(title="ler", value_area="lazer")
    segredo = _meta(title="SEGREDO", value_area="saude")
    _meta(title="não sei")
    _experimento(goal_id=segredo, hypothesis="SEGREDO")
    assert [g["id"] for g in H.goals_for_auto()] == [aberta] and H.experiments_for_auto() == []
    fora = str([H.list_goals(True, True), H.get_goal(segredo), H.list_experiments(), H.get_experiment(1),
                H.list_experiments_due_today(), H.update_goal(segredo, why="x")])
    assert "SEGREDO" not in fora and "Item de saúde" in fora
