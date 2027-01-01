"""Router de tarefas — expõe a camada de lógica da Kaguya como REST `/api/tasks/*`.

Cada endpoint envelopa **diretamente** uma função de `agents/kaguya/tools_tasks.py`
ou `tools_projects.py` — as mesmas funções que o agente Telegram usa (paridade de
canais, FR-002). Segue o padrão dos routers da Nami/Frieren/Journal:

    - Todas as rotas exigem ``Depends(require_user)`` (sem exceção).
    - Bodies de POST/PATCH são modelos Pydantic (nunca ``dict`` cru).
    - **Mutações** retornam ``{"status": ...}`` → ``_check_result`` converte erro em 400.
    - **Listagens** retornam o dado direto (sem ``status``) → NÃO passam por ``_check_result``.

Registrado em ``webapp/backend/main.py`` sob o prefixo ``/api/tasks``.
Contrato: ``specs/011-tasks-mvp/contracts/api-tasks.md``.
"""

import logging
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StrictInt

from webapp.backend.deps import require_user

# ─── Camada de lógica da Kaguya — importada diretamente (sem instanciar o agente) ──
from agents.kaguya.tools_projects import (
    get_sidebar,
    create_project, update_project, delete_project,
    create_group, update_group, delete_group,
    list_columns, create_column, update_column, delete_column, reorder_columns,
    copy_columns,    # copia estrutura de colunas de um board para outro (sem tarefas)
    get_group_board,  # board agregado de grupo (colunas unificadas por nome)
    set_group_context,  # ação em massa de contexto Trabalho/Pessoal — spec 038
    archive_project, restore_project, list_archived_projects,  # spec 039
)
from agents.kaguya.tools_tasks import (
    list_tasks, list_tasks_today, search_tasks, list_trash, list_eisenhower_tasks,
    get_task,   # leitura pontual de uma tarefa pelo id (usado pelo editor de notas Markdown)
    create_task, update_task, complete_task, reopen_task,
    reorder_task, delete_task, restore_task,
    set_recurrence, clear_recurrence,
    move_task,  # re-parentear / DnD 3 zonas — fatia 025
    # Meu Dia — fatia 016
    add_to_my_day, remove_from_my_day, reschedule_pending,
    set_estimate, set_time_block, clear_time_block, list_my_day,
    # Modo férias — ocultar Trabalho no Meu Dia + digest (spec 065)
    get_myday_prefs, set_myday_prefs,
    # Processamento do inbox (GTD) — spec 034
    list_inbox_queue, process_inbox_item,
)
from agents.kaguya.tools_tags import (
    list_tags, create_tag, update_tag, delete_tag, list_tasks_by_tag,
    list_tags_with_counts, merge_tags,    # gerenciador de tags — spec 075
)
# Spec 075: agenda, dependências, edição em massa, logbook/lixeira, templates e revisão de listas.
from agents.kaguya.tools_schedule import (
    get_schedule_prefs, set_schedule_prefs,
    list_schedule_overrides, set_schedule_override, clear_schedule_override,
)
from agents.kaguya.tools_dependencies import add_dependency, remove_dependency, list_dependencies
from agents.kaguya.tools_bulk import bulk_update_tasks, undo_bulk_update
from agents.kaguya.tools_logbook import (
    list_completed, get_task_activity, list_trash_detailed, restore_many, purge_tasks, empty_trash,
)
from agents.kaguya.tools_templates import (
    duplicate_task, duplicate_project, create_task_template, create_project_template,
    list_templates, apply_template, delete_template,
)
from agents.kaguya.tools_projects import list_projects_due_review, list_deleted_projects, restore_deleted_project
from agents.kaguya.tools_stats import get_stats_payload
# Smart-lists (filtros salvos) e calendário — fatia 013 (P2/P3).
from agents.kaguya.tools_filters import (
    list_filters, create_filter, update_filter, delete_filter,
    list_tasks_by_filter, list_today_overdue,
    list_builtin_filters, list_tasks_by_builtin,
)
from agents.kaguya.tools_kanban_views import (
    list_views, create_view, update_view, delete_view, list_board_for_view, filter_board, filter_group_board_ids, filter_task_ids,
)
from agents.kaguya.tools_calendar import list_tasks_in_range
# Views fixas de mercado (Todas/Hoje/Amanhã/Próximos 7 Dias/Inbox) — spec 034.
from agents.kaguya.tools_views import (
    list_view_all, list_view_today, list_view_tomorrow, list_view_next7,
    list_view_inbox, get_view_counts,
)
# Contextos de execução dedicados — spec 034.
from agents.kaguya.tools_contexts import (
    list_contexts, create_context, update_context, delete_context,
)
# Calendar Hub — fatia 019 (US2): providers cross-agent + prefs de exibição
from agents.kaguya.calendar_hub import list_sources, aggregate
from agents.kaguya.calendar_prefs import get_calendar_prefs, set_calendar_pref
# Hábitos — fatia 014 / Fase 4. CRUD + check-ins + histórico (força calculada na leitura).
from agents.kaguya.tools_habits import (
    list_habits, get_habit, create_habit, update_habit,
    archive_habit, unarchive_habit, list_archived_habits, check_in, remove_check_in, get_habit_history,
    list_habit_source_providers,
    # Meu Dia (spec 067) — hábito selecionado entra no plano/capacidade do dia
    add_habit_to_my_day, remove_habit_from_my_day,
)
# Tiny Experiments — spec 029 (camada de lógica em agents/kaguya/tools_experiments.py).
from agents.kaguya.tools_experiments import (
    create_experiment, list_experiments, get_experiment, update_experiment,
    delete_experiment, log_experiment, remove_log, pause_experiment,
    resume_experiment, review_experiment, reopen_experiment, list_experiments_due_today,
    list_experiments_to_review, set_review_invite, set_ai_reading,
    get_task_experiment, attach_experiment_task, detach_experiment_task,
)
# Metas — spec 030 (camada de lógica em agents/kaguya/tools_goals.py).
from agents.kaguya.tools_goals import (
    create_goal, list_goals, get_goal, update_goal, delete_goal,
    add_milestone, update_milestone, delete_milestone, list_goal_areas,
    link_movement, unlink_movement, list_linkable_items, review_goal,
    # Vínculo externo (cross-agent) + métrica automática — spec 036
    list_goal_link_providers, search_goal_link_items,
    link_external_item, unlink_external_item, set_metric_mode,
    # Lixeira, registros, semana difícil e pergunta do mês — spec 113
    restore_goal, log_goal, remove_goal_log, set_goal_week, undo_goal_review,
)
from agents.kaguya import goal_ai
# Revisão semanal guiada — spec 035 (camada de lógica em agents/kaguya/tools_review.py).
from agents.kaguya.tools_review import (
    get_open_review, start_or_resume_review, mark_step_seen, complete_review,
    get_last_completed_review, list_review_history, list_waiting_ordered,
    mark_project_reviewed,
)
# Foco / Pomodoro gameficado — spec 037 + spec 062 (camada de lógica em agents/kaguya/tools_focus.py).
from agents.kaguya.tools import create_expense_reminder  # cross-agent (Nami) — spec 047, US4
from agents.db import run_select  # checagem de duplicidade do lembrete (spec 047)
from agents.kaguya.tools_focus import (
    get_focus_prefs, get_active_session, list_activities, list_timed, start_session, finish_session, cancel_session, discard_session, extend_session, pause_session, reopen_session, set_duration,
    get_focus_today, get_focus_week, get_focus_history,
    get_focus_stats, get_focus_heatmap, get_focus_achievements, get_task_focus_summary,
)

logger = logging.getLogger(__name__)
router = APIRouter()


def _check_result(result: dict) -> dict:
    """Converte ``{"status": "error"}`` de uma tool em HTTP 400; deixa "ok" passar.

    Usado **só** em mutações (as listagens não têm campo "status").

    Args:
        result: Dicionário retornado por uma função da camada de lógica.

    Returns:
        O próprio ``result`` quando ``status == "ok"``.

    Raises:
        HTTPException: 400 com a mensagem em português quando ``status == "error"``.
    """
    if result.get("status") == "error":
        raise HTTPException(status_code=400, detail=result.get("message", "Erro desconhecido"))
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Modelos de body (Pydantic)
# ─────────────────────────────────────────────────────────────────────────────
class CreateProjectBody(BaseModel):
    """Body de criação de lista."""
    name: str
    group_id: Optional[int] = None
    color: Optional[str] = None
    icon: Optional[str] = None
    context: Literal["personal", "work"] = "personal"  # spec 038 — omitido: herda o espaço do grupo (spec 075)


class UpdateProjectBody(BaseModel):
    """Body de edição de lista (PATCH parcial — só campos enviados são aplicados)."""
    name: Optional[str] = None
    group_id: Optional[int] = None
    color: Optional[str] = None
    icon: Optional[str] = None
    position: Optional[int] = None
    context: Optional[Literal["personal", "work"]] = None  # spec 038 — Inbox recusa "work"
    review_interval_days: Optional[int] = None  # spec 075 — cadência de revisão (None = sem cadência)
    sequential: Optional[bool] = None           # spec 075 — só a próxima ação aparece


class SetGroupContextBody(BaseModel):
    """Body da ação em massa: contexto de todas as listas de um grupo (spec 038)."""
    context: Literal["personal", "work"]


class CreateGroupBody(BaseModel):
    """Body de criação de grupo."""
    name: str
    context: Literal["personal", "work"] = "personal"  # spec 075 — as listas novas do grupo herdam


class UpdateGroupBody(BaseModel):
    """Body de edição de grupo."""
    name: Optional[str] = None
    position: Optional[int] = None


class CreateColumnBody(BaseModel):
    """Body de criação de coluna de Kanban."""
    project_id: int
    name: str
    is_done_column: bool = False
    kind: Optional[str] = None  # backlog|blocked|todo|doing|review|auto (auto/omitido = pelo nome)


class UpdateColumnBody(BaseModel):
    """Body de edição de coluna."""
    name: Optional[str] = None
    position: Optional[int] = None
    is_done_column: Optional[bool] = None
    kind: Optional[str] = None  # backlog|blocked|todo|doing|review|auto


class ReorderColumnsBody(BaseModel):
    """Body da reordenação das colunas de uma lista (ordem final completa)."""
    ids: list[int]


class CopyColumnsBody(BaseModel):
    """Body para copiar a estrutura de colunas de outro board."""
    source_project_id: int  # id da lista cujas colunas serão copiadas


class RecurrenceBody(BaseModel):
    """Regra de recorrência: ``rrule`` (RFC 5545) + ``mode`` (fixed/after_completion)."""
    rrule: str
    mode: str = "fixed"


class CreateTaskBody(BaseModel):
    """Body de criação de tarefa (o webapp manda ``project_id``; sem ele → Inbox)."""
    title: str
    project_id: Optional[int] = None
    parent_id: Optional[int] = None
    priority: int = 0
    type: str = "task"
    due_date: Optional[str] = None
    due_time: Optional[str] = None
    description: Optional[str] = None
    column_id: Optional[int] = None              # coluna do Kanban (criar direto numa coluna)
    recurrence: Optional[RecurrenceBody] = None  # nested → model_dump vira dict para a tool
    tags: Optional[list[str]] = None             # nomes das tags (criadas se não existirem)
    person_ids: Optional[list[str]] = None       # responsáveis Komi (fatia 025)
    # Antecedência do aviso por push, em minutos (None/omitido = padrão 10; 0 = na hora; -1 = sem aviso).
    reminder_lead_min: Optional[int] = None
    reminder_leads_min: Optional[list[StrictInt]] = None
    deadline: Optional[str] = None               # prazo final / data fim (AAAA-MM-DD)
    # spec 088: esforço do GTD (1 rápida, 2 média, 3 alta energia; omitido = ainda não sei), quem faz e hora da data fim.
    effort: Optional[int] = None
    executor: str = "me"                         # me | ai | ai_me
    deadline_time: Optional[str] = None          # HH:MM, só informativa (não dispara alarme)


class UpdateTaskBody(BaseModel):
    """Body de edição de tarefa (PATCH parcial)."""
    title: Optional[str] = None
    description: Optional[str] = None
    priority: Optional[int] = None
    type: Optional[str] = None
    due_date: Optional[str] = None
    due_time: Optional[str] = None
    project_id: Optional[int] = None
    column_id: Optional[int] = None
    recurrence: Optional[RecurrenceBody] = None  # anexar/editar a regra
    clear_recurrence: bool = False               # remover a regra
    tags: Optional[list[str]] = None             # substitui o conjunto de tags (vazio = remover todas)
    duration_min: Optional[int] = None           # estimativa de duração (Meu Dia — fatia 016)
    person_ids: Optional[list[str]] = None       # substitui responsáveis Komi (fatia 025)
    # spec 034: status GTD real + contexto de execução (semântica _UNSET igual a due_date/description).
    gtd_status: Optional[str] = None             # next_action | waiting | someday | None (limpa)
    waiting_note: Optional[str] = None           # por quem/o quê espera (só com gtd_status='waiting')
    context_id: Optional[int] = None             # None = desassocia contexto
    # spec 075: adiar até uma data, follow-up e aguardando com pessoa (None = limpa).
    start_date: Optional[str] = None
    follow_up_date: Optional[str] = None
    deadline: Optional[str] = None               # prazo final / data fim (None = limpa)
    waiting_person_id: Optional[str] = None
    # Antecedência do aviso por push (minutos). Omitido = não mexe; null = volta ao padrão (10); -1 = sem aviso.
    reminder_lead_min: Optional[int] = None
    reminder_leads_min: Optional[list[StrictInt]] = None
    # spec 088: esforço (null = volta a "ainda não sei"), quem faz e hora informativa da data fim (null = limpa).
    effort: Optional[int] = None
    executor: Optional[str] = None
    deadline_time: Optional[str] = None


