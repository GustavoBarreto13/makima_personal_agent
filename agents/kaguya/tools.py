"""Fachada de tools da Kaguya para o agente (Telegram) + fluxos cross-agent.

Este módulo é a **fachada fina** que o agente ADK registra: re-exporta a camada de
lógica (``tools_tasks`` / ``tools_projects``) e implementa os dois fluxos cross-agent
com a Nami. Após a migração para o sistema próprio, nada aqui depende de API externa de tarefas.

Tools cross-agent:
    complete_payment_task    — completa a tarefa **e** lança a despesa (Nami) numa
                               única transação (tudo-ou-nada, FR-014).
    create_expense_reminder  — cria a tarefa de lembrete de pagamento no Postgres.

As demais tools (criar/listar/completar tarefas, listas) são as próprias funções da
camada de lógica, expostas com nomes amigáveis ao agente. Paridade total com o webapp:
as mesmas funções servem o router REST `/api/tasks/*`.
"""

from typing import Union

from agents.db import get_conn, run_select
from agents.kaguya.tz import now_sp as _tz_now_sp, today_sp as _tz_today_sp

# ── Re-exporta a camada de lógica (o agente registra estes nomes) ──
from agents.kaguya.tools_tasks import (  # noqa: F401
    list_tasks, list_tasks_today, search_tasks, create_task, update_task,
    complete_task, reopen_task, delete_task, restore_task, clear_recurrence,
    list_inbox_queue, process_inbox_item,
    set_time_block, clear_time_block,
)
from agents.kaguya.tools_projects import (  # noqa: F401
    get_sidebar, create_project, update_project, delete_project,
    resolve_project_id_by_name, resolve_project_id_by_name_any,
    set_group_context,  # ação em massa de contexto Trabalho/Pessoal — spec 038
    archive_project, restore_project, list_archived_projects,  # spec 039
)
# Tags (etiquetas) — fatia 013. Operações incrementais (add/remove) + listar por tag.
from agents.kaguya.tools_tags import (  # noqa: F401
    add_task_tag, remove_task_tag, list_tasks_by_tag,
)
# Smart-lists (filtros salvos) — fatia 013 / P2. O agente cria/edita/exclui passando a DSL
# de regras e consulta uma smart-list salva pelo NOME (paridade com o webapp — FR-012).
from agents.kaguya.tools_filters import (  # noqa: F401
    list_filters, create_filter, update_filter, delete_filter,
    list_tasks_by_filter_name, list_today_overdue,
)
# Calendário — fatia 013 / P3. Consulta por intervalo de datas ("o que tenho essa semana"),
# o equivalente Telegram da view de calendário do webapp (FR-017).
from agents.kaguya.tools_calendar import list_tasks_in_range  # noqa: F401
# Views fixas de mercado (Todas/Hoje/Amanhã/Próximos 7 Dias/Inbox) — spec 034.
from agents.kaguya.tools_views import (  # noqa: F401
    list_view_all, list_view_today, list_view_tomorrow, list_view_next7,
    list_view_inbox, get_view_counts,
)
# Contextos de execução dedicados — spec 034.
from agents.kaguya.tools_contexts import (  # noqa: F401
    list_contexts, create_context, update_context, delete_context,
)
# Hábitos — fatia 014 / Fase 4. CRUD + check-in + histórico; a força é calculada na leitura
# pelo motor puro. O agente cria hábito, faz check-in e consulta a força (paridade com o webapp).
from agents.kaguya.tools_habits import (  # noqa: F401
    list_habits, create_habit, update_habit, archive_habit,
    remove_check_in, get_habit, get_habit_history, resolve_habit_id_by_name,
    list_habit_source_providers, unarchive_habit, list_archived_habits,
)
# Tiny Experiments — spec 029. Webapp-first: as funções são re-exportadas aqui para o router
# REST (/api/tasks/experiments/*), mas nesta fatia NÃO são registradas no agente ADK em
# ``agent.py`` (research D6). A lógica nasce agnóstica de canal — quando a fatia do Telegram
# vier, basta adicionar estes nomes à lista de tools do agente + instruções no _INSTRUCTION,
# sem refatorar. ↓↓↓ ponto de extensão futuro (expor ao agente): ↓↓↓
from agents.kaguya.tools_experiments import (  # noqa: F401
    create_experiment, list_experiments, get_experiment, update_experiment,
    delete_experiment, log_experiment, remove_log, pause_experiment,
    resume_experiment, review_experiment, list_experiments_due_today,
    get_task_experiment, attach_experiment_task, detach_experiment_task,
    close_missed_experiment_occurrences,
)
# Metas — spec 030. Webapp-first: re-exportadas para o router REST (/api/tasks/goals/*), mas
# nesta fatia NÃO registradas no agente ADK em ``agent.py`` (research D8). A lógica nasce agnóstica
# de canal — a fatia futura do Telegram só adiciona estes nomes à lista de tools + instruções, sem
# refatorar. ↓↓↓ ponto de extensão futuro (expor ao agente): ↓↓↓
from agents.kaguya.tools_goals import (  # noqa: F401
    create_goal, list_goals, get_goal, update_goal, delete_goal,
    add_milestone, update_milestone, delete_milestone, list_goal_areas,
    link_movement, unlink_movement, list_linkable_items, review_goal,
    # Vínculo externo (cross-agent) + métrica automática — spec 036
    list_goal_link_providers, search_goal_link_items,
    link_external_item, unlink_external_item, set_metric_mode,
)
# Revisão semanal guiada — spec 035. Webapp-only (research.md R10): o wizard de 6 passos vive
# só no router REST (/api/tasks/reviews/*); nenhuma destas funções é registrada no agente ADK.
from agents.kaguya.tools_review import (  # noqa: F401
    get_open_review, start_or_resume_review, mark_step_seen, complete_review,
    get_last_completed_review, list_review_history, list_waiting_ordered,
    mark_project_reviewed, get_reminder_summary,
)
# Foco / Pomodoro gameficado — spec 037 + spec 062. Webapp-only: nenhuma destas funções é
# registrada no agente ADK (mesma decisão das specs 024/029/030/035/036) — o router REST
# (/api/tasks/focus/*) consome direto daqui.
from agents.kaguya.tools_focus import (  # noqa: F401
    get_focus_prefs, get_active_session, start_session, finish_session, cancel_session, discard_session,
    get_focus_today, get_focus_week, get_focus_history,
    get_focus_stats, get_focus_heatmap, get_focus_achievements, get_task_focus_summary, list_timed,
)


