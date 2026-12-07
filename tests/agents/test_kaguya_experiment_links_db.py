"""Testes de integração (PostgreSQL real) para vínculos N:N de Tiny Experiments ↔ Tasks/Hábitos.

Cobre:
- CRUD de vínculos (``link_experiment_item``, ``unlink_experiment_item``, ``list_experiment_linkable_items``)
  com cardinalidade N:N, idempotência, validações e hard delete preservando tasks/hábitos.
- Sincronização automática checkpoint → check-in (``tiny_experiment_logs.auto_logged``):
  - concluir tarefa vinculada marca o período do experimento ativo e o tira de ``due-today``;
  - preserva ``feeling`` e ``note`` de check-ins existentes;
  - ignora experimentos pausados, concluídos ou fora do intervalo ``[start_date, end_date]``;
  - reabrir tarefa só remove o log automático se sem reflexão e sem outro item cumprido no período;
  - propagação em tarefas recorrentes até o ``end_date`` do experimento (para quando encerra ou passa do fim);
  - check-in de hábito (sim/não e mensurável via ``met_target``, backfill e cadência semanal).

Como rodar (banco descartável em 127.0.0.1, nunca produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_kaguya_experiment_links_db.py -v
"""

import os
from datetime import timedelta

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Kaguya pulados.", allow_module_level=True)

from agents.db import get_conn  # noqa: E402
from agents.kaguya import tools_experiments as E  # noqa: E402
from agents.kaguya import tools_habits as H  # noqa: E402
from agents.kaguya import tools_tasks as T  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Criar banco temporário com o schema da Komi (pré-requisito) e o da Kaguya."""
    with banco_temporario("kaguya_exp_links_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql"]):
        yield


@pytest.fixture(autouse=True)
def _limpo():
    """Limpar tabelas tocadas pelos testes antes de cada caso."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tiny_experiment_links")
            cur.execute("DELETE FROM tiny_experiment_logs")
            cur.execute("DELETE FROM tiny_experiments")
            cur.execute("DELETE FROM habit_checkins")
            cur.execute("DELETE FROM habits")
            cur.execute("DELETE FROM task_recurrences")
            cur.execute("DELETE FROM tasks")


def _criar_exp(title="Vou meditar 5 min", cadence="daily", start_offset=-2, end_offset=10):
    hoje = today_sp()
    res = E.create_experiment(
        title=title,
        start_date=(hoje + timedelta(days=start_offset)).isoformat(),
        end_date=(hoje + timedelta(days=end_offset)).isoformat(),
        cadence=cadence,
    )
    assert res["status"] == "ok"
    return res["id"]


