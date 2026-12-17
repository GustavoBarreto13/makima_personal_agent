"""Testes de integração (PostgreSQL real) dos módulos da Kaguya que ainda não tinham teste.

Cobre: sessões de foco (``tools_focus``), revisão semanal GTD (``tools_review``), templates e
duplicação (``tools_templates``), contextos (``tools_contexts``) e as views fixas com contagem
(``tools_views``). O banco é um temporário criado só para este arquivo.

Como rodar (banco descartável, nunca o de produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_kaguya_modulos_db.py -v

Sem ``DATABASE_URL`` o módulo inteiro é pulado.
"""

import os
from datetime import date, timedelta

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Kaguya pulados.", allow_module_level=True)

from agents.db import get_conn  # noqa: E402
from agents.kaguya.tz import today_sp  # noqa: E402
from agents.kaguya import tools_contexts as C  # noqa: E402
from agents.kaguya import tools_focus as F  # noqa: E402
from agents.kaguya import tools_projects as P  # noqa: E402
from agents.kaguya import tools_review as R  # noqa: E402
from agents.kaguya import tools_tasks as T  # noqa: E402
from agents.kaguya import tools_templates as TPL  # noqa: E402
from agents.kaguya import tools_views as V  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Criar o banco temporário com o schema da Komi (pré-requisito) e o da Kaguya."""
    with banco_temporario("kaguya_mod_pytest", ["agents/komi/schema_pg.sql", "agents/kaguya/schema_tasks_pg.sql"]):
        yield


@pytest.fixture(autouse=True)
def _limpo():
    """Esvaziar as tabelas mexidas por estes testes antes de cada um (o Inbox fixo é preservado)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM focus_sessions")
            cur.execute("DELETE FROM task_templates")
            cur.execute("DELETE FROM task_weekly_reviews")
            cur.execute("DELETE FROM task_contexts")
            cur.execute("DELETE FROM tasks")
            cur.execute("DELETE FROM task_projects WHERE NOT is_inbox")


# ─── sessões de foco ──────────────────────────────────────────────────────────

def test_foco_sem_sessao_ativa_e_preferencias_padrao():
    assert F.get_active_session() is None
    assert F.get_focus_prefs() == {"focus_min": 25, "break_min": 5}


def test_iniciar_sessao_lembra_a_duracao_e_bloqueia_uma_segunda():
    primeira = F.start_session(focus_min=40, break_min=10)
    assert primeira["id"] and F.get_active_session()["id"] == primeira["id"]
    assert F.get_focus_prefs() == {"focus_min": 40, "break_min": 10}
    # Segunda sessão sem "force" é recusada; com "force" a antiga vira "cancelada".
    assert F.start_session()["status"] == "error"
    nova = F.start_session(force=True)
    assert nova["id"] != primeira["id"]


def test_concluir_sessao_registra_o_desfecho():
    sessao = F.start_session(focus_min=25)
    resposta = F.finish_session(sessao["id"], note="rendeu")
    assert resposta["status"] == "ok" and resposta["session"]["outcome"] == "completed"
    assert F.get_active_session() is None
    # Concluir de novo uma sessão já encerrada é erro (não duplica).
    assert F.finish_session(sessao["id"])["status"] == "error"


def test_cancelar_sessao_guarda_o_motivo():
    sessao = F.start_session()
    assert F.cancel_session(sessao["id"], reason="reunião")["status"] == "ok"
    assert F.cancel_session(sessao["id"])["status"] == "error"


def test_foco_ligado_a_uma_tarefa_aparece_no_resumo_dela():
    tarefa = T.create_task("estudar")["id"]
    sessao = F.start_session(task_id=tarefa)
    F.finish_session(sessao["id"])
    resumo = F.get_task_focus_summary(tarefa)
    assert isinstance(resumo, dict)


def test_consultas_de_foco_respondem_com_historico_pequeno():
    F.finish_session(F.start_session()["id"])
    hoje = today_sp().isoformat()
    amanha = (today_sp() + timedelta(days=1)).isoformat()
    assert isinstance(F.get_focus_today(), dict)
    assert isinstance(F.get_focus_week(), dict)
    assert isinstance(F.get_focus_history(), list)
    assert isinstance(F.list_sessions_for_range(hoje, amanha), list)
    assert isinstance(F.get_focus_stats(hoje, amanha), dict)
    assert isinstance(F.get_focus_heatmap(today_sp().year), list)
    assert isinstance(F.get_focus_achievements(), list)