# ─────────────────────────────────────────────────────────────────────────────
# Wrappers amigáveis ao agente (nomes do contrato kaguya-tools.md)
# ─────────────────────────────────────────────────────────────────────────────
def get_current_datetime() -> dict:
    """Retorna a data e a hora **atuais** no fuso do usuário (America/Sao_Paulo).

    Use SEMPRE que precisar saber que dia é hoje ou resolver uma data relativa
    ("amanhã", "ontem", "hoje", "sexta que vem", "daqui a 3 dias"). A linha
    "Conversation started" do contexto é a data em que a conversa começou — **não**
    necessariamente hoje. Nunca deduza a data atual do histórico da conversa.

    Returns:
        ``{"iso", "date", "weekday", "time", "tomorrow", "yesterday"}`` — ``date``,
        ``tomorrow`` e ``yesterday`` em ``AAAA-MM-DD``; ``weekday`` em pt-BR;
        ``time`` em ``HH:MM``; ``iso`` é o datetime completo com offset.
    """
    from datetime import datetime as _dt, timedelta as _td
    from zoneinfo import ZoneInfo

    _WEEKDAYS_PT = [
        "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo",
    ]
    now = _dt.now(ZoneInfo("America/Sao_Paulo"))
    today = now.date()
    return {
        "iso": now.isoformat(timespec="seconds"),
        "date": today.isoformat(),
        "weekday": _WEEKDAYS_PT[today.weekday()],
        "time": now.strftime("%H:%M"),
        "tomorrow": (today + _td(days=1)).isoformat(),
        "yesterday": (today - _td(days=1)).isoformat(),
    }


def list_projects() -> dict:
    """Lista as listas (e grupos), com contagem de tarefas abertas, para a Kaguya.

    Returns:
        ``{"groups": [...], "projects": [...]}`` — use para resolver o nome de uma
        lista que o usuário citou antes de criar/listar tarefas nela.
    """
    return get_sidebar()


def list_tasks_by_project(project: Union[int, str], include_completed: bool = False) -> Union[list, dict]:
    """Lista as tarefas de uma lista, aceitando o id **ou** o nome da lista.

    Args:
        project: Id (número) ou nome da lista (resolvido por prefixo, sem caixa).
        include_completed: Se True, inclui também as concluídas.

    Returns:
        Lista de tarefas (com subtarefas aninhadas), ou ``{"status": "error", ...}`` se o
        nome não casar nenhuma lista viva — se casar uma lista **arquivada**, o erro
        informa isso e oferece restaurar em vez do genérico "não encontrada" (FR-008,
        spec 039).
    """
    if isinstance(project, int):
        pid = project
    elif str(project).strip().isdigit():
        pid = int(str(project).strip())
    else:
        pid = resolve_project_id_by_name(str(project))
    if pid is None:
        # Não achou entre as vivas — tenta entre TODAS (incl. arquivadas) para distinguir
        # "não existe" de "existe mas está arquivada" antes de desistir.
        found = resolve_project_id_by_name_any(str(project)) if not isinstance(project, int) else None
        if found and found[1]:
            return {
                "status": "error",
                "message": f"A lista '{project}' está arquivada. Restaure-a (id {found[0]}) antes de usar.",
            }
        return {"status": "error", "message": f"Lista '{project}' não encontrada."}
    return list_tasks(pid, include_completed)


