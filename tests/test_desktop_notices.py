"""Makima Desktop (spec 093) contra um PostgreSQL descartável: entrega única, Desfazer do aviso e pausa do foco.

Execute com:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
    pytest tests/test_desktop_notices.py -v
"""

import os
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from agents.db import run_dml, run_select
from agents.kaguya import tools_focus, tools_tasks
from agents.kaguya.tz import today_sp
from notifications import desktop, prefs, store
from tests.agents.db_testing import banco_temporario
from tests.agents.komi_testing import SCHEMAS_COMPLETOS
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")
client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco temporário com tarefas, foco e a Central"""
    with banco_temporario("desktop_notices_pytest", [*SCHEMAS_COMPLETOS, "notifications/schema_pg.sql"]):
        yield


@pytest.fixture(autouse=True)
def limpo():
    """Cada teste começa sem avisos, tarefas nem foco"""
    for tabela in ("notifications", "notification_prefs", "focus_sessions", "tasks"):
        run_dml(f"DELETE FROM {tabela}")


def test_cada_computador_recebe_uma_vez_e_so_o_que_a_central_permite():
    store.record("reminder", "Reunião", "Às 10h", action={"kind": "task", "id": 7, "actions": ["complete", "tomorrow"]})
    lido = store.record("reminder", "Já lido no celular", "x")
    run_dml("UPDATE notifications SET read_at = NOW() WHERE id = %(id)s", {"id": lido})
    antigo = store.record("reminder", "De ontem", "x")
    run_dml("UPDATE notifications SET created_at = NOW() - INTERVAL '1 day' WHERE id = %(id)s", {"id": antigo})

    primeira = desktop.claim("pc-1")
    assert [i["title"] for i in primeira] == ["Reunião"]
    assert [a["label"] for a in primeira[0]["actions"]] == ["Concluir", "Amanhã"] and primeira[0]["token"]
    assert desktop.claim("pc-1") == []
    assert len(desktop.claim("pc-2")) == 1

    prefs.set_channels("reminder", [])
    store.record("reminder", "Canal desligado", "x")
    assert desktop.claim("pc-1") == []


def test_durante_o_foco_so_lembrete_passa_e_o_resto_espera():
    sessao = tools_focus.start_session(focus_min=25)
    store.record("reminder", "Reunião", "x")
    store.record("infra_alerta", "Deploy", "x")
    prefs.set_channels("infra_alerta", ["push"])
    assert [i["title"] for i in desktop.claim("pc-1")] == ["Reunião"]
    tools_focus.finish_session(sessao["id"])
    assert [i["title"] for i in desktop.claim("pc-1")] == ["Deploy"]


def acao(token, action):
    """Tocar num botão do aviso"""
    return client.post("/api/push/action", json={"token": token, "action": action})


@pytest.mark.parametrize("action", ["complete", "tomorrow"])
def test_desfazer_do_aviso_vale_uma_vez(action):
    from webapp.backend.push_actions import sign_action_token

    # Longe de hoje: numa data que já é amanhã, "Amanhã" não mudaria nada
    dia = (today_sp() + timedelta(days=5)).isoformat()
    tarefa = tools_tasks.create_task("Regar", due_date=dia, due_time="10:00", recurrence={"rrule": "FREQ=DAILY", "mode": "fixed"})
    id = tarefa.get("task_id") or tarefa["id"]
    estado = "SELECT id, due_date, due_time, completed_at FROM tasks WHERE deleted_at IS NULL ORDER BY id"
    antes = run_select(estado)
    feito = acao(sign_action_token(id), action).json()
    assert run_select(estado) != antes
    assert acao(feito["undo_token"], feito["undo_action"]).status_code == 200
    assert run_select(estado) == antes
    # Segundo toque: a tarefa já voltou, e nada muda
    assert acao(feito["undo_token"], feito["undo_action"]).status_code == 409
    assert run_select(estado) == antes


def test_trocar_o_tempo_do_foco_nunca_acaba_no_passado_e_o_desfazer_devolve():
    id = tools_focus.start_session(focus_min=25)["id"]
    run_dml("UPDATE focus_sessions SET started_at = now() - INTERVAL '10 minutes 30 seconds' WHERE id = %(id)s", {"id": id})
    assert tools_focus.set_duration(id, 40)["remaining_sec"] == pytest.approx(29.5 * 60, abs=5)
    # Menos do que já passou: vira o próximo minuto cheio, e o foco continua aberto
    curto = tools_focus.set_duration(id, 3)
    assert (curto["duration_planned_min"], curto["phase"]) == (11, "foco")
    # Desfazer é mandar a duração antiga. Pausado, continua pausado
    tools_focus.pause_session(id, True)
    voltou = tools_focus.set_duration(id, 25)
    assert voltou["paused_at"] and voltou["remaining_sec"] == pytest.approx(14.5 * 60, abs=5)
    tools_focus.discard_session(id)
    assert tools_focus.set_duration(id, 25)["status"] == "error"


def test_cronometro_mede_sem_fim_e_o_esquecido_ou_descartado_some_da_conta():
    def cronometrar(nome, minutos):
        id = tools_focus.start_session(count_up=True, activity={"kind": "free", "ref": nome})["id"]
        run_dml("UPDATE focus_sessions SET started_at = now() - %(m)s * INTERVAL '1 minute' WHERE id = %(id)s", {"id": id, "m": minutos})
        return id

    # Três horas depois continua aberto, e o tempo inteiro vale
    id = cronometrar("Lavar louça", 180)
    aberta = tools_focus.get_active_session()
    assert aberta["count_up"] and aberta["elapsed_sec"] == pytest.approx(180 * 60, abs=5)
    assert tools_focus.set_duration(id, 30)["phase"] == "foco"  # um aparelho com o app antigo não encerra o cronômetro
    assert tools_focus.finish_session(id)["session"]["duration_focused_min"] == 180
    for minutos in (20, 22):
        tools_focus.finish_session(cronometrar("lavar louça", minutos))
    # O dia fora do comum não muda a resposta
    assert tools_focus.list_timed() == [{"name": "lavar louça", "minutes": 22, "times": 3}]
    # Descartado e esquecido: não viram tempo nem desistência
    tools_focus.cancel_session(cronometrar("Lavar louça", 5))
    cronometrar("Lavar louça", 13 * 60)
    assert tools_focus.get_active_session() is None
    hoje = tools_focus.get_focus_stats("2000-01-01", today_sp().isoformat())["outcome"]
    assert (hoje["completed"], hoje["cancelled"], hoje["abandoned"]) == (3, 0, 0)
    assert tools_focus.list_timed()[0]["times"] == 3


def test_foco_pausado_nao_conta_o_tempo_parado():
    id = tools_focus.start_session(focus_min=25)["id"]
    run_dml("UPDATE focus_sessions SET started_at = now() - INTERVAL '10 minutes' WHERE id = %(id)s", {"id": id})
    assert tools_focus.pause_session(id, True)["paused_at"]
    # Uma hora parado: sem a pausa, a sessão já teria sido encerrada como abandonada
    run_dml("UPDATE focus_sessions SET started_at = started_at - INTERVAL '1 hour', paused_at = paused_at - INTERVAL '1 hour' WHERE id = %(id)s", {"id": id})
    assert tools_focus.get_active_session()["remaining_sec"] == pytest.approx(15 * 60, abs=5)
    voltou = tools_focus.pause_session(id, False)
    assert voltou["paused_at"] is None and voltou["remaining_sec"] == pytest.approx(15 * 60, abs=5)
    assert tools_focus.finish_session(id)["session"]["duration_focused_min"] == 10


@pytest.mark.parametrize("antes", [None, 30.0])
def test_desfazer_a_conclusao_volta_o_foco_e_o_habito(antes):
    from agents.kaguya import tools_habits

    habito = run_select("INSERT INTO habits (name) VALUES ('Ler') RETURNING id")[0]["id"]
    if antes is not None:
        tools_habits.check_in(habito, value=antes)
    marcado = f"SELECT value FROM habit_checkins WHERE habit_id = {habito}"
    estado = run_select(marcado)
    id = tools_focus.start_session(habit_id=habito, focus_min=25)["id"]
    run_dml("UPDATE focus_sessions SET started_at = now() - INTERVAL '10 minutes' WHERE id = %(id)s", {"id": id})
    fim = tools_focus.finish_session(id)["session"]
    assert fim["habit_checked_in"]
    assert tools_focus.reopen_session(id, fim["check_in_before"])["remaining_sec"] == pytest.approx(15 * 60, abs=5)
    assert run_select(marcado) == estado
    # Segundo toque: o foco já voltou, e nada muda
    assert tools_focus.reopen_session(id, fim["check_in_before"])["status"] == "error"


def _sessao(id):
    """O que ficou gravado de um foco"""
    return run_select("SELECT outcome, EXTRACT(EPOCH FROM ended_at - started_at) / 60 AS minutos FROM focus_sessions WHERE id = %(id)s", {"id": id})[0]


@pytest.mark.parametrize("como, minutos, desfecho", [
    ("sozinho", 31, "completed"), ("desistir", 27, "completed"), ("outro", 27, "completed"), ("desistir", 20, "cancelled"),
])
def test_quem_chega_ao_fim_do_foco_concluiu_mesmo_sem_tocar_em_nada(como, minutos, desfecho):
    habito = run_select("INSERT INTO habits (name) VALUES ('Estudar') RETURNING id")[0]["id"]
    id = tools_focus.start_session(habit_id=habito, focus_min=25, break_min=5)["id"]
    run_dml(f"UPDATE focus_sessions SET started_at = now() - INTERVAL '{minutos} minutes' WHERE id = %(id)s", {"id": id})
    if como == "sozinho":
        assert tools_focus.get_active_session() is None
    elif como == "desistir":
        tools_focus.cancel_session(id)
    else:
        tools_focus.start_session(force=True)
    gravado = _sessao(id)
    assert gravado["outcome"] == desfecho and float(gravado["minutos"]) == pytest.approx(min(minutos, 25), abs=0.1)
    # O hábito ligado ao foco só é marcado quando ele chega ao fim
    assert len(run_select(f"SELECT 1 FROM habit_checkins WHERE habit_id = {habito}")) == (desfecho == "completed")


def test_sair_do_app_com_a_trava_vale_na_hora_da_saida_e_tem_desfazer():
    from webapp.backend import widget_content

    id = tools_focus.start_session(focus_min=25)["id"]
    # Saiu aos 21 minutos, e o celular só teve internet 5 minutos depois: não pode virar foco concluído
    run_dml("UPDATE focus_sessions SET started_at = now() - INTERVAL '26 minutes' WHERE id = %(id)s", {"id": id})
    saiu = widget_content.leave_focus(id, widget_content.now_sp() - timedelta(minutes=5))
    assert _sessao(id)["outcome"] == "cancelled"
    widget_content.undo("teste@exemplo.com", **saiu["undo"])
    assert tools_focus.get_active_session()["remaining_sec"] == pytest.approx(4 * 60, abs=5)
    # Pausado em outro aparelho: sair do app não encerra nada
    tools_focus.pause_session(id, True)
    with pytest.raises(widget_content.WidgetError):
        widget_content.leave_focus(id, widget_content.now_sp())
    assert tools_focus.get_active_session()["paused_at"]