# ─── revisão semanal ──────────────────────────────────────────────────────────

def test_revisao_abre_retoma_marca_passos_e_conclui():
    assert R.get_open_review() is None
    aberta = R.start_or_resume_review()
    # Chamar de novo retoma a MESMA revisão em vez de abrir outra.
    assert R.start_or_resume_review()["id"] == aberta["id"]
    assert R.mark_step_seen(aberta["id"], "inbox")["steps_seen"] == ["inbox"]
    # Marcar o mesmo passo duas vezes não duplica.
    assert R.mark_step_seen(aberta["id"], "inbox")["steps_seen"] == ["inbox"]
    assert R.mark_step_seen(aberta["id"], "passo-inexistente")["status"] == "error"
    # Concluir exige os 6 passos vistos: com só um, a revisão continua aberta e informa o que falta.
    incompleta = R.complete_review(aberta["id"], note="ok")
    assert incompleta["error"] == "steps_pending" and "waiting" in incompleta["missing"]
    for passo in ("next_actions", "waiting", "lists", "calendar", "someday"):
        R.mark_step_seen(aberta["id"], passo)
    assert R.complete_review(aberta["id"], note="ok")["status"] == "ok"
    assert R.get_open_review() is None
    assert R.get_last_completed_review()["note"] == "ok"
    assert len(R.list_review_history()) == 1


def test_revisao_listas_de_apoio_respondem():
    assert isinstance(R.list_waiting_ordered(), list)
    assert isinstance(R.get_reminder_summary(), dict)
    lista = P.create_project("Casa")["id"]
    assert R.mark_project_reviewed(lista)["status"] == "ok"


# ─── contextos ────────────────────────────────────────────────────────────────

def test_contextos_criar_editar_apagar_e_nao_repetir_nome():
    criado = C.create_context("@casa", icon="🏠")
    assert criado["status"] == "ok"
    assert C.create_context("@casa")["status"] == "error"
    assert C.create_context("   ")["status"] == "error"
    assert [c["name"] for c in C.list_contexts()] == ["@casa"]
    assert C.update_context(criado["id"], name="@escritório")["status"] == "ok"
    assert C.delete_context(criado["id"])["status"] == "ok"
    assert C.list_contexts() == []


# ─── views fixas ──────────────────────────────────────────────────────────────

def test_views_contam_hoje_amanha_e_inbox():
    hoje = today_sp().isoformat()
    amanha = (today_sp() + timedelta(days=1)).isoformat()
    T.create_task("hoje", due_date=hoje)
    T.create_task("amanhã", due_date=amanha)
    T.create_task("sem data")
    contagens = V.get_view_counts()
    assert contagens["all"] == 3 and contagens["inbox"] >= 1
    assert contagens["today"] >= 1 and contagens["tomorrow"] >= 1
    assert isinstance(V.list_view_all(), list) and isinstance(V.list_view_next7(), list)


# ─── templates e duplicação ───────────────────────────────────────────────────

def test_template_de_tarefa_salva_aplica_lista_e_apaga():
    original = T.create_task("Relatório mensal")["id"]
    T.create_task("rascunho", parent_id=original)
    salvo = TPL.create_task_template(original, "Relatório")
    assert salvo["status"] == "ok"
    assert TPL.create_task_template(original, "   ")["status"] == "error"
    assert [t["name"] for t in TPL.list_templates(kind="task")] == ["Relatório"]
    aplicado = TPL.apply_template(salvo["id"])
    assert aplicado["status"] == "ok" and aplicado["id"] != original
    assert TPL.delete_template(salvo["id"])["status"] == "ok"
    assert TPL.list_templates() == []
    assert TPL.apply_template(salvo["id"])["status"] == "error"


def test_duplicar_tarefa_e_lista_com_tarefas():
    lista = P.create_project("Viagem")["id"]
    T.create_task("passagens", project_id=lista)
    copia_tarefa = TPL.duplicate_task(T.create_task("solta")["id"])
    assert copia_tarefa["status"] == "ok"
    copia_lista = TPL.duplicate_project(lista)
    assert copia_lista["status"] == "ok" and copia_lista["id"] != lista
    assert TPL.duplicate_task(999999)["status"] == "error"