def resolve_view_by_name(name: str) -> Union[list, dict]:
    """Resolve uma das 5 views fixas de mercado pelo nome falado (Telegram — spec 034/FR-014).

    Casamento tolerante (igual a ``list_tasks_by_filter_name``): exato ignorando caixa
    primeiro, depois por prefixo/sinônimo comum.

    Args:
        name: Nome da view como o usuário falou (ex.: "amanhã", "próximos 7 dias", "todas").

    Returns:
        Lista de tarefas serializadas, ou ``{"status": "error", ...}`` se não casar nenhuma.
    """
    if not name or not name.strip():
        return {"status": "error", "message": "Diga qual view: todas, hoje, amanhã, próximos 7 dias ou inbox."}
    termo = name.strip().lower()

    if termo in ("todas", "tudo"):
        return list_view_all()
    if termo in ("hoje", "hoje + vencidas", "hoje e vencidas"):
        return list_view_today()
    if termo in ("amanhã", "amanha"):
        return list_view_tomorrow()
    if termo in ("próximos 7 dias", "proximos 7 dias", "próximos 7 dia", "7 dias", "semana"):
        return list_view_next7()
    if termo in ("inbox", "caixa de entrada"):
        return list_view_inbox()
    return {"status": "error", "message": f"Não reconheci a view '{name}'."}


def set_task_recurrence(
    task_id: int,
    freq: str,
    interval: int = 1,
    weekday: str = "",
    monthday: int = 0,
    mode: str = "fixed",
    count: int = 0,
    until: str = "",
) -> dict:
    """Define a recorrência de uma tarefa a partir de uma intenção simples (sem RRULE crua).

    A Kaguya descreve a recorrência em linguagem natural; esta tool traduz para a regra
    técnica. A tarefa **precisa ter data de vencimento** (a âncora da série).

    Args:
        task_id: Id da tarefa (tarefa-pai).
        freq: ``DAILY`` | ``WEEKLY`` | ``MONTHLY`` | ``YEARLY``.
        interval: A cada quantos períodos (ex.: ``freq=DAILY, interval=3`` = a cada 3 dias).
        weekday: Para ``WEEKLY``, o dia em código (``MO`` seg, ``TU`` ter, ``WE`` qua,
            ``TH`` qui, ``FR`` sex, ``SA`` sáb, ``SU`` dom). Vários dias separados por vírgula
            (``"MO,WE,FR"``) ou ``"WEEKDAYS"`` para segunda a sexta. Vazio = qualquer.
        monthday: Para ``MONTHLY``, o dia do mês (1–31) ou ``-1`` para o último dia do mês.
            0 = sem dia fixo.
        mode: ``fixed`` (data-fixa, padrão) ou ``after_completion`` (conta da conclusão real,
            ex.: "a cada 3 dias depois que eu fizer").
        count: Encerra a série após N ocorrências. 0 = sem limite (exclusivo com ``until``).
        until: Encerra a série nesta data (``YYYY-MM-DD``). Vazio = sem fim (exclusivo com ``count``).

    Returns:
        ``{"status": "ok", "recurrence_text": "todo dia 5"}`` ou erro em português.
    """
    # Imports locais: a regra de montagem vive no motor; a persistência na camada de lógica.
    from agents.kaguya.recurrence import build_rrule, describe_rrule
    from agents.kaguya.tools_tasks import set_recurrence

    try:
        # Converte 0/"" para None (os opcionais que o build_rrule entende como "não usar").
        rrule = build_rrule(
            freq, interval=interval, weekday=weekday or None, monthday=monthday or None,
            count=count or None, until=until or None,
        )
    except ValueError as e:
        return {"status": "error", "message": str(e)}

    result = set_recurrence(task_id, rrule, mode)
    if result.get("status") == "ok":
        # Devolve a descrição para a Kaguya ecoar ("Recorrência: todo dia 5").
        result["recurrence_text"] = describe_rrule(rrule)
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Hábitos — wrappers amigáveis ao agente (fatia 014)
# ─────────────────────────────────────────────────────────────────────────────
def check_in_habit(habit: Union[int, str], value: float = 0) -> dict:
    """Registra o check-in de hoje de um hábito, aceitando o id **ou** o nome do hábito.

    É o que a Kaguya usa quando o usuário diz "fiz minha meditação de hoje". Resolve o hábito
    por nome (prefixo, ignorando caixa) quando não vier um id, e ecoa o score recalculado
    (consistência + tendência).

    Args:
        habit: Id (número) ou nome do hábito (ex.: "meditar").
        value: Valor medido (hábito mensurável, ex.: 25 páginas). 0 = sem valor (sim/não).

    Returns:
        ``{"status": "ok", "consistency": <0–100>, "trend": ..., ...}`` ou
        ``{"status": "error", ...}`` se o nome não casar nenhum hábito.
    """
    # Import local da função de mutação (o re-export do topo expõe os nomes ao agente; aqui
    # chamamos diretamente para não depender da ordem dos re-exports).
    from agents.kaguya.tools_habits import check_in

    # Resolve id ou nome → id (mesma lógica de list_tasks_by_project).
    if isinstance(habit, int):
        hid = habit
    elif str(habit).strip().isdigit():
        hid = int(str(habit).strip())
    else:
        hid = resolve_habit_id_by_name(str(habit))
    if hid is None:
        return {"status": "error", "message": f"Hábito '{habit}' não encontrado."}

    # value <= 0 significa "sem valor medido" (hábito sim/não): manda None para o banco.
    return check_in(hid, value=value if value and value > 0 else None)