def test_vinculo_nn_idempotente_validacoes_e_hard_delete():
    exp1 = _criar_exp("Exp 1")
    exp2 = _criar_exp("Exp 2")
    t = T.create_task("Checkpoint A")
    h = H.create_habit("Meditar")
    assert t["status"] == "ok" and h["status"] == "ok"

    # N:N: mesmo hábito e mesma tarefa podem pertencer a dois experimentos ao mesmo tempo.
    assert E.link_experiment_item(exp1, "task", t["id"])["status"] == "ok"
    assert E.link_experiment_item(exp2, "task", t["id"])["status"] == "ok"
    assert E.link_experiment_item(exp1, "habit", h["id"])["status"] == "ok"
    assert E.link_experiment_item(exp2, "habit", h["id"])["status"] == "ok"
    # Idempotente: vincular duas vezes não duplica nem dá erro.
    assert E.link_experiment_item(exp1, "task", t["id"])["status"] == "ok"

    det = E.get_experiment(exp1)
    assert [x["id"] for x in det["links"]["tasks"]] == [t["id"]]
    assert [x["id"] for x in det["links"]["habits"]] == [h["id"]]
    assert det["linked_tasks_count"] == 1
    assert det["linked_habits_count"] == 1

    # Listagem traz contagens sem precisar carregar o detalhe.
    lista = {x["id"]: x for x in E.list_experiments()}
    assert lista[exp1]["linked_tasks_count"] == 1
    assert lista[exp1]["linked_habits_count"] == 1

    # Vinculáveis marcam already_linked corretamente.
    linkables = {x["id"]: x for x in E.list_experiment_linkable_items("task", exp1)}
    assert linkables[t["id"]]["already_linked"] is True

    # Validações de erro.
    assert E.link_experiment_item(exp1, "invalido", t["id"])["status"] == "error"
    assert E.link_experiment_item(999999, "task", t["id"])["status"] == "error"
    assert E.link_experiment_item(exp1, "task", 999999)["status"] == "error"
    assert E.unlink_experiment_item(exp1, "task", 999999)["status"] == "error"

    # Desvincular mantém tarefa viva.
    assert E.unlink_experiment_item(exp1, "task", t["id"])["status"] == "ok"
    assert T.get_task(t["id"])["id"] == t["id"]

    # Hard delete do experimento apaga vínculos sem apagar tarefa ou hábito.
    assert E.delete_experiment(exp2)["status"] == "ok"
    assert T.get_task(t["id"])["id"] == t["id"]
    assert H.get_habit(h["id"])["id"] == h["id"]

    # Experimento concluído não aceita novos vínculos.
    assert E.review_experiment(exp1, "persist", "Funcionou")["status"] == "ok"
    assert E.link_experiment_item(exp1, "task", t["id"])["status"] == "error"


def test_concluir_e_reabrir_tarefa_sincroniza_checkin_automatico():
    exp_ativo = _criar_exp("Exp ativo")
    exp_pausado = _criar_exp("Exp pausado")
    exp_fora = _criar_exp("Exp futuro", start_offset=3, end_offset=10)
    E.pause_experiment(exp_pausado)

    t1 = T.create_task("Checkpoint 1")["id"]
    t2 = T.create_task("Checkpoint 2")["id"]
    for eid in (exp_ativo, exp_pausado, exp_fora):
        E.link_experiment_item(eid, "task", t1)
    E.link_experiment_item(exp_ativo, "task", t2)

    # Antes de concluir: exp_ativo está pendente no Meu Dia.
    assert exp_ativo in {x["id"] for x in E.list_experiments_due_today()}

    # Concluir t1 registra check-in automático só no experimento ativo dentro da janela.
    res = T.complete_task(t1)
    assert res["status"] == "ok"
    assert res.get("synced_experiments") == [exp_ativo]

    det_ativo = E.get_experiment(exp_ativo)
    assert det_ativo["logged_current"] is True
    assert len(det_ativo["logs"]) == 1
    assert det_ativo["logs"][0]["done"] is True
    assert det_ativo["logs"][0]["auto_logged"] is True
    assert exp_ativo not in {x["id"] for x in E.list_experiments_due_today()}

    assert E.get_experiment(exp_pausado)["logs"] == []
    assert E.get_experiment(exp_fora)["logs"] == []

    # Reabrir t1 (sem reflexão e sem outro item cumprido) desfaz o check-in automático.
    assert T.reopen_task(t1)["status"] == "ok"
    assert E.get_experiment(exp_ativo)["logs"] == []

    # Com dois checkpoints concluídos no mesmo dia, reabrir só um mantém o check-in.
    T.complete_task(t1)
    T.complete_task(t2)
    T.reopen_task(t1)
    assert len(E.get_experiment(exp_ativo)["logs"]) == 1

    # Se o usuário adicionar sensação/nota manualmente, reabrir t2 NÃO apaga a reflexão.
    hoje_iso = today_sp().isoformat()
    E.log_experiment(exp_ativo, hoje_iso, done=True, feeling=5, note="Ótimo foco")
    T.reopen_task(t2)
    logs = E.get_experiment(exp_ativo)["logs"]
    assert len(logs) == 1
    assert logs[0]["feeling"] == 5
    assert logs[0]["note"] == "Ótimo foco"
    assert logs[0]["auto_logged"] is False


