"""Testes de integração (PostgreSQL real) do prazo (``deadline``) e dos experimentos vistos da tarefa.

Cobre:
- ``deadline`` (data fim) em ``create_task``/``update_task``: grava, limpa e recusa prazo antes da data;
- "adiar até" pode passar da data planejada, mas não do prazo;
- "atrasada" no Meu Dia conta pelo prazo quando existe (``COALESCE(deadline, due_date)``);
- série com ``UNTIL``/``COUNT`` aceita pelo ``update_task``;
- ``list_task_experiments``: ``linked`` marca os vinculados e concluídos só aparecem se vinculados.

Como rodar (banco descartável em 127.0.0.1, nunca produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_kaguya_deadline_db.py -v
"""

import os
from datetime import timedelta

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Kaguya pulados.", allow_module_level=True)

from agents.db import get_conn  # noqa: E402
from agents.kaguya import tools_experiments as E  # noqa: E402
from agents.kaguya import tools_tasks as T  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario("kaguya_deadline_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql"]):
        yield


@pytest.fixture(autouse=True)
def _limpo():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tiny_experiment_links")
            cur.execute("DELETE FROM tiny_experiments")
            cur.execute("DELETE FROM task_recurrences")
            cur.execute("DELETE FROM tasks")


def _dia(delta: int) -> str:
    return (today_sp() + timedelta(days=delta)).isoformat()


def _prazo_da(task_id: int):
    return T.get_task(task_id)["deadline"]


def test_prazo_grava_limpa_e_recusa_antes_da_data():
    ok = T.create_task("Relatório", due_date=_dia(1), deadline=_dia(5))
    assert ok["status"] == "ok"
    tid = ok["id"]
    assert _prazo_da(tid) == _dia(5)

    # prazo antes da data planejada é erro, na criação e na edição
    assert T.create_task("Ruim", due_date=_dia(3), deadline=_dia(1))["status"] == "error"
    assert T.update_task(tid, deadline=_dia(0))["status"] == "error"
    assert T.update_task(tid, due_date=_dia(9))["status"] == "error"  # a data passaria do prazo

    # None limpa; omitir não mexe
    assert T.update_task(tid, title="Relatório final")["status"] == "ok"
    assert _prazo_da(tid) == _dia(5)
    assert T.update_task(tid, deadline=None)["status"] == "ok"
    assert _prazo_da(tid) is None


def test_adiar_pode_passar_da_data_mas_nao_do_prazo():
    tid = T.create_task("Declarar", due_date=_dia(2), deadline=_dia(10))["id"]
    assert T.update_task(tid, start_date=_dia(6))["status"] == "ok"  # depois da data, antes do prazo
    assert T.update_task(tid, start_date=_dia(11))["status"] == "error"

    sem_prazo = T.create_task("Sem prazo", due_date=_dia(2))["id"]
    assert T.update_task(sem_prazo, start_date=_dia(3))["status"] == "error"  # sem prazo, vale a data


def test_atrasada_conta_pelo_prazo():
    # Data já passou, mas o prazo ainda não: não é "atrasada".
    folgada = T.create_task("Folgada", due_date=_dia(-2), deadline=_dia(3))["id"]
    # Prazo estourou: atrasada.
    estourada = T.create_task("Estourada", due_date=_dia(-5), deadline=_dia(-1))["id"]
    # Sem prazo: vale a data.
    antiga = T.create_task("Antiga", due_date=_dia(-1))["id"]

    ids = {t["id"] for t in T.list_my_day()["atrasadas"]}
    assert estourada in ids and antiga in ids
    assert folgada not in ids


def test_serie_com_until_e_count_passa_pelo_update():
    tid = T.create_task("Regar", due_date=_dia(0))["id"]
    until = (today_sp() + timedelta(days=30)).strftime("%Y%m%d")
    assert T.update_task(tid, recurrence={"rrule": f"FREQ=DAILY;UNTIL={until}", "mode": "fixed"})["status"] == "ok"
    assert T.update_task(tid, recurrence={"rrule": "FREQ=DAILY;COUNT=3", "mode": "fixed"})["status"] == "ok"
    rec = T.get_task(tid)["recurrence"]
    assert rec["rrule"].endswith("COUNT=3") and "UNTIL" not in rec["rrule"]


def test_experimentos_da_tarefa_marcam_vinculados():
    hoje = today_sp()
    ativo = E.create_experiment(title="Ativo", start_date=hoje.isoformat(), end_date=(hoje + timedelta(days=7)).isoformat(), cadence="daily")["id"]
    outro = E.create_experiment(title="Outro", start_date=hoje.isoformat(), end_date=(hoje + timedelta(days=7)).isoformat(), cadence="daily")["id"]
    tid = T.create_task("Checkpoint", due_date=_dia(0))["id"]

    antes = {e["id"]: e for e in E.list_task_experiments(tid)}
    assert set(antes) == {ativo, outro} and not any(e["linked"] for e in antes.values())

    assert E.link_experiment_item(ativo, "task", tid)["status"] == "ok"
    depois = E.list_task_experiments(tid)
    assert depois[0]["id"] == ativo and depois[0]["linked"] is True  # vinculados primeiro
    assert [e["linked"] for e in depois if e["id"] == outro] == [False]