def habit_status(habit: str = "") -> Union[list, dict]:
    """Consulta o score (consistência/tendência/recente) de um hábito ou de todos.

    Args:
        habit: Nome do hábito a consultar. Vazio = devolve todos os hábitos ativos.

    Returns:
        O dicionário de um hábito (com ``consistency``/``trend``/``recent_done``/
        ``recent_total``/``done_today``) quando um nome é informado, ou a lista de todos quando
        vazio; ``{"status": "error", ...}`` se o nome não casar.
    """
    nome = (habit or "").strip()
    if not nome:
        return list_habits()        # todos os hábitos ativos (listagem)
    hid = resolve_habit_id_by_name(nome)
    if hid is None:
        return {"status": "error", "message": f"Hábito '{habit}' não encontrado."}
    return get_habit(hid)


# Nomes de dia em português (completos e abreviados) → código iCal, para o agente falar
# naturalmente ("toda segunda e quarta") em vez de exigir MO/WE crus (spec 067).
_WEEKDAY_PT_TO_ICAL = {
    "segunda": "MO", "seg": "MO",
    "terça": "TU", "terca": "TU", "ter": "TU",
    "quarta": "WE", "qua": "WE",
    "quinta": "TH", "qui": "TH",
    "sexta": "FR", "sex": "FR",
    "sábado": "SA", "sabado": "SA", "sab": "SA",
    "domingo": "SU", "dom": "SU",
}


def set_habit_reminders(habit: Union[int, str], weekdays: str, time: str = "") -> dict:
    """Define os alertas semanais de um hábito no Google Calendar, por id **ou** nome (spec 067).

    Cada alerta vira um evento recorrente no calendário dedicado "Kaguya — Hábitos" —
    independente da meta de frequência (`freq_num`/`freq_den`), que continua sendo só a
    régua da consistência.

    Args:
        habit: Id (número) ou nome do hábito (ex.: "academia").
        weekdays: Dias da semana separados por vírgula, em português (ex.: "segunda,
            quarta, sexta"). Aceita nomes completos ou abreviações
            (seg/ter/qua/qui/sex/sab/dom). Vazio remove TODOS os alertas do hábito.
        time: Horário "HH:MM" aplicado a TODOS os dias informados. Vazio (padrão) = evento
            de dia inteiro nesses dias (aparece na agenda, mas SEM push — limitação do
            Google Calendar para eventos de dia inteiro).

    Returns:
        ``{"status": "ok", ...}`` ou ``{"status": "error", ...}`` — hábito não encontrado,
        nome de hábito ambíguo, ou dia da semana não reconhecido.
    """
    from agents.kaguya.tools_habits import set_habit_schedule

    # Resolve id ou nome → id (mesma lógica de check_in_habit).
    if isinstance(habit, int):
        hid = habit
    elif str(habit).strip().isdigit():
        hid = int(str(habit).strip())
    else:
        hid = resolve_habit_id_by_name(str(habit))
    if hid is None:
        return {"status": "error", "message": f"Hábito '{habit}' não encontrado."}

    dias_raw = [d.strip().lower() for d in (weekdays or "").split(",") if d.strip()]
    schedules = []
    for dia in dias_raw:
        codigo = _WEEKDAY_PT_TO_ICAL.get(dia)
        if codigo is None:
            return {
                "status": "error",
                "message": f"Dia da semana não reconhecido: '{dia}'. Use segunda..domingo.",
            }
        schedules.append({"weekday": codigo, "time": time or None})

    return set_habit_schedule(hid, schedules)


def add_habit_to_my_day_by_name(habit: Union[int, str]) -> dict:
    """Adiciona um hábito ao Meu Dia de hoje, aceitando o id **ou** o nome do hábito (spec 067).

    É a única forma de um hábito entrar no plano/capacidade do Meu Dia — hábito não
    selecionado é invisível ali.

    Args:
        habit: Id (número) ou nome do hábito.

    Returns:
        ``{"status": "ok", ...}`` ou ``{"status": "error", ...}`` se o nome não casar.
    """
    from agents.kaguya.tools_habits import add_habit_to_my_day

    if isinstance(habit, int):
        hid = habit
    elif str(habit).strip().isdigit():
        hid = int(str(habit).strip())
    else:
        hid = resolve_habit_id_by_name(str(habit))
    if hid is None:
        return {"status": "error", "message": f"Hábito '{habit}' não encontrado."}

    return add_habit_to_my_day(hid)


# ─────────────────────────────────────────────────────────────────────────────
# Meu Dia — wrappers amigáveis ao agente (fatia 016)
# ─────────────────────────────────────────────────────────────────────────────

def plan_my_day() -> dict:
    """Lista o plano do dia hoje com o resumo de capacity (relato textual p/ o Telegram).

    Returns:
        ``{date, plano, pendencias_ontem, sugestoes, capacity}`` — a mesma estrutura
        do endpoint ``GET /api/tasks/my-day``.
    """
    from agents.kaguya.tools_tasks import list_my_day
    return list_my_day()