def test_sync_preserva_feeling_e_note_quando_ja_existia_log():
    exp = _criar_exp("Exp com nota")
    t = T.create_task("Checkpoint")["id"]
    E.link_experiment_item(exp, "task", t)

    hoje_iso = today_sp().isoformat()
    E.log_experiment(exp, hoje_iso, done=False, feeling=2, note="Ainda não fiz")

    T.complete_task(t)
    logs = E.get_experiment(exp)["logs"]
    assert len(logs) == 1
    assert logs[0]["done"] is True
    assert logs[0]["feeling"] == 2
    assert logs[0]["note"] == "Ainda não fiz"
    assert logs[0]["auto_logged"] is False


def test_tarefa_recorrente_propaga_vinculo_ate_end_date():
    hoje = today_sp()
    # Experimento termina amanhã (end_offset = 1).
    exp = _criar_exp("Exp curto", start_offset=0, end_offset=1)
    t_res = T.create_task(
        "Meditar 5 min",
        due_date=hoje.isoformat(),
        recurrence={"rrule": "FREQ=DAILY", "mode": "fixed"},
    )
    assert t_res["status"] == "ok"
    t1 = t_res["id"]
    E.link_experiment_item(exp, "task", t1)

    # Concluir ocorrência de hoje gera ocorrência de amanhã (dentro de end_date) → vínculo propagado!
    c1 = T.complete_task(t1)
    t2 = c1["generated_task_id"]
    assert t2 is not None
    linked_ids = {x["id"] for x in E.get_experiment(exp)["links"]["tasks"]}
    assert {t1, t2} <= linked_ids

    # Concluir ocorrência de amanhã gera ocorrência depois de amanhã (> end_date) → NÃO propaga mais!
    c2 = T.complete_task(t2)
    t3 = c2["generated_task_id"]
    assert t3 is not None
    linked_ids_after = {x["id"] for x in E.get_experiment(exp)["links"]["tasks"]}
    assert t3 not in linked_ids_after


def test_habito_sim_nao_mensuravel_e_cadencia_semanal():
    hoje = today_sp()
    exp_diario = _criar_exp("Exp leitura", cadence="daily", start_offset=-5, end_offset=5)
    exp_semanal = _criar_exp("Exp semanal", cadence="weekly", start_offset=-7, end_offset=14)

    # Hábito mensurável (meta = 20 páginas).
    h = H.create_habit("Ler", target_value=20, unit="páginas")["id"]
    E.link_experiment_item(exp_diario, "habit", h)
    E.link_experiment_item(exp_semanal, "habit", h)

    ontem = (hoje - timedelta(days=1)).isoformat()
    # Valor abaixo da meta NÃO marca o experimento.
    H.check_in(h, date_iso=ontem, value=10)
    assert E.get_experiment(exp_diario)["logs"] == []
    assert E.get_experiment(exp_semanal)["logs"] == []

    # Atingir a meta sincroniza diário (ontem) e semanal (segunda-feira da semana de ontem).
    H.check_in(h, date_iso=ontem, value=25)
    assert len(E.get_experiment(exp_diario)["logs"]) == 1
    assert E.get_experiment(exp_diario)["logs"][0]["period_date"] == ontem
    assert len(E.get_experiment(exp_semanal)["logs"]) == 1

    # Reduzir valor abaixo da meta desfaz o log automático.
    H.check_in(h, date_iso=ontem, value=5)
    assert E.get_experiment(exp_diario)["logs"] == []
    assert E.get_experiment(exp_semanal)["logs"] == []

    # Cumprir novamente e depois remover check-in também desfaz o log automático.
    H.check_in(h, date_iso=ontem, value=20)
    assert len(E.get_experiment(exp_diario)["logs"]) == 1
    assert H.remove_check_in(h, date_iso=ontem)["status"] == "ok"
    assert E.get_experiment(exp_diario)["logs"] == []
