"""Testes de integração (PostgreSQL real): check-in de experimento = ocorrência da tarefa recorrente.

Modelo (substitui os antigos vínculos N:N de ``tiny_experiment_links``): um experimento tem no
máximo UMA tarefa recorrente (``tiny_experiments.series_id`` = ``tasks.series_id``) e cada
ocorrência é o check-in do período do seu vencimento — feito (concluída) ou não feito (fechada
como ``skipped`` quando o período passa).

Cobre:
- criar com a tarefa (regra ``fixed`` com ``UNTIL``, ``series_id`` nos dois, vencimento no início);
- concluir uma ocorrência marca o período do VENCIMENTO, inclusive concluída com atraso;
- reabrir desfaz o check-in (apaga sem reflexão; com nota vira "não fiz");
- "não feito" automático: dias perdidos viram logs ``done=false`` + ocorrências ``skipped``;
- pausado avança a série sem registrar;
- corrigir à mão ("fiz" num período fechado) troca o ``skipped``; "fiz" no período aberto conclui;
- mudar as datas reescreve o ``UNTIL``; concluir o experimento encerra a série;
- usar uma tarefa existente (attach) e desvincular (detach).

Como rodar (banco descartável, nunca produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_kaguya_experiment_series_db.py -v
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
    with banco_temporario("kaguya_exp_series_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql"]):
        yield


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    monkeypatch.setenv("GCAL_SYNC_ENABLED", "false")
    E._last_close_day = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tiny_experiment_logs")
            cur.execute("DELETE FROM tiny_experiments")
            cur.execute("DELETE FROM task_recurrences")
            cur.execute("DELETE FROM task_activity")
            cur.execute("DELETE FROM tasks")


def _dia(offset):
    return today_sp() + timedelta(days=offset)


def _criar(start=0, end=4, cadence="daily", com_tarefa=True):
    res = E.create_experiment(title="Vou acordar cedo", start_date=_dia(start).isoformat(),
                              end_date=_dia(end).isoformat(), cadence=cadence, create_task=com_tarefa)
    assert res["status"] == "ok", res
    return res["id"], res.get("task_id")


def _q(sql, params=()):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def _logs(exp_id):
    return {r[0]: (r[1], r[2]) for r in _q(
        "SELECT period_date, done, task_id FROM tiny_experiment_logs WHERE experiment_id = %s", (exp_id,))}


def _abertas(exp_id):
    return _q("SELECT t.id, t.due_date FROM tasks t JOIN tiny_experiments e ON e.series_id = t.series_id "
              "WHERE e.id = %s AND t.completed_at IS NULL AND t.deleted_at IS NULL ORDER BY t.due_date", (exp_id,))


def test_criar_com_tarefa_grava_serie_e_regra_com_until():
    exp_id, tid = _criar(0, 4)
    (serie_exp,), = _q("SELECT series_id FROM tiny_experiments WHERE id = %s", (exp_id,))
    (serie_t, due), = _q("SELECT series_id, due_date FROM tasks WHERE id = %s", (tid,))
    assert serie_exp == serie_t and due == _dia(0)
    (rrule, mode, anchor), = _q("SELECT rrule, mode, anchor_date FROM task_recurrences WHERE task_id = %s", (tid,))
    assert rrule == f"FREQ=DAILY;UNTIL={_dia(4).strftime('%Y%m%d')}" and mode == "fixed" and anchor == _dia(0)
    assert E.get_experiment(exp_id)["task"]["id"] == tid


def test_semanal_repete_no_dia_da_semana_do_inicio():
    _, tid = _criar(0, 20, cadence="weekly")
    (rrule,), = _q("SELECT rrule FROM task_recurrences WHERE task_id = %s", (tid,))
    assert rrule.startswith("FREQ=WEEKLY;BYDAY=") and "UNTIL=" in rrule


def test_sem_tarefa_continua_manual():
    exp_id, tid = _criar(com_tarefa=False)
    assert tid is None and E.get_experiment(exp_id)["has_task"] is False


def test_concluir_marca_o_periodo_do_vencimento_e_gera_a_proxima():
    exp_id, tid = _criar(0, 4)
    res = T.complete_task(tid)
    assert res["status"] == "ok" and res["next_due_date"] == _dia(1).isoformat()
    assert _logs(exp_id) == {_dia(0): (True, tid)}


def test_concluir_com_atraso_marca_o_dia_certo_e_o_meio_vira_nao_fiz():
    exp_id, tid = _criar(-3, 4)
    T.complete_task(tid)  # ocorrência de 3 dias atrás
    assert _logs(exp_id)[_dia(-3)] == (True, tid)
    E.close_missed_experiment_occurrences(force=True)
    logs = _logs(exp_id)
    assert logs[_dia(-2)][0] is False and logs[_dia(-1)][0] is False
    assert [d for _, d in _abertas(exp_id)] == [_dia(0)]  # a de hoje está viva


def test_reabrir_sem_reflexao_apaga_o_check_in():
    exp_id, tid = _criar(0, 4)
    T.complete_task(tid)
    T.reopen_task(tid)
    assert _logs(exp_id) == {}


def test_reabrir_com_nota_preserva_e_vira_nao_fiz():
    exp_id, tid = _criar(0, 4)
    T.complete_task(tid)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tiny_experiment_logs SET note = 'acordei 6h' WHERE experiment_id = %s", (exp_id,))
    T.reopen_task(tid)
    assert _logs(exp_id) == {_dia(0): (False, tid)}


def test_nao_feito_automatico_fecha_os_dias_perdidos():
    exp_id, tid = _criar(-3, 4)
    res = E.close_missed_experiment_occurrences(force=True)
    assert res["skipped"] == 3
    logs = _logs(exp_id)
    assert {d: v[0] for d, v in logs.items()} == {_dia(-3): False, _dia(-2): False, _dia(-1): False}
    (n_skipped,), = _q("SELECT count(*) FROM tasks WHERE skipped AND completed_at IS NOT NULL")
    assert n_skipped == 3
    assert [d for _, d in _abertas(exp_id)] == [_dia(0)]
    # Idempotente: rodar de novo não muda nada.
    assert E.close_missed_experiment_occurrences(force=True)["skipped"] == 0


def test_nao_sobrescreve_um_registro_manual_do_periodo():
    exp_id, _ = _criar(-1, 4)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO tiny_experiment_logs (experiment_id, period_date, done, note) "
                        "VALUES (%s, %s, TRUE, 'fiz sem marcar')", (exp_id, _dia(-1)))
    E.close_missed_experiment_occurrences(force=True)
    assert _logs(exp_id)[_dia(-1)][0] is True


def test_pausado_avanca_a_serie_sem_registrar():
    exp_id, _ = _criar(-2, 4)
    assert E.pause_experiment(exp_id)["status"] == "ok"
    E.close_missed_experiment_occurrences(force=True)
    assert _logs(exp_id) == {}
    assert [d for _, d in _abertas(exp_id)] == [_dia(0)]


def test_corrigir_para_fiz_um_periodo_fechado_desfaz_o_skipped():
    exp_id, _ = _criar(-1, 4)
    E.close_missed_experiment_occurrences(force=True)
    (skip_id,), = _q("SELECT id FROM tasks WHERE skipped")
    assert E.log_experiment(exp_id, _dia(-1).isoformat(), True, feeling=4)["status"] == "ok"
    (skipped, fechada), = _q("SELECT skipped, completed_at IS NOT NULL FROM tasks WHERE id = %s", (skip_id,))
    assert skipped is False and fechada is True
    assert _logs(exp_id)[_dia(-1)] == (True, skip_id)


def test_fiz_hoje_pelo_check_in_conclui_a_ocorrencia_aberta():
    exp_id, tid = _criar(0, 4)
    assert E.log_experiment(exp_id, _dia(0).isoformat(), True, note="ok")["status"] == "ok"
    (fechada,), = _q("SELECT completed_at IS NOT NULL FROM tasks WHERE id = %s", (tid,))
    assert fechada is True
    assert [d for _, d in _abertas(exp_id)] == [_dia(1)]
    (note,), = _q("SELECT note FROM tiny_experiment_logs WHERE experiment_id = %s", (exp_id,))
    assert note == "ok"  # a conclusão não apaga a reflexão


def test_nao_fiz_hoje_pula_a_ocorrencia_e_gera_a_proxima():
    exp_id, tid = _criar(0, 4)
    E.log_experiment(exp_id, _dia(0).isoformat(), False)
    (skipped,), = _q("SELECT skipped FROM tasks WHERE id = %s", (tid,))
    assert skipped is True
    assert [d for _, d in _abertas(exp_id)] == [_dia(1)]


def test_mudar_o_fim_reescreve_o_until():
    exp_id, tid = _criar(0, 4)
    assert E.update_experiment(exp_id, end_date=_dia(9).isoformat())["status"] == "ok"
    (rrule,), = _q("SELECT rrule FROM task_recurrences WHERE task_id = %s", (tid,))
    assert rrule.endswith(f"UNTIL={_dia(9).strftime('%Y%m%d')}")


def test_mudar_o_inicio_leva_o_horario_reservado():
    exp_id, tid = _criar(0, 6)
    T.set_time_block(tid, f"{_dia(0).isoformat()}T19:00:00-03:00", f"{_dia(0).isoformat()}T19:45:00-03:00")
    assert E.update_experiment(exp_id, start_date=_dia(2).isoformat())["status"] == "ok"
    (due, ini, fim), = _q("SELECT due_date, start_at AT TIME ZONE 'America/Sao_Paulo', end_at AT TIME ZONE 'America/Sao_Paulo' FROM tasks WHERE id = %s", (tid,))
    assert due == ini.date() == _dia(2) and (ini.hour, fim - ini) == (19, timedelta(minutes=45))


def test_concluir_o_experimento_encerra_a_serie():
    exp_id, tid = _criar(0, 4)
    assert E.review_experiment(exp_id, "persist", "funcionou")["status"] == "ok"
    (apagada,), = _q("SELECT deleted_at IS NOT NULL FROM tasks WHERE id = %s", (tid,))
    (ativa,), = _q("SELECT active FROM task_recurrences WHERE task_id = %s", (tid,))
    assert apagada is True and ativa is False


def test_excluir_o_experimento_mantem_a_tarefa():
    exp_id, tid = _criar(0, 4)
    assert E.delete_experiment(exp_id)["status"] == "ok"
    (viva,), = _q("SELECT deleted_at IS NULL FROM tasks WHERE id = %s", (tid,))
    assert viva is True


def test_attach_troca_a_repeticao_e_detach_so_desfaz_o_vinculo():
    exp_id, _ = _criar(0, 4, com_tarefa=False)
    tid = T.create_task("Acordar 6h", due_date=_dia(7).isoformat())["id"]
    assert E.attach_experiment_task(exp_id, tid)["status"] == "ok"
    (due,), = _q("SELECT due_date FROM tasks WHERE id = %s", (tid,))
    assert due == _dia(0)  # vai para o 1º período a partir de hoje
    (rrule,), = _q("SELECT rrule FROM task_recurrences WHERE task_id = %s", (tid,))
    assert rrule.startswith("FREQ=DAILY;UNTIL=")
    assert E.get_task_experiment(tid)["experiment"]["id"] == exp_id
    # Um experimento tem no máximo uma tarefa.
    outra = T.create_task("Outra", due_date=_dia(0).isoformat())["id"]
    assert E.attach_experiment_task(exp_id, outra)["status"] == "error"

    assert E.detach_experiment_task(exp_id)["status"] == "ok"
    assert E.get_task_experiment(tid)["experiment"] is None
    (ainda,), = _q("SELECT count(*) FROM task_recurrences WHERE task_id = %s AND active", (tid,))
    assert ainda == 1  # a tarefa e a repetição continuam


def test_attach_recusa_subtarefa():
    exp_id, _ = _criar(0, 4, com_tarefa=False)
    pai = T.create_task("Pai", due_date=_dia(0).isoformat())["id"]
    filho = T.create_task("Filho", parent_id=pai)["id"]
    assert E.attach_experiment_task(exp_id, filho)["status"] == "error"


def test_due_today_ignora_experimento_com_tarefa():
    _criar(0, 4)
    manual, _ = _criar(0, 4, com_tarefa=False)
    assert [e["id"] for e in E.list_experiments_due_today()] == [manual]