def my_day_status() -> str:
    """Retorna um resumo textual do plano + capacity de hoje (pt-BR).

    Quando há tarefas/eventos em algum dos contextos (Trabalho/Pessoal — spec 038),
    acrescenta os dois blocos ao final: "trabalho: <estimado> de <livre>; pessoal:
    <estimado> de <livre>" (FR-009) — mesmos números da divisão exibida no webapp.

    Returns:
        String formatada para o Telegram, ex.:
        "Plano de hoje: 5 tarefas · ~3h estimadas · folga de 1h · trabalho: 2h de 6h; pessoal: 1h de 8h"
    """
    from agents.kaguya.tools_tasks import list_my_day
    r = list_my_day()
    cap = r["capacity"]
    plano = r["plano"]
    pendencias = r["pendencias_ontem"]
    cap_work = r["capacity_work"]
    cap_personal = r["capacity_personal"]

    def fmtmin(m: int) -> str:
        """Formata minutos como ``45min``, ``2h`` ou ``1h 30min``."""
        h, mins = divmod(abs(m), 60)
        if h == 0: return f"{mins}min"
        return f"{h}h" if mins == 0 else f"{h}h {mins}min"

    partes = [f"Plano de hoje: {len(plano)} tarefa(s)"]
    if cap["estimado_min"]:
        partes.append(f"~{fmtmin(cap['estimado_min'])} estimados")
    if cap["calendar_ok"] and cap["agenda_min"]:
        partes.append(f"{fmtmin(cap['agenda_min'])} de agenda")
    if cap["excedeu"]:
        partes.append(f"⚠ +{fmtmin(abs(cap['folga_min']))} acima do disponível")
    elif cap["folga_min"] > 0:
        partes.append(f"folga de {fmtmin(cap['folga_min'])}")
    if pendencias:
        partes.append(f"{len(pendencias)} pendência(s) de ontem")
    # Atrasadas (vencidas fora do plano, para puxar) e compromissos do dia: só contagem, em uma linha.
    if r.get("atrasadas"):
        partes.append(f"{len(r['atrasadas'])} atrasada(s) para puxar")
    if r.get("eventos"):
        partes.append(f"{len(r['eventos'])} compromisso(s) hoje")
    # Dois blocos por contexto (spec 038) — só aparece quando há algo planejado em algum lado
    # e o modo férias (spec 065) não está escondendo o Trabalho.
    if not r.get("hide_work") and (cap_work["no_plano"] or cap_personal["no_plano"]):
        partes.append(
            f"trabalho: {fmtmin(cap_work['estimado_min'])} de {fmtmin(cap_work['livre_min'])}; "
            f"pessoal: {fmtmin(cap_personal['estimado_min'])} de {fmtmin(cap_personal['livre_min'])}"
        )
    return " · ".join(partes)


def add_to_my_day_by_name(task: Union[int, str], date: str = "") -> dict:
    """Adiciona uma tarefa ao Meu Dia, aceitando id ou nome.

    Args:
        task: Id (número) ou nome/prefixo da tarefa.
        date: Data "YYYY-MM-DD". Vazio = hoje.

    Returns:
        Dicionário de status.
    """
    from agents.kaguya.tools_tasks import add_to_my_day
    from agents.kaguya.tools_projects import resolve_project_id_by_name

    tid = _resolve_task_id(task)
    if tid is None:
        return {"status": "error", "message": f"Tarefa '{task}' não encontrada."}
    return add_to_my_day(tid, date or None)


def remove_from_my_day_by_name(task: Union[int, str]) -> dict:
    """Remove uma tarefa do Meu Dia, aceitando id ou nome.

    Args:
        task: Id (número) ou nome/prefixo da tarefa.

    Returns:
        Dicionário de status.
    """
    from agents.kaguya.tools_tasks import remove_from_my_day

    tid = _resolve_task_id(task)
    if tid is None:
        return {"status": "error", "message": f"Tarefa '{task}' não encontrada."}
    return remove_from_my_day(tid)


def set_estimate_by_name(task: Union[int, str], minutes: int) -> dict:
    """Grava a estimativa de duração de uma tarefa, aceitando id ou nome.

    Args:
        task: Id (número) ou nome/prefixo da tarefa.
        minutes: Estimativa em minutos (deve ser positivo).

    Returns:
        Dicionário de status.
    """
    from agents.kaguya.tools_tasks import set_estimate

    tid = _resolve_task_id(task)
    if tid is None:
        return {"status": "error", "message": f"Tarefa '{task}' não encontrada."}
    return set_estimate(tid, minutes)


def _resolve_task_id(task: Union[int, str]) -> Union[int, None]:
    """Resolve tarefa por id ou por busca de nome (prefixo, sem caixa).

    Usado pelos wrappers de Meu Dia para aceitar id OU nome como as outras tools.

    Args:
        task: Id numérico ou nome/prefixo.

    Returns:
        Id da tarefa ou None se não encontrar.
    """
    from agents.kaguya.tools_tasks import search_tasks

    if isinstance(task, int):
        return task
    if str(task).strip().isdigit():
        return int(str(task).strip())
    # Busca pelo nome (ILIKE) e pega o primeiro resultado.
    results = search_tasks(str(task).strip())
    if results:
        return results[0]["id"]
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Calendar Hub — relato textual com camadas cross-agent (fatia 019)
# ─────────────────────────────────────────────────────────────────────────────

