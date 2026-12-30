"""Camada de lógica — calendário (consulta por intervalo de datas) da Kaguya.

Quinta peça da **camada de lógica única**. Aqui vive a regra que alimenta a view de
calendário do webapp (P3 da fatia 013) e a consulta "o que tenho essa semana" do Telegram
(FR-017): dada uma janela de datas, devolve as tarefas **datadas** posicionadas nos dias
certos, **mais** as próximas ocorrências **virtuais** das tarefas recorrentes da 012.

Princípio crítico (SC-005): as ocorrências futuras das recorrentes são **calculadas**, nunca
materializadas — não criamos linhas futuras em ``tasks``. O motor puro
``recurrence.project_occurrences`` faz a aritmética; aqui só lemos o banco e montamos a
resposta. A projeção é sempre limitada à janela visível (FR-015).

Convenção: é uma **listagem** (retorna a lista direto, sem "status"). Cada item ganha
``is_virtual`` (``False`` = linha real; ``True`` = ocorrência projetada) e, nas virtuais,
``series_task_id`` apontando para a tarefa viva da série (e ``id = None``).
"""

from datetime import date, datetime, timedelta
from typing import Optional

from agents.db import run_select
from agents.kaguya import recurrence as rec_engine
from agents.kaguya.tz import SP_TZ


def _shift_time_block(
    start_at: Optional[datetime],
    end_at: Optional[datetime],
    target_day: date,
) -> tuple[Optional[str], Optional[str]]:
    """Desloca um bloco de tempo (``start_at``/``end_at``) para ``target_day`` em SP_TZ."""
    if start_at is None:
        return None, None
    start_local = start_at.astimezone(SP_TZ) if start_at.tzinfo is not None else start_at
    delta = timedelta(days=(target_day - start_local.date()).days)
    new_start = start_local + delta
    if end_at is not None:
        end_local = end_at.astimezone(SP_TZ) if end_at.tzinfo is not None else end_at
        new_end = new_start + (end_local - start_local)
        return new_start.isoformat(), new_end.isoformat()
    return new_start.isoformat(), None