class MoveTaskBody(BaseModel):
    """Body de re-parentear por drag-and-drop 3 zonas (fatia 025)."""
    new_parent_id: Optional[int] = None  # None = promover a tarefa-raiz
    after_id: Optional[int] = None      # vizinho que fica antes no destino
    before_id: Optional[int] = None     # vizinho que fica depois no destino


class CreateContextBody(BaseModel):
    """Body de criação de contexto de execução — spec 034."""
    name: str
    icon: Optional[str] = None


class UpdateContextBody(BaseModel):
    """Body de edição de contexto (PATCH parcial) — spec 034."""
    name: Optional[str] = None
    icon: Optional[str] = None
    position: Optional[int] = None


class ProcessInboxItemBody(BaseModel):
    """Body de uma decisão do processamento guiado do inbox — spec 034."""
    decision: str  # next_action | waiting | someday | schedule | done | trash
    context_id: Optional[int] = None    # só usado com decision="next_action"
    project_id: Optional[int] = None    # só usado com decision="next_action" (lista de destino)
    waiting_note: Optional[str] = None  # só usado com decision="waiting"
    due_date: Optional[str] = None      # obrigatório com decision="schedule"


# ── Meu Dia — fatia 016 ───────────────────────────────────────────────────────

class AddToMyDayBody(BaseModel):
    """Body opcional de ``POST /{id}/my-day``. Sem body = usa hoje."""
    date: Optional[str] = None   # "YYYY-MM-DD"; ausente = hoje (fuso SP)


class MyDayPrefsBody(BaseModel):
    """Body de ``PATCH /my-day/prefs`` — modo férias (spec 065)."""
    hide_work: bool


class RescheduleBody(BaseModel):
    """Body do atalho de pendências: 'today' | 'tomorrow' | 'later'."""
    when: str  # today | tomorrow | later


class TimeBlockBody(BaseModel):
    """Body de time-blocking (``POST /{id}/time-block``).

    ``end_at`` é derivado de ``start_at + (duration_min or 30min)`` quando ausente.
    """
    start_at: str            # ISO 8601, ex.: "2026-06-13T14:00:00-03:00"
    end_at: Optional[str] = None
    duration_min: Optional[int] = None


class CompleteTaskBody(BaseModel):
    """Body de conclusão (``cascade`` concluir subtarefas; ``end_series`` encerra a recorrência)."""
    cascade: bool = False
    end_series: bool = False


class SetRecurrenceBody(BaseModel):
    """Body do atalho de definição de recorrência."""
    rrule: str
    mode: str = "fixed"


class ReorderBody(BaseModel):
    """Body de reordenação manual (vizinhos que definem a nova posição)."""
    after_id: Optional[int] = None
    before_id: Optional[int] = None


class CreateTagBody(BaseModel):
    """Body de criação de tag (etiqueta)."""
    name: str
    color: Optional[str] = None


class UpdateTagBody(BaseModel):
    """Body de edição de tag (PATCH parcial)."""
    name: Optional[str] = None
    color: Optional[str] = None


class CreateFilterBody(BaseModel):
    """Body de criação de smart-list (filtro salvo).

    ``rules`` é o objeto da DSL ``{"combinator", "conditions": [...]}`` (≥1 condição);
    aceitamos ``dict`` cru AQUI porque é uma estrutura de dados (não entrada solta) — a
    camada de lógica valida o shape e **parametriza** todos os valores ao traduzir para SQL.
    """
    name: str
    rules: dict
    default_view: str = "list"
    icon: Optional[str] = None


class UpdateFilterBody(BaseModel):
    """Body de edição de smart-list (PATCH parcial — só campos enviados)."""
    name: Optional[str] = None
    rules: Optional[dict] = None
    default_view: Optional[str] = None
    icon: Optional[str] = None
    position: Optional[int] = None


class CreateKanbanViewBody(BaseModel):
    """Body de criação de view de Kanban (spec 024).

    ``display`` = ``{adornos:{...}, slots:[m1,m2,m3]}``; ``filter`` = ``FilterRules``
    opcional (mesmo DSL das smart-lists) ou ``None``. Aceitamos ``dict`` cru porque são
    estruturas de dados — a camada de lógica valida o shape e parametriza o filtro.
    """
    name: str
    display: dict
    filter: Optional[dict] = None


class UpdateKanbanViewBody(BaseModel):
    """Body de edição de view de Kanban (PATCH parcial — só campos enviados).

    ``clear_filter=True`` remove o filtro (seta NULL); enviar ``filter`` o substitui.
    A view built-in "Completa" é imutável (a camada de lógica rejeita com 400).
    """
    name: Optional[str] = None
    display: Optional[dict] = None
    filter: Optional[dict] = None
    clear_filter: Optional[bool] = None
    position: Optional[int] = None


class HabitScheduleBody(BaseModel):
    """Um alerta semanal de hábito no Google Calendar (spec 067).

    ``weekday`` é o código iCal (``MO``..``SU``); ``time`` é ``"HH:MM"`` ou ``None``/ausente
    (evento de dia inteiro, sem push).
    """
    weekday: str
    time: Optional[str] = None


class CreateHabitBody(BaseModel):
    """Body de criação de hábito.

    Frequência alvo = ``freq_num`` vezes a cada ``freq_den`` dias (ex.: 5/7 = "5x por semana").
    ``target_value``+``unit`` tornam o hábito mensurável (ex.: 20 "páginas"); sem eles é sim/não.
    ``schedules``/``reminder_lead_min``/``duration_min`` são os alertas no Google Calendar
    (spec 067) — independentes da frequência alvo.
    """
    name: str
    freq_num: int = 1
    freq_den: int = 1
    target_value: Optional[float] = None
    unit: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    source_provider_id: Optional[str] = None  # fonte automática de check-in (spec 036)
    schedules: Optional[list[HabitScheduleBody]] = None  # alertas semanais (spec 067)
    reminder_lead_min: int = 0    # antecedência do popup, em min, p/ alertas com hora
    duration_min: Optional[int] = None  # duração do bloco no calendário


class UpdateHabitBody(BaseModel):
    """Body de edição de hábito (PATCH parcial — só campos enviados são aplicados)."""
    name: Optional[str] = None
    freq_num: Optional[int] = None
    freq_den: Optional[int] = None
    target_value: Optional[float] = None
    unit: Optional[str] = None
    icon: Optional[str] = None
    color: Optional[str] = None
    clear_target: bool = False   # True = remove a meta (volta a ser sim/não)
    source_provider_id: Optional[str] = None  # nova fonte automática (spec 036)
    clear_source: bool = False   # True = remove a fonte automática (volta a ser 100% manual)
    # Alertas no Google Calendar (spec 067) — schedules=None é "não enviado" (preserva o
    # conjunto atual); enviar uma lista SUBSTITUI o conjunto inteiro (semântica de set).
    schedules: Optional[list[HabitScheduleBody]] = None
    reminder_lead_min: Optional[int] = None
    duration_min: Optional[int] = None
    clear_duration: bool = False  # True = remove a duração declarada


class CheckInBody(BaseModel):
    """Body de check-in de um hábito (``date`` opcional = hoje; ``value`` para mensurável)."""
    date: Optional[str] = None   # AAAA-MM-DD; None = hoje
    value: Optional[float] = None


# ── Tiny Experiments — spec 029 ────────────────────────────────────────────────
class CreateExperimentBody(BaseModel):
    """Body de criação de experimento (a fórmula "Vou [ação] por [duração]" + prazo + cadência)."""
    title: str                                          # obrigatório
    start_date: str                                     # AAAA-MM-DD
    end_date: str                                       # AAAA-MM-DD (>= start_date)
    why: Optional[str] = None
    hypothesis: Optional[str] = None
    cadence: Literal["daily", "weekly"] = "daily"
    # Tarefa do check-in criada junto (cada ocorrência = o check-in de um período).
    create_task: bool = False
    task_title: Optional[str] = None
    due_time: Optional[str] = None                      # HH:MM
    project_id: Optional[int] = None                    # padrão: Inbox
    goal_id: Optional[int] = None                       # meta ou rascunho a que pertence (spec 113)
    about_health: Optional[bool] = None


class UpdateExperimentBody(BaseModel):
    """Body de edição de experimento (PATCH parcial — só campos enviados são aplicados)."""
    title: Optional[str] = None
    why: Optional[str] = None
    hypothesis: Optional[str] = None
    cadence: Optional[Literal["daily", "weekly"]] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class LogExperimentBody(BaseModel):
    """Body de check-in de um experimento (upsert por período; backfill dentro do intervalo)."""
    period_date: str                                    # AAAA-MM-DD (corrente ou passado)
    done: bool                                          # obrigatório
    feeling: Optional[int] = None                       # 1..5
    note: Optional[str] = None


class ReviewExperimentBody(BaseModel):
    """Body do fim do experimento: só a escolha é obrigatória (spec 113)."""
    verdict: Literal["persist", "pause", "pivot"]
    review: Optional[str] = None
    surprise: Optional[str] = None
    compare: Optional[Literal["better", "same", "worse"]] = None


class ExperimentInviteBody(BaseModel):
    """Body para dispensar (ou trazer de volta) o convite de ver o resultado."""
    dismissed: bool


class ExperimentReadingBody(BaseModel):
    """Body do pedido de leitura por IA (com a resposta sobre saúde, quando a tela perguntou)."""
    about_health: Optional[bool] = None


class CompareValueBody(BaseModel):
    """Body do pedido "Comparar com IA": a meta ainda na tela e a área escolhida."""
    title: str
    value_area: str
    about_health: Optional[bool] = None


class ExperimentIdeasBody(BaseModel):
    """Body do pedido de ideias de experimento."""
    title: str
    value_area: Optional[str] = None
    about_health: Optional[bool] = None


class AttachExperimentTaskBody(BaseModel):
    """Body para usar uma tarefa existente como a tarefa do check-in do experimento."""
    task_id: int


# ── Metas — spec 030 ──────────────────────────────────────────────────────────
class CreateGoalBody(BaseModel):
    """Body de criação de meta (título + prazo obrigatórios; o resto é opcional)."""
    title: str
    deadline: str                                       # AAAA-MM-DD
    why: Optional[str] = None
    life_area: Optional[str] = None
    metric_target: Optional[float] = None
    metric_unit: Optional[str] = None
    anti_goals: Optional[str] = None
    accountability: Optional[str] = None
    # Plano da meta (spec 113): tudo opcional, sempre com as palavras do usuário.
    value_area: Optional[str] = None
    about_health: Optional[bool] = None
    weekly_target: Optional[int] = None
    weekly_current: Optional[int] = None
    minimum_text: Optional[str] = None
    starter_text: Optional[str] = None
    obstacle_text: Optional[str] = None
    draft: Optional[bool] = None


class UpdateGoalBody(BaseModel):
    """Body de edição de meta (PATCH parcial — só campos enviados são aplicados)."""
    title: Optional[str] = None
    why: Optional[str] = None
    life_area: Optional[str] = None
    metric_target: Optional[float] = None
    metric_unit: Optional[str] = None
    metric_current: Optional[float] = None              # atualizar o valor atual (FR-005)
    deadline: Optional[str] = None
    anti_goals: Optional[str] = None
    accountability: Optional[str] = None
    # Plano da meta (spec 113): tudo opcional, sempre com as palavras do usuário.
    value_area: Optional[str] = None
    about_health: Optional[bool] = None
    weekly_target: Optional[int] = None
    weekly_current: Optional[int] = None
    minimum_text: Optional[str] = None
    starter_text: Optional[str] = None
    obstacle_text: Optional[str] = None
    draft: Optional[bool] = None


class AddMilestoneBody(BaseModel):
    """Body de criação de marco."""
    title: str


class UpdateMilestoneBody(BaseModel):
    """Body de edição de marco (renomear e/ou concluir/reabrir)."""
    title: Optional[str] = None
    done: Optional[bool] = None


class LinkMovementBody(BaseModel):
    """Body de vínculo/desvínculo de um movimento (item de execução) a uma meta."""
    item_type: Literal["experiment", "task", "habit"]
    item_id: int


class LinkExternalItemBody(BaseModel):
    """Body de vínculo/desvínculo de um item de outro agente a uma meta (spec 036)."""
    provider_id: str
    entity_id: str


class SetMetricModeBody(BaseModel):
    """Body de alternância do modo da métrica de uma meta (spec 036)."""
    mode: Literal["manual", "auto"]


class ReviewGoalBody(BaseModel):
    """Body da pergunta leve sobre a meta; sem ``decision``, só dispensa (spec 113)."""
    decision: Optional[Literal["continue", "change", "let_go"]] = None
    feels_good: Optional[bool] = None
    note: Optional[str] = None
    new_deadline: Optional[str] = None


class LogGoalBody(BaseModel):
    """Body de "Fiz hoje" (``done_on`` vazio = hoje)."""
    done_on: Optional[str] = None
    kind: Literal["normal", "minimum"] = "normal"


class GoalWeekBody(BaseModel):
    """Body da semana da meta: difícil ou não, e o que atrapalhou."""
    hard: Optional[bool] = None
    note: Optional[str] = None


class MarkStepSeenBody(BaseModel):
    """Body de marcação de passo visto na revisão semanal (spec 035)."""
    step: Literal["inbox", "next_actions", "waiting", "lists", "calendar", "someday"]


class CompleteReviewBody(BaseModel):
    """Body de conclusão da revisão semanal — nota final opcional (spec 035)."""
    note: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Sidebar / listas / grupos / colunas
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/sidebar")
def get_sidebar_route(user: dict = Depends(require_user)) -> dict:
    """Payload único da sidebar (grupos + listas com contagem e flag de board)."""
    return get_sidebar()  # listagem — sem _check_result