def list_week_with_hub(start_date: str, end_date: str) -> str:
    """Consulta tarefas Kaguya + itens de todas as fontes conectadas no intervalo dado.

    Estende ``list_tasks_in_range`` com o Calendar Hub: além das tarefas Kaguya, traz
    lançamentos financeiros (Nami), sessões de leitura (Frieren), entradas de diário
    (Violet) e outros provedores registrados no hub. Agrupa por dia e por fonte, em
    HTML pronto para o Telegram. Os itens cross-agent são exibidos como **somente-leitura**
    — o usuário deve acessar o webapp do agente correspondente para editá-los.

    Use esta função quando o usuário perguntar "o que tenho essa semana?" ou pedir
    uma visão integrada de tarefas + agenda + outras fontes no mesmo período.

    Args:
        start_date: Data inicial AAAA-MM-DD.
        end_date: Data final AAAA-MM-DD.

    Returns:
        String HTML (Telegram) com todos os itens agrupados por dia. Retorna mensagem
        de vazio se nenhum item existir no período.

    Example:
        >>> list_week_with_hub("2026-06-09", "2026-06-15")
        "📅 <b>Período: 2026-06-09 → 2026-06-15</b>\\n\\n<b>Seg, 09/jun</b>\\n  ..."
    """
    from collections import defaultdict
    from datetime import date as _date

    from agents.kaguya import calendar_hub
    from agents.kaguya.tools_calendar import list_tasks_in_range

    # --- 1. Tarefas Kaguya ---------------------------------------------------
    # list_tasks_in_range já inclui ocorrências virtuais de recorrentes.
    tasks = list_tasks_in_range(start_date, end_date)

    # --- 2. Itens cross-agent (hub) ------------------------------------------
    # O hub agrega Nami, Frieren, Violet, Akane. A fonte "kaguya" no hub retorna []
    # (as tarefas vêm de list_tasks_in_range acima), então não há duplicação.
    hub_result = calendar_hub.aggregate(start_date, end_date)
    hub_items = hub_result.get("items", [])

    # --- 3. Agrupa por data --------------------------------------------------
    # Cada slot é uma lista de entradas {"source": str, "data": dict}.
    by_date: dict[str, list] = defaultdict(list)

    for t in tasks:
        # Usa start_at[:10] como data quando disponível; senão due_date
        day = (t.get("start_at") or "")[:10] or t.get("due_date", "")
        if not day:
            continue
        by_date[day].append(("kaguya", t))

    for item in hub_items:
        day = item.get("date", "")
        if not day:
            continue
        # Pula fonte "kaguya" (as tarefas já vieram de list_tasks_in_range)
        if item.get("cal") == "kaguya":
            continue
        by_date[day].append((item.get("cal", "hub"), item))

    dias_ordenados = sorted(by_date.keys())

    if not dias_ordenados:
        return f"Nenhum item no período de {_fmt_date(start_date)} a {_fmt_date(end_date)}."

    # --- 4. Formata por dia --------------------------------------------------
    linhas = [f"📅 <b>Período: {_fmt_date(start_date)} → {_fmt_date(end_date)}</b>"]

    _PRIO = {3: "🔴", 2: "🟡", 1: "🔵", 0: "⚪"}
    # Ícone por fonte cross-agent
    _ICON = {"nami": "💰", "frieren": "📚", "violet": "📝", "akane": "🎬"}
    # Rótulo legível por fonte
    _LABEL = {"nami": "Nami", "frieren": "Frieren", "violet": "Violet", "akane": "Akane"}
    # Dias da semana em pt-BR (weekday() 0=segunda…6=domingo)
    _DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
    # Meses abreviados (1-indexado)
    _MESES = ["", "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

    for dia in dias_ordenados:
        d = _date.fromisoformat(dia)
        nome_dia = f"{_DIAS[d.weekday()]}, {d.day:02d}/{_MESES[d.month]}"
        linhas.append(f"\n<b>{nome_dia}</b>")

        for source, entry in by_date[dia]:
            if source == "kaguya":
                # Tarefa Kaguya: ícone de prioridade + título em negrito + recorrência
                prio = _PRIO.get(entry.get("priority", 0), "⚪")
                virtual = " ↻" if entry.get("is_virtual") else ""
                horario = ""
                if entry.get("start_at") and len(entry["start_at"]) >= 16:
                    # Exibe apenas HH:MM (o T separa data e hora no ISO)
                    horario = " · " + entry["start_at"][11:16]
                linhas.append(f"  📋 {prio} <b>{entry['title']}</b>{virtual}{horario}")
            else:
                # Item cross-agent: ícone por fonte + título + horário (se disponível)
                icon = _ICON.get(source, "📌")
                label = _LABEL.get(source, source.capitalize())
                title = entry.get("title", "—")
                horario = ""
                start_str = entry.get("start") or ""
                if start_str and not entry.get("all_day") and "T" in start_str:
                    horario = " · " + start_str[11:16]
                # Rótulo entre colchetes indica a fonte e que é somente-leitura
                linhas.append(f"  {icon} {title}{horario} <i>[{label}]</i>")

    # Avisa fontes que falharam durante a coleta (degradação graciosa)
    if hub_result.get("errors"):
        fontes_com_erro = ", ".join(hub_result["errors"])
        linhas.append(f"\n⚠ Fontes indisponíveis: {fontes_com_erro}")

    return "\n".join(linhas)


def _fmt_date(iso: str) -> str:
    """Formata uma data AAAA-MM-DD como DD/MM para exibição.

    Args:
        iso: Data em formato ISO (AAAA-MM-DD).

    Returns:
        String no formato DD/MM, ex.: "09/06".
    """
    if len(iso) < 10:
        return iso
    # Extrai os campos numéricos sem criar objetos desnecessariamente
    return f"{iso[8:10]}/{iso[5:7]}"


# ─────────────────────────────────────────────────────────────────────────────
# Eisenhower — relato textual por quadrante (fatia 017)
# ─────────────────────────────────────────────────────────────────────────────

def eisenhower_status() -> str:
    """Relata as tarefas abertas organizadas nos 4 quadrantes da matriz de Eisenhower.

    A mesma classificação do webapp (urgente = vence em ≤2 dias; importante = prioridade ≥ 2).
    A grade visual fica no webapp; no Telegram este relato textual garante a paridade.

    Returns:
        String formatada com cada quadrante e suas tarefas, em pt-BR.
    """
    from datetime import date as _date
    from agents.kaguya.tools_tasks import list_eisenhower_tasks

    hoje = _tz_today_sp()
    tarefas = list_eisenhower_tasks()

    def _urgente(t: dict) -> bool:
        """Dizer se a tarefa vence em até 2 dias (ou já venceu)"""
        if not t.get("due_date"):
            return False
        # Calcula dias restantes (negativo = vencida → também urgente)
        delta = (_date.fromisoformat(t["due_date"]) - hoje).days
        return delta <= 2

    def _importante(t: dict) -> bool:
        return (t.get("priority") or 0) >= 2

    # Quadrantes com nome e filtro.
    quads = [
        ("🔴 Faça agora (urgente + importante)",    lambda t: _urgente(t) and _importante(t)),
        ("🟡 Agende (importante, não urgente)",      lambda t: not _urgente(t) and _importante(t)),
        ("🔵 Resolva rápido (urgente, não importante)", lambda t: _urgente(t) and not _importante(t)),
        ("⚪ Depois (nem urgente, nem importante)",  lambda t: not _urgente(t) and not _importante(t)),
    ]

    linhas = []
    for nome, filtro in quads:
        items = [t for t in tarefas if filtro(t)]
        if not items:
            continue
        linhas.append(f"<b>{nome}</b>")
        for t in items[:10]:  # limita a 10 por quadrante para não estourar o chat
            venc = f" · 📅 {t['due_date']}" if t.get("due_date") else ""
            lista = f" · 📁 {t.get('project_name', '')}" if t.get("project_name") else ""
            linhas.append(f"  📋 {t['title']}{venc}{lista}")
        if len(items) > 10:
            linhas.append(f"  … +{len(items) - 10} mais")
        linhas.append("")  # linha em branco entre quadrantes

    if not linhas:
        return "Nenhuma tarefa aberta no momento."

    total = len(tarefas)
    cabecalho = f"Matriz de Eisenhower — {total} tarefa(s) aberta(s)\n"
    return cabecalho + "\n".join(linhas).rstrip()


# ─────────────────────────────────────────────────────────────────────────────
# Cross-agent: pagamento atômico (Kaguya + Nami)
# ─────────────────────────────────────────────────────────────────────────────
def complete_payment_task(
    task_id: int,
    amount: float,
    category: str,
    account: str,
    transaction_name: str = "",
) -> dict:
    """Completa uma tarefa de pagamento **e** lança a despesa, tudo-ou-nada.

    Fluxo principal de integração Kaguya↔Nami. Diferente da versão antiga (API externa +
    BigQuery, que podia ficar "partial"), agora as duas escritas ocorrem na **mesma
    transação PostgreSQL**: ou ambas persistem, ou nenhuma. A Kaguya deve confirmar
    valor, categoria e conta com o usuário ANTES de chamar — sem defaults financeiros.

    Args:
        task_id: Id da tarefa de pagamento (no banco próprio).
        amount: Valor pago em reais.
        category: Categoria da despesa (ex.: "Moradia").
        account: Conta/meio de pagamento (ex.: "Nubank").
        transaction_name: Nome da despesa; se vazio, usa o título da tarefa.

    Returns:
        ``{"status": "ok", ...}`` quando ambas as etapas persistem, ou
        ``{"status": "error", "message": ...}`` quando nada foi persistido.
    """
    # Import local evita acoplar a inicialização da Kaguya às dependências da Nami.
    from agents.nami.tools import create_transaction_on_cursor
    from agents.kaguya.tools_tasks import _complete_task_on_cursor

    try:
        with get_conn() as conn:                # commit único ao sair sem exceção
            with conn.cursor() as cur:
                # 0) O aviso do banco já lançou este boleto e concluiu o lembrete? Então não há o que lançar de novo.
                from agents.nami.tools_boletos import boleto_ja_pago
                if boleto_ja_pago(cur, task_id):
                    # O gasto está vivo; falta só garantir que a tarefa também esteja concluída (ela pode ter sido reaberta).
                    cur.execute("SELECT completed_at IS NOT NULL FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,))
                    estado = cur.fetchone()
                    if estado is None:
                        return {"status": "error", "message": "Tarefa não encontrada."}
                    if not estado[0]:
                        comp = _complete_task_on_cursor(cur, task_id, cascade=True)
                        if comp.get("status") != "ok":
                            conn.rollback()
                            return {"status": "error", "message": comp.get("message", "Não foi possível completar a tarefa.")}
                    return {"status": "ok", "tx_id": None, "message": "Esse boleto já estava pago e lançado pela Nami. Não lancei de novo."}

                # 1) Completa a tarefa (cascateando subtarefas de um pagamento).
                comp = _complete_task_on_cursor(cur, task_id, cascade=True)
                if comp.get("status") != "ok":
                    conn.rollback()
                    return {"status": "error", "message": comp.get("message", "Não foi possível completar a tarefa.")}

                # 2) Resolve o nome da despesa (título da tarefa, se não informado).
                name = transaction_name
                if not name:
                    cur.execute("SELECT title FROM tasks WHERE id = %s", (task_id,))
                    row = cur.fetchone()
                    name = row[0] if row else "Pagamento"

                # 3) Lança a despesa no MESMO cursor (Nami é dona do SQL dela).
                tx = create_transaction_on_cursor(
                    cur, name=name, valor=amount, tipo="Despesa",
                    categoria=category, conta=account, source="kaguya",
                )
                if tx.get("status") != "ok":
                    conn.rollback()  # despesa inválida → desfaz inclusive a conclusão
                    return {"status": "error", "message": tx.get("message", "Não foi possível lançar a despesa.")}

                # Ambas ok → o get_conn comita as duas escritas juntas ao sair.
                return {
                    "status": "ok",
                    "tx_id": tx.get("id"),
                    "message": f"Tarefa concluída e despesa de R${amount:.2f} lançada em {category}.",
                }
    except Exception as e:
        # Qualquer erro de banco aborta tudo (get_conn já fez rollback).
        return {"status": "error", "message": str(e)}


def create_expense_reminder(
    title: str,
    due_date: str,
    project_name: str = "Finanças",
    amount: float = 0.0,
    description: str = "",
    privada: bool = False,
) -> dict:
    """Cria uma tarefa de lembrete de pagamento futuro **no banco próprio**.

    Apenas cria a tarefa (prioridade alta) — o lançamento da despesa só acontece quando
    o usuário realmente pagar (via ``complete_payment_task``).

    Args:
        title: Título do lembrete (ex.: "Pagar aluguel de junho").
        due_date: Data de vencimento AAAA-MM-DD.
        project_name: Lista onde criar (padrão "Finanças"; cai no Inbox se não existir).
        amount: Valor esperado — incluído nas notas para referência (opcional).
        description: Notas adicionais (opcional).
        privada: Pagamento de saúde: o lembrete não vai ao Google Agenda.

    Returns:
        ``{"status": "ok", "id": <int>}`` ou erro.
    """
    # Inclui o valor esperado nas notas para facilitar o pagamento depois.
    notes = description
    if amount and amount > 0:
        notes = f"Valor esperado: R${amount:.2f}. {description}".strip()

    # Proteção contra duplicação (spec 047, FR-005/SC-004) — agora compartilhada com a rota HTTP: se já
    # existe tarefa aberta com o mesmo título e vencimento na lista pedida (ou no Inbox, para onde o
    # lembrete cai quando a lista não existe), devolve a existente.
    prefix = (project_name or "Finanças")[:5] + "%"
    existing = run_select(
        """
        SELECT t.id FROM tasks t JOIN task_projects p ON p.id = t.project_id
         WHERE t.title = %(title)s AND t.due_date = %(due_date)s
           AND t.deleted_at IS NULL AND t.completed_at IS NULL
           AND (p.name ILIKE %(prefix)s OR p.is_inbox)
         LIMIT 1
        """,
        {"title": title, "due_date": due_date, "prefix": prefix},
    ) if due_date else []
    if existing:
        return {"status": "ok", "id": existing[0]["id"], "duplicate": True,
                "message": "Já existe um lembrete para este vencimento"}

    r = create_task(
        title=title,
        project_name=project_name,          # resolvido por prefixo; sem match → Inbox
        priority=3,                         # lembrete de pagamento nasce com prioridade alta
        due_date=due_date or None,
        description=notes or None,
        privada=privada,
    )
    if r.get("status") != "ok":
        return r
    out = {
        "status": "ok",
        "id": r["id"],
        "duplicate": False,
        "message": f"Lembrete criado: '{title}'" + (f" em {project_name}" if project_name else ""),
    }
    if r.get("warning"):
        out["warning"] = r["warning"]
    return out