def list_tasks_in_range(
    start_date: str,
    end_date: str,
    project_id: Optional[int] = None,
    space: Optional[str] = None,
) -> list:
    """Lista as tarefas (reais + ocorrências virtuais) com data dentro de ``[start, end]``.

    Combina duas fontes:
        1. **Tarefas reais**: linhas vivas (não na lixeira), de qualquer nível — tarefas-pai
           **e subtarefas datadas** —, com ``due_date`` dentro da janela. Entram abertas e
           concluídas (o calendário mostra o que está/foi agendado); tarefas sem ``due_date``
           ficam de fora do grid. Subtarefas trazem ``parent_title`` para contexto visual.
        2. **Ocorrências virtuais**: para cada recorrência ativa cuja tarefa viva tem data,
           projeta as próximas ocorrências na janela (via ``project_occurrences``), **sem
           gravar nada** — preservando o invariante "uma ocorrência viva por série" (SC-005).

    Args:
        start_date: Início da janela, ISO "AAAA-MM-DD" (inclusive).
        end_date: Fim da janela, ISO "AAAA-MM-DD" (inclusive).
        project_id: Se informado, restringe a uma lista específica.
        space: ``work`` | ``personal`` restringe ao espaço da lista (spec 075); ``None`` = todos.

    Returns:
        Lista de tarefas serializadas (cada uma com ``context`` herdado da lista, ``tags`` e ``assignees``).
        Reais com ``is_virtual=False``; virtuais com
        ``is_virtual=True``, ``series_task_id`` e ``id=None``. **Listagem**.
    """
    # Import lazy: ``tools_tasks`` importa indiretamente deste domínio; evitamos ciclo.
    from agents.kaguya.tools_tasks import _attach_assignees, _qualified, _serialize_task
    from agents.kaguya.tools_tags import _attach_tags

    # Filtro opcional por lista, sempre parametrizado.
    proj_clause = "AND t.project_id = %(pid)s" if project_id is not None else ""
    if space in ("work", "personal"):
        proj_clause += " AND p.context = %(space)s"
    params = {"start": start_date, "end": end_date, "pid": project_id, "space": space}

    # ── 1) Tarefas reais datadas na janela (pais E subtarefas — spec 028) ──
    # LEFT JOIN tasks mae: traz o título da tarefa-mãe para subtarefas mostrarem o badge.
    real_rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name, p.context, mae.title AS parent_title
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN tasks mae ON mae.id = t.parent_id
        WHERE t.deleted_at IS NULL
          AND p.archived_at IS NULL
          AND t.due_date BETWEEN %(start)s AND %(end)s
          {proj_clause}
        ORDER BY t.due_date, t.due_time NULLS LAST, t.priority DESC, t.position
        """,
        params,
    )
    reais = []
    for r in real_rows:
        item = _serialize_task(r)
        item["project_name"] = r["project_name"]
        item["context"] = r.get("context") or "personal"   # espaço herdado da lista (spec 075)
        # parent_title: None para tarefas raízes, título da mãe para subtarefas datadas.
        item["parent_title"] = r.get("parent_title")
        item["is_virtual"] = False  # linha real
        reais.append(item)
    reais = _attach_tags(reais)
    # Responsáveis (Komi): a visão Cartões pode mostrar a pessoa no cartão (spec 109). Uma consulta só para todas as tarefas.
    reais = _attach_assignees(reais)

    # ── 2) Ocorrências virtuais das recorrentes ativas ──
    # Lemos a regra (rrule/mode/anchor) junto com a tarefa viva da série. As datas cruas
    # (``due_date``/``anchor_date``) ainda são objetos ``date`` aqui (antes de serializar),
    # exatamente o que o motor de projeção espera.
    rec_rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name, p.context,
               r.rrule AS _rrule, r.mode AS _mode, r.anchor_date AS _anchor
        FROM task_recurrences r
        JOIN tasks t ON t.id = r.task_id
        JOIN task_projects p ON p.id = t.project_id
        WHERE r.active
          AND t.deleted_at IS NULL
          AND t.completed_at IS NULL
          AND p.archived_at IS NULL
          AND t.due_date IS NOT NULL
          {proj_clause}
        """,
        params,
    )

    # Anexa as tags e os responsáveis às tarefas vivas (as virtuais herdam os mesmos da série).
    live_serialized = []
    for r in rec_rows:
        live = _serialize_task(r)
        live["project_name"] = r["project_name"]
        live["context"] = r.get("context") or "personal"
        live_serialized.append(live)
    live_serialized = _attach_assignees(_attach_tags(live_serialized))
    tags_por_id = {t["id"]: t.get("tags", []) for t in live_serialized}
    pessoas_por_id = {t["id"]: t.get("assignees", []) for t in live_serialized}

    virtuais = []
    janela_ini = date.fromisoformat(start_date)
    janela_fim = date.fromisoformat(end_date)
    for r in rec_rows:
        # Projeta as próximas datas da série dentro da janela (puro, sem banco).
        datas = rec_engine.project_occurrences(
            r["_rrule"], r["_anchor"], r["_mode"],
            live_due=r["due_date"],            # ``date`` cru da linha viva
            window_start=janela_ini,
            window_end=janela_fim,
        )
        if not datas:
            continue
        base = _serialize_task(r)              # campos de exibição da série (título, prioridade…)
        for d in datas:
            # Clona o "cartão" da série para a data projetada; marca como virtual.
            v_start, v_end = _shift_time_block(r.get("start_at"), r.get("end_at"), d)
            ocorrencia = dict(base)
            ocorrencia["id"] = None                       # virtual não tem linha própria
            ocorrencia["series_task_id"] = r["id"]        # aponta para a tarefa viva da série
            ocorrencia["is_virtual"] = True
            ocorrencia["due_date"] = d.isoformat()
            ocorrencia["start_at"] = v_start
            ocorrencia["end_at"] = v_end
            ocorrencia["completed_at"] = None             # projeção futura está sempre aberta
            ocorrencia["skipped"] = False
            ocorrencia["project_name"] = r["project_name"]
            ocorrencia["context"] = r.get("context") or "personal"
            ocorrencia["tags"] = tags_por_id.get(r["id"], [])
            ocorrencia["assignees"] = pessoas_por_id.get(r["id"], [])
            virtuais.append(ocorrencia)

    # Reais + virtuais, ordenadas por data (string ISO ordena cronologicamente).
    todas = reais + virtuais
    todas.sort(key=lambda t: (t.get("due_date") or "", t.get("due_time") or ""))
    return todas