@router.post("/projects", status_code=201)
def create_project_route(body: CreateProjectBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma lista."""
    return _check_result(create_project(**body.model_dump(exclude_unset=True)))


@router.patch("/projects/{project_id}")
def update_project_route(project_id: int, body: UpdateProjectBody, user: dict = Depends(require_user)) -> dict:
    """Edita uma lista (renomear, mover de grupo, cor/ícone, reordenar)."""
    return _check_result(update_project(project_id, **body.model_dump(exclude_unset=True)))


@router.delete("/projects/{project_id}")
def delete_project_route(
    project_id: int,
    mode: str = Query(..., description="move_to_inbox | delete_tasks"),
    user: dict = Depends(require_user),
) -> dict:
    """Exclui uma lista; ``mode`` decide o destino das tarefas. Inbox → 400."""
    return _check_result(delete_project(project_id, mode))


@router.get("/projects/archived")
def list_archived_projects_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista as listas arquivadas, com data de arquivamento e contagem de tarefas (spec 039)."""
    return list_archived_projects()  # listagem — sem _check_result


@router.post("/projects/{project_id}/archive")
def archive_project_route(project_id: int, user: dict = Depends(require_user)) -> dict:
    """Arquiva uma lista sem tocar tarefas/colunas (spec 039). Inbox → 400."""
    return _check_result(archive_project(project_id))


@router.post("/projects/{project_id}/restore")
def restore_project_route(project_id: int, user: dict = Depends(require_user)) -> dict:
    """Restaura uma lista arquivada (spec 039)."""
    return _check_result(restore_project(project_id))


@router.post("/groups", status_code=201)
def create_group_route(body: CreateGroupBody, user: dict = Depends(require_user)) -> dict:
    """Cria um grupo de listas."""
    return _check_result(create_group(**body.model_dump(exclude_unset=True)))


@router.patch("/groups/{group_id}")
def update_group_route(group_id: int, body: UpdateGroupBody, user: dict = Depends(require_user)) -> dict:
    """Renomeia/reordena um grupo."""
    return _check_result(update_group(group_id, **body.model_dump(exclude_unset=True)))


@router.post("/groups/{group_id}/context")
def set_group_context_route(group_id: int, body: SetGroupContextBody, user: dict = Depends(require_user)) -> dict:
    """Define o contexto (Pessoal/Trabalho) de todas as listas do grupo de uma vez (spec 038, FR-003)."""
    return _check_result(set_group_context(group_id, body.context))


@router.delete("/groups/{group_id}")
def delete_group_route(group_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui um grupo (as listas dele ficam sem grupo)."""
    return _check_result(delete_group(group_id))


@router.get("/projects/{project_id}/columns")
def list_columns_route(project_id: int, user: dict = Depends(require_user)) -> list[dict]:
    """Lista as colunas do board de uma lista."""
    return list_columns(project_id)  # listagem


@router.post("/columns", status_code=201)
def create_column_route(body: CreateColumnBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma coluna (a primeira ativa o Kanban)."""
    return _check_result(create_column(**body.model_dump(exclude_unset=True)))


@router.patch("/columns/{column_id}")
def update_column_route(column_id: int, body: UpdateColumnBody, user: dict = Depends(require_user)) -> dict:
    """Renomeia/reordena/marca done uma coluna."""
    return _check_result(update_column(column_id, **body.model_dump(exclude_unset=True)))


@router.delete("/columns/{column_id}")
def delete_column_route(column_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui uma coluna (as tarefas dela ficam sem coluna)."""
    return _check_result(delete_column(column_id))


@router.put("/projects/{project_id}/columns/order")
def reorder_columns_route(project_id: int, body: ReorderColumnsBody, user: dict = Depends(require_user)) -> dict:
    """Reordena as colunas do board de uma lista (ids na ordem final, todas as colunas)."""
    return _check_result(reorder_columns(project_id, body.ids))


@router.post("/projects/{project_id}/copy-columns", status_code=201)
def copy_columns_route(
    project_id: int,
    body: CopyColumnsBody,
    user: dict = Depends(require_user),
) -> dict:
    """Copia a estrutura de colunas de outro board para esta lista (sem tarefas).

    Só funciona se a lista de destino ainda não tiver board (sem colunas).
    Preserva nomes, ordem e o flag is_done_column. Operação transacional.
    """
    return _check_result(copy_columns(body.source_project_id, project_id))


@router.post("/projects/{project_id}/mark-reviewed")
def mark_project_reviewed_route(project_id: int, user: dict = Depends(require_user)) -> dict:
    """Marca a lista como revisada agora — passo 4 da revisão semanal (spec 035).

    Propriedade da LISTA, não da revisão: pode ser chamada fora do wizard também.
    """
    return _check_result(mark_project_reviewed(project_id))


# ─────────────────────────────────────────────────────────────────────────────
# Tarefas
# ─────────────────────────────────────────────────────────────────────────────
@router.get("")
def list_tasks_route(
    project_id: int = Query(..., description="Id da lista"),
    include_completed: bool = Query(False),
    include_deferred: bool = Query(False, description="Inclui as adiadas (start_date no futuro)"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Lista as tarefas de uma lista (com subtarefas aninhadas)."""
    return list_tasks(project_id, include_completed, include_deferred)  # listagem


@router.get("/today")
def list_tasks_today_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> dict:
    """Tarefas de hoje + vencidas (``{overdue, today}``); ``space`` = work|personal."""
    return list_tasks_today(space)  # listagem


class FilterIdsBody(BaseModel):
    """Filtro avulso das telas de tarefas (Lista, Quadro, Matriz, Calendário): a DSL das smart-lists + o espaço Trabalho/Pessoal."""
    rules: Optional[dict] = None
    space: Optional[str] = None


@router.post("/filter-ids")
def filter_ids_route(body: FilterIdsBody, user: dict = Depends(require_user)) -> dict:
    """Ids das tarefas que cumprem as regras (``ids: null`` = sem filtro); a tela cruza com o que já carregou."""
    return _check_result(filter_task_ids(body.rules, body.space))


@router.get("/eisenhower")
def list_eisenhower_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """Todas as tarefas-pai abertas para a view Eisenhower (classificação derivada no front)."""
    return list_eisenhower_tasks(space)  # listagem — sem _check_result


@router.get("/search")
def search_tasks_route(
    q: str = Query(...), space: Optional[str] = None, include_completed: bool = False,
    user: dict = Depends(require_user),
) -> list[dict]:
    """Busca tarefas por texto (abertas; ``include_completed`` inclui as concluídas)."""
    return search_tasks(q, space, include_completed)  # listagem


@router.get("/trash")
def list_trash_route(
    project_id: Optional[int] = Query(None), user: dict = Depends(require_user)
) -> list[dict]:
    """Lista a lixeira (soft delete), opcionalmente por lista."""
    return list_trash(project_id)  # listagem


# ─────────────────────────────────────────────────────────────────────────────
# Processamento do inbox (GTD) — spec 034
# ─────────────────────────────────────────────────────────────────────────────
# "/inbox" é caminho LITERAL: o conversor int de "/{task_id}" rejeita "inbox" (mesma
# garantia de /tags, /filters, /kanban-views — sem ambiguidade de rota).
@router.get("/inbox/queue")
def inbox_queue_route(user: dict = Depends(require_user)) -> dict:
    """Fila do processamento do inbox — itens ainda não processados (FR-003/FR-004)."""
    return list_inbox_queue()  # listagem — sem _check_result


@router.post("/inbox/{task_id}/process")
def process_inbox_item_route(
    task_id: int, body: ProcessInboxItemBody, user: dict = Depends(require_user)
) -> dict:
    """Aplica uma decisão do wizard a um item da fila (next_action/waiting/someday/schedule/done/trash)."""
    return _check_result(process_inbox_item(task_id, **body.model_dump(exclude_unset=True)))


# ─────────────────────────────────────────────────────────────────────────────
# Views fixas de mercado (Todas/Hoje/Amanhã/Próximos 7 Dias/Inbox) — spec 034
# ─────────────────────────────────────────────────────────────────────────────
# "/views" é caminho LITERAL — mesma garantia de /inbox/tags/filters/kanban-views.
@router.get("/views/counts")
def view_counts_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> dict:
    """Contadores das 5 views fixas, para os badges da sidebar."""
    return get_view_counts(space)  # listagem — sem _check_result


@router.get("/views/all")
def view_all_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """View fixa "Todas" — todas as tarefas abertas, independente de lista ou data."""
    return list_view_all(space)  # listagem


@router.get("/views/today")
def view_today_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """View fixa "Hoje" — vencem hoje + atrasadas."""
    return list_view_today(space)  # listagem


@router.get("/views/tomorrow")
def view_tomorrow_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """View fixa "Amanhã"."""
    return list_view_tomorrow(space)  # listagem


@router.get("/views/next7")
def view_next7_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """View fixa "Próximos 7 Dias" (inclui hoje)."""
    return list_view_next7(space)  # listagem


@router.get("/views/inbox")
def view_inbox_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """View fixa "Inbox"."""
    return list_view_inbox(space)  # listagem


@router.post("", status_code=201)
def create_task_route(body: CreateTaskBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma tarefa (ou subtarefa).

    O webapp cria tarefas com título vazio (linha-placeholder para edição inline na árvore),
    por isso passamos allow_empty_title=True. O agente Telegram chama create_task() diretamente
    sem essa flag e continua recebendo erro amigável para títulos em branco.
    """
    return _check_result(create_task(allow_empty_title=True, **body.model_dump(exclude_unset=True)))


@router.patch("/{task_id:int}")
def update_task_route(task_id: int, body: UpdateTaskBody, user: dict = Depends(require_user)) -> dict:
    """Edita uma tarefa (mover de lista aplica a regra da coluna)."""
    return _check_result(update_task(task_id, **body.model_dump(exclude_unset=True)))


@router.post("/{task_id}/complete")
def complete_task_route(
    task_id: int, body: CompleteTaskBody, user: dict = Depends(require_user)
) -> dict:
    """Completa uma tarefa.

    Atenção: ``needs_cascade`` (subtarefas abertas) **não** é erro de validação — é um
    pedido de confirmação. Retornamos 200 com o sinal para o front perguntar e repetir
    com ``cascade=true``. Erro real (tarefa inexistente) vira 400 via ``_check_result``.
    """
    result = complete_task(task_id, body.cascade, body.end_series)
    if result.get("needs_cascade"):
        return result  # 200 — o front confirma e repete com cascade=true
    return _check_result(result)  # numa recorrente, inclui generated_task_id/next_due_date


@router.post("/{task_id}/reopen")
def reopen_task_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Reabre uma tarefa concluída (bloqueado se o pai está concluído)."""
    return _check_result(reopen_task(task_id))


@router.post("/{task_id}/position")
def reorder_task_route(task_id: int, body: ReorderBody, user: dict = Depends(require_user)) -> dict:
    """Reordena uma tarefa entre dois vizinhos (posição esparsa)."""
    return _check_result(reorder_task(task_id, body.after_id, body.before_id))


@router.post("/{task_id}/move")
def move_task_route(task_id: int, body: MoveTaskBody, user: dict = Depends(require_user)) -> dict:
    """Re-parentear uma tarefa por DnD 3 zonas (before/child/after) — fatia 025.

    ``new_parent_id=None`` promove a tarefa a tarefa-raiz independente.
    Anti-ciclo e cap de profundidade (12) são validados na tool.
    """
    return _check_result(
        move_task(task_id, body.new_parent_id, body.after_id, body.before_id)
    )


@router.delete("/{task_id:int}")
def delete_task_route(
    task_id: int,
    scope: str = Query("this", description="this (só esta ocorrência) | series (a série inteira)"),
    user: dict = Depends(require_user),
) -> dict:
    """Soft delete de uma tarefa (vai para a lixeira).

    Numa recorrente, ``scope=this`` exclui só esta ocorrência e gera a próxima;
    ``scope=series`` exclui esta e desativa a regra (sem gerar).
    """
    return _check_result(delete_task(task_id, scope))


# ":int" faz o caminho só casar com números. Sem isso, "/trash/restore" (restaurar várias tarefas da
# lixeira) era interceptado por esta rota com task_id="trash" e respondia 422 em produção.
@router.post("/{task_id:int}/restore")
def restore_task_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Restaura uma tarefa da lixeira."""
    return _check_result(restore_task(task_id))


# ─────────────────────────────────────────────────────────────────────────────
# Recorrência (atalhos explícitos; o mesmo efeito de PATCH com recurrence)
# ─────────────────────────────────────────────────────────────────────────────
@router.post("/{task_id}/recurrence")
def set_recurrence_route(task_id: int, body: SetRecurrenceBody, user: dict = Depends(require_user)) -> dict:
    """Anexa/substitui a regra de recorrência de uma tarefa (exige ``due_date``)."""
    return _check_result(set_recurrence(task_id, body.rrule, body.mode))


@router.delete("/{task_id}/recurrence")
def clear_recurrence_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Remove a regra de recorrência (a tarefa volta a ser simples)."""
    return _check_result(clear_recurrence(task_id))


# ─────────────────────────────────────────────────────────────────────────────
# Tags (etiquetas) — fatia 013
# ─────────────────────────────────────────────────────────────────────────────
# Atenção à ordem das rotas: ``/tags`` e ``/by-tag`` são caminhos LITERAIS e precisam ser
# casados antes de ``/{task_id}`` (que captura qualquer coisa). Como o FastAPI casa na ordem
# de registro e ``/{task_id}`` está acima, declaramos estas com prefixos próprios (``/tags``,
# ``/by-tag``) que não colidem com o padrão numérico de ``/{task_id}`` — o conversor de tipo
# de ``task_id`` (int) já rejeita "tags"/"by-tag", então não há ambiguidade.
@router.get("/tags")
def list_tags_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista todas as tags cadastradas (ordem alfabética)."""
    return list_tags()  # listagem — sem _check_result


@router.post("/tags", status_code=201)
def create_tag_route(body: CreateTagBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma tag (erro 400 se já existir uma com o mesmo nome ignorando caixa)."""
    return _check_result(create_tag(**body.model_dump(exclude_unset=True)))


@router.patch("/tags/{tag_id}")
def update_tag_route(tag_id: int, body: UpdateTagBody, user: dict = Depends(require_user)) -> dict:
    """Renomeia/recolore uma tag."""
    return _check_result(update_tag(tag_id, **body.model_dump(exclude_unset=True)))


@router.delete("/tags/{tag_id}")
def delete_tag_route(tag_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui uma tag (os vínculos somem; as tarefas permanecem)."""
    return _check_result(delete_tag(tag_id))


@router.get("/contexts")
def list_contexts_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista os contextos de execução (ordem da sidebar)."""
    return list_contexts()  # listagem — sem _check_result


@router.post("/contexts", status_code=201)
def create_context_route(body: CreateContextBody, user: dict = Depends(require_user)) -> dict:
    """Cria um contexto (erro 400 se já existir um com o mesmo nome ignorando caixa)."""
    return _check_result(create_context(**body.model_dump(exclude_unset=True)))


@router.patch("/contexts/{context_id}")
def update_context_route(context_id: int, body: UpdateContextBody, user: dict = Depends(require_user)) -> dict:
    """Renomeia/reordena/reicona um contexto."""
    return _check_result(update_context(context_id, **body.model_dump(exclude_unset=True)))


@router.delete("/contexts/{context_id}")
def delete_context_route(context_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui um contexto (as tarefas que o usavam ficam sem contexto, nunca são apagadas)."""
    return _check_result(delete_context(context_id))


@router.get("/by-tag")
def list_tasks_by_tag_route(
    name: str = Query(..., description="Nome da tag (com ou sem #)"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Lista as tarefas abertas que têm uma determinada tag."""
    return list_tasks_by_tag(name)  # listagem


# ─────────────────────────────────────────────────────────────────────────────
# Smart-lists (filtros salvos) — fatia 013 / P2
# ─────────────────────────────────────────────────────────────────────────────
# Como nas tags, ``/filters`` é um caminho LITERAL: o conversor int de ``/{task_id}``
# rejeita "filters", então não há ambiguidade de rota.
@router.get("/filters")
def list_filters_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista as smart-lists salvas (ordem da sidebar)."""
    return list_filters()  # listagem — sem _check_result


@router.get("/filters/today-overdue")
def today_overdue_route(space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """Smart-list built-in "Hoje + Vencidas" (não persistida)."""
    return list_today_overdue(space)  # listagem


@router.get("/filters/builtins")
def list_builtins_route(user: dict = Depends(require_user)) -> list[dict]:
    """Built-ins GTD adicionais (Próximas Ações, Aguardando, Algum dia, Rápidas, Alta energia)."""
    return list_builtin_filters()  # listagem — metadados {key, name, icon}


@router.get("/filters/builtin/{key}/tasks")
def builtin_tasks_route(key: str, space: Optional[str] = None, user: dict = Depends(require_user)) -> list[dict]:
    """Abre um built-in GTD pela chave e devolve as tarefas que casam (lista plana)."""
    return list_tasks_by_builtin(key, space)  # listagem


@router.post("/filters", status_code=201)
def create_filter_route(body: CreateFilterBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma smart-list (rejeita regra sem condição com 400)."""
    return _check_result(create_filter(**body.model_dump(exclude_unset=True)))


@router.patch("/filters/{filter_id}")
def update_filter_route(filter_id: int, body: UpdateFilterBody, user: dict = Depends(require_user)) -> dict:
    """Edita uma smart-list (nome, regras, ícone, view padrão, posição)."""
    return _check_result(update_filter(filter_id, **body.model_dump(exclude_unset=True)))


@router.delete("/filters/{filter_id}")
def delete_filter_route(filter_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui uma smart-list (nenhuma tarefa é afetada)."""
    return _check_result(delete_filter(filter_id))


@router.get("/filters/{filter_id}/tasks")
def filter_tasks_route(filter_id: int, space: Optional[str] = None, user: dict = Depends(require_user)) -> dict:
    """Abre uma smart-list: ``{tasks, orphans}`` (referências órfãs sinalizadas, sem erro)."""
    return list_tasks_by_filter(filter_id, space)  # listagem


# ─────────────────────────────────────────────────────────────────────────────
# Views de Kanban configuráveis — spec 024
# ─────────────────────────────────────────────────────────────────────────────
# ``/kanban-views`` é um caminho LITERAL: o conversor int de ``/{task_id}`` rejeita
# "kanban-views", então não há ambiguidade de rota (mesma garantia de /filters).
@router.get("/kanban-views")
def list_kanban_views_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista as views de Kanban (sempre inclui a built-in "Completa")."""
    return list_views()  # listagem — sem _check_result


@router.post("/kanban-views", status_code=201)
def create_kanban_view_route(body: CreateKanbanViewBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma view customizada (valida display/slots e o filtro opcional)."""
    return _check_result(create_view(**body.model_dump(exclude_unset=True)))


@router.patch("/kanban-views/{view_id}")
def update_kanban_view_route(view_id: int, body: UpdateKanbanViewBody, user: dict = Depends(require_user)) -> dict:
    """Edita uma view; a built-in "Completa" é imutável (rejeitada com 400)."""
    return _check_result(update_view(view_id, **body.model_dump(exclude_unset=True)))


@router.delete("/kanban-views/{view_id}")
def delete_kanban_view_route(view_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui uma view customizada; a built-in "Completa" não pode ser excluída."""
    return _check_result(delete_view(view_id))


class KanbanBoardBody(BaseModel):
    """Board de uma lista com um filtro avulso (a mesma DSL das smart-lists), sem salvar view."""
    project_id: int
    rules: Optional[dict] = None


@router.post("/kanban-board")
def kanban_board_filtered_route(body: KanbanBoardBody, user: dict = Depends(require_user)) -> list[dict]:
    """Tarefas do board de uma lista filtradas por regras avulsas (inclui concluídas)."""
    return _check_result(filter_board(body.project_id, body.rules))["tasks"]


@router.get("/kanban-views/{view_id}/board")
def kanban_view_board_route(
    view_id: int,
    project_id: int = Query(..., description="Lista (board) a carregar"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Tarefas do board de uma lista com o filtro da view aplicado (US3). Listagem."""
    return list_board_for_view(view_id, project_id)


# ─────────────────────────────────────────────────────────────────────────────
# Board de Grupo — Kanban agregado por status unificado
# ─────────────────────────────────────────────────────────────────────────────
# NOTA DE ROTA: o prefixo literal "/groups/" garante que esta rota nunca seja
# capturada pelo conversor int do GET /{task_id} (que fica no final do arquivo).
# Registrada aqui, junto dos outros endpoints estáticos, antes do /{task_id} final.
class GroupBoardFilterBody(BaseModel):
    """Filtro avulso do quadro de um grupo (mesma DSL das smart-lists)."""
    rules: Optional[dict] = None


@router.post("/groups/{group_id}/board-filter")
def group_board_filter_route(group_id: int, body: GroupBoardFilterBody, user: dict = Depends(require_user)) -> dict:
    """Ids das tarefas do grupo que cumprem as regras (``ids: null`` = sem filtro)."""
    return _check_result(filter_group_board_ids(group_id, body.rules))


@router.get("/groups/{group_id}/board")
def group_board_route(group_id: int, user: dict = Depends(require_user)) -> dict:
    """Board agregado de um grupo: listas + colunas unificadas + tarefas.

    As colunas de mesmo nome (case-insensitive) de listas diferentes são mescladas
    numa coluna única. Cada tarefa retornada traz ``project_id`` e ``column_id`` para
    que o frontend consiga resolver qual coluna-membro usar ao arrastar.

    Listagem — o payload de sucesso NÃO tem campo ``status``, portanto não passa por
    ``_check_result``. Grupo inexistente retorna status=error → 400.
    """
    # get_group_board devolve {"status":"error"} se o grupo não existir
    # ou o payload completo {group, lists, columns, tasks} quando tudo certo.
    # _check_result trata o caso de erro e deixa o sucesso passar intacto.
    return _check_result(get_group_board(group_id))


# ─────────────────────────────────────────────────────────────────────────────
# Calendário (consulta por intervalo) — fatia 013 / P3
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/calendar")
def calendar_route(
    start: str = Query(..., description="Início da janela (AAAA-MM-DD)"),
    end: str = Query(..., description="Fim da janela (AAAA-MM-DD)"),
    project_id: Optional[int] = Query(None, description="Restringe a uma lista"),
    space: Optional[str] = Query(None, description="work | personal — espaço da lista (spec 075)"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Tarefas datadas + ocorrências virtuais das recorrentes na janela (sem materializar)."""
    return list_tasks_in_range(start, end, project_id, space)  # listagem


# ─────────────────────────────────────────────────────────────────────────────
# Calendar Hub — fatia 019 (US2): providers cross-agent + prefs de exibição
# ─────────────────────────────────────────────────────────────────────────────

class CalendarPrefBody(BaseModel):
    """Body do PATCH de preferência de calendário (todos os campos opcionais)."""
    visible: Optional[bool] = None
    color: Optional[str] = None
    position: Optional[int] = None
    context: Optional[Literal["personal", "work"]] = None  # spec 038


@router.get("/calendar/sources")
def calendar_sources_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista todas as fontes de calendário registradas no hub, com prefs do usuário.

    Retorna kaguya, nami, frieren, violet, akane e (quando as credenciais OAuth do
    Google Calendar estão configuradas) a fonte "gcal" — Agenda pessoal. As prefs
    de cor e visibilidade de cada fonte são mescladas da tabela ``calendar_prefs``.

    A fonte "gcal" não está no hub para evitar duplicação com o aggregate (eventos
    do Google chegam via endpoint separado /calendar/events). O endpoint a injeta
    aqui para que ela apareça na sidebar e o frontend saiba que deve carregá-la.
    """
    # with_prefs=True mescla as prefs do banco (cor/visibilidade) sobre os metadados base
    sources = list_sources(with_prefs=True)

    # Injeta um item por calendário Google quando as credenciais OAuth estão configuradas.
    # Sem o refresh_token a integração não funciona — melhor não exibir nada.
    import os
    if os.environ.get("GOOGLE_CALENDAR_REFRESH_TOKEN"):
        # Carrega as prefs salvas para todos os calendários Google (chave: "gcal:<cal_id>")
        try:
            from agents.kaguya.calendar_prefs import get_calendar_prefs
            prefs_by_id = {p["calendar_id"]: p for p in get_calendar_prefs()}
        except Exception:
            prefs_by_id = {}

        # Busca os calendários reais da conta Google.
        # Se o Google estiver offline, silencia o erro e continua sem fontes gcal.
        from agents.kaguya import gcal as gcal_mod
        try:
            gcal_calendars = gcal_mod.list_calendars()
        except Exception:
            gcal_calendars = []

        # Calendários a pular: espelho de tarefas (já representado por "kaguya"),
        # TickTick, e os calendários-espelho do Calendar Hub (spec 069 —
        # "Nami — Finanças", "Mai — Séries", ...): esses já são fontes próprias na
        # seção "Makima" da sidebar; listá-los aqui de novo, na seção "Google",
        # duplicaria cada um.
        _SKIP_NAMES = {"TickTick", *gcal_mod.MIRRORED_SOURCES.values()}

        # "Kaguya — Hábitos" (spec 067) NÃO é uma fonte do hub — os alertas são
        # eventos recorrentes reais do Google, que chegam pelo feed /calendar/events
        # e são filtrados client-side por "gcal:<calendar_id>". Então a entrada aqui
        # PRECISA continuar com id "gcal:<id>" (senão os alertas somem do grid), mas
        # é reformatada para viver na seção "Makima" (kind "base", conta "makima"),
        # sem o toggle Trabalho/Pessoal — igual às demais fontes gerenciadas pela Kaguya.
        _HABITS_CAL_NAME = "Kaguya — Hábitos"

        # Índice da fonte "kaguya" (Tarefas) — para inserir os Hábitos logo em seguida.
        _kaguya_idx = next((i for i, s in enumerate(sources) if s.get("id") == "kaguya"), -1)

        for idx, c in enumerate(gcal_calendars):
            if c.get("is_kaguya"):
                continue
            if c.get("name") in _SKIP_NAMES:
                continue

            # Cada calendário Google vira uma fonte "gcal:<id>" — chave única
            source_id = f"gcal:{c['id']}"
            pref = prefs_by_id.get(source_id, {})

            if c.get("name") == _HABITS_CAL_NAME:
                habits_entry = {
                    "id": source_id,  # mantém "gcal:<id>" p/ o feed de eventos e o filtro de visibilidade
                    "account": "makima",
                    "kind": "base",
                    "name": "Kaguya · Hábitos",
                    "color": pref.get("color") or c.get("bg_color") or "oklch(0.62 0.19 290)",
                    "visible": pref.get("visible", True),
                    "position": pref.get("position", 1),
                    "writable": c.get("writable", False),
                }
                if _kaguya_idx >= 0:
                    sources.insert(_kaguya_idx + 1, habits_entry)
                    _kaguya_idx = -1  # não inserir de novo se o loop revisitar (defensivo)
                else:
                    sources.append(habits_entry)
                continue

            sources.append({
                "id": source_id,
                # Conta separada na sidebar para distinguir da suíte Makima
                "account": "Google",
                "kind": "integration",
                "name": c["name"],
                # Prioridade: pref do usuário > cor nativa do Google > azul Google padrão
                "color": pref.get("color") or c.get("bg_color") or "#4285F4",
                "visible": pref.get("visible", True),
                "position": pref.get("position", 90 + idx),
                # Indica se o usuário tem permissão de escrita (owner/writer) neste calendário
                "writable": c.get("writable", False),
                # Trabalho/Pessoal (spec 038) — decide contra qual capacity do Meu Dia conta.
                "context": pref.get("context") or "personal",
            })

    return sources


@router.get("/calendar/aggregate")
def calendar_aggregate_route(
    start: str = Query(..., description="Início da janela (AAAA-MM-DD)"),
    end: str = Query(..., description="Fim da janela (AAAA-MM-DD)"),
    sources: Optional[str] = Query(None, description="Source IDs separados por vírgula para filtrar"),
    user: dict = Depends(require_user),
) -> dict:
    """Agrega eventos de todos os provedores (ou dos filtrados) em um feed único.

    O parâmetro ``sources`` aceita uma lista separada por vírgula de source IDs
    (ex.: ``nami,frieren``). Quando omitido, usa todas as fontes visíveis.
    Provedores com erro vão para ``result["errors"]`` sem interromper os demais.
    """
    # Converte a string de query param em lista de IDs ou None (para "todas as fontes")
    sources_list = [s.strip() for s in sources.split(",")] if sources else None
    # aggregate retorna {"sources": [...], "items": [...], "errors": [...]}
    return aggregate(start, end, sources=sources_list)


@router.get("/calendar/prefs")
def calendar_prefs_route(user: dict = Depends(require_user)) -> list[dict]:
    """Retorna as preferências de exibição de todos os calendários salvas no banco."""
    return get_calendar_prefs()  # listagem — sem _check_result


@router.patch("/calendar/prefs/{calendar_id}")
def set_calendar_pref_route(
    calendar_id: str,
    body: CalendarPrefBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualiza as preferências de um calendário (upsert parcial).

    Apenas os campos não-None do body são atualizados — campos ausentes preservam
    o valor atual (ou usam o padrão ao inserir pela primeira vez).
    """
    return _check_result(
        set_calendar_pref(
            calendar_id,
            visible=body.visible,
            color=body.color,
            position=body.position,
            context=body.context,
        )
    )


# ─────────────────────────────────────────────────────────────────────────────
# Google Calendar CRUD — fatia 019, US4 (T031)
# ─────────────────────────────────────────────────────────────────────────────
# Importação lazy dentro de cada endpoint: as funções de gcal.py dependem de
# google-auth, que pode não estar instalado em todos os ambientes.
# Todos os endpoints exigem Depends(require_user) — sem exceção.

class GCalEventBody(BaseModel):
    """Body compartilhado para criação/atualização de evento Google Calendar."""
    summary: str
    start: str                        # ISO 8601 (com hora) ou YYYY-MM-DD (all-day)
    end: str
    all_day: bool = False
    description: Optional[str] = None
    location: Optional[str] = None


class GCalEventPatchBody(BaseModel):
    """Body de atualização parcial de evento Google Calendar (todos os campos opcionais)."""
    summary: Optional[str] = None
    start: Optional[str] = None
    end: Optional[str] = None
    all_day: Optional[bool] = None
    description: Optional[str] = None
    location: Optional[str] = None
    color: Optional[str] = None       # cor customizada por evento (exibida no overlay)
    calendar_id: Optional[str] = None # ID do calendário Google de origem (para editar o correto)


@router.get("/calendar/calendars")
def list_gcal_calendars_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista todos os calendários Google disponíveis na conta.

    Retorna ``is_main`` e ``is_kaguya`` para que a UI possa distinguir o principal
    e o espelho de tarefas do bot.
    """
    from agents.kaguya import gcal
    return gcal.list_calendars()


@router.get("/calendar/events")
def list_gcal_events_route(
    start: str = Query(..., description="Data de início YYYY-MM-DD"),
    end: str = Query(..., description="Data de fim YYYY-MM-DD (inclusive)"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Lista eventos de todos os calendários Google no intervalo.

    Exclui automaticamente "Kaguya — Tarefas" e "TickTick" para evitar
    duplicatas com as tarefas já renderizadas pelo sistema (anti-duplicação D6).
    **Inclui** os alertas de hábito de "Kaguya — Hábitos" (spec 067, exclude
    padrão de `gcal.list_events`, sem override) — diferente do Meu Dia e do
    digest matinal, que pedem `exclude` explícito para escondê-los.
    Retorna lista vazia (não 500) em caso de falha de autenticação ou indisponibilidade
    do Google Calendar — o frontend já tem catch() que trata lista vazia graciosamente.
    """
    import logging
    from agents.kaguya import gcal
    try:
        return gcal.list_events(start, end)
    except Exception as exc:
        # Não propaga 500 para o frontend — GCal offline/auth inválido não deve
        # quebrar o calendário todo. O log preserva o rastreio para diagnóstico.
        logging.getLogger(__name__).error("gcal.list_events falhou: %s", exc, exc_info=True)
        return []


@router.get("/calendar/gcal-status")
def gcal_status_route(user: dict = Depends(require_user)) -> dict:
    """Verifica se o Google Calendar está autenticado e acessível.

    Retorna ``{"connected": True}`` quando o token OAuth é válido, ou
    ``{"connected": False, "reason": "<mensagem>"}`` quando não é — por exemplo,
    quando o refresh token foi revogado (``invalid_grant``) ou as variáveis
    GOOGLE_CALENDAR_* não estão configuradas.

    Usado pelo frontend para mostrar um aviso visível na fonte "Agenda pessoal"
    em vez de sumir silenciosamente quando a autenticação falha.
    """
    import os
    import logging

    # Se nem o refresh token está configurado, não há o que checar.
    if not os.environ.get("GOOGLE_CALENDAR_REFRESH_TOKEN"):
        return {"connected": False, "reason": "GOOGLE_CALENDAR_REFRESH_TOKEN não configurado"}

    from agents.kaguya import gcal
    try:
        # Tenta construir o serviço OAuth — isso renuncia o access token se necessário.
        # Se o refresh token estiver revogado, lança RefreshError aqui.
        gcal._get_service()
        return {"connected": True, "reason": None}
    except Exception as exc:
        # Loga com nível WARNING (não ERROR, pois o frontend vai mostrar o aviso para o usuário)
        logging.getLogger(__name__).warning("gcal_status: autenticação falhou — %s", exc)
        # Extrai a mensagem curta para exibir na UI (sem stacktrace completo)
        reason = str(exc)
        # O invalid_grant é a causa mais comum; torna a mensagem amigável
        if "invalid_grant" in reason:
            reason = "Token revogado ou expirado — rode scripts/authorize_calendar.py para gerar um novo"
        return {"connected": False, "reason": reason}


@router.post("/calendar/events", status_code=201)
def create_gcal_event_route(
    body: GCalEventBody,
    user: dict = Depends(require_user),
) -> dict:
    """Cria um evento no calendário principal (GOOGLE_CALENDAR_MAIN_CALENDAR_ID).

    Para criação no calendário "Kaguya — Tarefas" (espelho de tarefa), usar
    ``create_task`` com data — o gcal_sync espelha automaticamente.
    """
    import os
    from agents.kaguya import gcal
    cal_id = os.environ.get("GOOGLE_CALENDAR_MAIN_CALENDAR_ID", "primary")
    result = gcal.create_event(
        calendar_id=cal_id,
        summary=body.summary,
        start=body.start,
        end=body.end,
        all_day=body.all_day,
        description=body.description or "",
        location=body.location or "",
    )
    # Invalida o cache de eventos para que a nova criação apareça imediatamente
    # na próxima chamada a list_events() — sem esperar o TTL de 60s expirar.
    gcal.invalidate_events_cache()
    return result


@router.patch("/calendar/events/{event_id}")
def update_gcal_event_route(
    event_id: str,
    body: GCalEventPatchBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualiza campos de um evento Google Calendar existente.

    Apenas os campos não-None do body são alterados; os demais preservam o valor atual.
    O ``event_id`` aqui pode ser de qualquer calendário — usa o calendário principal
    para simplificar (a maioria dos eventos da "Agenda pessoal" está lá).
    """
    import os
    from agents.kaguya import gcal
    # Usa o calendário informado pelo frontend (para calendários secundários) ou o principal
    cal_id = body.calendar_id or os.environ.get("GOOGLE_CALENDAR_MAIN_CALENDAR_ID", "primary")
    patch = body.model_dump(exclude_none=True)
    # Remove campos que não são passados para gcal.update_event
    patch.pop("color", None)
    patch.pop("calendar_id", None)
    result = gcal.update_event(calendar_id=cal_id, event_id=event_id, **patch)
    # Invalida o cache de eventos para que a edição apareça imediatamente
    gcal.invalidate_events_cache()
    return result


@router.delete("/calendar/events/{event_id}")
def delete_gcal_event_route(
    event_id: str,
    calendar_id: Optional[str] = Query(None, description="ID do calendário Google de origem"),
    user: dict = Depends(require_user),
) -> dict:
    """Remove um evento Google Calendar (irreversível).

    Usa ``calendar_id`` quando informado (para calendários secundários) ou o principal
    configurado em GOOGLE_CALENDAR_MAIN_CALENDAR_ID.
    Para remover do espelho de tarefas, usar ``delete_task`` — o gcal_sync
    remove o evento automaticamente.
    """
    import os
    from agents.kaguya import gcal
    cal_id = calendar_id or os.environ.get("GOOGLE_CALENDAR_MAIN_CALENDAR_ID", "primary")
    result = _check_result(gcal.delete_event(calendar_id=cal_id, event_id=event_id))
    # Invalida o cache de eventos para que a exclusão apareça imediatamente
    gcal.invalidate_events_cache()
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Hábitos — fatia 014 / Fase 4
# ─────────────────────────────────────────────────────────────────────────────
# Como nas tags, ``/habits`` é um caminho LITERAL: o conversor int de ``/{task_id}`` rejeita
# "habits", então não há ambiguidade de rota. As métricas (força/aderência) vêm calculadas na
# leitura pela camada de lógica — o router só envelopa as funções (paridade com o Telegram).
@router.get("/habits")
def list_habits_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista os hábitos ativos, com força, aderência e estado de hoje."""
    return list_habits()  # listagem — sem _check_result


@router.post("/habits", status_code=201)
def create_habit_route(body: CreateHabitBody, user: dict = Depends(require_user)) -> dict:
    """Cria um hábito (erro 400 se a frequência for inválida)."""
    return _check_result(create_habit(**body.model_dump(exclude_unset=True)))


# Estático — declarado ANTES de /habits/{habit_id} (mesma regra das outras rotas literais
# desta seção). Lista as fontes automáticas registradas (spec 036).
@router.get("/habits/source-providers")
def list_habit_source_providers_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista as fontes automáticas de hábito disponíveis (ex.: diário da Violet)."""
    return list_habit_source_providers()  # listagem — sem _check_result


# Estático — antes de /habits/{habit_id}. Hábitos arquivados (para restaurar).
@router.get("/habits/archived")
def list_archived_habits_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista os hábitos arquivados."""
    return list_archived_habits()  # listagem — sem _check_result


@router.get("/habits/{habit_id}")
def get_habit_route(habit_id: int, user: dict = Depends(require_user)) -> dict:
    """Detalhe de um hábito (com força/aderência)."""
    result = get_habit(habit_id)
    # get_habit devolve {"status": "error"} quando não encontra → vira 400 via _check_result.
    return _check_result(result) if result.get("status") == "error" else result


@router.patch("/habits/{habit_id}")
def update_habit_route(habit_id: int, body: UpdateHabitBody, user: dict = Depends(require_user)) -> dict:
    """Edita um hábito (nome, frequência, meta, ícone, cor)."""
    return _check_result(update_habit(habit_id, **body.model_dump(exclude_unset=True)))


@router.delete("/habits/{habit_id}")
def archive_habit_route(habit_id: int, user: dict = Depends(require_user)) -> dict:
    """Arquiva um hábito (soft delete — o histórico é preservado)."""
    return _check_result(archive_habit(habit_id))


@router.post("/habits/{habit_id}/restore")
def restore_habit_route(habit_id: int, user: dict = Depends(require_user)) -> dict:
    """Reativa um hábito arquivado (o histórico volta intacto)."""
    return _check_result(unarchive_habit(habit_id))


@router.get("/habits/{habit_id}/history")
def habit_history_route(
    habit_id: int,
    year: int = Query(..., description="Ano do histórico (ex.: 2026)"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Check-ins de um hábito num ano (esparso) para o heatmap anual."""
    return get_habit_history(habit_id, year)  # listagem


@router.post("/habits/{habit_id}/checkin")
def check_in_route(habit_id: int, body: CheckInBody, user: dict = Depends(require_user)) -> dict:
    """Registra/atualiza o check-in de um dia (um por dia; refazer atualiza o valor)."""
    return _check_result(check_in(habit_id, body.date, body.value))


@router.delete("/habits/{habit_id}/checkin")
def remove_check_in_route(
    habit_id: int,
    date: Optional[str] = Query(None, description="Dia do check-in (AAAA-MM-DD); vazio = hoje"),
    user: dict = Depends(require_user),
) -> dict:
    """Remove o check-in de um dia (desfaz o cumprimento)."""
    return _check_result(remove_check_in(habit_id, date))


# Meu Dia (spec 067) — hábito selecionado entra no plano/capacidade do dia (GET /my-day
# devolve a chave `habitos`). Mesmo padrão de POST/DELETE das tarefas em `/{task_id}/my-day`
# (mesmo body `AddToMyDayBody` — a forma é idêntica, sem motivo pra duplicar o modelo).
@router.post("/habits/{habit_id}/my-day")
def add_habit_to_my_day_route(
    habit_id: int, body: AddToMyDayBody = AddToMyDayBody(), user: dict = Depends(require_user)
) -> dict:
    """Adiciona o hábito ao Meu Dia de uma data — sua duração entra na capacidade do dia."""
    return _check_result(add_habit_to_my_day(habit_id, body.date))


@router.delete("/habits/{habit_id}/my-day")
def remove_habit_from_my_day_route(habit_id: int, user: dict = Depends(require_user)) -> dict:
    """Tira o hábito do Meu Dia, sem arquivá-lo."""
    return _check_result(remove_habit_from_my_day(habit_id))


# ─────────────────────────────────────────────────────────────────────────────
# Tiny Experiments — spec 029
# ─────────────────────────────────────────────────────────────────────────────
# IMPORTANTE (contrato): as rotas ESTÁTICAS (/experiments e /experiments/due-today) são
# declaradas ANTES da paramétrica /experiments/{id} — senão o FastAPI capturaria "due-today"
# como {id}. As métricas de aderência vêm calculadas na leitura pela camada de lógica.
@router.get("/experiments")
def list_experiments_route(
    include_completed: bool = Query(False, description="Inclui os concluídos"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Lista os experimentos (ativos/pausados; concluídos se ``include_completed``)."""
    return list_experiments(include_completed)  # listagem — sem _check_result


@router.get("/experiments/due-today")
def experiments_due_today_route(user: dict = Depends(require_user)) -> list[dict]:
    """Experimentos ativos cuja cadência cai hoje e ainda sem check-in (para o Meu Dia)."""
    return list_experiments_due_today()  # listagem — sem _check_result


@router.get("/experiments/to-review")
def experiments_to_review_route(user: dict = Depends(require_user)) -> list[dict]:
    """Experimentos que terminaram e ainda não foram vistos (convite discreto do Meu Dia)."""
    return list_experiments_to_review()  # listagem — sem _check_result


@router.post("/experiments", status_code=201)
def create_experiment_route(body: CreateExperimentBody, user: dict = Depends(require_user)) -> dict:
    """Cria um experimento (400 se ``end_date < start_date`` ou cadência inválida)."""
    return _check_result(create_experiment(**body.model_dump(exclude_unset=True)))


@router.get("/experiments/{experiment_id}")
def get_experiment_route(experiment_id: int, user: dict = Depends(require_user)) -> dict:
    """Detalhe de um experimento (com ``logs`` e métricas derivadas)."""
    result = get_experiment(experiment_id)
    # get_experiment devolve {"status": "error"} quando não encontra → vira 400 via _check_result.
    return _check_result(result) if result.get("status") == "error" else result


@router.patch("/experiments/{experiment_id}")
def update_experiment_route(
    experiment_id: int, body: UpdateExperimentBody, user: dict = Depends(require_user)
) -> dict:
    """Edita um experimento (fórmula, why/hipótese, cadência, datas)."""
    return _check_result(update_experiment(experiment_id, **body.model_dump(exclude_unset=True)))


@router.delete("/experiments/{experiment_id}")
def delete_experiment_route(
    experiment_id: int,
    with_task: bool = Query(False, description="Leva junto a tarefa do check-in (Desfazer da criação)"),
    user: dict = Depends(require_user),
) -> dict:
    """Exclui um experimento (hard delete — os check-ins vão junto por CASCADE)."""
    return _check_result(delete_experiment(experiment_id, with_task))


@router.post("/experiments/{experiment_id}/log")
def log_experiment_route(
    experiment_id: int, body: LogExperimentBody, user: dict = Depends(require_user)
) -> dict:
    """Registra/atualiza o check-in de um período (upsert; backfill dentro do intervalo)."""
    return _check_result(log_experiment(
        experiment_id, body.period_date, body.done, body.feeling, body.note
    ))


@router.delete("/experiments/{experiment_id}/log")
def remove_log_route(
    experiment_id: int,
    period_date: str = Query(..., description="Período do check-in (AAAA-MM-DD)"),
    user: dict = Depends(require_user),
) -> dict:
    """Remove o check-in de um período."""
    return _check_result(remove_log(experiment_id, period_date))


@router.post("/experiments/{experiment_id}/pause")
def pause_experiment_route(experiment_id: int, user: dict = Depends(require_user)) -> dict:
    """Pausa um experimento ativo."""
    return _check_result(pause_experiment(experiment_id))


@router.post("/experiments/{experiment_id}/resume")
def resume_experiment_route(experiment_id: int, user: dict = Depends(require_user)) -> dict:
    """Retoma um experimento pausado."""
    return _check_result(resume_experiment(experiment_id))


@router.post("/experiments/{experiment_id}/review")
def review_experiment_route(
    experiment_id: int, body: ReviewExperimentBody, user: dict = Depends(require_user)
) -> dict:
    """Encerra um experimento com a escolha do usuário (as respostas são opcionais)."""
    return _check_result(review_experiment(experiment_id, body.verdict, body.review, body.surprise, body.compare))


@router.post("/experiments/{experiment_id}/reopen")
def reopen_experiment_route(experiment_id: int, user: dict = Depends(require_user)) -> dict:
    """Reabre um experimento encerrado (Desfazer), com a tarefa do check-in."""
    return _check_result(reopen_experiment(experiment_id))


@router.post("/experiments/{experiment_id}/invite")
def experiment_invite_route(
    experiment_id: int, body: ExperimentInviteBody, user: dict = Depends(require_user)
) -> dict:
    """Dispensa o convite para ver o resultado, ou traz de volta."""
    return _check_result(set_review_invite(experiment_id, body.dismissed))


@router.post("/experiments/{experiment_id}/reading")
def experiment_reading_route(
    experiment_id: int, body: ExperimentReadingBody, user: dict = Depends(require_user)
) -> dict:
    """Leitura por IA dos registros, só quando pedida. Saúde nunca é enviada."""
    return _check_result(goal_ai.experiment_reading(experiment_id, body.about_health))


@router.delete("/experiments/{experiment_id}/reading")
def remove_experiment_reading_route(experiment_id: int, user: dict = Depends(require_user)) -> dict:
    """Tira a leitura da IA guardada no experimento."""
    return _check_result(set_ai_reading(experiment_id, None))


@router.post("/experiments/{experiment_id}/task")
def attach_experiment_task_route(
    experiment_id: int, body: AttachExperimentTaskBody, user: dict = Depends(require_user)
) -> dict:
    """Usa uma tarefa existente como a tarefa do check-in (a repetição dela vira a do experimento)."""
    return _check_result(attach_experiment_task(experiment_id, body.task_id))


@router.delete("/experiments/{experiment_id}/task")
def detach_experiment_task_route(experiment_id: int, user: dict = Depends(require_user)) -> dict:
    """Desvincula a tarefa do check-in (a tarefa continua; o check-in volta a ser manual)."""
    return _check_result(detach_experiment_task(experiment_id))


# ─────────────────────────────────────────────────────────────────────────────
# Metas — spec 030
# ─────────────────────────────────────────────────────────────────────────────
# IMPORTANTE (contrato): as rotas ESTÁTICAS (/goals, /goals/areas, /goals/linkable) são
# declaradas ANTES da paramétrica /goals/{goal_id} — senão o FastAPI capturaria "areas"/
# "linkable" como {goal_id}. O progresso vem calculado na leitura pela camada de lógica.
@router.get("/goals")
def list_goals_route(
    include_completed: bool = Query(False, description="Inclui as metas encerradas"),
    include_drafts: bool = Query(False, description="Inclui os rascunhos"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Lista as metas (ativas; encerradas e rascunhos só se pedidos)."""
    return list_goals(include_completed, include_drafts)  # listagem — sem _check_result


@router.get("/goals/areas")
def goal_areas_route(user: dict = Depends(require_user)) -> list[dict]:
    """Contagem de metas ativas por área da vida (SC-006)."""
    return list_goal_areas()  # listagem — sem _check_result


@router.get("/goals/value-areas")
def goal_value_areas_route(user: dict = Depends(require_user)) -> dict:
    """As 12 áreas da Avaliação dos Valores, só para ler ao lado da meta (spec 113)."""
    # A Violet é dona dos valores. Se ela falhar, a meta continua funcionando sem o texto.
    try:
        from agents.journal.values import areas_for_goals  # noqa: PLC0415
        return areas_for_goals()
    except Exception as exc:  # noqa: BLE001
        logger.warning("metas: valores indisponíveis (%s)", type(exc).__name__)
        return {"available": False, "areas": []}


@router.post("/goals/compare-value")
def goal_compare_value_route(body: CompareValueBody, user: dict = Depends(require_user)) -> dict:
    """Compara a meta com o valor escolhido por IA, só quando pedido. Saúde nunca é enviada."""
    return _check_result(goal_ai.compare_value(**body.model_dump()))


@router.post("/goals/experiment-ideas")
def goal_experiment_ideas_route(body: ExperimentIdeasBody, user: dict = Depends(require_user)) -> dict:
    """Até 3 ideias de experimento, só quando pedidas. Nada é criado aqui."""
    return _check_result(goal_ai.experiment_ideas(**body.model_dump()))


@router.get("/goals/linkable")
def goal_linkable_route(
    item_type: str = Query(..., description="experiment | task | habit"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Itens de um tipo que podem ser vinculados a uma meta (com ``linked_goal_id``)."""
    return list_linkable_items(item_type)  # listagem — sem _check_result


# Vínculo externo (cross-agent) — spec 036. Estáticas, também antes de /goals/{goal_id}.
@router.get("/goals/link-providers")
def goal_link_providers_route(user: dict = Depends(require_user)) -> list[dict]:
    """Lista os provedores de vínculo de meta registrados (ex.: livros da Frieren)."""
    return list_goal_link_providers()  # listagem — sem _check_result


@router.get("/goals/link-providers/{provider_id}/search")
def goal_link_search_route(
    provider_id: str,
    q: str = Query("", description="Texto de busca"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Busca itens vinculáveis num provedor (best-effort — lista vazia se o provedor falhar)."""
    return search_goal_link_items(provider_id, q)  # listagem — sem _check_result


@router.post("/goals", status_code=201)
def create_goal_route(body: CreateGoalBody, user: dict = Depends(require_user)) -> dict:
    """Cria uma meta (400 se o prazo for inválido; 422 se faltar título/prazo)."""
    return _check_result(create_goal(**{**body.model_dump(exclude_unset=True), "draft": bool(body.draft)}))


@router.get("/goals/{goal_id}")
def get_goal_route(goal_id: int, user: dict = Depends(require_user)) -> dict:
    """Detalhe de uma meta (com ``milestones``, ``movements`` e progresso)."""
    result = get_goal(goal_id)
    # get_goal devolve {"status": "error"} quando não encontra → vira 400 via _check_result.
    return _check_result(result) if result.get("status") == "error" else result


@router.patch("/goals/{goal_id}")
def update_goal_route(goal_id: int, body: UpdateGoalBody, user: dict = Depends(require_user)) -> dict:
    """Edita uma meta (título, métrica, prazo, área, etc.; inclui ``metric_current``)."""
    return _check_result(update_goal(goal_id, **body.model_dump(exclude_unset=True)))


@router.delete("/goals/{goal_id}")
def delete_goal_route(goal_id: int, user: dict = Depends(require_user)) -> dict:
    """Manda uma meta para a lixeira (``/restore`` traz tudo de volta)."""
    return _check_result(delete_goal(goal_id))


@router.post("/goals/{goal_id}/restore")
def restore_goal_route(goal_id: int, user: dict = Depends(require_user)) -> dict:
    """Traz de volta uma meta excluída (Desfazer)."""
    return _check_result(restore_goal(goal_id))


@router.post("/goals/{goal_id}/log")
def log_goal_route(goal_id: int, body: LogGoalBody, user: dict = Depends(require_user)) -> dict:
    """Registra que a meta foi feita num dia (normal ou o mínimo)."""
    return _check_result(log_goal(goal_id, body.done_on, body.kind))


@router.delete("/goals/{goal_id}/log")
def remove_goal_log_route(
    goal_id: int,
    done_on: str = Query(..., description="Dia do registro (AAAA-MM-DD)"),
    restore: Optional[Literal["normal", "minimum"]] = Query(None, description="Volta ao registro que havia antes"),
    user: dict = Depends(require_user),
) -> dict:
    """Tira o registro de um dia, ou devolve o anterior (Desfazer)."""
    return _check_result(remove_goal_log(goal_id, done_on, restore))


@router.put("/goals/{goal_id}/weeks/{week_start}")
def goal_week_route(goal_id: int, week_start: str, body: GoalWeekBody, user: dict = Depends(require_user)) -> dict:
    """Marca a semana atual ou a anterior como difícil, ou guarda o que atrapalhou."""
    return _check_result(set_goal_week(goal_id, week_start, **body.model_dump(exclude_unset=True)))


@router.post("/goals/{goal_id}/milestones", status_code=201)
def add_milestone_route(goal_id: int, body: AddMilestoneBody, user: dict = Depends(require_user)) -> dict:
    """Adiciona um marco a uma meta."""
    return _check_result(add_milestone(goal_id, body.title))


@router.patch("/goals/{goal_id}/milestones/{milestone_id}")
def update_milestone_route(
    goal_id: int, milestone_id: int, body: UpdateMilestoneBody, user: dict = Depends(require_user)
) -> dict:
    """Edita um marco (renomear e/ou concluir/reabrir)."""
    return _check_result(update_milestone(milestone_id, **body.model_dump(exclude_unset=True)))


@router.delete("/goals/{goal_id}/milestones/{milestone_id}")
def delete_milestone_route(goal_id: int, milestone_id: int, user: dict = Depends(require_user)) -> dict:
    """Remove um marco."""
    return _check_result(delete_milestone(milestone_id))


@router.post("/goals/{goal_id}/link")
def link_movement_route(goal_id: int, body: LinkMovementBody, user: dict = Depends(require_user)) -> dict:
    """Vincula um item (experimento/tarefa/hábito) à meta."""
    return _check_result(link_movement(goal_id, body.item_type, body.item_id))


@router.post("/goals/{goal_id}/unlink")
def unlink_movement_route(goal_id: int, body: LinkMovementBody, user: dict = Depends(require_user)) -> dict:
    """Desvincula um item da meta (o item permanece na sua seção)."""
    return _check_result(unlink_movement(body.item_type, body.item_id))


@router.post("/goals/{goal_id}/links")
def link_external_item_route(
    goal_id: int, body: LinkExternalItemBody, user: dict = Depends(require_user)
) -> dict:
    """Vincula um item de outro agente (ex.: livro da Frieren) à meta — spec 036."""
    return _check_result(link_external_item(goal_id, body.provider_id, body.entity_id))


@router.delete("/goals/{goal_id}/links/{provider_id}/{entity_id}")
def unlink_external_item_route(
    goal_id: int, provider_id: str, entity_id: str, user: dict = Depends(require_user)
) -> dict:
    """Desvincula um item externo da meta (o item de origem nunca é tocado) — spec 036."""
    return _check_result(unlink_external_item(goal_id, provider_id, entity_id))


@router.patch("/goals/{goal_id}/metric-mode")
def set_goal_metric_mode_route(
    goal_id: int, body: SetMetricModeBody, user: dict = Depends(require_user)
) -> dict:
    """Alterna o modo da métrica entre manual e automático (spec 036)."""
    return _check_result(set_metric_mode(goal_id, body.mode))


@router.post("/goals/{goal_id}/review")
def review_goal_route(goal_id: int, body: ReviewGoalBody, user: dict = Depends(require_user)) -> dict:
    """Guarda a resposta à pergunta leve sobre a meta; "deixar ir" encerra."""
    return _check_result(review_goal(goal_id, **body.model_dump()))


@router.delete("/goals/{goal_id}/reviews/{review_id}")
def undo_goal_review_route(goal_id: int, review_id: int, user: dict = Depends(require_user)) -> dict:
    """Desfaz a última resposta (e reabre a meta, se ela foi encerrada por ela)."""
    return _check_result(undo_goal_review(goal_id, review_id))


# ─────────────────────────────────────────────────────────────────────────────
# Meu Dia — fatia 016
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/my-day/prefs")
def get_myday_prefs_route(user: dict = Depends(require_user)) -> dict:
    """Preferência do modo férias (spec 065). Listagem — retorna dado direto."""
    return get_myday_prefs()


@router.patch("/my-day/prefs")
def set_myday_prefs_route(body: MyDayPrefsBody, user: dict = Depends(require_user)) -> dict:
    """Liga/desliga o modo férias — esconde o contexto Trabalho no Meu Dia e no digest."""
    return _check_result(set_myday_prefs(body.hide_work))


@router.get("/my-day")
def my_day_route(
    date: Optional[str] = Query(None, description="Data YYYY-MM-DD (vazio = hoje)"),
    user: dict = Depends(require_user),
) -> dict:
    """Ritual do Meu Dia: plano, pendências de ontem, sugestões e capacity.

    Listagem — retorna dado direto (sem ``_check_result``).
    A capacity cruza estimativas das tarefas com eventos do Google Calendar.
    Se o Calendar não responder, devolve ``capacity.calendar_ok=False`` — nunca quebra.
    """
    return list_my_day(date)   # listagem: retorna direto, sem _check_result


@router.post("/{task_id}/my-day")
def add_to_my_day_route(
    task_id: int, body: AddToMyDayBody = AddToMyDayBody(), user: dict = Depends(require_user)
) -> dict:
    """Marca a tarefa no Meu Dia de uma data (body opcional; ausente = hoje)."""
    return _check_result(add_to_my_day(task_id, body.date))


@router.delete("/{task_id}/my-day")
def remove_from_my_day_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Tira a tarefa do Meu Dia (``my_day_date = NULL``); não a apaga."""
    return _check_result(remove_from_my_day(task_id))


@router.post("/{task_id}/reschedule")
def reschedule_route(task_id: int, body: RescheduleBody, user: dict = Depends(require_user)) -> dict:
    """Atalho do ritual de pendências: move para hoje, amanhã ou tira do Meu Dia."""
    return _check_result(reschedule_pending(task_id, body.when))


@router.post("/{task_id}/time-block")
def set_time_block_route(task_id: int, body: TimeBlockBody, user: dict = Depends(require_user)) -> dict:
    """Grava o bloco de tempo (time-blocking). ``end_at`` é derivado se ausente."""
    return _check_result(set_time_block(task_id, body.start_at, body.end_at, body.duration_min))


@router.delete("/{task_id}/time-block")
def clear_time_block_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Remove o bloco de tempo (``start_at = end_at = NULL``); mantém a tarefa no plano."""
    return _check_result(clear_time_block(task_id))


# ─────────────────────────────────────────────────────────────────────────────
# Foco / Pomodoro gameficado — spec 037 + spec 062
# ─────────────────────────────────────────────────────────────────────────────
# Todas as rotas ficam sob /focus/* — nenhuma colide com /{task_id} (que é 1 segmento
# só e exige int; /focus/... tem sempre 2+ segmentos, então nunca é ambíguo com ele).
# A exceção é /tasks/{task_id}/focus-summary — 2 segmentos, também nunca colide com
# /{task_id} sozinho.

class FocusActivity(BaseModel):
    """Leitura, jogo ou baralho que dá nome ao foco (spec 100), ou um nome escrito na hora (`free`)."""
    kind: Literal["book", "game", "deck", "free"]
    ref: str = Field(min_length=1, max_length=100)


class FocusDurationBody(BaseModel):
    """Nova duração total do foco em andamento, em minutos (até um dia)."""
    focus_min: int = Field(ge=1, le=1440)


class StartFocusBody(BaseModel):
    """Corpo para iniciar sessão de foco: tarefa ou hábito (opcionais), duração e pausa planejadas."""
    task_id: Optional[int] = None
    habit_id: Optional[int] = None  # spec 062 — "focar NO hábito X"
    focus_min: int = 25
    break_min: int = 5
    force: bool = False
    remember: bool = True  # spec 097 — False: a duração não vira o novo padrão
    activity: Optional[FocusActivity] = None
    count_up: bool = False  # cronômetro: conta para cima e ignora as durações


class FinishFocusBody(BaseModel):
    """Corpo para concluir a sessão de foco (nota opcional)."""
    note: Optional[str] = None


class CancelFocusBody(BaseModel):
    """Corpo para cancelar a sessão de foco (motivo opcional)."""
    reason: Optional[str] = None  # spec 062 — "o que te tirou do foco?" (pulável)


class CheckInBefore(BaseModel):
    """Como o hábito estava antes de concluir o foco."""
    existed: bool
    value: Optional[float] = None


class ReopenFocusBody(BaseModel):
    """Corpo para desfazer o fim do foco."""
    check_in_before: Optional[CheckInBefore] = None


@router.get("/focus/prefs")
def get_focus_prefs_route(user: dict = Depends(require_user)) -> dict:
    """Preferência atual de duração (foco/pausa), lembrada entre sessões."""
    return get_focus_prefs()  # listagem — sem _check_result


@router.get("/focus/active")
def get_active_session_route(user: dict = Depends(require_user)) -> Optional[dict]:
    """Sessão ativa (com fase/tempo restante derivados), ou ``null`` se não há nenhuma.

    Fecha automaticamente qualquer sessão abandonada antes de responder (FR-008) —
    listagem, sem ``_check_result``.
    """
    return get_active_session()


@router.get("/focus/activities")
def focus_activities_route(user: dict = Depends(require_user)) -> list[dict]:
    """Livros em leitura, jogos em andamento e baralhos que podem dar nome a um foco (spec 100)."""
    return list_activities()


@router.get("/focus/timed")
def focus_timed_route(user: dict = Depends(require_user)) -> list[dict]:
    """Quanto tempo a pessoa costuma levar nas últimas coisas que cronometrou."""
    return list_timed()


@router.post("/focus/start", status_code=201)
def start_focus_route(body: StartFocusBody, user: dict = Depends(require_user)) -> dict:
    """Inicia uma sessão de foco (de uma tarefa, de um hábito, ou avulsa); 409 se já existe uma ativa."""
    result = start_session(body.task_id, body.habit_id, body.focus_min, body.break_min, body.force, body.remember,
                           body.activity and body.activity.model_dump(), body.count_up)
    if result.get("status") == "error":
        raise HTTPException(status_code=409, detail=result.get("message"))
    return result


@router.post("/focus/{session_id}/finish")
def finish_focus_route(
    session_id: int, body: FinishFocusBody = FinishFocusBody(), user: dict = Depends(require_user)
) -> dict:
    """Conclui a sessão ativa (antecipadamente ou no fim natural), com nota opcional.

    Se a sessão tinha um hábito vinculado, o check-in é feito na mesma transação
    (spec 062) — a resposta ecoa ``habit_checked_in`` para o frontend confirmar.
    """
    return _check_result(finish_session(session_id, body.note))


@router.post("/focus/{session_id}/pause")
def pause_focus_route(session_id: int, user: dict = Depends(require_user)) -> dict:
    """Pausa o foco em andamento, em qualquer aparelho."""
    return _check_result(pause_session(session_id, True))


@router.post("/focus/{session_id}/resume")
def resume_focus_route(session_id: int, user: dict = Depends(require_user)) -> dict:
    """Retoma o foco pausado."""
    return _check_result(pause_session(session_id, False))


@router.post("/focus/{session_id}/extend")
def extend_focus_route(session_id: int, user: dict = Depends(require_user)) -> dict:
    """Mais 5 minutos de foco, contados de agora."""
    return _check_result(extend_session(session_id))


@router.post("/focus/{session_id}/duration")
def set_focus_duration_route(session_id: int, body: FocusDurationBody, user: dict = Depends(require_user)) -> dict:
    """Troca a duração do foco em andamento. O Desfazer manda a duração anterior."""
    return _check_result(set_duration(session_id, body.focus_min))


@router.post("/focus/{session_id}/reopen")
def reopen_focus_route(
    session_id: int, body: ReopenFocusBody = ReopenFocusBody(), user: dict = Depends(require_user)
) -> dict:
    """Desfaz a conclusão ou a desistência recente: o foco volta a correr de onde parou."""
    return _check_result(reopen_session(session_id, body.check_in_before and body.check_in_before.model_dump()))


@router.post("/focus/{session_id}/cancel")
def cancel_focus_route(
    session_id: int, body: CancelFocusBody = CancelFocusBody(), user: dict = Depends(require_user)
) -> dict:
    """Cancela a sessão ativa — desistência ativa; motivo opcional em texto livre (spec 062)."""
    return _check_result(cancel_session(session_id, body.reason))


@router.delete("/focus/{session_id}")
def discard_focus_route(session_id: int, user: dict = Depends(require_user)) -> dict:
    """Desfaz o início de uma sessão aberta: ela some, sem contar como desistência (spec 097)."""
    return _check_result(discard_session(session_id))


@router.get("/focus/today")
def get_focus_today_route(user: dict = Depends(require_user)) -> dict:
    """Resumo do dia local: tempo total focado + número de sessões."""
    return get_focus_today()  # listagem


@router.get("/focus/week")
def get_focus_week_route(user: dict = Depends(require_user)) -> dict:
    """Série dos últimos 7 dias locais (hoje incluso)."""
    return get_focus_week()  # listagem


@router.get("/focus/history")
def get_focus_history_route(
    date: Optional[str] = Query(None, description="Dia local YYYY-MM-DD (vazio = hoje)"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Sessões ENCERRADAS de um dia local — inclui falhas, com ``outcome``/``cancel_reason`` (spec 062)."""
    return get_focus_history(date)  # listagem


@router.get("/focus/stats")
def get_focus_stats_route(
    start: str = Query(..., description="Início do período, dia local YYYY-MM-DD"),
    end: str = Query(..., description="Fim do período, dia local YYYY-MM-DD"),
    user: dict = Depends(require_user),
) -> dict:
    """Payload único do overview de foco (spec 062) — totais, por dia/hora, desfechos,
    streak, rankings e sessões cruas do período (para a floresta).
    """
    return get_focus_stats(start, end)  # listagem


@router.get("/focus/heatmap")
def get_focus_heatmap_route(
    year: int = Query(..., description="Ano, ex.: 2026"),
    user: dict = Depends(require_user),
) -> list[dict]:
    """Heatmap anual de minutos focados por dia (espelha ``/habits/{id}/history``)."""
    return get_focus_heatmap(year)  # listagem


@router.get("/focus/achievements")
def get_focus_achievements_route(user: dict = Depends(require_user)) -> list[dict]:
    """Catálogo inteiro de conquistas de foco, avaliado contra o histórico completo."""
    return get_focus_achievements()  # listagem


@router.get("/{task_id}/focus-summary")
def get_task_focus_summary_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Tempo acumulado de foco numa tarefa (cabeçalho do TaskModal)."""
    return get_task_focus_summary(task_id)  # listagem


# ─────────────────────────────────────────────────────────────────────────────
# Revisão semanal guiada — spec 035
# ─────────────────────────────────────────────────────────────────────────────
@router.get("/reviews/current")
def get_open_review_route(user: dict = Depends(require_user)) -> Optional[dict]:
    """Revisão aberta (ou ``null``) — leitura pura, não cria nada."""
    return get_open_review()  # listagem — sem _check_result


@router.post("/reviews/start")
def start_review_route(user: dict = Depends(require_user)) -> dict:
    """Inicia uma revisão nova, ou retoma a aberta (FR-005 — no máximo uma)."""
    return start_or_resume_review()  # sempre "sucesso" (cria ou retoma) — sem _check_result


@router.patch("/reviews/{review_id}/step")
def mark_step_seen_route(
    review_id: int, body: MarkStepSeenBody, user: dict = Depends(require_user)
) -> dict:
    """Marca um dos 6 passos como visto na revisão aberta (idempotente)."""
    return _check_result(mark_step_seen(review_id, body.step))


@router.post("/reviews/{review_id}/complete")
def complete_review_route(
    review_id: int, body: CompleteReviewBody, user: dict = Depends(require_user)
) -> dict:
    """Conclui a revisão — exige os 6 passos vistos (FR-006).

    ``steps_pending`` (passos faltando) **não** é erro de validação — é 200 com a lista de
    passos que faltam, para o front sinalizar quais faltam (mesmo padrão de ``needs_cascade``
    em ``complete_task_route``). Erro real (revisão inexistente/já concluída) vira 400.
    """
    result = complete_review(review_id, body.note)
    if result.get("error") == "steps_pending":
        return result  # 200 — front mostra os passos faltando
    return _check_result(result)


@router.get("/reviews/last")
def get_last_completed_review_route(user: dict = Depends(require_user)) -> Optional[dict]:
    """Revisão concluída mais recente (indicador do painel — US4), ou ``null``."""
    return get_last_completed_review()  # listagem


@router.get("/reviews/history")
def list_review_history_route(user: dict = Depends(require_user)) -> list[dict]:
    """Histórico de revisões concluídas, mais recente primeiro (FR-004)."""
    return list_review_history()  # listagem


@router.get("/reviews/waiting-ordered")
def list_waiting_ordered_route(user: dict = Depends(require_user)) -> list[dict]:
    """Itens 'aguardando', mais antigos primeiro (FR-003) — passo 3 do ritual."""
    return list_waiting_ordered()  # listagem


# ═════════════════════════════════════════════════════════════════════════════
# LEMBRETE DE PAGAMENTO (cross-agent Nami → Kaguya) — spec 047, US4
# ═════════════════════════════════════════════════════════════════════════════

class CreateReminderBody(BaseModel):
    """Corpo da requisição do botão "Lembrar-me" (Dashboard/Parcelamentos da Nami)."""
    title: str            # Ex.: "Pagar fatura Cartão Nu"
    due_date: str          # AAAA-MM-DD — data do vencimento exibido
    amount: float = 0.0    # Valor de referência (opcional, vai nas notas)
    description: str = ""  # Observação adicional (opcional)


@router.post("/reminders", status_code=201)
def create_expense_reminder_route(
    body: CreateReminderBody,
    user: dict = Depends(require_user),
) -> dict:
    """Cria um lembrete de pagamento na lista "Finanças" a partir de um vencimento da Nami.

    Protege contra duplicação (FR-005/SC-004): se já existe uma tarefa aberta com o
    mesmo título e a mesma data de vencimento na lista Finanças, não cria de novo —
    devolve a existente com `"duplicate": true`.

    Args:
        body: Título, data de vencimento e valor de referência do vencimento clicado.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", o id da tarefa (nova ou já existente) e
        "duplicate": bool.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # A checagem de duplicata vive em create_expense_reminder (compartilhada com o agente no Telegram).
    result = create_expense_reminder(
        title=body.title, due_date=body.due_date,
        amount=body.amount, description=body.description,
    )
    return _check_result(result)


# ═════════════════════════════════════════════════════════════════════════════
# SPEC 075 — agenda, dependências, massa, logbook, lixeira, templates, tags
# ═════════════════════════════════════════════════════════════════════════════

class SchedulePrefsBody(BaseModel):
    """PATCH da agenda padrão (expediente, almoço, acordar/dormir). Dias da semana em ISO (1=segunda)."""
    work_days: Optional[list[int]] = None
    work_start: Optional[str] = None
    work_end: Optional[str] = None
    lunch_start: Optional[str] = None
    lunch_end: Optional[str] = None
    lunch_is_free: Optional[bool] = None
    wake_time: Optional[str] = None
    sleep_time: Optional[str] = None
    clear_lunch: bool = False


class ScheduleOverrideBody(BaseModel):
    """Exceção de um dia: trabalhar num dia livre (works=true) ou folgar num dia útil (works=false)."""
    works: bool
    work_start: Optional[str] = None
    work_end: Optional[str] = None
    note: Optional[str] = None


@router.get("/schedule")
def get_schedule_route(user: dict = Depends(require_user)) -> dict:
    """Agenda padrão do usuário (expediente, almoço, acordar/dormir)."""
    return get_schedule_prefs()


@router.patch("/schedule")
def patch_schedule_route(body: SchedulePrefsBody, user: dict = Depends(require_user)) -> dict:
    """Atualiza a agenda padrão (PATCH parcial)."""
    return _check_result(set_schedule_prefs(**body.model_dump(exclude_unset=True)))


@router.get("/schedule/overrides")
def list_schedule_overrides_route(
    from_date: Optional[str] = Query(None, alias="from"),
    to_date: Optional[str] = Query(None, alias="to"),
    user: dict = Depends(require_user),
) -> list:
    """Exceções de agenda no intervalo (padrão: de hoje em diante)."""
    return list_schedule_overrides(from_date, to_date)


@router.put("/schedule/overrides/{day}")
def put_schedule_override_route(day: str, body: ScheduleOverrideBody, user: dict = Depends(require_user)) -> dict:
    """Define a exceção de um dia (``YYYY-MM-DD``)."""
    return _check_result(set_schedule_override(day, **body.model_dump()))


@router.delete("/schedule/overrides/{day}")
def delete_schedule_override_route(day: str, user: dict = Depends(require_user)) -> dict:
    """Remove a exceção de um dia (volta a valer a agenda padrão)."""
    return _check_result(clear_schedule_override(day))


# ── Dependências ───────────────────────────────────────────────────────────────

class DependencyBody(BaseModel):
    """Corpo para criar dependência: a tarefa só começa depois de ``blocked_by_id``."""
    blocked_by_id: int


@router.get("/{task_id}/dependencies")
def list_dependencies_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """De quem a tarefa depende e quem depende dela."""
    return list_dependencies(task_id)


@router.post("/{task_id}/dependencies", status_code=201)
def add_dependency_route(task_id: int, body: DependencyBody, user: dict = Depends(require_user)) -> dict:
    """Faz a tarefa depender de outra (barra ciclos)."""
    return _check_result(add_dependency(task_id, body.blocked_by_id))


@router.delete("/{task_id}/dependencies/{blocked_by_id}")
def remove_dependency_route(task_id: int, blocked_by_id: int, user: dict = Depends(require_user)) -> dict:
    """Remove uma dependência."""
    return _check_result(remove_dependency(task_id, blocked_by_id))


# ── Edição em massa ────────────────────────────────────────────────────────────

class BulkBody(BaseModel):
    """Corpo da edição em massa: tarefas, ação e valor."""
    task_ids: list[int]
    action: str
    value: Any = None


class BulkUndoBody(BaseModel):
    """Corpo para desfazer uma edição em massa (snapshot devolvido por ela)."""
    undo: dict


@router.post("/bulk")
def bulk_route(body: BulkBody, user: dict = Depends(require_user)) -> dict:
    """Aplica UMA ação a várias tarefas numa transação; devolve ``undo`` para o "Desfazer"."""
    return _check_result(bulk_update_tasks(body.task_ids, body.action, body.value))


@router.post("/bulk/undo")
def bulk_undo_route(body: BulkUndoBody, user: dict = Depends(require_user)) -> dict:
    """Reverte uma ação em massa a partir do ``undo`` devolvido por ``POST /bulk``."""
    return _check_result(undo_bulk_update(body.undo))


# ── Logbook, atividade e lixeira ───────────────────────────────────────────────

@router.get("/completed")
def list_completed_route(
    start: Optional[str] = None, end: Optional[str] = None, space: Optional[str] = None,
    project_id: Optional[int] = None, q: Optional[str] = None,
    limit: int = 100, offset: int = 0,
    user: dict = Depends(require_user),
) -> dict:
    """Logbook: tarefas concluídas por dia local, com filtro de espaço, lista e busca."""
    return list_completed(start, end, space, project_id, q, limit, offset)


@router.get("/{task_id}/activity")
def task_activity_route(task_id: int, limit: int = 100, user: dict = Depends(require_user)) -> list:
    """Linha do tempo da tarefa (criada, reagendada, no Meu Dia, concluída…)."""
    return get_task_activity(task_id, limit)


class TaskIdsBody(BaseModel):
    """Corpo com a lista de ids de tarefas."""
    task_ids: list[int]


class EmptyTrashBody(BaseModel):
    """Corpo para esvaziar a lixeira (opcionalmente só o que tem mais de N dias)."""
    older_than_days: Optional[int] = None


@router.get("/trash/detailed")
def trash_detailed_route(space: Optional[str] = None, project_id: Optional[int] = None,
                         user: dict = Depends(require_user)) -> list:
    """Lixeira por árvore, com lista de origem, data e nº de descendentes."""
    return list_trash_detailed(space, project_id)


@router.post("/trash/restore")
def trash_restore_route(body: TaskIdsBody, user: dict = Depends(require_user)) -> dict:
    """Restaura várias árvores da lixeira."""
    return _check_result(restore_many(body.task_ids))


@router.post("/trash/purge")
def trash_purge_route(body: TaskIdsBody, user: dict = Depends(require_user)) -> dict:
    """Exclui de vez tarefas que já estão na lixeira (irreversível)."""
    return _check_result(purge_tasks(body.task_ids))


@router.post("/trash/empty")
def trash_empty_route(body: EmptyTrashBody, user: dict = Depends(require_user)) -> dict:
    """Esvazia a lixeira (opcionalmente só o excluído há mais de N dias). Irreversível."""
    return _check_result(empty_trash(body.older_than_days))


# ── Duplicar e templates ───────────────────────────────────────────────────────

class TemplateNameBody(BaseModel):
    """Corpo com o nome (e espaço) do template a criar."""
    name: str
    space: Optional[str] = None


class ApplyTemplateBody(BaseModel):
    """Corpo para aplicar um template: lista de destino, nome e data-base."""
    project_id: Optional[int] = None
    name: Optional[str] = None
    base_date: Optional[str] = None


@router.post("/{task_id}/duplicate", status_code=201)
def duplicate_task_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Duplica a tarefa com subtarefas e tags."""
    return _check_result(duplicate_task(task_id))


@router.post("/projects/{project_id}/duplicate", status_code=201)
def duplicate_project_route(project_id: int, include_tasks: bool = True, user: dict = Depends(require_user)) -> dict:
    """Duplica a lista (colunas e, opcionalmente, tarefas abertas)."""
    return _check_result(duplicate_project(project_id, include_tasks))


@router.get("/templates")
def list_templates_route(kind: Optional[str] = None, space: Optional[str] = None,
                         user: dict = Depends(require_user)) -> list:
    """Templates de tarefa e de lista."""
    return list_templates(kind, space)


@router.post("/templates/task/{task_id}", status_code=201)
def create_task_template_route(task_id: int, body: TemplateNameBody, user: dict = Depends(require_user)) -> dict:
    """Salva uma tarefa como template."""
    return _check_result(create_task_template(task_id, body.name, body.space))


@router.post("/templates/project/{project_id}", status_code=201)
def create_project_template_route(project_id: int, body: TemplateNameBody, user: dict = Depends(require_user)) -> dict:
    """Salva uma lista como template."""
    return _check_result(create_project_template(project_id, body.name))


@router.post("/templates/{template_id}/apply", status_code=201)
def apply_template_route(template_id: int, body: ApplyTemplateBody, user: dict = Depends(require_user)) -> dict:
    """Aplica um template (cria a tarefa ou a lista)."""
    return _check_result(apply_template(template_id, body.project_id, body.name, body.base_date))


@router.delete("/templates/{template_id}")
def delete_template_route(template_id: int, user: dict = Depends(require_user)) -> dict:
    """Exclui um template."""
    return _check_result(delete_template(template_id))


# ── Estatísticas (StatsPayload do Design System) ──────────────────────────────

@router.get("/stats")
def stats_route(
    year: Optional[int] = None, month: Optional[int] = Query(None, ge=1, le=12),
    space: Optional[str] = None, user: dict = Depends(require_user),
) -> dict:
    """Estatísticas de tarefas no contrato ``StatsPayload`` + bloco ``planning`` (onde o plano falha)."""
    return get_stats_payload(year, month, space)


# ── Tags (gerenciador) e revisão de listas ────────────────────────────────────

class MergeTagsBody(BaseModel):
    """Corpo para mesclar etiquetas: as tarefas passam para a etiqueta ``target_id``."""
    target_id: int


@router.get("/tags/counts")
def list_tags_counts_route(user: dict = Depends(require_user)) -> list:
    """Tags com a contagem de tarefas que usam cada uma."""
    return list_tags_with_counts()


@router.post("/tags/{tag_id}/merge")
def merge_tags_route(tag_id: int, body: MergeTagsBody, user: dict = Depends(require_user)) -> dict:
    """Mescla a tag ``tag_id`` na ``target_id`` (a primeira some)."""
    return _check_result(merge_tags(tag_id, body.target_id))


@router.get("/projects/deleted")
def list_deleted_projects_route(user: dict = Depends(require_user)) -> list:
    """Listas excluídas (restauráveis, sem o board)."""
    return list_deleted_projects()


@router.post("/projects/{project_id}/restore-deleted")
def restore_deleted_project_route(project_id: int, user: dict = Depends(require_user)) -> dict:
    """Restaura uma lista excluída."""
    return _check_result(restore_deleted_project(project_id))


@router.get("/projects/due-review")
def projects_due_review_route(user: dict = Depends(require_user)) -> list:
    """Listas que precisam de revisão (cadência vencida ou nunca revisadas)."""
    return list_projects_due_review()


# IMPORTANTE: este GET /{task_id} deve ficar no FINAL do arquivo, depois de TODAS as
# rotas estáticas (my-day, kanban-views, tags, calendar, habits, etc.).
# Se estiver antes delas, o FastAPI captura "/my-day" como task_id="my-day",
# falha ao converter para int e devolve 422 para todas essas rotas.
@router.get("/{task_id:int}/experiment")
def task_experiment_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """O experimento de que a tarefa é o check-in (ou os que ainda não têm tarefa), para o painel."""
    return get_task_experiment(task_id)  # leitura — sem _check_result


@router.get("/{task_id:int}")
def get_task_route(task_id: int, user: dict = Depends(require_user)) -> dict:
    """Busca uma tarefa específica pelo id (com subtarefas, recorrência, tags e responsáveis).

    Usado pelo editor de notas Markdown do frontend para reabrir a tarefa
    mencionada num chip [[id|Título]]. Retorna status=error se não encontrada.
    """
    return _check_result(get_task(task_id))
