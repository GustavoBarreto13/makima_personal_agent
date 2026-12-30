"""Camada de lógica — CRUD de tarefas e subtarefas da Kaguya.

Metade principal da **camada de lógica única** (a outra é `tools_projects.py`).
Toda regra de negócio de tarefas vive aqui; Telegram (agente) e webapp (router
`/api/tasks/*`) são fachadas finas e paritárias sobre estas funções (FR-002).

Estados são **derivados** (sem coluna ``status``):
    - aberta   = ``completed_at IS NULL AND deleted_at IS NULL``
    - vencida  = aberta e ``due_date < hoje``
    - concluída= ``completed_at IS NOT NULL``
    - lixeira  = ``deleted_at IS NOT NULL`` (restaurável)

Convenções: mutações retornam ``{"status": ...}``; listagens retornam o dado direto.
Posições manuais são esparsas ×1000, com renormalização transparente em colisão (FR-008).

Contrato REST: ``specs/011-tasks-mvp/contracts/api-tasks.md``.
Regras detalhadas: ``specs/011-tasks-mvp/data-model.md``.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from agents.db import get_conn, run_select, run_dml
from agents.kaguya import recurrence as rec_engine
from agents.kaguya.tools_projects import resolve_project_id_by_name
# Helpers de tags (etiquetas N:N). Import no topo é seguro: ``tools_tags`` só importa de
# ``agents.db`` no topo dele (as funções que precisam de ``tools_tasks`` fazem import lazy).
from agents.kaguya.tools_tags import _set_task_tags, _attach_tags
from agents.kaguya.tz import SP_TZ, now_sp as _tz_now_sp, today_sp as _tz_today_sp
# Regra única de "o que cobra": tipo da coluna do Kanban + status GTD (ver task_state.py).
from agents.kaguya.task_state import chargeable_sql, flow_state, is_overdue_eligible, overdue_sql

# Incremento padrão entre posições manuais (mesma constante semântica do Journal).
_POSITION_STEP = 1000

# Conjuntos válidos para validação amigável antes de bater no CHECK do banco.
_VALID_PRIORITIES = {0, 1, 2, 3}
_VALID_TYPES = {"task", "event", "birthday"}
# Status GTD real (spec 034) — None é o quarto valor implícito ("não classificada").
_VALID_GTD_STATUSES = {"next_action", "waiting", "someday"}

# Sentinela para distinguir "parâmetro não enviado" de "enviado como None (limpar)".
# Usado em update_task para que due_date=None signifique "limpar a data" e não "ignorar".
_UNSET = object()

# Tarefa "disponível": não está adiada (start_date) para depois de hoje. Exige o alias ``t``.
# Vale nas visões de trabalho (listas, Hoje, Meu Dia, DSL); a visão "Adiadas" é a exceção.
AVAILABLE_SQL = "(t.start_date IS NULL OR t.start_date <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)"

# Data em que a tarefa "estoura": o prazo (``deadline``), quando existe; senão a data planejada.
# ``due_date`` = quando pretendo fazer; ``deadline`` = até quando posso terminar. Exige o alias ``t``.
OVERDUE_DATE_SQL = "COALESCE(t.deadline, t.due_date)"

# Colunas da tarefa que viajam nas respostas (ordem estável; nested subtasks à parte).
_TASK_FIELDS = [
    "id", "project_id", "column_id", "parent_id", "title", "description", "type", "priority",
    "due_date", "due_time", "start_at", "end_at", "duration_min", "my_day_date",
    # Incluído na fatia 019 (T015): id do evento Google Calendar vinculado a esta tarefa.
    # Viaja em TODAS as responses de tarefa (incluindo list_tasks_in_range usado pelo calendário).
    "google_event_id",
    # spec 034: status GTD real + campos de espera + contexto de execução.
    "gtd_status", "waiting_note", "waiting_since", "context_id",
    # spec 075: adiar (start_date), aguardando com pessoa + follow-up e identidade da série.
    "start_date", "follow_up_date", "waiting_person_id", "series_id", "skipped",
    # Prazo final (data fim): ``due_date`` é quando pretendo fazer, ``deadline`` é até quando posso terminar.
    "deadline",
    # spec 088: hora informativa da Data fim, esforço do GTD (1 rápida, 2 média, 3 alta energia) e quem faz.
    "deadline_time", "effort", "executor",
    # Antecedência do aviso por push (minutos; NULL = padrão 10; 0 = na hora; -1 = sem aviso).
    "reminder_lead_min", "reminder_leads_min",
    "position", "completed_at", "deleted_at", "created_at", "updated_at",
]
# Lista simples (sem alias) — para queries sem JOIN.
_TASK_COLUMNS = ", ".join(_TASK_FIELDS)

# Fuso horário de São Paulo (UTC-3 / UTC-2 no horário de verão).
# Usado para interpretar strings de horário naive (sem offset) enviadas pelo usuário,
# que sempre se referem ao horário local do Gustavo — nunca a UTC.
_SP_TZ = ZoneInfo("America/Sao_Paulo")


def _normalize_dt_to_sp(dt_str: str) -> datetime:
    """Parseia uma string ISO 8601 e garante que o resultado seja timezone-aware em SP.

    Se a string já tiver offset explícito (ex.: "2026-06-15T14:00:00-03:00"),
    ele é preservado — a hora já está correta.
    Se a string for naive (sem offset, ex.: "2026-06-15T14:00:00"), assume-se
    que o horário é local de São Paulo (America/Sao_Paulo).
    Isso evita que "14:00" naive seja interpretado como "14:00 UTC" pelo PostgreSQL,
    o que resultaria em "11:00" no horário de Brasília — 3 horas adiantado.

    Args:
        dt_str: String no formato ISO 8601 com ou sem offset de fuso horário.

    Returns:
        Objeto datetime sempre com tzinfo preenchido (aware).

    Raises:
        ValueError: Se a string não for um formato ISO 8601 válido.
    """
    # Parseia a string para objeto datetime (pode ser naive ou aware)
    dt = datetime.fromisoformat(dt_str)

    if dt.tzinfo is None:
        # Sem offset explícito: o usuário informou horário local de São Paulo.
        # Associa o fuso SP ao datetime — NÃO converte a hora (14:00 continua 14:00 SP).
        dt = dt.replace(tzinfo=_SP_TZ)

    # Retorna o datetime já aware (com fuso) — psycopg2 converte para UTC ao salvar no banco
    return dt


def _qualified(alias: str) -> str:
    """Retorna a lista de colunas de tasks com prefixo de alias (ex.: ``t.id, t.title, ...``).

    Necessário em queries com JOIN em ``task_projects`` (que também tem ``id``,
    ``position``, ``created_at`` — sem o prefixo o Postgres acusa coluna ambígua).
    """
    return ", ".join(f"{alias}.{f}" for f in _TASK_FIELDS)


# ─────────────────────────────────────────────────────────────────────────────
# Serialização — converte datas/horas para strings JSON estáveis
# ─────────────────────────────────────────────────────────────────────────────
def _serialize_task(row: dict) -> dict:
    """Converte os campos temporais de uma linha de ``tasks`` para strings ISO.

    O webapp (FastAPI) e o agente (LLM) consomem o mesmo dicionário; padronizar as
    datas como texto evita surpresas de serialização e bate com o contrato REST
    (``due_date`` = "YYYY-MM-DD", ``due_time`` = "HH:MM").

    Args:
        row: Dicionário vindo do ``run_select`` (uma linha de tasks).

    Returns:
        O mesmo dicionário com campos de data/hora/timestamp como strings (ou None).
    """
    out = dict(row)
    # Garante shape estável: campos da fatia 025 com defaults para não quebrar consumidores.
    out.setdefault("assignees", [])
    out.setdefault("parent_title", None)
    # Datas simples → "YYYY-MM-DD"
    for f in ("due_date", "my_day_date", "start_date", "follow_up_date", "deadline"):
        if out.get(f) is not None:
            out[f] = out[f].isoformat()
    if out.get("series_id") is not None:
        out["series_id"] = str(out["series_id"])
    # Hora → "HH:MM" (corta segundos, que não usamos)
    if out.get("due_time") is not None:
        out["due_time"] = out["due_time"].strftime("%H:%M")
    # Hora informativa da Data fim (spec 088) — mesmo formato.
    if out.get("deadline_time") is not None:
        out["deadline_time"] = out["deadline_time"].strftime("%H:%M")
    # Timestamps com timezone → ISO 8601 completo
    for f in ("start_at", "end_at", "completed_at", "deleted_at", "created_at", "updated_at", "waiting_since"):
        if out.get(f) is not None:
            out[f] = out[f].isoformat()
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Helpers internos
# ─────────────────────────────────────────────────────────────────────────────
def _get_inbox_id(cur) -> int:
    """Retorna o id do Inbox usando um cursor aberto (ver tools_projects._get_inbox_id)."""
    cur.execute("SELECT id FROM task_projects WHERE is_inbox LIMIT 1")
    row = cur.fetchone()
    if not row:
        raise RuntimeError("Inbox não encontrado — o schema/seed não foi aplicado.")
    return row[0]


def _get_birthdays_list_id(cur) -> int:
    """Retorna o id da lista "Aniversários", criando-a sob demanda na primeira chamada.

    Análogo a _get_inbox_id, mas para a lista especial de aniversários do sync
    Komi↔Kaguya (fase 026). A lista não é semeada pelo schema/seed — é criada
    aqui ao primeiro uso para não existir em instâncias sem o sync ativado.

    Args:
        cur: Cursor psycopg2 ativo (dentro de uma transação do chamador).

    Returns:
        ID (int) da lista "Aniversários" — criada se não existir.

    Example:
        >>> with get_conn() as conn:
        ...     with conn.cursor() as cur:
        ...         list_id = _get_birthdays_list_id(cur)
    """
    # Tenta encontrar a lista já existente (idempotência)
    cur.execute("SELECT id FROM task_projects WHERE is_birthdays LIMIT 1")
    row = cur.fetchone()
    if row:
        return row[0]

    # Primeira chamada: cria a lista "Aniversários" com ícone e cor padrão
    cur.execute(
        "INSERT INTO task_projects (name, icon, color, is_birthdays) "
        "VALUES (%s, %s, %s, TRUE) RETURNING id",
        ("Aniversários", "🎂", "#FF6B6B"),
    )
    return cur.fetchone()[0]


def _safe_exec(cur, sql: str, params: tuple = ()) -> None:
    """Executa um SQL "acessório" sem poder derrubar a transação principal.

    Usa SAVEPOINT: se falhar (ex.: tabela da spec 075 ainda não migrada), desfaz só este passo e a
    operação principal segue. É o que permite gravar o histórico (``task_activity``) com segurança.
    """
    cur.execute("SAVEPOINT kg_safe")
    try:
        cur.execute(sql, params)
        cur.execute("RELEASE SAVEPOINT kg_safe")
    except Exception:  # noqa: BLE001 — acessório; nunca bloqueia a ação do usuário
        cur.execute("ROLLBACK TO SAVEPOINT kg_safe")


def _log_activity(cur, task_id: int, kind: str, from_value=None, to_value=None) -> None:
    """Registra um evento no histórico da tarefa (``task_activity``), na MESMA transação da ação.

    ``kind``: created | completed | reopened | rescheduled | my_day_in | my_day_out | deferred |
    moved | deleted | restored. ``from_value``/``to_value`` viram texto (data ISO, id de lista…).
    """
    _safe_exec(
        cur,
        "INSERT INTO task_activity (task_id, kind, from_value, to_value) VALUES (%s, %s, %s, %s)",
        (task_id, kind, None if from_value is None else str(from_value), None if to_value is None else str(to_value)),
    )


def _first_column_id(cur, project_id: int) -> Optional[int]:
    """Retorna a primeira coluna (menor ``position``) do board de uma lista, ou None.

    Usado ao mover uma tarefa para outra lista: ela entra na primeira coluna do
    destino, ou fica sem coluna se o destino não tiver board.
    """
    cur.execute(
        "SELECT id FROM task_columns WHERE project_id = %s ORDER BY position, id LIMIT 1",
        (project_id,),
    )
    row = cur.fetchone()
    return row[0] if row else None


def _todo_column_for_backlog(cur, column_id: Optional[int]) -> Optional[dict]:
    """Achar a coluna To Do para onde vai uma tarefa que virou próxima ação

    Só responde quando a tarefa está numa coluna do tipo Backlog. Quem já está em Doing, Homolog,
    Blocked ou outra coluna fica onde está, porque a pessoa a colocou ali de propósito.

    Args:
        cur: Cursor psycopg2 ativo.
        column_id: Coluna atual da tarefa (``None`` = fora do quadro).

    Returns:
        ``{"id": int, "name": str}`` da primeira coluna To Do da mesma lista, ou ``None`` se a tarefa
        não está em Backlog ou a lista não tem To Do.
    """
    # Fora do quadro não existe coluna de origem, então não há o que mover.
    if column_id is None:
        return None
    # "origem" é a coluna atual; "destino" é a To Do da mesma lista. Sem as duas, nada volta.
    cur.execute(
        "SELECT destino.id, destino.name FROM task_columns origem "
        "JOIN task_columns destino ON destino.project_id = origem.project_id AND destino.kind = 'todo' "
        "WHERE origem.id = %s AND origem.kind = 'backlog' "
        "ORDER BY destino.position, destino.id LIMIT 1",
        (column_id,),
    )
    row = cur.fetchone()
    return {"id": row[0], "name": row[1]} if row else None


def _attach_subtasks(parents: list[dict]) -> list[dict]:
    """Anexa toda a subárvore (N níveis) de subtarefas vivas a cada tarefa-pai.

    Usa uma única query ``WITH RECURSIVE`` para carregar todos os descendentes das
    raízes de uma vez — sem N+1, sem múltiplas roundtrips. O resultado é aninhado
    recursivamente: cada tarefa recebe ``subtasks`` com seus filhos diretos; cada
    filho recebe os próprios filhos, e assim por diante.

    Args:
        parents: Lista de tarefas-pai (``parent_id IS NULL``) já serializadas.

    Returns:
        A mesma lista com ``subtasks`` preenchido em profundidade arbitrária.
    """
    root_ids = [p["id"] for p in parents]
    # Inicializa a chave em todos os nós raiz (mesmo os sem filhos) para shape estável.
    for p in parents:
        p["subtasks"] = []
    if not root_ids:
        return parents

    # CTE recursiva: começa nas raízes e desce até não haver mais filhos vivos.
    # A coluna ``depth`` serve como proteção de loop (cap 12) e para ordenar o build.
    all_descendants = run_select(
        f"""
        WITH RECURSIVE subtree AS (
            -- âncoras: filhos diretos dos nós raiz passados
            SELECT {_TASK_COLUMNS}, 1 AS depth
            FROM tasks
            WHERE parent_id = ANY(%(root_ids)s) AND deleted_at IS NULL
            UNION ALL
            -- passo recursivo: filhos dos nós já encontrados (profundidade < 12)
            SELECT {", ".join(f"t.{f}" for f in _TASK_FIELDS)}, st.depth + 1
            FROM tasks t
            JOIN subtree st ON t.parent_id = st.id
            WHERE t.deleted_at IS NULL AND st.depth < 12
        )
        SELECT * FROM subtree
        ORDER BY depth, position, id
        """,
        {"root_ids": root_ids},
    )

    # Monta um índice único de TODOS os nós conhecidos (raízes + descendentes).
    # Depois percorre os descendentes em ordem de profundidade (âncoras primeiro)
    # para aninhar sob o pai correto em O(n).
    node_map: dict[int, dict] = {p["id"]: p for p in parents}

    for row in all_descendants:
        node = _serialize_task(row)
        node["subtasks"] = []
        node_map[node["id"]] = node

    # Segunda passagem: encosta cada descendente no "subtasks" do pai.
    for row in all_descendants:
        child_id = row["id"]
        parent_id = row["parent_id"]
        child_node = node_map.get(child_id)
        parent_node = node_map.get(parent_id)
        if child_node is not None and parent_node is not None:
            parent_node["subtasks"].append(child_node)

    return parents


def _attach_assignees(tasks: list[dict]) -> list[dict]:
    """Anexa os responsáveis (da Komi) a cada tarefa, sob a chave ``assignees``.

    Faz uma única query batch em ``person_links JOIN people`` para evitar N+1.
    Funciona para qualquer lista plana de tarefas (raízes, subtarefas, buscas, etc.).

    Args:
        tasks: Lista de tarefas já serializadas (com campo ``id``).

    Returns:
        A mesma lista com ``assignees`` preenchido em cada item (lista vazia se ninguém).
    """
    # Inicializa a chave em todos para um shape sempre consistente.
    for t in tasks:
        t["assignees"] = []
    if not tasks:
        return tasks

    task_ids = [t["id"] for t in tasks]
    # entity_id é TEXT na tabela, então fazemos cast explícito ao comparar.
    rows = run_select(
        """
        SELECT pl.entity_id::int AS task_id, p.id, p.name, p.avatar_url
        FROM person_links pl
        JOIN people p ON p.id = pl.person_id
        WHERE pl.entity_type = 'task'
          AND pl.entity_id = ANY(%(ids)s::text[])
          AND p.deleted = FALSE
        ORDER BY p.name
        """,
        {"ids": [str(tid) for tid in task_ids]},
    )

    # Distribui os responsáveis pela tarefa correspondente em O(n).
    by_task: dict[int, list] = {t["id"]: t["assignees"] for t in tasks}
    for r in rows:
        assignee = {"id": r["id"], "name": r["name"], "avatar_url": r["avatar_url"]}
        by_task.get(r["task_id"], []).append(assignee)

    return tasks


def _serialize_recurrence(row: dict) -> dict:
    """Converte uma linha de ``task_recurrences`` no objeto do contrato REST.

    Args:
        row: Dicionário com ``rrule``, ``mode``, ``anchor_date``, ``active``.

    Returns:
        Dicionário com a âncora como string ISO (``anchor_date`` = "YYYY-MM-DD").
    """
    return {
        "rrule": row["rrule"],
        "mode": row["mode"],
        # anchor_date é um date do banco; vira string ISO para o JSON/eco.
        "anchor_date": row["anchor_date"].isoformat() if row.get("anchor_date") else None,
        "active": row["active"],
    }


def _attach_recurrence(parents: list[dict]) -> list[dict]:
    """Anexa a regra de recorrência **ativa** (se houver) a cada tarefa-pai.

    Faz uma única query para todos os pais (evita N+1, igual a ``_attach_subtasks``).
    Define sempre as chaves ``recurrence`` (objeto ou None) e ``recurrence_text``
    (descrição pt-BR via ``describe_rrule``) para um shape de resposta consistente.

    Args:
        parents: Lista de tarefas-pai já serializadas.

    Returns:
        A mesma lista, com ``recurrence``/``recurrence_text`` preenchidos.
    """
    # Inicializa as chaves em todos (mesmo os sem regra) para um shape estável.
    for p in parents:
        p["recurrence"] = None
        p["recurrence_text"] = None
    ids = [p["id"] for p in parents]
    if not ids:
        return parents
    rows = run_select(
        """
        SELECT task_id, rrule, mode, anchor_date, active
        FROM task_recurrences
        WHERE task_id = ANY(%(ids)s) AND active
        """,
        {"ids": ids},
    )
    by_id = {p["id"]: p for p in parents}
    for r in rows:
        parent = by_id.get(r["task_id"])
        if parent is not None:
            parent["recurrence"] = _serialize_recurrence(r)
            # Texto amigável para a UI/eco não precisar decodificar RRULE.
            parent["recurrence_text"] = rec_engine.describe_rrule(r["rrule"])
    return parents


# ─────────────────────────────────────────────────────────────────────────────
# Recorrência — validação, definição e geração da próxima ocorrência
# ─────────────────────────────────────────────────────────────────────────────
def _validate_recurrence(rrule: str, mode: str, due_date) -> Optional[str]:
    """Valida uma regra de recorrência antes de persistir; retorna a mensagem de erro ou None.

    Args:
        rrule: Regra RFC 5545.
        mode: ``fixed`` | ``after_completion``.
        due_date: A âncora (date ou string ISO); recorrência exige data.

    Returns:
        ``None`` se a regra é válida; senão uma mensagem em português.
    """
    if due_date is None:
        return "Defina uma data de vencimento antes de tornar a tarefa recorrente."
    # Aceita tanto date quanto string ISO (create_task passa string; o banco devolve date).
    if isinstance(due_date, str):
        try:
            due_date = date.fromisoformat(due_date)
        except ValueError:
            return "Data de vencimento inválida."
    if mode not in (rec_engine.MODE_FIXED, rec_engine.MODE_AFTER_COMPLETION):
        return "Modo de recorrência inválido (use 'fixed' ou 'after_completion')."
    # Tenta calcular uma próxima ocorrência: valida de fato a RRULE (rrulestr levanta se inválida).
    try:
        rec_engine.next_occurrence(rrule, due_date, mode, current_due=due_date, completed_on=due_date)
    except Exception:
        return "Regra de recorrência inválida."
    return None


def _set_recurrence_on_cursor(cur, task_id: int, rrule: str, mode: str) -> dict:
    """Anexa/substitui a regra de recorrência de uma tarefa usando um cursor aberto.

    A âncora (``anchor_date``) nasce igual ao ``due_date`` da tarefa e **não** é alterada ao
    reeditar a regra (edge case 8 da master: editar a regra não move a âncora).

    Args:
        cur: Cursor psycopg2 ativo.
        task_id: Id da tarefa (tarefa-pai; subtarefas não recorrem).
        rrule: Regra RFC 5545.
        mode: ``fixed`` | ``after_completion``.

    Returns:
        ``{"status": "ok"}`` ou ``{"status": "error", "message": ...}``.
    """
    cur.execute("SELECT due_date, parent_id FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,))
    row = cur.fetchone()
    if not row:
        return {"status": "error", "message": "Tarefa não encontrada."}
    due_date, parent_id = row
    if parent_id is not None:
        return {"status": "error", "message": "Subtarefas não podem ser recorrentes."}
    err = _validate_recurrence(rrule, mode, due_date)
    if err:
        return {"status": "error", "message": err}
    # ON CONFLICT (task_id): a tabela tem UNIQUE(task_id) — reeditar não duplica e mantém a âncora.
    cur.execute(
        """
        INSERT INTO task_recurrences (task_id, rrule, mode, anchor_date, active)
        VALUES (%s, %s, %s, %s, TRUE)
        ON CONFLICT (task_id) DO UPDATE
            SET rrule = EXCLUDED.rrule, mode = EXCLUDED.mode, active = TRUE
        """,
        (task_id, rrule, mode, due_date),
    )
    return {"status": "ok"}


def _herdar_privacidade(cur, nova_id: int, origem_id: int) -> None:
    """Marcar a cópia como privada se a original for (dado de saúde não vai ao Google Agenda)

    Args:
        cur: Cursor comum da transação.
        nova_id: Tarefa recém-criada.
        origem_id: Tarefa de que ela é cópia ou próxima ocorrência.
    """
    cur.execute("SELECT (to_jsonb(t)->>'privada')::boolean FROM tasks t WHERE id = %s", (origem_id,))
    linha = cur.fetchone()
    if linha and linha[0]:
        cur.execute("UPDATE tasks SET privada = TRUE WHERE id = %s", (nova_id,))


def _generate_next_occurrence(cur, task_id: int, completed_on: Optional[date] = None) -> Optional[dict]:
    """Gera a próxima ocorrência de uma tarefa recorrente (modelo "completar-e-gerar").

    Pressupõe que a tarefa ``task_id`` acabou de ser consumida (concluída ou excluída como
    "só esta"). Cria uma **nova linha viva** herdando os campos, com as subtarefas resetadas
    para não-concluídas (edge case 6), e **realoca** a regra (``task_recurrences.task_id``)
    para a nova linha. Se a série se esgotou, desativa a regra e não gera nada.

    Args:
        cur: Cursor psycopg2 ativo (mesma transação da conclusão/exclusão).
        task_id: Id da ocorrência consumida.
        completed_on: Data da conclusão (padrão: hoje, UTC-3). O fechamento de ocorrências "não
            feitas" de experimento passa o próprio vencimento, para avançar a série UMA ocorrência
            por vez (em modo ``fixed``, concluir atrasado com hoje pularia as intermediárias).

    Returns:
        ``{"generated_task_id": int, "next_due_date": str}`` quando gerou; ``None`` quando a
        tarefa não é recorrente ativa ou a série terminou.
    """
    # A regra é 1:1 com a tarefa VIVA; busca a regra ativa atrelada a esta tarefa.
    cur.execute(
        "SELECT id, rrule, mode, anchor_date FROM task_recurrences WHERE task_id = %s AND active",
        (task_id,),
    )
    rule = cur.fetchone()
    if not rule:
        return None  # não é recorrente (ou série já encerrada)
    rec_id, rrule, mode, anchor_date = rule

    # Campos da ocorrência consumida (herdados pela próxima — inclui GTD/contexto, spec 034/R10).
    cur.execute(
        "SELECT project_id, title, description, type, priority, due_date, due_time, "
        "gtd_status, context_id, waiting_note, duration_min, goal_id, column_id, start_at, end_at, "
        "series_id, reminder_lead_min, effort, executor, reminder_leads_min FROM tasks WHERE id = %s",
        (task_id,),
    )
    (project_id, title, description, ttype, priority, due_date, due_time,
     gtd_status, context_id, waiting_note, duration_min, goal_id, old_column_id,
     start_at, end_at, series_id, reminder_lead_min, effort, executor, reminder_leads_min) = cur.fetchone()
    # Identidade da série: a 1ª geração batiza a ocorrência consumida; as seguintes só herdam. É o que
    # permite reconstruir o histórico de uma recorrente (antes cada ocorrência era uma linha solta).
    if series_id is None:
        series_id = str(uuid.uuid4())
        cur.execute("UPDATE tasks SET series_id = %s WHERE id = %s", (series_id, task_id))

    # Calcula a próxima data pela semântica do motor puro (research.md §3).
    nxt = rec_engine.next_occurrence(
        rrule, anchor_date, mode, current_due=due_date, completed_on=completed_on or _tz_today_sp()
    )
    if nxt is None:
        # Série esgotada (COUNT/UNTIL): desativa a regra, não gera.
        cur.execute("UPDATE task_recurrences SET active = FALSE WHERE id = %s", (rec_id,))
        return None

    # A nova ocorrência entra no fim da lista. Em board, mantém a coluna da ocorrência consumida
    # quando ela NÃO era a "done" (a tarefa concluída está na done); senão volta à primeira coluna.
    new_column = _first_column_id(cur, project_id)
    if old_column_id is not None:
        cur.execute(
            "SELECT is_done_column FROM task_columns WHERE id = %s AND project_id = %s",
            (old_column_id, project_id),
        )
        col = cur.fetchone()
        if col and not col[0]:
            new_column = old_column_id
    cur.execute(
        f"SELECT COALESCE(MAX(position), 0) + %s FROM tasks WHERE project_id = %s AND parent_id IS NULL",
        (_POSITION_STEP, project_id),
    )
    position = cur.fetchone()[0]

    # O bloco de horário (start/end) acompanha o deslocamento do vencimento (mesmo horário, novo dia).
    shift = timedelta(days=(nxt - due_date).days) if due_date else None
    new_start = start_at + shift if (start_at and shift is not None) else None
    new_end = end_at + shift if (end_at and shift is not None and new_start) else None
    cur.execute(
        """
        INSERT INTO tasks
            (project_id, column_id, parent_id, title, description, type, priority, due_date, due_time,
             position, gtd_status, context_id, waiting_note, duration_min, goal_id, start_at, end_at,
             series_id, reminder_lead_min, effort, executor, reminder_leads_min)
        VALUES (%s, %s, NULL, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (project_id, new_column, title, description, ttype, priority, nxt, due_time, position,
         gtd_status, context_id, waiting_note, duration_min, goal_id, new_start, new_end, series_id,
         reminder_lead_min, effort, executor, reminder_leads_min),
    )
    new_id = cur.fetchone()[0]

    _herdar_privacidade(cur, new_id, task_id)
    # Tags e pessoas vinculadas são da série, não de uma ocorrência: a próxima herda ambas.
    cur.execute(
        "INSERT INTO task_tag_links (task_id, tag_id) "
        "SELECT %s, tag_id FROM task_tag_links WHERE task_id = %s ON CONFLICT DO NOTHING",
        (new_id, task_id),
    )
    # person_links é da Komi (bancos sem o schema dela não têm a tabela — nesse caso não há o que copiar).
    cur.execute("SELECT to_regclass('person_links')")
    if cur.fetchone()[0]:
        from agents.komi.integration import copy_links  # noqa: PLC0415 — contrato da Komi (spec 077)
        copy_links(cur, "task", task_id, new_id)

    # Se o status herdado é "waiting", esta é uma NOVA espera (R10/clarificação) — o
    # timestamp reseta para agora, nunca herda o waiting_since da ocorrência anterior.
    if gtd_status == "waiting":
        cur.execute("UPDATE tasks SET waiting_since = now() WHERE id = %s", (new_id,))

    # Move a regra para a nova linha viva (UNIQUE(task_id) continua válido).
    cur.execute("UPDATE task_recurrences SET task_id = %s WHERE id = %s", (new_id, rec_id))

    # Reset de subárvore (BFS): clona toda a hierarquia de subtarefas da ocorrência consumida
    # como ABERTAS na nova ocorrência (edge case 6). Mantém o mapeamento old_id → new_id
    # para aninhar corretamente ao descer para filhos de filhos.
    queue = [(task_id, new_id)]   # fila BFS: (id_original, id_novo_pai)
    while queue:
        old_parent, new_parent = queue.pop(0)
        cur.execute(
            "SELECT id, title, description, type, priority, position, duration_min, due_date, due_time, "
            "reminder_lead_min, reminder_leads_min, effort, executor FROM tasks WHERE parent_id = %s AND deleted_at IS NULL ORDER BY position, id",
            (old_parent,),
        )
        for (old_id, s_title, s_desc, s_type, s_prio, s_pos, s_dur, s_due, s_due_time,
             s_lead, s_leads, s_effort, s_executor) in cur.fetchall():
            # Subtarefa com data acompanha o deslocamento da série; estimativa e tags são herdadas.
            s_new_due = s_due + shift if (s_due and shift is not None) else None
            cur.execute(
                """
                INSERT INTO tasks (project_id, parent_id, title, description, type, priority, position,
                                   duration_min, due_date, due_time, reminder_lead_min, reminder_leads_min, effort, executor)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (project_id, new_parent, s_title, s_desc, s_type, s_prio, s_pos, s_dur, s_new_due,
                 s_due_time if s_new_due else None, s_lead, s_leads, s_effort, s_executor),
            )
            new_child_id = cur.fetchone()[0]
            _herdar_privacidade(cur, new_child_id, old_id)
            cur.execute(
                "INSERT INTO task_tag_links (task_id, tag_id) "
                "SELECT %s, tag_id FROM task_tag_links WHERE task_id = %s ON CONFLICT DO NOTHING",
                (new_child_id, old_id),
            )
            # Enfileira para clonar os filhos deste nó no próximo nível.
            queue.append((old_id, new_child_id))

    return {"generated_task_id": new_id, "next_due_date": nxt.isoformat()}


def set_recurrence(task_id: int, rrule: str, mode: str = "fixed") -> dict:
    """Anexa/substitui a regra de recorrência de uma tarefa (atalho público).

    Args:
        task_id: Id da tarefa (tarefa-pai com ``due_date``).
        rrule: Regra RFC 5545 (use ``recurrence.build_rrule`` para montar).
        mode: ``fixed`` (default) ou ``after_completion``.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            result = _set_recurrence_on_cursor(cur, task_id, rrule, mode)
            if result["status"] == "error":
                conn.rollback()  # nada deve persistir em caso de regra inválida
    if result["status"] == "ok":
        result["message"] = "Recorrência definida."
    return result


def clear_recurrence(task_id: int) -> dict:
    """Remove a regra de recorrência de uma tarefa (volta a ser tarefa simples).

    Args:
        task_id: Id da tarefa.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM task_recurrences WHERE task_id = %s", (task_id,))
    return {"status": "ok", "message": "Recorrência removida."}


# ─────────────────────────────────────────────────────────────────────────────
# Listagens
# ─────────────────────────────────────────────────────────────────────────────
def list_tasks(project_id: int, include_completed: bool = False, include_deferred: bool = False) -> list[dict]:
    """Lista as tarefas-pai de uma lista (com subtarefas aninhadas), ordenadas por posição.

    Serve tanto a view lista quanto o Kanban (o front agrupa por ``column_id``).

    Args:
        project_id: Id da lista.
        include_completed: Se True, inclui também as tarefas-pai concluídas.
        include_deferred: Se True, inclui as adiadas (``start_date`` no futuro); por padrão elas
            somem da lista até o dia de início (spec 075).

    Returns:
        Lista de tarefas-pai serializadas, cada uma com ``subtasks`` (lista). **Listagem**.
    """
    # Filtro de conclusão montado de forma parametrizada (sem interpolar valores).
    completed_clause = "" if include_completed else "AND completed_at IS NULL"
    deferred_clause = "" if include_deferred else (
        "AND (start_date IS NULL OR start_date <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)"
    )
    parents = run_select(
        f"""
        SELECT {_TASK_COLUMNS} FROM tasks
        WHERE project_id = %(pid)s AND parent_id IS NULL AND deleted_at IS NULL
        {completed_clause}
        {deferred_clause}
        ORDER BY position, id
        """,
        {"pid": project_id},
    )
    parents = [_serialize_task(p) for p in parents]
    parents = _attach_subtasks(parents)   # árvore N-níveis recursiva (fatia 025)
    parents = _attach_recurrence(parents)
    # Anexa as tags (etiquetas) de cada tarefa-pai para a TaskRow mostrar os chips.
    parents = _attach_tags(parents)
    # Achata raízes + subtarefas em um único array flat para o batch de assignees (Komi).
    flat: list[dict] = []
    def _collect(nodes: list[dict]) -> None:
        """Achatar a árvore de tarefas (pais e subtarefas) na lista `flat`"""
        for n in nodes:
            flat.append(n)
            if n.get("subtasks"):
                _collect(n["subtasks"])
    _collect(parents)
    _attach_assignees(flat)
    _attach_blocked(flat)
    return parents


def _attach_blocked(tasks: list[dict]) -> None:
    """Marca ``blocked`` (bool) em cada tarefa: tem dependência cujo bloqueador ainda está aberto.

    Em bloco (uma query), sem N+1. Se as tabelas da spec 075 ainda não existem, marca ``False``.
    """
    try:
        from agents.kaguya.tools_dependencies import blocked_task_ids
        blocked = blocked_task_ids([t["id"] for t in tasks if t.get("id") is not None])
    except Exception:  # noqa: BLE001 — recurso novo nunca derruba a listagem
        blocked = set()
    for t in tasks:
        t["blocked"] = t.get("id") in blocked


def list_tasks_today(space: Optional[str] = None, only_chargeable: bool = False) -> dict:
    """Lista tarefas de hoje e vencidas (abertas), com o nome da lista em cada uma.

    Args:
        space: ``work`` | ``personal`` restringe ao espaço da lista (spec 075); ``None`` = todos.
        only_chargeable: True = tira o que NÃO é pendência do usuário (colunas Homolog/Blocked/
            Backlog e GTD aguardando/algum dia — ver ``task_state``). Usar em IAs e alarmes que
            "cobram"; a tela do webapp segue mostrando tudo.

    Returns:
        ``{"overdue": [...], "today": [...]}`` — tarefas-pai abertas com ``due_date``
        anterior a hoje (overdue) ou igual a hoje (today). Cada item traz
        ``project_name`` e ``context`` (herdado da lista, spec 038) para o consumidor
        agrupar/filtrar, mais ``column_kind`` e ``flow_state`` (o que a tarefa está
        esperando). **Listagem**.
    """
    rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name, p.context, c.kind AS column_kind
        FROM tasks t JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN task_columns c ON c.id = t.column_id
        WHERE t.parent_id IS NULL
          AND t.deleted_at IS NULL
          AND t.completed_at IS NULL
          AND t.due_date IS NOT NULL
          AND t.due_date <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
          AND p.archived_at IS NULL
          AND p.deleted_at IS NULL
          AND (t.start_date IS NULL OR t.start_date <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date)
          AND (%(space)s::text IS NULL OR p.context = %(space)s)
          AND (NOT %(only_chargeable)s OR {chargeable_sql()})
        ORDER BY t.due_date, t.priority DESC, t.position
        """,
        {"space": space if space in ("work", "personal") else None, "only_chargeable": only_chargeable},
    )
    today = _tz_today_sp().isoformat()
    overdue, due_today = [], []
    for r in rows:
        item = _serialize_task(r)
        item["project_name"] = r["project_name"]
        item["context"] = r.get("context") or "personal"
        item["flow_state"] = flow_state(item)
        # due_date já é string ISO aqui; compara como texto (ISO ordena cronologicamente).
        if item["due_date"] == today:
            due_today.append(item)
        elif is_overdue_eligible(item):
            # Evento de dias passados não é "atrasado": compromisso não se conclui (task_state).
            overdue.append(item)
    # Anexa a recorrência ativa (glyph/eco) e as tags às tarefas das duas seções.
    _attach_recurrence(overdue)
    _attach_recurrence(due_today)
    _attach_tags(overdue)
    _attach_tags(due_today)
    return {"overdue": overdue, "today": due_today}


def list_tasks_awaiting() -> list[dict]:
    """Listar tarefas-pai abertas que estão esperando validação ou desbloqueio (Homolog/Blocked).

    Complementa o filtro de "cobráveis": o que sai das vencidas/hoje por estar em homologação
    ou bloqueado não some — as IAs recebem esta lista só como contexto ("aguardando"), nunca
    como cobrança.

    Returns:
        Tarefas com ``project_name``, ``context``, ``column_kind`` e ``flow_state``,
        das mais antigas às mais novas. **Listagem**.
    """
    rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name, p.context, c.kind AS column_kind
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        JOIN task_columns c ON c.id = t.column_id
        WHERE t.parent_id IS NULL
          AND t.deleted_at IS NULL
          AND t.completed_at IS NULL
          AND c.kind IN ('review', 'blocked')
          AND p.archived_at IS NULL
          AND p.deleted_at IS NULL
        ORDER BY t.updated_at, t.position
        """
    )
    items = []
    for r in rows:
        item = _serialize_task(r)
        item["project_name"] = r["project_name"]
        item["context"] = r.get("context") or "personal"
        item["flow_state"] = flow_state(item)
        items.append(item)
    return items


def annotate_flow_state(tasks: list[dict]) -> list[dict]:
    """Anexar ``column_kind`` e ``flow_state`` a tarefas que vieram de outra query (em lote).

    Serve às listas que não passam por ``list_tasks_today`` (ex.: Próximas Ações do GTD):
    uma única consulta traz o tipo da coluna de todas e a regra de ``task_state`` decide o
    resto. Modifica os dicts no lugar e devolve a mesma lista.

    Args:
        tasks: Tarefas serializadas (precisam de ``id``; ``gtd_status`` já vem nelas).

    Returns:
        A mesma lista, com ``column_kind`` e ``flow_state`` preenchidos em cada item.
    """
    ids = [t["id"] for t in tasks if t.get("id") is not None]
    kinds: dict[int, Optional[str]] = {}
    if ids:
        rows = run_select(
            """
            SELECT t.id, c.kind FROM tasks t
            LEFT JOIN task_columns c ON c.id = t.column_id
            WHERE t.id = ANY(%(ids)s)
            """,
            {"ids": ids},
        )
        kinds = {r["id"]: r["kind"] for r in rows}
    for t in tasks:
        t["column_kind"] = kinds.get(t.get("id"))
        t["flow_state"] = flow_state(t)
    return tasks


def list_tasks_due_for_reminder() -> list[dict]:
    """Lista tarefas-pai abertas cujo vencimento chegou e que ainda não foram avisadas.

    Usado pelo job pontual ``kaguya_due_reminders`` (scheduler/, a cada 5min — spec 064
    notificações): diferente de `list_tasks_today`, que sempre traz TUDO que é hoje/vencido
    (bom para consulta sob demanda), esta função só traz o que ainda não gerou aviso
    (`due_reminder_sent_at IS NULL`) — o alarme dispara uma vez por ocorrência, não repete
    a cada rodada. Vencimento "chegou" = `due_date` antes de hoje, OU `due_date` de hoje com
    `due_time` nulo (dia inteiro, considerado vencido assim que o dia começa) ou já passado.

    Só entram tarefas "cobráveis" (``task_state.chargeable_sql``): o que está em homologação,
    bloqueado, em backlog, delegado ou "algum dia" não dispara alarme — não é pendência sua.

    Returns:
        Tarefas-pai (com `project_name`) que acabaram de vencer e ainda não notificaram.
        Quem chama deve marcar como notificadas via `mark_due_reminder_sent` após o envio.
    """
    rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name, c.kind AS column_kind
        FROM tasks t JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN task_columns c ON c.id = t.column_id
        WHERE t.parent_id IS NULL
          AND t.deleted_at IS NULL
          AND t.completed_at IS NULL
          AND {chargeable_sql()}
          AND {overdue_sql()}
          AND t.due_reminder_sent_at IS NULL
          AND t.due_date IS NOT NULL
          AND p.archived_at IS NULL
          AND (
              t.due_date < (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
              OR (
                  t.due_date = (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
                  AND (t.due_time IS NULL OR t.due_time <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::time)
              )
          )
        ORDER BY t.due_date, t.due_time NULLS FIRST, t.priority DESC, t.position
        """
    )
    items = []
    for r in rows:
        item = _serialize_task(r)
        item["project_name"] = r["project_name"]
        items.append(item)
    _attach_recurrence(items)
    _attach_tags(items)
    return items


def mark_due_reminder_sent(task_ids: list[int]) -> None:
    """Marca as tarefas como notificadas pelo lembrete pontual (rearma só ao reagendar).

    Args:
        task_ids: Ids das tarefas cujo aviso acabou de ser enviado com sucesso.
    """
    if not task_ids:
        return
    run_dml(
        "UPDATE tasks SET due_reminder_sent_at = NOW() WHERE id = ANY(%(ids)s)",
        {"ids": task_ids},
    )


def list_eisenhower_tasks(space: Optional[str] = None) -> list[dict]:
    """Lista todas as tarefas-pai abertas para a view Eisenhower.

    Retorna todas as tarefas abertas (não concluídas, não deletadas) sem filtro de
    lista — a classificação em quadrantes (urgente × importante) é feita no consumidor
    (front ou agente) sobre estes dados. Inclui ``project_name`` para contexto.

    Returns:
        Lista de tarefas-pai abertas com tags e ``project_name``, ordenadas por
        ``due_date`` ASC (NULL por último), prioridade DESC e posição.
    """
    rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name, p.context
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        WHERE t.parent_id IS NULL
          AND t.completed_at IS NULL
          AND t.deleted_at IS NULL
          AND p.archived_at IS NULL
          AND (%(space)s::text IS NULL OR p.context = %(space)s)
        ORDER BY
            t.due_date ASC NULLS LAST,
            t.priority DESC,
            t.position
        """,
        {"space": space if space in ("work", "personal") else None},
    )
    out = []
    for r in rows:
        item = _serialize_task(r)
        item["project_name"] = r["project_name"]
        item["context"] = r["context"] or "personal"
        out.append(item)
    return _attach_tags(out)


def search_tasks(query: str, space: Optional[str] = None, include_completed: bool = False) -> list[dict]:
    """Busca tarefas por texto no título ou na descrição (ILIKE, case-insensitive).

    Por padrão só abertas; ``include_completed=True`` inclui as concluídas (a busca do logbook,
    spec 075). ``space`` (``work`` | ``personal``) restringe ao espaço da lista da tarefa.

    Única view que continua trazendo tarefas de listas arquivadas (FR-003, spec 039) — a
    busca global "acha tudo"; cada item sinaliza a origem via ``archived``.

    Args:
        query: Termo de busca.

    Returns:
        Lista plana de tarefas abertas que casam, com ``project_name`` e ``archived``
        (``True`` quando a lista dona está arquivada). **Listagem**.
    """
    if not query or not query.strip():
        return []
    rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name,
               p.archived_at IS NOT NULL AS project_archived
        FROM tasks t JOIN task_projects p ON p.id = t.project_id
        WHERE t.deleted_at IS NULL AND (%(inc)s OR t.completed_at IS NULL)
          AND (t.title ILIKE %(q)s OR t.description ILIKE %(q)s)
          AND (%(space)s::text IS NULL OR p.context = %(space)s)
        ORDER BY t.completed_at IS NOT NULL, t.due_date NULLS LAST, t.priority DESC, t.position
        """,
        {"q": f"%{query.strip()}%", "inc": bool(include_completed),
         "space": space if space in ("work", "personal") else None},
    )
    out = []
    for r in rows:
        item = _serialize_task(r)
        item["project_name"] = r["project_name"]
        item["archived"] = bool(r["project_archived"])
        out.append(item)
    out = _attach_recurrence(out)
    # Anexa as tags para os resultados da busca também mostrarem os chips.
    return _attach_tags(out)


def get_task(task_id: int) -> dict:
    """Busca uma tarefa específica pelo id, com subtarefas, recorrência, tags e responsáveis.

    Usado principalmente pelo frontend para reabrir uma tarefa mencionada em notas
    (chips [[id|Título]] no editor Markdown). Retorna o mesmo shape de list_tasks,
    mas para uma única tarefa pelo seu id.

    Args:
        task_id: Id numérico da tarefa a buscar.

    Returns:
        A tarefa serializada com subtasks/recurrence/tags/assignees se encontrada,
        ou ``{"status": "error", "message": "..."}`` se não existir ou estiver deletada.

    Example:
        >>> result = get_task(42)
        >>> result["title"]
        'Revisar proposta'
    """
    # Busca a tarefa pelo id, excluindo soft-deletes (deleted_at IS NOT NULL)
    rows = run_select(
        f"""
        SELECT {_qualified("t")}, p.name AS project_name
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        WHERE t.id = %(tid)s AND t.deleted_at IS NULL
        """,
        {"tid": task_id},
    )
    if not rows:
        # Tarefa não encontrada ou soft-deletada
        return {"status": "error", "message": f"Tarefa #{task_id} não encontrada."}

    # Serializa o resultado — converte datas/timestamps para strings ISO
    task = _serialize_task(rows[0])
    # Adiciona project_name para o frontend exibir o contexto da tarefa
    task["project_name"] = rows[0]["project_name"]

    # Agrupa num array de um elemento para usar os helpers de batch
    # (todos os helpers operam sobre listas para evitar N+1 queries)
    batch = [task]
    _attach_subtasks(batch)    # subtarefas aninhadas (árvore N-níveis)
    _attach_recurrence(batch)  # regra de recorrência ativa, se houver
    _attach_tags(batch)        # etiquetas (N:N via task_tags/task_tag_links)
    _attach_assignees(batch)   # responsáveis da Komi (person_links)

    # Retorna a tarefa única (fora do array) com status de sucesso
    return {"status": "ok", **batch[0]}


def list_trash(project_id: Optional[int] = None) -> list[dict]:
    """Lista as tarefas na lixeira (soft delete), opcionalmente de uma lista só.

    Args:
        project_id: Se informado, filtra pela lista; senão, traz de todas.

    Returns:
        Lista de tarefas soft-deletadas (mais recentes primeiro). **Listagem**.
    """
    where = "deleted_at IS NOT NULL"
    params: dict = {}
    if project_id is not None:
        where += " AND project_id = %(pid)s"
        params["pid"] = project_id
    rows = run_select(
        f"SELECT {_TASK_COLUMNS} FROM tasks WHERE {where} ORDER BY deleted_at DESC", params
    )
    return [_serialize_task(r) for r in rows]


# ─────────────────────────────────────────────────────────────────────────────
# Processamento do inbox (GTD) — spec 034
# ─────────────────────────────────────────────────────────────────────────────
# As 6 decisões do wizard (FR-003). Cada uma delas move a tarefa para fora da fila
# via uma coluna JÁ existente (gtd_status, due_date, completed_at, deleted_at) —
# nenhuma coluna de "processado" é necessária (research.md R2).
_INBOX_DECISIONS = {"next_action", "waiting", "someday", "schedule", "done", "trash"}


def list_inbox_queue() -> dict:
    """Lista os itens do Inbox ainda não processados (a fila do clarify — FR-003/FR-004).

    Um item "processado" é, por definição, qualquer tarefa-pai do Inbox que já ganhou um
    ``gtd_status`` ou uma ``due_date`` (ou foi concluída/excluída — e aí nem aparece mais,
    porque a base já filtra tarefas vivas e abertas). A fila é 100% derivada: não existe
    coluna própria de "processado" (research.md R2).

    Returns:
        ``{"items": [...], "total": <int>}`` — tarefas-pai do Inbox, vivas, abertas, sem
        ``gtd_status`` e sem ``due_date``, ordenadas pela mais antiga primeiro (a ordem de
        captura). **Listagem**.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            inbox_id = _get_inbox_id(cur)
    rows = run_select(
        f"""
        SELECT {_TASK_COLUMNS} FROM tasks
        WHERE project_id = %(inbox_id)s AND parent_id IS NULL AND deleted_at IS NULL
          AND completed_at IS NULL AND gtd_status IS NULL AND due_date IS NULL
        ORDER BY created_at, id
        """,
        {"inbox_id": inbox_id},
    )
    items = [_serialize_task(r) for r in rows]
    return {"items": items, "total": len(items)}


def process_inbox_item(
    task_id: int,
    decision: str,
    context_id: Optional[int] = None,
    project_id: Optional[int] = None,
    waiting_note: Optional[str] = None,
    due_date: Optional[str] = None,
) -> dict:
    """Aplica uma das 6 decisões do processamento guiado do inbox a um item (FR-003).

    Reusa integralmente ``update_task``/``complete_task``/``delete_task`` — nenhuma regra de
    negócio nova é criada aqui, só o dispatch da decisão (paridade de canal: a mesma função
    serve os botões do Telegram e o texto livre — research.md R9).

    Args:
        task_id: Id da tarefa (item da fila).
        decision: Uma de ``"next_action"``, ``"waiting"``, ``"someday"``, ``"schedule"``,
            ``"done"``, ``"trash"``.
        context_id: Contexto opcional (só usado com ``decision="next_action"``).
        project_id: Lista de destino opcional (só usado com ``decision="next_action"``) —
            se omitido, a tarefa permanece no Inbox, só com o status GTD definido.
        waiting_note: Anotação de "por quem/o quê" (só usado com ``decision="waiting"``).
        due_date: Data (``YYYY-MM-DD``, obrigatória com ``decision="schedule"``).

    Returns:
        Dicionário de status (mesmo shape de ``update_task``/``complete_task``/``delete_task``).
    """
    if decision not in _INBOX_DECISIONS:
        return {"status": "error", "message": "Decisão inválida (use next_action, waiting, someday, schedule, done ou trash)."}

    if decision == "next_action":
        return update_task(task_id, gtd_status="next_action", context_id=context_id, project_id=project_id)
    if decision == "waiting":
        return update_task(task_id, gtd_status="waiting", waiting_note=waiting_note)
    if decision == "someday":
        return update_task(task_id, gtd_status="someday")
    if decision == "schedule":
        if not due_date:
            return {"status": "error", "message": "Informe a data para agendar (decision='schedule')."}
        return update_task(task_id, due_date=due_date)
    if decision == "done":
        return complete_task(task_id)
    # decision == "trash"
    return delete_task(task_id)


# ─────────────────────────────────────────────────────────────────────────────
# Criação
# ─────────────────────────────────────────────────────────────────────────────
def _check_reminder_lead(value) -> str | None:
    """Valida ``reminder_lead_min`` (``None`` = padrão; ``-1`` = sem aviso; até 7 dias). Devolve a mensagem de erro."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not -1 <= value <= 10080:
        return "A antecedência do aviso deve ser um número de minutos entre 0 e 10080 (ou -1 para não avisar)."
    return None


def _check_reminder_leads(values) -> str | None:
    if values is None:
        return None
    if not isinstance(values, list) or any(
        not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= 10080 for v in values
    ):
        return "Cada lembrete deve estar entre 0 e 10080 minutos antes do horário."
    if len(set(values)) != len(values):
        return "Escolha horários diferentes para os lembretes."
    return None


_VALID_EFFORTS = (1, 2, 3)
_VALID_EXECUTORS = ("me", "ai", "ai_me")


def _check_effort_executor(effort, executor) -> Optional[str]:
    """Validar o esforço (1–3 ou vazio) e quem faz (me/ai/ai_me); devolve a mensagem de erro ou ``None``.

    Example:
        >>> _check_effort_executor(2, "ai")
        >>> _check_effort_executor(5, "me")
        'Esforço inválido (use 1 rápida, 2 média ou 3 alta energia).'
    """
    if effort is not None and effort not in _VALID_EFFORTS:
        return "Esforço inválido (use 1 rápida, 2 média ou 3 alta energia)."
    if executor not in _VALID_EXECUTORS:
        return "Quem faz inválido (use me, ai ou ai_me)."
    return None


def create_task(
    title: str,
    project_id: Optional[int] = None,
    project_name: Optional[str] = None,
    parent_id: Optional[int] = None,
    priority: int = 0,
    type: str = "task",
    due_date: Optional[str] = None,
    due_time: Optional[str] = None,
    description: Optional[str] = None,
    recurrence: Optional[dict] = None,
    column_id: Optional[int] = None,
    tags: Optional[list] = None,
    person_ids: Optional[list] = None,
    allow_empty_title: bool = False,
    reminder_lead_min: Optional[int] = None,
    deadline: Optional[str] = None,
    effort: Optional[int] = None,
    executor: str = "me",
    deadline_time: Optional[str] = None,
    reminder_leads_min: Optional[list[int]] = None,
    privada: bool = False,
) -> dict:
    """Cria uma tarefa (ou subtarefa) e a posiciona no fim da sua lista/escopo.

    Também é a forma de **agendar um compromisso/evento/reunião com horário**: use
    ``type="event"`` + ``due_date``/``due_time``. Se o compromisso tem início E fim (ex.:
    "reunião das 14h às 16h"), crie aqui e em seguida chame ``set_time_block`` com o
    intervalo. **Esta é a forma correta de agendar — não use as tools de escrita do
    Google Calendar (`create_event`), que são só para o calendário principal sob pedido
    explícito.** Compromissos criados aqui já aparecem no Google Calendar automaticamente.

    Resolução da lista: ``project_id`` tem prioridade; senão tenta ``project_name``
    (usado pelo agente); se nada resolver, cai no **Inbox** (captura órfã).

    Resolução da coluna (Kanban): se ``column_id`` for passado, a tarefa nasce nessa coluna
    (validada contra a lista). Se não for passado mas a lista **tiver board** (≥1 coluna), a
    tarefa cai na **primeira coluna** — assim ela aparece no Kanban e a view Lista e o Kanban
    nunca divergem. Listas sem board continuam com a tarefa sem coluna (Kanban é opcional).

    Args:
        title: Título da tarefa. Normalmente não-vazio; mas o webapp pode criar uma linha
            placeholder vazia para edição inline — nesses casos passa ``allow_empty_title=True``.
        project_id: Id da lista (webapp envia isto).
        project_name: Nome da lista (agente envia isto; resolvido por prefixo).
        parent_id: Se informado, cria subtarefa (N níveis) sob essa tarefa-pai.
        priority: 0..3 (nenhuma/baixa/média/alta).
        type: ``task`` (a fazer) | ``event`` (compromisso/reunião/evento com horário —
            use quando o pedido tiver hora marcada) | ``birthday`` (NÃO cria tarefa: registra o
            aniversário na pessoa da Komi — ver ``agents.kaguya.birthdays``; spec 077).
        due_date: "YYYY-MM-DD" (opcional).
        due_time: "HH:MM" (exige ``due_date``).
        description: Notas (opcional).
        recurrence: ``{"rrule": str, "mode": "fixed"|"after_completion"}`` (opcional). Exige
            ``due_date`` (a âncora).
        column_id: Coluna de Kanban onde criar a tarefa (opcional). Ignorado em subtarefas. Se
            omitido e a lista tiver board, usa a primeira coluna automaticamente.
        tags: Lista de nomes de tag a vincular (opcional). Tags inexistentes são criadas
            na hora; o nome é único ignorando caixa (``Mercado`` == ``mercado``).
        person_ids: Lista de UUIDs de pessoas a vincular à tarefa (spec 014 / FR-009). Opcional.
        allow_empty_title: Se ``True``, permite criar a tarefa com título vazio (string vazia
            ``""``). Usado exclusivamente pelo router do webapp para criação inline na árvore
            de tarefas — o agente Telegram nunca passa ``True`` e continua recebendo erro
            amigável se tentar criar uma tarefa sem título.
        reminder_leads_min: Antecedências distintas em minutos (0 a 10080). Lista vazia desativa os avisos.
        reminder_lead_min: Quantos minutos ANTES do horário o app avisa por push (``due_time`` ou
            bloco de tempo). Omitido = padrão de 10 min; ``0`` = na hora; ``-1`` = não avisar. Tarefa
            só com data não tem aviso próprio (entra no resumo das 07:30).
        privada: Dado de saúde: a tarefa nunca é espelhada no Google Agenda.

    Returns:
        ``{"status": "ok", "id": <int>, "project_id": <int>}`` ou erro em português.
    """
    # Normaliza o título: aceita None ou ausente do body — trata como string vazia.
    # Isso evita AttributeError em title.strip() quando o webapp omite o campo.
    title = title or ""

    # ── Validações de entrada (mensagens amigáveis antes dos CHECKs do banco) ──
    # Título vazio é bloqueado para o agente Telegram (allow_empty_title=False por padrão).
    # O webapp passa allow_empty_title=True para criar linhas-placeholder da edição inline.
    if not allow_empty_title and not title.strip():
        return {"status": "error", "message": "O título não pode ser vazio."}
    if priority not in _VALID_PRIORITIES:
        return {"status": "error", "message": "Prioridade inválida (use 0, 1, 2 ou 3)."}
    if type not in _VALID_TYPES:
        return {"status": "error", "message": "Tipo inválido (use task, event ou birthday)."}
    if deadline and due_date and str(deadline) < str(due_date):
        return {"status": "error", "message": "O prazo não pode ser antes da data."}
    if (erro := _check_effort_executor(effort, executor)) is not None:
        return {"status": "error", "message": erro}
    if deadline_time and not deadline:
        return {"status": "error", "message": "A hora do prazo exige a data fim."}
    if due_time and not due_date:
        return {"status": "error", "message": "Hora de vencimento exige uma data."}
    if (erro := _check_reminder_leads(reminder_leads_min)) is not None:
        return {"status": "error", "message": erro}
    if reminder_leads_min is not None:
        reminder_lead_min = reminder_leads_min[0] if reminder_leads_min else -1
    if (erro := _check_reminder_lead(reminder_lead_min)) is not None:
        return {"status": "error", "message": erro}

    # Aniversário NÃO é tarefa (spec 077): vira o campo da pessoa na Komi, que o põe sozinha no
    # calendário com lembrete. Nada é criado no banco da Kaguya.
    if type == "birthday":
        from agents.kaguya.birthdays import register_birthday  # noqa: PLC0415
        return register_birthday(title, due_date, person_ids)

    # ── Recorrência: resolve a intenção e valida ANTES de escrever (get_conn commita no return) ──
    rec = recurrence
    if rec is not None:
        if parent_id is not None:
            return {"status": "error", "message": "Subtarefas não podem ser recorrentes."}
        err = _validate_recurrence(rec.get("rrule", ""), rec.get("mode", "fixed"), due_date)
        if err:
            return {"status": "error", "message": err}

    fallback_warning = None   # preenchido quando o nome da lista não casa e a tarefa cai no Inbox
    with get_conn() as conn:
        with conn.cursor() as cur:
            # ── Subtarefa: valida o pai (existe, vivo, profundidade ≤ 12, não concluído) ──
            if parent_id is not None:
                cur.execute(
                    "SELECT project_id, parent_id, completed_at, deleted_at FROM tasks WHERE id = %s",
                    (parent_id,),
                )
                parent = cur.fetchone()
                if not parent or parent[3] is not None:  # inexistente ou na lixeira
                    return {"status": "error", "message": "Tarefa-pai não encontrada."}
                if parent[2] is not None:  # pai concluído
                    return {"status": "error", "message": "A tarefa-pai está concluída — reabra-a antes de adicionar subtarefas."}
                # Verifica o limite de profundidade (12 níveis) subindo a árvore via CTE.
                cur.execute(
                    """
                    WITH RECURSIVE ancestors AS (
                        SELECT id, parent_id, 1 AS depth
                        FROM tasks WHERE id = %s
                        UNION ALL
                        SELECT t.id, t.parent_id, a.depth + 1
                        FROM tasks t JOIN ancestors a ON t.id = a.parent_id
                        WHERE a.depth < 14
                    )
                    SELECT COALESCE(MAX(depth), 0) FROM ancestors
                    """,
                    (parent_id,),
                )
                depth_of_parent = cur.fetchone()[0]
                if depth_of_parent >= 12:
                    return {"status": "error", "message": "Profundidade máxima de 12 níveis atingida."}
                # Subtarefa herda a lista do pai e nasce sem coluna.
                resolved_project = parent[0]
                resolved_column = None
                scope_filter = "parent_id = %s"
                scope_val = parent_id
            else:
                # ── Tarefa-pai: resolve a lista (id > nome > Inbox) ──
                if project_id is not None:
                    cur.execute("SELECT id FROM task_projects WHERE id = %s AND archived_at IS NULL", (project_id,))
                    if not cur.fetchone():
                        return {"status": "error", "message": "Lista não encontrada."}
                    resolved_project = project_id
                elif project_name:
                    resolved_project = resolve_project_id_by_name(project_name)
                    if not resolved_project:
                        # Nome sem correspondência: cai no Inbox, mas AVISA — antes era silencioso e
                        # uma tarefa de trabalho podia aterrissar na lista pessoal sem ninguém notar.
                        resolved_project = _get_inbox_id(cur)
                        fallback_warning = f"Lista '{project_name}' não encontrada — a tarefa foi para o Inbox."
                else:
                    resolved_project = _get_inbox_id(cur)
                # ── Coluna do Kanban (só para tarefa-pai) ──
                if column_id is not None:
                    # Coluna explícita: precisa existir E pertencer à lista resolvida.
                    cur.execute(
                        "SELECT 1 FROM task_columns WHERE id = %s AND project_id = %s",
                        (column_id, resolved_project),
                    )
                    if not cur.fetchone():
                        return {"status": "error", "message": "Coluna não encontrada nesta lista."}
                    resolved_column = column_id
                else:
                    # Sem coluna explícita: se a lista tiver board, entra na 1ª coluna (aparece no
                    # Kanban e mantém Lista⇄Kanban em sincronia); sem board, fica sem coluna.
                    resolved_column = _first_column_id(cur, resolved_project)
                scope_filter = "project_id = %s AND parent_id IS NULL"
                scope_val = resolved_project

            # ── Posição: fim do escopo (irmãos da mesma lista/pai) ──
            cur.execute(
                f"SELECT COALESCE(MAX(position), 0) + %s FROM tasks WHERE {scope_filter}",
                (_POSITION_STEP, scope_val),
            )
            position = cur.fetchone()[0]

            # ── Insere ──
            cur.execute(
                """
                INSERT INTO tasks
                    (project_id, column_id, parent_id, title, description, type, priority,
                     due_date, due_time, position, reminder_lead_min, deadline,
                     effort, executor, deadline_time, reminder_leads_min)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    resolved_project, resolved_column, parent_id, title.strip(),
                    description, type, priority, due_date, due_time, position, reminder_lead_min, deadline,
                    effort, executor, deadline_time or None, reminder_leads_min,
                ),
            )
            new_id = cur.fetchone()[0]
            _log_activity(cur, new_id, "created", to_value=resolved_project)
            if privada:
                # Antes do commit: o espelho do Google só enxerga a tarefa já marcada.
                cur.execute("UPDATE tasks SET privada = TRUE WHERE id = %s", (new_id,))
            elif parent_id is not None:
                _herdar_privacidade(cur, new_id, parent_id)      # continua privada mesmo se sair de baixo da mãe

            # Recorrência: a tarefa já existe e a regra foi validada acima → anexa na mesma transação.
            if rec is not None:
                _set_recurrence_on_cursor(cur, new_id, rec["rrule"], rec.get("mode", "fixed"))

            # Tags: grava o conjunto de etiquetas na MESMA transação (criando as que faltarem).
            if tags is not None:
                _set_task_tags(cur, new_id, tags)

            # Vínculos de pessoas — mesma transação (spec 014 / FR-009). Import lazy para
            # evitar ciclo agents.kaguya → agents.komi → agents.kaguya.
            if person_ids:
                from agents.komi.integration import link_people  # noqa: PLC0415
                link_people(cur, "task", new_id, person_ids)

    result = {"status": "ok", "id": new_id, "project_id": resolved_project, "message": f"Tarefa '{title.strip()}' criada."}
    if fallback_warning:
        result["warning"] = fallback_warning
    # Espelha no Google Calendar fora da transação (best-effort; nunca bloqueia o CRUD)
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(new_id)
    except Exception:
        pass
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Edição / mover
# ─────────────────────────────────────────────────────────────────────────────
def block_to_day_sql(hour: str = "(start_at AT TIME ZONE 'America/Sao_Paulo')::time") -> str:
    """Montar o trecho de UPDATE que leva o bloco de horário para o dia ``%(day)s``

    É a regra única de "mudou a data, o horário reservado vai junto" (spec 109): listas, calendário, Eisenhower,
    adiar e bots usam este mesmo trecho. A hora (de São Paulo) e a duração ficam iguais.
    Tarefa sem bloco continua sem bloco. Com ``day`` vazio (tarefa sem data), o bloco também sai.

    Args:
        hour: Expressão SQL da hora de início no dia novo. O padrão é a hora que o bloco já tem.

    Returns:
        ``"start_at = ..., end_at = ..."``, para usar num ``UPDATE tasks SET`` que receba o parâmetro ``day``.
    """
    # Início novo = dia novo + hora. No SQL, qualquer conta com dia vazio dá vazio: é assim que "sem data" tira o bloco.
    start = f"((%(day)s::date + {hour}) AT TIME ZONE 'America/Sao_Paulo')"
    # O UPDATE lê sempre os valores antigos: `end_at - start_at` é a duração de antes da mudança.
    return (f"start_at = CASE WHEN start_at IS NOT NULL THEN {start} END, "
            f"end_at = CASE WHEN start_at IS NOT NULL THEN {start} + (end_at - start_at) END")


def update_task(
    task_id: int,
    title: Optional[str] = None,
    description: Optional[str] = _UNSET,
    priority: Optional[int] = None,
    type: Optional[str] = None,
    due_date: Optional[str] = _UNSET,
    due_time: Optional[str] = _UNSET,
    project_id: Optional[int] = None,
    column_id: Optional[int] = _UNSET,
    recurrence: Optional[dict] = None,
    clear_recurrence: bool = False,
    tags: Optional[list] = None,
    duration_min: Optional[int] = _UNSET,
    person_ids: Optional[list] = None,
    gtd_status: Optional[str] = _UNSET,
    waiting_note: Optional[str] = _UNSET,
    context_id: Optional[int] = _UNSET,
    start_date: Optional[str] = _UNSET,
    follow_up_date: Optional[str] = _UNSET,
    waiting_person_id: Optional[str] = _UNSET,
    reminder_lead_min: Optional[int] = _UNSET,
    deadline: Optional[str] = _UNSET,
    effort: Optional[int] = _UNSET,
    executor: str = _UNSET,
    deadline_time: Optional[str] = _UNSET,
    reminder_leads_min: Optional[list[int]] = _UNSET,
) -> dict:
    """Edita campos de uma tarefa; mover de lista aplica a regra da coluna do destino.

    Ao trocar ``project_id``, a tarefa entra na primeira coluna do board destino (ou
    fica sem coluna se o destino não tiver board) — a menos que ``column_id`` seja
    passado explicitamente.

    Args:
        task_id: Id da tarefa.
        title/priority/type/project_id:
            Campos a atualizar (todos opcionais; PATCH parcial).
        column_id: Coluna do Kanban. Omitido (``_UNSET``) = não mexe (ao trocar de lista, vai
            para a primeira coluna do destino); ``None`` = tira do board (sem coluna); int = move.
        description: Notas. Omitido (``_UNSET``) = não mexe; ``None`` = limpa
            (grava NULL); string = grava — mesma semântica de ``due_date``.
        due_date: Data de vencimento (``YYYY-MM-DD``). Omitido = não mexe;
            ``None`` = limpa a data (grava NULL — e arrasta due_time e o bloco de horário junto);
            string = grava a data. Se a data mudou, o bloco de horário vai para o dia novo, com a mesma
            hora e duração (ou na hora de ``due_time``, se ela veio junto).
        due_time: Hora de vencimento (``HH:MM``). Omitido = não mexe;
            ``None`` = limpa só a hora; string = grava a hora (exige data já existente
            ou due_date enviado junto). Ignorado se due_date=None (hora cai junto).
        recurrence: ``{"rrule", "mode"}`` para anexar/editar a regra (mantém a âncora — edge 8).
        clear_recurrence: Se True, remove a regra (tarefa volta a ser simples).
        tags: Se informado (lista de nomes), substitui o conjunto de tags da tarefa
            (lista vazia = remover todas). ``None`` = não mexe nas tags.
        duration_min: Estimativa de duração em minutos (insumo da CapacityBar do Meu Dia).
            Omitido = não mexe; ``None`` = limpa a estimativa; int = grava.
        person_ids: Se informado (lista de UUIDs), **substitui** o conjunto de responsáveis
            (fatia 025). Lista vazia = remover todos. ``None`` = não mexe.
        gtd_status: Status GTD real (spec 034). Omitido (``_UNSET``) = não mexe; ``None`` =
            limpa (volta a "não classificada"); ``"next_action"``/``"waiting"``/``"someday"``
            = grava. Entrar em ``"waiting"`` grava ``waiting_since = now()``; sair de
            ``"waiting"`` limpa ``waiting_since`` (mantém ``waiting_note``).
        waiting_note: Anotação de "por quem/o quê" espera. Omitido = não mexe; ``None`` =
            limpa; string = grava. Só tem efeito visível quando ``gtd_status = "waiting"``.
        context_id: Contexto de execução (spec 034). Omitido = não mexe; ``None`` =
            desassocia; int = associa (no máximo um contexto por tarefa).
        start_date: Data de início / "adiar até" (``YYYY-MM-DD``, spec 075): a tarefa some das visões
            até esse dia. Omitido = não mexe; ``None`` = limpa; não pode passar do vencimento.
        deadline: Prazo final / data fim (``YYYY-MM-DD``): até quando a tarefa precisa estar pronta.
            ``due_date`` continua sendo quando pretendo fazer. Omitido = não mexe; ``None`` = limpa;
            não pode ser antes de ``due_date``. Sem prazo, a tarefa estoura pela ``due_date``.
        follow_up_date: Quando cobrar uma tarefa "aguardando" (``YYYY-MM-DD``): no dia ela cai no
            Meu Dia. Omitido = não mexe; ``None`` = limpa.
        waiting_person_id: Pessoa (id da Komi) de quem se espera. Omitido = não mexe; ``None`` = limpa.
        reminder_leads_min: Antecedências distintas em minutos (0 a 10080). Lista vazia desativa os avisos.
        reminder_lead_min: Minutos ANTES do horário em que o app avisa por push. Omitido = não mexe;
            ``None`` = volta ao padrão (10 min); ``0`` = na hora; ``-1`` = não avisar.
        effort: Esforço do GTD (spec 088): 1 rápida, 2 média, 3 alta energia. Omitido = não mexe;
            ``None`` = volta a "ainda não sei".
        executor: Quem faz: ``me`` (padrão), ``ai`` (a IA faz e eu aprovo) ou ``ai_me`` (a IA prepara e eu decido).
        deadline_time: Hora informativa da data fim (``HH:MM``). Não dispara alarme nem muda o "atrasada".
            Omitido = não mexe; ``None`` = limpa.

    Returns:
        Dicionário de status.
    """
    if effort is not _UNSET or executor is not _UNSET:
        # Valida só o que veio: o que ficou _UNSET não entra na checagem.
        if (erro := _check_effort_executor(None if effort is _UNSET else effort,
                                           "me" if executor is _UNSET else executor)) is not None:
            return {"status": "error", "message": erro}
    if reminder_leads_min is not _UNSET:
        if (erro := _check_reminder_leads(reminder_leads_min)) is not None:
            return {"status": "error", "message": erro}
        reminder_lead_min = None if reminder_leads_min is None else (
            reminder_leads_min[0] if reminder_leads_min else -1
        )
    if reminder_lead_min is not _UNSET and (erro := _check_reminder_lead(reminder_lead_min)) is not None:
        return {"status": "error", "message": erro}
    # Validações dos campos enumerados.
    if priority is not None and priority not in _VALID_PRIORITIES:
        return {"status": "error", "message": "Prioridade inválida (use 0, 1, 2 ou 3)."}
    if type is not None and type not in _VALID_TYPES:
        return {"status": "error", "message": "Tipo inválido (use task ou event)."}
    if type == "birthday":
        return {"status": "error", "message": "Aniversário não é tarefa: ele fica na Komi (campo da pessoa) e já aparece no calendário com lembrete."}
    if gtd_status is not _UNSET and gtd_status is not None and gtd_status not in _VALID_GTD_STATUSES:
        return {"status": "error", "message": "Status GTD inválido (use next_action, waiting ou someday)."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT due_date, project_id, gtd_status, completed_at, deadline, column_id "
                "FROM tasks WHERE id = %s AND deleted_at IS NULL",
                (task_id,),
            )
            existing = cur.fetchone()
            if not existing:
                return {"status": "error", "message": "Tarefa não encontrada."}
            current_project_id = existing[1]   # lista atual — base para detectar troca real de lista
            current_gtd_status = existing[2]   # status GTD atual — base das regras de transição (spec 034)
            was_completed = existing[3] is not None
            completed_via_column = False   # True quando soltar na coluna done concluiu a tarefa
            reopened_via_column = False    # True quando tirar da coluna done reabriu a tarefa

            sets, params = [], {"id": task_id}
            if title is not None:
                if not title.strip():
                    return {"status": "error", "message": "O título não pode ser vazio."}
                sets.append("title = %(title)s")
                params["title"] = title.strip()
            # description: _UNSET = não mexe · None = limpa (grava NULL) · string = grava.
            if description is not _UNSET:
                sets.append("description = %(description)s")
                params["description"] = description   # None → SQL NULL; string → grava
            if priority is not None:
                sets.append("priority = %(priority)s")
                params["priority"] = priority
            if type is not None:
                sets.append("type = %(type)s")
                params["type"] = type
            # due_date: _UNSET = não mexe · None = limpa (grava NULL) · string = grava.
            if due_date is not _UNSET:
                sets.append("due_date = %(due_date)s")
                params["due_date"] = due_date   # None → SQL NULL; string → grava a data

            # Hora sem data é inválida. Se a data foi explicitamente apagada (due_date=None),
            # a hora cai junto automaticamente — evita hora órfã e erro de validação.
            if due_date is None:
                # Cascatear: a data foi limpa, então a hora também some.
                sets.append("due_time = %(due_time)s")
                params["due_time"] = None
            elif due_time is not _UNSET:
                # due_time: _UNSET = não mexe · None = limpa só a hora · string = grava.
                if due_time is not None:
                    # Setar uma hora exige uma data: a nova (se enviada) ou a já existente.
                    effective_date = due_date if due_date is not _UNSET else existing[0]
                    if not effective_date:
                        return {"status": "error", "message": "Hora de vencimento exige uma data."}
                sets.append("due_time = %(due_time)s")
                params["due_time"] = due_time   # None → limpa só a hora; string → grava

            # A data mudou: o horário reservado vai junto, senão a tarefa continuaria no dia antigo do calendário.
            # Reenviar a mesma data não mexe em nada (o Meu Dia pode reservar um horário em outro dia).
            if due_date is not _UNSET and str(due_date) != str(existing[0]):
                params["day"] = due_date
                # Data e hora novas no mesmo pedido: o bloco começa na hora nova.
                sets.append(block_to_day_sql("%(due_time)s::time") if params.get("due_time") else block_to_day_sql())

            # due_date/due_time mudaram de verdade → rearma o alarme do lembrete pontual
            # (kaguya_due_reminders, scheduler/): reagendar deve poder notificar de novo.
            if due_date is not _UNSET or due_time is not _UNSET:
                sets.append("due_reminder_sent_at = NULL")

            # Mover de lista: só aplica a regra da coluna quando o project_id MUDA de verdade.
            # (Antes, qualquer PATCH com project_id — mesmo igual ao atual, como o TaskModal
            # sempre envia — resetava a coluna para a primeira; por isso editar a prioridade
            # jogava o card de volta pra 1ª coluna.)
            if project_id is not None and project_id != current_project_id:
                cur.execute("SELECT 1 FROM task_projects WHERE id = %s AND archived_at IS NULL", (project_id,))
                if not cur.fetchone():
                    return {"status": "error", "message": "Lista de destino não encontrada."}
                sets.append("project_id = %(project_id)s")
                params["project_id"] = project_id
                if column_id is _UNSET:
                    params["column_id"] = _first_column_id(cur, project_id)
                    sets.append("column_id = %(column_id)s")
            if column_id is None:
                # Explícito: tirar do board (a tarefa continua na lista, sem coluna).
                sets.append("column_id = NULL")
            elif column_id is not _UNSET:
                # Valida que a coluna pertence à lista efetiva da tarefa (após eventual troca
                # de lista feita acima). Sem essa checagem, um column_id de outra lista seria
                # gravado e o card ficaria invisível no board desta lista.
                # Nota: create_task já faz essa validação em ~linha 647; aqui espelhamos.
                effective_project = params.get("project_id", current_project_id)
                cur.execute(
                    "SELECT is_done_column FROM task_columns WHERE id = %s AND project_id = %s",
                    (column_id, effective_project),
                )
                col_row = cur.fetchone()
                if not col_row:
                    return {"status": "error", "message": "Coluna não pertence à lista da tarefa."}
                # Coluna "Concluído" ≡ tarefa concluída (a regra vale no backend, não só no drop do
                # front): soltar na done conclui (com recorrência e cascata, como o botão concluir);
                # tirar de uma tarefa concluída para outra coluna a reabre.
                if col_row[0] and not was_completed:
                    done = _complete_task_on_cursor(cur, task_id, cascade=True)
                    if done["status"] == "error":
                        return done
                    # _complete_task_on_cursor já levou o card para a coluna done.
                    completed_via_column = True
                else:
                    sets.append("column_id = %(column_id)s")
                    params["column_id"] = column_id
                    if was_completed and not col_row[0]:
                        sets.append("completed_at = NULL"); sets.append("skipped = FALSE")
                        reopened_via_column = True

            # Antecedência do aviso por push: _UNSET = não mexe · None = padrão · valor = grava.
            if reminder_lead_min is not _UNSET:
                sets.append("reminder_lead_min = %(reminder_lead_min)s")
                params["reminder_lead_min"] = reminder_lead_min
                # Escritas antigas no campo único substituem a configuração múltipla.
                sets.append("reminder_leads_min = %(reminder_leads_min)s")
                params["reminder_leads_min"] = None if reminder_leads_min is _UNSET else reminder_leads_min

            # Estimativa de duração do Meu Dia (fatia 016).
            if duration_min is not _UNSET:
                if duration_min is not None and duration_min < 0:
                    return {"status": "error", "message": "A estimativa não pode ser negativa."}
                sets.append("duration_min = %(duration_min)s")
                params["duration_min"] = duration_min   # None → limpa a estimativa

            # ── Status GTD real (spec 034) — regras de transição ──
            # gtd_status: _UNSET = não mexe · None = limpa (volta a "não classificada") · valor = grava.
            resulting_gtd_status = gtd_status if gtd_status is not _UNSET else current_gtd_status
            if gtd_status is not _UNSET:
                sets.append("gtd_status = %(gtd_status)s")
                params["gtd_status"] = gtd_status
                # Entrar em "waiting" (de qualquer outro valor) reseta a contagem de espera;
                # sair de "waiting" limpa — mas preserva waiting_note (fica "mudo" até a próxima vez).
                if gtd_status == "waiting" and current_gtd_status != "waiting":
                    sets.append("waiting_since = now()")
                elif current_gtd_status == "waiting" and gtd_status != "waiting":
                    sets.append("waiting_since = NULL")

            # Virou próxima ação e está no Backlog → vai sozinha para To Do (pedido do Gustavo).
            # Só na virada: reenviar o mesmo status não tira do Backlog quem foi devolvido para lá.
            # Coluna escolhida no mesmo pedido vence, e é assim que o Desfazer devolve ao Backlog.
            moved_column = None
            if (gtd_status == "next_action" and current_gtd_status != "next_action"
                    and column_id is _UNSET and not was_completed):
                # Se a lista mudou neste pedido, a coluna que vale é a de chegada na lista nova.
                origin_column = params["column_id"] if "column_id" in params else existing[5]
                todo = _todo_column_for_backlog(cur, origin_column)
                if todo is not None:
                    if "column_id" not in params:
                        sets.append("column_id = %(column_id)s")
                    params["column_id"] = todo["id"]
                    # De onde saiu e para onde foi: a tela usa para avisar e oferecer Desfazer.
                    moved_column = {"from": origin_column, "to": todo["id"], "name": todo["name"]}

            # waiting_note: _UNSET = não mexe · None = limpa · string = grava.
            if waiting_note is not _UNSET:
                sets.append("waiting_note = %(waiting_note)s")
                params["waiting_note"] = waiting_note

            # context_id: _UNSET = não mexe · None = desassocia · int = associa.
            if context_id is not _UNSET:
                sets.append("context_id = %(context_id)s")
                params["context_id"] = context_id

            # ── Adiar / follow-up / aguardando com pessoa (spec 075) ──
            deferred_to = _UNSET
            if start_date is not _UNSET:
                eff_due = due_date if due_date is not _UNSET else existing[0]
                eff_end = deadline if deadline is not _UNSET else existing[4]
                limite = eff_end or eff_due  # adiar até depois da data planejada, mas antes do prazo, vale
                if start_date is not None and limite is not None and str(start_date) > str(limite):
                    return {"status": "error", "message": "O adiamento não pode passar do prazo (ou da data, se não há prazo)."}
                sets.append("start_date = %(start_date)s")
                params["start_date"] = start_date
                deferred_to = start_date
            if deadline is not _UNSET or due_date is not _UNSET:
                eff_due2 = due_date if due_date is not _UNSET else existing[0]
                eff_end2 = deadline if deadline is not _UNSET else existing[4]
                if eff_due2 is not None and eff_end2 is not None and str(eff_end2) < str(eff_due2):
                    return {"status": "error", "message": "O prazo não pode ser antes da data."}
            if deadline is not _UNSET:
                sets.append("deadline = %(deadline)s")
                params["deadline"] = deadline
                # Sem data fim, a hora do prazo cai junto (não existe hora sem data).
                if deadline is None and deadline_time is _UNSET:
                    sets.append("deadline_time = NULL")
            if deadline_time is not _UNSET:
                eff_end3 = deadline if deadline is not _UNSET else existing[4]
                if deadline_time is not None and eff_end3 is None:
                    return {"status": "error", "message": "A hora do prazo exige a data fim."}
                sets.append("deadline_time = %(deadline_time)s")
                params["deadline_time"] = deadline_time
            # Esforço e quem faz (spec 088): _UNSET = não mexe · None (só no esforço) = "ainda não sei".
            if effort is not _UNSET:
                sets.append("effort = %(effort)s")
                params["effort"] = effort
            if executor is not _UNSET:
                sets.append("executor = %(executor)s")
                params["executor"] = executor
            if follow_up_date is not _UNSET:
                sets.append("follow_up_date = %(follow_up_date)s")
                params["follow_up_date"] = follow_up_date
            if waiting_person_id is not _UNSET:
                sets.append("waiting_person_id = %(waiting_person_id)s")
                params["waiting_person_id"] = waiting_person_id

            # FR-012: agendar (devolver uma due_date real) limpa "algum dia" — os dois estados
            # são contraditórios pela própria definição do GTD ("algum dia" = ainda sem data).
            # Recalcula a data final (a nova, se enviada; senão a que já existia) e força
            # gtd_status=NULL se o resultado ainda seria "someday".
            final_due_date = due_date if due_date is not _UNSET else existing[0]
            if final_due_date is not None and resulting_gtd_status == "someday":
                if "gtd_status = %(gtd_status)s" not in sets:
                    sets.append("gtd_status = %(gtd_status)s")
                params["gtd_status"] = None
                # someday nunca seta waiting_since — nada a limpar aqui.

            # Há algo a fazer? campos OU recorrência OU tags OU responsáveis (fatia 025).
            if (not sets and recurrence is None and not clear_recurrence and not completed_via_column
                    and tags is None and person_ids is None):
                return {"status": "error", "message": "Nada para atualizar."}

            # Aplica as mudanças de campo (se houver) antes de mexer na recorrência.
            if sets:
                sets.append("updated_at = now()")
                cur.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id = %(id)s", params)
                # Histórico (base do logbook e das estatísticas de planejamento).
                if due_date is not _UNSET and str(due_date) != str(existing[0]):
                    _log_activity(cur, task_id, "rescheduled", from_value=existing[0], to_value=due_date)
                if deferred_to is not _UNSET:
                    _log_activity(cur, task_id, "deferred", to_value=deferred_to)
                if "project_id" in params:
                    _log_activity(cur, task_id, "moved", from_value=current_project_id, to_value=params["project_id"])
                if reopened_via_column and existing[3] is not None:
                    from agents.kaguya.tools_experiments import _undo_checkin_on_cursor  # noqa: PLC0415
                    _undo_checkin_on_cursor(cur, task_id)

            # Tags: aplica o conjunto exato de etiquetas (lista vazia = remover todas).
            if tags is not None:
                _set_task_tags(cur, task_id, tags)

            # Responsáveis (Komi) — semântica de substituição: o conjunto final é exatamente o enviado
            # (quem continua é preservado; quem saiu é desvinculado). Import lazy contra ciclo de módulos.
            if person_ids is not None:
                from agents.komi.integration import sync_people  # noqa: PLC0415
                sync_people(cur, "task", task_id, person_ids)

            # ── Recorrência: limpar, definir, ou garantir a anual ao virar aniversário ──
            rec_result = None
            if clear_recurrence:
                cur.execute("DELETE FROM task_recurrences WHERE task_id = %s", (task_id,))
            elif recurrence is not None:
                rec_result = _set_recurrence_on_cursor(
                    cur, task_id, recurrence.get("rrule", ""), recurrence.get("mode", "fixed")
                )
            # Regra inválida → desfaz tudo (a edição de campos também) para não persistir pela metade.
            if rec_result is not None and rec_result["status"] == "error":
                conn.rollback()
                return rec_result
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    if moved_column is not None:
        return {"status": "ok", "message": f"Tarefa atualizada e movida para {moved_column['name']}.",
                "moved_column": moved_column}
    return {"status": "ok", "message": "Tarefa atualizada."}


# ─────────────────────────────────────────────────────────────────────────────
# Concluir / reabrir
# ─────────────────────────────────────────────────────────────────────────────
# Descendentes vivos de uma tarefa (todos os níveis); o único parâmetro %s é o id da raiz. A raiz
# NÃO entra em ``d``. Usado pela cascata de concluir/excluir/restaurar.
_DESCENDANTS_CTE = (
    "WITH RECURSIVE d AS ("
    "  SELECT id FROM tasks WHERE parent_id = %s AND deleted_at IS NULL"
    "  UNION ALL"
    "  SELECT t.id FROM tasks t JOIN d ON t.parent_id = d.id WHERE t.deleted_at IS NULL"
    ") "
)


def _complete_task_on_cursor(
    cur, task_id: int, cascade: bool = False, end_series: bool = False, completed_at: Optional[datetime] = None,
) -> dict:
    """Completa uma tarefa usando um cursor já aberto (sem abrir transação própria).

    Extraído para que ``complete_payment_task`` (tarefa + despesa) possa completar a
    tarefa **na mesma transação** do lançamento financeiro (atomicidade — FR-014). Se a tarefa
    for recorrente ativa, a próxima ocorrência é gerada aqui mesmo (modelo "completar-e-gerar")
    — então pagamentos recorrentes também regeneram atomicamente.

    Args:
        cur: Cursor psycopg2 ativo.
        task_id: Id da tarefa a completar.
        cascade: Se True, completa as subtarefas abertas junto.
        end_series: Se True (numa recorrente), encerra a série — conclui sem gerar a próxima e
            desativa a regra (preserva o histórico).
        completed_at: Instante em que a pessoa concluiu, quando o aviso chega atrasado (widget sem
            internet). ``None`` = agora.

    Returns:
        ``{"status": "ok", "generated_task_id"?: int, "next_due_date"?: str}`` ou
        ``{"status": "error", "needs_cascade": True, ...}`` quando há subtarefas abertas e
        ``cascade`` é False.
    """
    cur.execute(
        "SELECT parent_id, completed_at, deleted_at FROM tasks WHERE id = %s", (task_id,)
    )
    row = cur.fetchone()
    if not row or row[2] is not None:
        return {"status": "error", "message": "Tarefa não encontrada."}

    # Se for tarefa-pai, verifica subtarefas abertas (em QUALQUER nível — a árvore vai até 12)
    # antes de concluir.
    if row[0] is None:
        cur.execute(
            _DESCENDANTS_CTE + "SELECT COUNT(*) FROM tasks WHERE id IN (SELECT id FROM d) AND completed_at IS NULL",
            (task_id,),
        )
        open_subs = cur.fetchone()[0]
        if open_subs > 0 and not cascade:
            # O canal deve confirmar com o usuário e repetir com cascade=True.
            return {
                "status": "error",
                "needs_cascade": True,
                "open_subtasks": open_subs,
                "message": f"Esta tarefa tem {open_subs} subtarefa(s) aberta(s). Concluir todas?",
            }
        if open_subs > 0 and cascade:
            _safe_exec(
                cur,
                _DESCENDANTS_CTE + "INSERT INTO task_activity (task_id, kind) "
                "SELECT id, 'completed' FROM tasks WHERE id IN (SELECT id FROM d) AND completed_at IS NULL",
                (task_id,),
            )
            cur.execute(
                _DESCENDANTS_CTE + "UPDATE tasks SET completed_at = COALESCE(%s, now()), updated_at = now() "
                "WHERE id IN (SELECT id FROM d) AND completed_at IS NULL",
                (task_id, completed_at),
            )

    # Completa a própria tarefa — e, em lista com board, leva o card para a coluna "Concluído".
    # Concluir de verdade nunca é "não fiz": limpa o skipped (ocorrência de experimento corrigida).
    cur.execute(
        "UPDATE tasks SET completed_at = COALESCE(%s, now()), skipped = FALSE, updated_at = now() WHERE id = %s",
        (completed_at, task_id),
    )
    cur.execute(
        "UPDATE tasks t SET column_id = c.id FROM task_columns c "
        "WHERE t.id = %s AND t.parent_id IS NULL AND c.project_id = t.project_id AND c.is_done_column",
        (task_id,),
    )
    _log_activity(cur, task_id, "completed")

    # Ocorrência da série de um experimento = check-in "fiz" do período do vencimento dela.
    from agents.kaguya.tools_experiments import _checkin_from_occurrence_on_cursor  # noqa: PLC0415
    synced_exps = _checkin_from_occurrence_on_cursor(cur, task_id)

    # ── Recorrência: gerar a próxima ocorrência ou encerrar a série ──
    result = {"status": "ok"}
    if synced_exps:
        result["synced_experiments"] = synced_exps
    cur.execute("SELECT 1 FROM task_recurrences WHERE task_id = %s AND active", (task_id,))
    if cur.fetchone():
        if end_series:
            # "Concluir para sempre": desativa a regra (preserva histórico), não gera a próxima.
            cur.execute("UPDATE task_recurrences SET active = FALSE WHERE task_id = %s", (task_id,))
            result["generated_task_id"] = None
            result["series_ended"] = True
        else:
            # Check-in de experimento: a próxima sai do vencimento DESTA ocorrência (não de hoje),
            # para cada período ter a sua — os que passaram sem conclusão o fechamento marca "não fiz".
            # Conclusão que chegou atrasada: "a cada N dias depois de feita" conta do dia em que foi feita.
            completed_on = completed_at.astimezone(SP_TZ).date() if completed_at else None
            if synced_exps:
                cur.execute("SELECT due_date FROM tasks WHERE id = %s", (task_id,))
                completed_on = cur.fetchone()[0]
            gen = _generate_next_occurrence(cur, task_id, completed_on=completed_on)
            result["generated_task_id"] = gen["generated_task_id"] if gen else None
            if gen:
                result["next_due_date"] = gen["next_due_date"]
    return result


def complete_task(
    task_id: int, cascade: bool = False, end_series: bool = False, completed_at: Optional[datetime] = None,
) -> dict:
    """Completa uma tarefa (e suas subtarefas, se ``cascade``). Recebe também o drop na coluna done.

    Numa tarefa recorrente, concluir gera a próxima ocorrência (``generated_task_id``/
    ``next_due_date`` na resposta); ``end_series=True`` encerra a série em vez de gerar.

    Args:
        task_id: Id da tarefa.
        cascade: Se True, conclui em cascata as subtarefas abertas.
        end_series: Se True (recorrente), encerra a série em vez de gerar a próxima.
        completed_at: Instante (com fuso) em que a pessoa concluiu; ``None`` = agora.

    Returns:
        Dicionário de status; com ``needs_cascade`` quando há subtarefas abertas e
        ``cascade`` é False (o canal pergunta e repete com ``cascade=True``).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            result = _complete_task_on_cursor(cur, task_id, cascade, end_series, completed_at)
            if result["status"] == "error" and not result.get("needs_cascade"):
                # Erro "real" (tarefa inexistente): desfaz para não commitar nada.
                conn.rollback()
            elif result.get("needs_cascade"):
                conn.rollback()  # ainda não concluiu nada — só sinaliza a confirmação
    if result["status"] == "ok":
        result["message"] = "Tarefa concluída."
        try:
            from agents.kaguya import gcal_sync as _gs
            _gs.push_task(task_id)
            if result.get("generated_task_id"):
                _gs.push_task(result["generated_task_id"])   # a próxima ocorrência também vai ao Google
        except Exception:
            pass
    return result


def _new_start(
    due_date, due_time, start_at: Optional[datetime], now: datetime,
    delta: Optional[timedelta], tomorrow: bool,
) -> Optional[datetime]:
    """Novo início de uma tarefa adiada (função pura, sem banco).

    Adiar empurra a partir do que for mais tarde entre o horário da tarefa e "agora": uma tarefa
    que já passou da hora não pode ser "adiada" para o passado. "Amanhã" mantém o mesmo horário,
    no dia seguinte ao de hoje.

    Args:
        due_date: Data de vencimento (``date``) ou ``None``.
        due_time: Hora de vencimento (``time``) ou ``None``.
        start_at: Início do bloco de tempo (com fuso) ou ``None``.
        now: Instante atual (com fuso de São Paulo).
        delta: Quanto empurrar (ignorado quando ``tomorrow``).
        tomorrow: Se True, leva para o mesmo horário de amanhã.

    Returns:
        O novo início (fuso de São Paulo), ou ``None`` se a tarefa não tem horário.
    """
    if start_at is not None:
        atual = start_at.astimezone(now.tzinfo)
    elif due_date is not None and due_time is not None:
        atual = datetime.combine(due_date, due_time.replace(tzinfo=None), tzinfo=now.tzinfo)
    else:
        return None
    if tomorrow:
        return datetime.combine(now.date() + timedelta(days=1), atual.timetz())
    return max(atual, now) + (delta or timedelta(0))


def _reschedule_task(task_id: int, delta: Optional[timedelta], tomorrow: bool) -> dict:
    """Move o horário de uma tarefa (base de ``snooze_task`` e ``postpone_to_tomorrow``).

    Com bloco de tempo (``start_at``), o bloco inteiro anda junto, porque é ele que manda no
    lembrete, e a data acompanha se era o mesmo dia (sem passar do prazo). Sem bloco, muda ``due_date``/``due_time``. A chave de "já avisei" do lembrete
    inclui o horário, então o aviso se rearma sozinho.

    Args:
        task_id: Id da tarefa.
        delta: Quanto empurrar (usado quando ``tomorrow`` é False).
        tomorrow: Se True, leva a tarefa para o mesmo horário do dia seguinte.

    Returns:
        Dicionário de status, com ``start`` (ISO) do novo horário em caso de sucesso.
    """
    agora = _tz_now_sp()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT due_date, due_time, start_at, end_at, completed_at FROM tasks "
                "WHERE id = %s AND deleted_at IS NULL",
                (task_id,),
            )
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Tarefa não encontrada."}
            due_date, due_time, start_at, end_at, completed_at = row
            if completed_at is not None:
                return {"status": "error", "message": "A tarefa já está concluída."}

            novo = _new_start(due_date, due_time, start_at, agora, delta, tomorrow)
            if novo is None:
                return {"status": "error", "message": "Tarefa sem horário."}

            if start_at is not None:
                duracao = (end_at - start_at) if end_at is not None else timedelta(minutes=30)
                # A data só acompanha se estava no dia do bloco. Bloco reservado hoje para algo que vence sexta não muda a sexta.
                cur.execute(
                    "UPDATE tasks SET due_date = CASE WHEN due_date = (start_at AT TIME ZONE 'America/Sao_Paulo')::date "
                    "AND (deadline IS NULL OR deadline >= %(day)s) THEN %(day)s ELSE due_date END, "
                    "start_at = %(start)s, end_at = %(end)s, updated_at = now() WHERE id = %(id)s",
                    {"day": novo.date(), "start": novo, "end": novo + duracao, "id": task_id},
                )
            else:
                cur.execute(
                    "UPDATE tasks SET due_date = %s, due_time = %s, updated_at = now() WHERE id = %s",
                    (novo.date(), novo.timetz().replace(tzinfo=None), task_id),
                )
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    return {"status": "ok", "message": "Tarefa reagendada.", "start": novo.isoformat()}


def snooze_task(task_id: int, minutes: int = 60) -> dict:
    """Adia uma tarefa com horário por alguns minutos (botão "Adiar 1h" do lembrete).

    Args:
        task_id: Id da tarefa.
        minutes: Quanto adiar, em minutos (padrão 60).

    Returns:
        Dicionário de status com o novo horário em ``start``.
    """
    return _reschedule_task(task_id, timedelta(minutes=minutes), tomorrow=False)


def postpone_to_tomorrow(task_id: int) -> dict:
    """Leva uma tarefa com horário para o mesmo horário de amanhã (botão "Amanhã" do lembrete).

    Args:
        task_id: Id da tarefa.

    Returns:
        Dicionário de status com o novo horário em ``start``.
    """
    return _reschedule_task(task_id, None, tomorrow=True)


def reopen_task(task_id: int) -> dict:
    """Reabre uma tarefa concluída (limpa ``completed_at``).

    Bloqueia reabrir uma subtarefa cujo pai está concluído (estado inconsistente):
    sugere reabrir o pai primeiro.

    Args:
        task_id: Id da tarefa a reabrir.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            error = _reopen_on_cursor(cur, task_id)
            if error:
                return {"status": "error", "message": error}
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    return {"status": "ok", "message": "Tarefa reaberta."}


def _reopen_on_cursor(cur, task_id: int) -> Optional[str]:
    """Reabre a tarefa numa transação já aberta.

    Args:
        cur: Cursor da transação de quem chamou.
        task_id: Id da tarefa.

    Returns:
        O motivo da recusa, ou ``None`` quando reabriu.
    """
    cur.execute("SELECT parent_id, deleted_at, completed_at FROM tasks WHERE id = %s", (task_id,))
    row = cur.fetchone()
    if not row or row[1] is not None:
        return "Tarefa não encontrada."
    # Se é subtarefa, o pai precisa estar aberto.
    if row[0] is not None:
        cur.execute("SELECT completed_at FROM tasks WHERE id = %s", (row[0],))
        parent = cur.fetchone()
        if parent and parent[0] is not None:
            return "A tarefa-pai está concluída — reabra-a primeiro."
    cur.execute(
        "UPDATE tasks SET completed_at = NULL, skipped = FALSE, updated_at = now() WHERE id = %s",
        (task_id,),
    )
    # Reabrir tira o card da coluna "Concluído": volta à primeira coluna do board.
    cur.execute(
        "UPDATE tasks t SET column_id = ("
        "  SELECT id FROM task_columns WHERE project_id = t.project_id "
        "  ORDER BY position, id LIMIT 1) "
        "WHERE t.id = %s AND t.column_id IN (SELECT id FROM task_columns WHERE is_done_column)",
        (task_id,),
    )
    _log_activity(cur, task_id, "reopened")
    if row[2] is not None:
        from agents.kaguya.tools_experiments import _undo_checkin_on_cursor  # noqa: PLC0415
        _undo_checkin_on_cursor(cur, task_id)
    return None


def undo_complete(task_id: int, had_rule: bool = False) -> dict:
    """Desfaz uma conclusão recém-feita, inclusive a próxima vez que ela criou.

    ``reopen_task`` só reabre a tarefa: numa tarefa que se repete, ficariam duas abertas. Aqui a repetição volta
    para a vez que foi reaberta e a próxima, que nasceu da conclusão, vai para a lixeira. Se alguém já mexeu na
    próxima, nada muda: apagar levaria embora o que a pessoa escreveu nela.

    Args:
        task_id: Id da tarefa concluída.
        had_rule: Se ela tinha uma repetição ativa antes de concluir. Quando a série acabou nesta conclusão, é o que
            diz que a regra deve voltar a valer.

    Returns:
        ``{"status": "ok"}``, ou erro com ``conflict: True`` quando a próxima vez já foi mexida.
    """
    generated: list[int] = []
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT series_id FROM tasks WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (task_id,))
        row = cur.fetchone()
        if not row:
            return {"status": "error", "message": "Tarefa não encontrada."}
        # A regra ativa mudou de dono na conclusão: quem está com ela agora é a próxima vez.
        cur.execute(
            "SELECT r.id, n.id FROM task_recurrences r JOIN tasks n ON n.id = r.task_id "
            "WHERE r.active AND n.series_id = %s AND n.id > %s FOR UPDATE",
            (row[0], task_id),
        )
        moved = cur.fetchone() if row[0] else None
        if moved:
            cur.execute(_DESCENDANTS_CTE + "SELECT id FROM d", (moved[1],))
            generated = [moved[1], *(r[0] for r in cur.fetchall())]
            # Intocada = aberta, viva e sem nenhuma edição desde que nasceu.
            cur.execute(
                "SELECT COUNT(*) FROM tasks WHERE id = ANY(%s) AND (completed_at IS NOT NULL OR deleted_at IS NOT NULL "
                "OR updated_at <> created_at)", (generated,),
            )
            if cur.fetchone()[0]:
                return {"status": "error", "conflict": True, "message": "A próxima vez desta tarefa já mudou."}
        error = _reopen_on_cursor(cur, task_id)
        if error:
            return {"status": "error", "message": error}
        if moved:
            cur.execute("UPDATE task_recurrences SET task_id = %s WHERE id = %s", (task_id, moved[0]))
            cur.execute("UPDATE tasks SET deleted_at = now(), updated_at = now() WHERE id = ANY(%s)", (generated,))
        elif had_rule:
            cur.execute("UPDATE task_recurrences SET active = TRUE WHERE task_id = %s", (task_id,))
    try:
        from agents.kaguya import gcal_sync as _gs
        for gone in generated:
            _gs.remove_task_event(gone)
        _gs.push_task(task_id)
    except Exception:
        pass  # o Google é só o espelho: a Kaguya já voltou ao estado certo
    return {"status": "ok", "message": "Tarefa reaberta."}


# ─────────────────────────────────────────────────────────────────────────────
# Mover / re-parentear (fatia 025) — DnD 3 zonas + indent/outdent/promote
# ─────────────────────────────────────────────────────────────────────────────
def move_task(
    task_id: int,
    new_parent_id: Optional[int],
    after_id: Optional[int] = None,
    before_id: Optional[int] = None,
) -> dict:
    """Move uma tarefa para um novo pai (re-parentear) e posiciona entre vizinhos.

    Cobre os 3 casos do drag-and-drop de árvore:
    - ``before`` / ``after`` (same parent): muda apenas posição no mesmo escopo
    - ``child`` (novo pai): muda ``parent_id`` + ``project_id`` + calcula nova posição

    Validações:
    - Anti-ciclo: ``new_parent_id`` não pode ser a própria tarefa nem nenhum descendente.
    - Profundidade: a subárvore movida não pode ultrapassar 12 níveis.
    - Mãe concluída: não pode receber subtarefas.

    Args:
        task_id: Tarefa a mover.
        new_parent_id: Novo pai (``None`` para promover a tarefa-raiz).
        after_id: Vizinho que deve ficar **antes** no destino (opcional).
        before_id: Vizinho que deve ficar **depois** no destino (opcional).

    Returns:
        ``{"status": "ok", "position": <int>}`` ou erro.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Carrega estado atual da tarefa.
            cur.execute(
                "SELECT project_id, parent_id, deleted_at FROM tasks WHERE id = %s",
                (task_id,),
            )
            row = cur.fetchone()
            if not row or row[2] is not None:
                return {"status": "error", "message": "Tarefa não encontrada."}
            current_project_id, current_parent_id = row[0], row[1]

            # ── Anti-ciclo: proíbe tornar um descendente o novo pai ──
            if new_parent_id is not None:
                if new_parent_id == task_id:
                    return {"status": "error", "message": "Uma tarefa não pode ser seu próprio pai."}
                # Busca todos os descendentes da tarefa movida (CTE recursiva).
                cur.execute(
                    """
                    WITH RECURSIVE desc_tree AS (
                        SELECT id FROM tasks WHERE parent_id = %s AND deleted_at IS NULL
                        UNION ALL
                        SELECT t.id FROM tasks t
                        JOIN desc_tree d ON t.parent_id = d.id
                        WHERE t.deleted_at IS NULL
                    )
                    SELECT id FROM desc_tree WHERE id = %s
                    """,
                    (task_id, new_parent_id),
                )
                if cur.fetchone():
                    return {"status": "error", "message": "Não é possível mover uma tarefa para dentro de um de seus descendentes."}

                # Valida o novo pai (existe, não concluído, sem lixeira).
                cur.execute(
                    "SELECT project_id, completed_at, deleted_at FROM tasks WHERE id = %s",
                    (new_parent_id,),
                )
                new_parent_row = cur.fetchone()
                if not new_parent_row or new_parent_row[2] is not None:
                    return {"status": "error", "message": "Tarefa-pai de destino não encontrada."}
                if new_parent_row[1] is not None:
                    return {"status": "error", "message": "A tarefa-pai de destino está concluída."}

                # Verifica profundidade: o pai de destino não pode estar a ≥ 11 níveis
                # (deixa espaço para a subárvore movida atingir 12 no total).
                cur.execute(
                    """
                    WITH RECURSIVE ancestors AS (
                        SELECT id, parent_id, 1 AS depth
                        FROM tasks WHERE id = %s
                        UNION ALL
                        SELECT t.id, t.parent_id, a.depth + 1
                        FROM tasks t JOIN ancestors a ON t.id = a.parent_id
                        WHERE a.depth < 14
                    )
                    SELECT COALESCE(MAX(depth), 0) FROM ancestors
                    """,
                    (new_parent_id,),
                )
                dest_depth = cur.fetchone()[0]
                if dest_depth >= 11:
                    return {"status": "error", "message": "Profundidade máxima de 12 níveis atingida no destino."}

                resolved_project = new_parent_row[0]
            else:
                # Promovendo a tarefa-raiz: mantém o project_id atual.
                resolved_project = current_project_id

            # ── Calcula nova posição (ponto médio entre vizinhos no novo escopo) ──
            scope_cond = "project_id = %s AND parent_id IS NOT DISTINCT FROM %s"
            scope_params = (resolved_project, new_parent_id)

            cur.execute(
                f"""
                SELECT id, position FROM tasks
                WHERE {scope_cond}
                  AND deleted_at IS NULL AND id <> %s
                ORDER BY position, id
                """,
                (*scope_params, task_id),
            )
            scope_rows = cur.fetchall()
            order = [r[0] for r in scope_rows]
            pos_by_id = {r[0]: r[1] for r in scope_rows}

            def _mid_pos() -> int:
                """Calcula posição de destino pelo ponto médio entre after_id e before_id."""
                if after_id and after_id in pos_by_id:
                    lo = pos_by_id[after_id]
                    idx = order.index(after_id)
                    hi = pos_by_id[order[idx + 1]] if idx + 1 < len(order) else None
                    if hi is None:
                        return lo + _POSITION_STEP
                    mid = (lo + hi) // 2
                    return mid if mid > lo else None  # type: ignore[return-value]
                if before_id and before_id in pos_by_id:
                    hi = pos_by_id[before_id]
                    idx = order.index(before_id)
                    lo = pos_by_id[order[idx - 1]] if idx > 0 else None
                    if lo is None:
                        mid = hi // 2
                        return mid if mid < hi else None  # type: ignore[return-value]
                    mid = (lo + hi) // 2
                    return mid if mid > lo else None  # type: ignore[return-value]
                # Sem vizinhos: fim do escopo.
                return (pos_by_id[order[-1]] + _POSITION_STEP) if order else _POSITION_STEP

            target = _mid_pos()
            # Se o ponto médio colidiu (sem inteiro livre), renormaliza o escopo e tenta de novo.
            if target is None:
                for rank, tid in enumerate(order, start=1):
                    cur.execute("UPDATE tasks SET position = %s WHERE id = %s", (rank * _POSITION_STEP, tid))
                pos_by_id = {tid: (i + 1) * _POSITION_STEP for i, tid in enumerate(order)}
                target = _mid_pos() or (_POSITION_STEP * (len(order) + 1))

            # ── Aplica o move atômico ──
            cur.execute(
                """
                UPDATE tasks
                SET parent_id = %s, project_id = %s, position = %s, column_id = NULL,
                    updated_at = now()
                WHERE id = %s
                """,
                (new_parent_id, resolved_project, target, task_id),
            )

            # Re-parenteia os descendentes: herdam o novo project_id para ficarem
            # no mesmo grupo visual (mantém a coesão da subárvore).
            if resolved_project != current_project_id:
                cur.execute(
                    """
                    WITH RECURSIVE moved_sub AS (
                        SELECT id FROM tasks WHERE parent_id = %s AND deleted_at IS NULL
                        UNION ALL
                        SELECT t.id FROM tasks t
                        JOIN moved_sub m ON t.parent_id = m.id
                        WHERE t.deleted_at IS NULL
                    )
                    UPDATE tasks SET project_id = %s, column_id = NULL, updated_at = now()
                    WHERE id IN (SELECT id FROM moved_sub)
                    """,
                    (task_id, resolved_project),
                )

    # Espelha no GCal fora da transação (best-effort).
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    return {"status": "ok", "position": target, "message": "Tarefa movida."}


# ─────────────────────────────────────────────────────────────────────────────
# Reordenação manual (posições esparsas + renormalização)
# ─────────────────────────────────────────────────────────────────────────────
def reorder_task(task_id: int, after_id: Optional[int] = None, before_id: Optional[int] = None) -> dict:
    """Reordena uma tarefa entre dois vizinhos (posição esparsa; renormaliza em colisão).

    O escopo de ordenação é o conjunto de tarefas com a **mesma lista e mesmo pai**
    (top-level juntas; subtarefas de um pai juntas).

    Args:
        task_id: Tarefa a mover.
        after_id: Vizinho que deve ficar **antes** dela (opcional).
        before_id: Vizinho que deve ficar **depois** dela (opcional).

    Returns:
        ``{"status": "ok", "position": <int>}`` ou erro.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT project_id, parent_id FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Tarefa não encontrada."}
            project_id, parent_id = row

            def _load_scope() -> tuple[list[int], dict[int, int]]:
                """Carrega o escopo (mesma lista + mesmo pai) **sem** a tarefa movida.

                ``IS NOT DISTINCT FROM`` trata NULL = NULL (subtarefas de pais distintos
                e tarefas top-level são escopos separados).

                Returns:
                    (ordem dos ids por posição, mapa id→posição).
                """
                cur.execute(
                    """
                    SELECT id, position FROM tasks
                    WHERE project_id = %s AND parent_id IS NOT DISTINCT FROM %s
                      AND deleted_at IS NULL AND id <> %s
                    ORDER BY position, id
                    """,
                    (project_id, parent_id, task_id),
                )
                rows = cur.fetchall()
                return [r[0] for r in rows], {r[0]: r[1] for r in rows}

            def _bounds(order: list[int], pos_by_id: dict[int, int]) -> tuple:
                """Deriva (limite_inferior, limite_superior) a partir de after_id/before_id.

                "Inserir após after_id" = entre after_id e quem vem depois dele.
                "Inserir antes de before_id" = entre quem vem antes e before_id.
                Sem vizinhos → fim do escopo.
                """
                if after_id is not None and after_id in pos_by_id:
                    lower = pos_by_id[after_id]
                    idx = order.index(after_id)
                    upper = pos_by_id[order[idx + 1]] if idx + 1 < len(order) else None
                    return lower, upper
                if before_id is not None and before_id in pos_by_id:
                    upper = pos_by_id[before_id]
                    idx = order.index(before_id)
                    lower = pos_by_id[order[idx - 1]] if idx - 1 >= 0 else None
                    return lower, upper
                # Sem vizinhos: solta no fim (após o último), ou 1000 se o escopo está vazio.
                return (pos_by_id[order[-1]] if order else 0), None

            def _target(lower, upper) -> tuple[int, bool]:
                """Calcula a posição-alvo e se houve colisão (não há inteiro livre entre os limites)."""
                if lower is not None and upper is not None:
                    mid = (lower + upper) // 2
                    return mid, (mid <= lower or mid >= upper)
                if lower is not None:                      # fim da lista
                    return lower + _POSITION_STEP, False
                if upper is not None:                      # começo da lista
                    mid = upper // 2
                    return mid, (mid <= 0 or mid >= upper)
                return _POSITION_STEP, False               # escopo vazio

            order, pos_by_id = _load_scope()
            lower, upper = _bounds(order, pos_by_id)
            target, collision = _target(lower, upper)

            # Colisão → renumera o escopo em passos de 1000 e recalcula (agora há folga).
            if collision:
                for rank, tid in enumerate(order, start=1):
                    cur.execute("UPDATE tasks SET position = %s WHERE id = %s", (rank * _POSITION_STEP, tid))
                pos_by_id = {tid: (i + 1) * _POSITION_STEP for i, tid in enumerate(order)}
                lower, upper = _bounds(order, pos_by_id)
                target, _ = _target(lower, upper)

            cur.execute(
                "UPDATE tasks SET position = %s, updated_at = now() WHERE id = %s", (target, task_id)
            )
    return {"status": "ok", "position": target, "message": "Ordem atualizada."}


# ─────────────────────────────────────────────────────────────────────────────
# Soft delete / restaurar
# ─────────────────────────────────────────────────────────────────────────────
def delete_task(task_id: int, scope: str = "this") -> dict:
    """Soft delete: marca ``deleted_at`` na tarefa e nas subtarefas dela.

    Numa tarefa recorrente, ``scope`` decide o destino da série:
    ``this`` (default) exclui só esta ocorrência e **gera a próxima**; ``series`` exclui esta e
    **desativa** a regra (sem gerar) — a regra é preservada como histórico.

    Args:
        task_id: Id da tarefa a excluir.
        scope: ``this`` | ``series`` (só relevante em recorrentes).

    Returns:
        Dicionário de status (a tarefa fica restaurável na lixeira).
    """
    if scope not in ("this", "series"):
        return {"status": "error", "message": "Escopo inválido (use 'this' ou 'series')."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,))
            if not cur.fetchone():
                return {"status": "error", "message": "Tarefa não encontrada."}

            # ── Recorrência: gera a próxima (this) ou desativa a regra (series), antes de excluir ──
            generated = None
            cur.execute("SELECT 1 FROM task_recurrences WHERE task_id = %s AND active", (task_id,))
            if cur.fetchone():
                if scope == "series":
                    cur.execute("UPDATE task_recurrences SET active = FALSE WHERE task_id = %s", (task_id,))
                else:  # "this": a série continua — gera a próxima ocorrência antes do soft delete
                    generated = _generate_next_occurrence(cur, task_id)

            # Marca a tarefa e TODAS as subtarefas vivas (qualquer nível) de uma vez. now() é fixo
            # dentro da transação, então raiz e descendentes ficam com o MESMO deleted_at — é isso
            # que permite ao restore trazer de volta só o que saiu junto.
            cur.execute(
                _DESCENDANTS_CTE + "UPDATE tasks SET deleted_at = now(), updated_at = now() "
                "WHERE (id = %s OR id IN (SELECT id FROM d)) AND deleted_at IS NULL",
                (task_id, task_id),
            )
            _log_activity(cur, task_id, "deleted")
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.remove_task_event(task_id)
        if generated:
            _gs.push_task(generated["generated_task_id"])   # "só esta": a próxima ocorrência é espelhada
    except Exception:
        pass
    result = {"status": "ok", "message": "Tarefa enviada para a lixeira."}
    if generated:
        result["generated_task_id"] = generated["generated_task_id"]
    return result


def restore_task(task_id: int) -> dict:
    """Restaura uma tarefa da lixeira (limpa ``deleted_at`` da tarefa e das subtarefas).

    Args:
        task_id: Id da tarefa soft-deletada.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT deleted_at FROM tasks WHERE id = %s AND deleted_at IS NOT NULL", (task_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Tarefa não encontrada na lixeira."}
            # Restaura a raiz e só os descendentes (qualquer nível) que saíram JUNTO com ela, isto é,
            # com o mesmo deleted_at — subtarefas excluídas antes, à parte, continuam na lixeira.
            cur.execute(
                "WITH RECURSIVE d AS ("
                "  SELECT id FROM tasks WHERE parent_id = %s AND deleted_at = %s"
                "  UNION ALL"
                "  SELECT t.id FROM tasks t JOIN d ON t.parent_id = d.id WHERE t.deleted_at = %s"
                ") UPDATE tasks SET deleted_at = NULL, updated_at = now() "
                "WHERE id = %s OR id IN (SELECT id FROM d)",
                (task_id, row[0], row[0], task_id),
            )
            _log_activity(cur, task_id, "restored")
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    return {"status": "ok", "message": "Tarefa restaurada."}


# ─────────────────────────────────────────────────────────────────────────────
# Meu Dia — Fase 3 / fatia 016
# ─────────────────────────────────────────────────────────────────────────────

def _today_sp() -> date:
    """Retorna a data de hoje no fuso America/Sao_Paulo."""
    return _tz_today_sp()


def add_to_my_day(task_id: int, date_str: Optional[str] = None) -> dict:
    """Marca uma tarefa como parte do Meu Dia de uma data (padrão: hoje).

    ``my_day_date`` é independente de ``due_date``: uma tarefa pode estar no
    plano de hoje sem vencer hoje, e vice-versa.

    Args:
        task_id: Id da tarefa.
        date_str: Data no formato "YYYY-MM-DD". ``None`` = hoje (fuso SP).

    Returns:
        Dicionário de status.
    """
    # Usa hoje se o chamador não informar data explícita.
    target = date_str if date_str else _today_sp().isoformat()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT my_day_date FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            prev = cur.fetchone()
            if not prev:
                return {"status": "error", "message": "Tarefa não encontrada."}
            cur.execute(
                "UPDATE tasks SET my_day_date = %s, updated_at = now() WHERE id = %s",
                (target, task_id),
            )
            _log_activity(cur, task_id, "my_day_in", from_value=prev[0], to_value=target)
    return {"status": "ok", "message": f"Adicionada ao Meu Dia de {target}."}


def remove_from_my_day(task_id: int) -> dict:
    """Tira uma tarefa do Meu Dia (``my_day_date = NULL``), sem apagá-la.

    Args:
        task_id: Id da tarefa.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT my_day_date FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            prev = cur.fetchone()
            if not prev:
                return {"status": "error", "message": "Tarefa não encontrada."}
            cur.execute(
                "UPDATE tasks SET my_day_date = NULL, updated_at = now() WHERE id = %s",
                (task_id,),
            )
            _log_activity(cur, task_id, "my_day_out", from_value=prev[0])
    return {"status": "ok", "message": "Removida do Meu Dia."}


def reschedule_pending(task_id: int, when: str) -> dict:
    """Atalho do ritual de pendências de ontem: ajusta ``my_day_date`` conforme a intenção.

    Args:
        task_id: Id da tarefa.
        when: ``"today"`` (hoje), ``"tomorrow"`` (amanhã), ``"later"`` (NULL — tira do Meu
            Dia, mas mantém a tarefa). Nunca apaga a tarefa.

    Returns:
        Dicionário de status.
    """
    if when not in ("today", "tomorrow", "later"):
        return {"status": "error", "message": "Valor de 'when' inválido. Use today, tomorrow ou later."}

    hoje = _today_sp()
    if when == "today":
        target: Optional[str] = hoje.isoformat()
    elif when == "tomorrow":
        target = (hoje + timedelta(days=1)).isoformat()
    else:
        target = None   # "later" → remove do Meu Dia

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT my_day_date FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            prev = cur.fetchone()
            if not prev:
                return {"status": "error", "message": "Tarefa não encontrada."}
            cur.execute(
                "UPDATE tasks SET my_day_date = %s, updated_at = now() WHERE id = %s",
                (target, task_id),
            )
            if target is None:
                _log_activity(cur, task_id, "my_day_out", from_value=prev[0])
            else:
                _log_activity(cur, task_id, "my_day_in", from_value=prev[0], to_value=target)
    msg = {"today": "Movida para hoje.", "tomorrow": "Movida para amanhã.", "later": "Retirada do Meu Dia."}.get(when, "Atualizada.")
    return {"status": "ok", "message": msg}


def set_estimate(task_id: int, duration_min: int) -> dict:
    """Grava a estimativa de duração de uma tarefa (insumo da CapacityBar).

    Args:
        task_id: Id da tarefa.
        duration_min: Estimativa em minutos (deve ser positivo).

    Returns:
        Dicionário de status.
    """
    if duration_min <= 0:
        return {"status": "error", "message": "A estimativa deve ser um número positivo de minutos."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            if not cur.fetchone():
                return {"status": "error", "message": "Tarefa não encontrada."}
            cur.execute(
                "UPDATE tasks SET duration_min = %s, updated_at = now() WHERE id = %s",
                (duration_min, task_id),
            )
    return {"status": "ok", "message": f"Estimativa de {duration_min} min gravada."}


def set_time_block(
    task_id: int,
    start_at: str,
    end_at: Optional[str] = None,
    duration_min: Optional[int] = None,
) -> dict:
    """Grava o bloco de tempo de uma tarefa (time-blocking).

    É o passo que dá a um compromisso um **início e um fim reais** ("das 14h às 16h").
    Use depois de ``create_task(type="event", due_date=..., due_time=...)`` quando o
    usuário informar o horário de término — sem isso, o espelho no Google Calendar trata
    o evento como um bloco fixo de 30 min. Não usar as tools do Google Calendar para isso.

    Se ``end_at`` não for informado, é derivado de ``start_at + (duration_min or 30min)``.
    Valida a CHECK do schema: ``end_at`` exige ``start_at`` (nunca levanta IntegrityError 500).

    Args:
        task_id: Id da tarefa.
        start_at: Início do bloco, ISO 8601 (ex.: "2026-06-13T14:00:00-03:00").
        end_at: Fim do bloco. Derivado se ausente.
        duration_min: Duração em minutos para derivar ``end_at`` (senão usa 30 min).
            Também atualiza a coluna ``duration_min`` da tarefa quando informado.

    Returns:
        Dicionário de status.
    """
    # Valida e parseia start_at.
    # CRÍTICO: usa _normalize_dt_to_sp para que strings naive (ex.: "2026-06-15T14:00:00")
    # sejam interpretadas como horário de São Paulo, não como UTC.
    # Se passarmos a string raw para o PostgreSQL (timestamptz), o banco interpreta como UTC
    # e armazena "14:00 UTC" — o que representa "11:00 SP", 3 horas antes do desejado.
    try:
        start_dt = _normalize_dt_to_sp(start_at)
    except ValueError:
        return {"status": "error", "message": "Formato de 'start_at' inválido. Use ISO 8601."}

    # Deriva end_dt se end_at não foi informado.
    if end_at is None:
        # Usa duration_min se válido; caso contrário assume bloco padrão de 30 minutos.
        minutos = duration_min if duration_min and duration_min > 0 else 30
        end_dt = start_dt + timedelta(minutes=minutos)
    else:
        # Normaliza end_at da mesma forma: string naive → assume fuso SP.
        try:
            end_dt = _normalize_dt_to_sp(end_at)
        except ValueError:
            return {"status": "error", "message": "Formato de 'end_at' inválido. Use ISO 8601."}
        if end_dt <= start_dt:
            return {"status": "error", "message": "O horário de fim deve ser posterior ao de início."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            if not cur.fetchone():
                return {"status": "error", "message": "Tarefa não encontrada."}

            # CRÍTICO: passa os objetos datetime (aware) para o psycopg2 — NÃO as strings.
            # O psycopg2 converte datetime aware para UTC ao gravar em colunas timestamptz,
            # preservando o instante correto. Passar a string raw quebraria isso (banco
            # assume UTC para strings sem offset).
            if duration_min and duration_min > 0:
                cur.execute(
                    "UPDATE tasks SET start_at = %s, end_at = %s, duration_min = %s, updated_at = now() WHERE id = %s",
                    (start_dt, end_dt, duration_min, task_id),
                )
            else:
                cur.execute(
                    "UPDATE tasks SET start_at = %s, end_at = %s, updated_at = now() WHERE id = %s",
                    (start_dt, end_dt, task_id),
                )
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    # Retorna strings ISO para o agente; usa isoformat() dos objetos aware (inclui offset).
    return {"status": "ok", "message": "Bloco de tempo gravado.", "start_at": start_dt.isoformat(), "end_at": end_dt.isoformat()}


def clear_time_block(task_id: int) -> dict:
    """Remove o bloco de tempo de uma tarefa (``start_at = end_at = NULL``).

    A tarefa continua no plano do Meu Dia; só sai da timeline.

    Args:
        task_id: Id da tarefa.

    Returns:
        Dicionário de status.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM tasks WHERE id = %s AND deleted_at IS NULL", (task_id,)
            )
            if not cur.fetchone():
                return {"status": "error", "message": "Tarefa não encontrada."}
            cur.execute(
                "UPDATE tasks SET start_at = NULL, end_at = NULL, updated_at = now() WHERE id = %s",
                (task_id,),
            )
    try:
        from agents.kaguya import gcal_sync as _gs
        _gs.push_task(task_id)
    except Exception:
        pass
    return {"status": "ok", "message": "Bloco de tempo removido."}


# ─────────────────────────────────────────────────────────────────────────────
# Modo férias — ocultar contexto Trabalho no Meu Dia + digest (spec 065)
# ─────────────────────────────────────────────────────────────────────────────

def get_myday_prefs() -> dict:
    """Lê a preferência global do modo férias (linha única de ``myday_prefs``).

    Returns:
        ``{"hide_work": bool}``.
    """
    rows = run_select("SELECT hide_work FROM myday_prefs WHERE id = 1")
    return {"hide_work": bool(rows[0]["hide_work"])} if rows else {"hide_work": False}


def set_myday_prefs(hide_work: bool) -> dict:
    """Liga/desliga o modo férias (ocultar contexto Trabalho no Meu Dia e no digest).

    Args:
        hide_work: ``True`` esconde tudo com contexto ``work``; ``False`` volta ao normal.

    Returns:
        Dicionário de status com a preferência já gravada.
    """
    run_dml(
        "INSERT INTO myday_prefs (id, hide_work) VALUES (1, %(hide_work)s) "
        "ON CONFLICT (id) DO UPDATE SET hide_work = %(hide_work)s",
        {"hide_work": hide_work},
    )
    return {"status": "ok", "hide_work": hide_work}


# ─────────────────────────────────────────────────────────────────────────────
# Integração gcal para o Meu Dia
# ─────────────────────────────────────────────────────────────────────────────

def _gcal_events_for_day(day_str: str) -> tuple[list[dict], list[tuple[int, int]], list[tuple[int, int]], list[tuple[int, int]], bool]:
    """Busca os eventos do Google Calendar para um dia, aplica preferências de visibilidade
    e calcula as tuplas de minutos (início, fim) para alimentar o compute_capacity — total
    e particionadas por contexto (Trabalho/Pessoal, spec 038).

    Nunca levanta — qualquer falha (Google offline, sem credencial, sem prefs) retorna
    ``([], [], [], [], False)`` sinalizando ``calendar_ok=False`` na capacity.

    Args:
        day_str: Data no formato "YYYY-MM-DD".

    Returns:
        Tupla de cinco valores:
            - eventos_serial: lista de dicts prontos para serialização JSON.
              Cada item: {id, title, start, end, all_day, calendar_id,
              calendar_name, color, context, location}.
            - eventos_tuplas: lista de (inicio_min, fim_min) em minutos desde
              a meia-noite BRT, apenas para eventos com hora (all_day=False).
              Usados por compute_capacity (capacity total, visão única).
            - eventos_tuplas_work: mesma coisa, só os eventos de calendários com
              ``context == "work"``.
            - eventos_tuplas_personal: mesma coisa, só os eventos de calendários
              sem contexto de trabalho (default "personal").
            - cal_ok: True quando o Google respondeu com sucesso.
    """
    try:
        from agents.kaguya import gcal as _gcal
        from agents.kaguya.calendar_prefs import get_calendar_prefs

        # Lê prefs salvas — dict keyed por calendar_id ("gcal:<cal_id>")
        prefs_list = get_calendar_prefs()
        prefs: dict[str, dict] = {p["calendar_id"]: p for p in prefs_list}

        # Busca os eventos do Google. exclude explícito (spec 067/069): além do
        # padrão (_DEFAULT_EXCLUDE — espelho Kaguya + TickTick + calendários-espelho
        # do hub), esconde também "Kaguya — Hábitos" — os alertas de hábito aparecem
        # na tela de Calendário (que usa o exclude PADRÃO, sem habitos), mas não
        # devem inflar a capacidade nem a timeline do Meu Dia (hábito só entra aqui
        # via seleção explícita — ver a chave "habitos").
        raw_events = _gcal.list_events(
            day_str, day_str, exclude=(*_gcal._DEFAULT_EXCLUDE, "Kaguya — Hábitos")
        )

        eventos_serial: list[dict] = []
        eventos_tuplas: list[tuple[int, int]] = []
        eventos_tuplas_work: list[tuple[int, int]] = []
        eventos_tuplas_personal: list[tuple[int, int]] = []

        for ev in raw_events:
            # Chave de pref: "gcal:<id_do_calendário>"
            pref_key = f"gcal:{ev.get('calendar_id', '')}"
            pref = prefs.get(pref_key, {})

            # Calendários invisíveis são pulados
            if not pref.get("visible", True):
                continue

            start: str = ev.get("start", "")
            end: str   = ev.get("end", "")
            all_day    = "T" not in start  # data sem "T" = dia inteiro
            context    = pref.get("context") or "personal"  # spec 038 — default Pessoal

            item: dict = {
                "id":            ev.get("id", ""),
                "title":         ev.get("summary", "(sem título)"),
                "start":         start if not all_day else None,
                "end":           end   if not all_day else None,
                "all_day":       all_day,
                "calendar_id":   ev.get("calendar_id", ""),
                "calendar_name": ev.get("calendar_name", ""),
                "color":         pref.get("color"),  # None → usa cor padrão no frontend
                "context":       context,
                # local do evento (spec 039) — já vinha em `ev` (gcal._format_event), só
                # não era copiado aqui; consumido pelo bloco do Meu Dia + link do Maps.
                "location":      ev.get("location", ""),
            }
            eventos_serial.append(item)

            # Tupla de minutos para capacity — só para eventos com hora
            if not all_day and start and end:
                try:
                    # _to_brt já normalizou para -03:00; extrair H e M diretamente
                    # é suficiente pois o offset é sempre -03:00 (horário de Brasília)
                    from datetime import datetime
                    dt_ini = datetime.fromisoformat(start)
                    dt_fim = datetime.fromisoformat(end)
                    ini_min = dt_ini.hour * 60 + dt_ini.minute
                    fim_min = dt_fim.hour * 60 + dt_fim.minute
                    if fim_min > ini_min:  # eventos mal formados (duração negativa) são pulados
                        tupla = (ini_min, fim_min)
                        eventos_tuplas.append(tupla)
                        if context == "work":
                            eventos_tuplas_work.append(tupla)
                        else:
                            eventos_tuplas_personal.append(tupla)
                except (ValueError, AttributeError):
                    pass  # evento com datetime inválido — pula, não quebra

        return eventos_serial, eventos_tuplas, eventos_tuplas_work, eventos_tuplas_personal, True

    except Exception:
        return [], [], [], [], False


def _kaguya_events_for_day(day_str: str, plano_ids: set) -> list[dict]:
    """Lista os eventos (tarefas ``type="event"``) da Kaguya que caem em ``day_str``.

    Eventos criados na Kaguya moram no banco (e só são espelhados no Google no calendário
    "Kaguya — Tarefas", que o Meu Dia exclui de propósito para não duplicar). Sem esta
    função eles não apareciam em lugar nenhum do Meu Dia.

    Reaproveita ``tools_calendar.list_tasks_in_range`` (traz ``context``, recorrentes
    virtuais e ignora listas arquivadas). Nunca levanta: qualquer falha devolve ``[]``.

    Args:
        day_str: Dia no formato "YYYY-MM-DD".
        plano_ids: Ids de tarefas já no plano de hoje (evita mostrar o mesmo evento 2×).

    Returns:
        Lista de dicts no mesmo formato de ``_gcal_events_for_day`` (``id``, ``title``,
        ``start``, ``end``, ``all_day``, ``calendar_id``, ``calendar_name``, ``color``,
        ``context``, ``location``) mais ``task_id`` e ``is_virtual``.
    """
    try:
        from agents.kaguya.tools_calendar import list_tasks_in_range
        from agents.kaguya.tz import SP_TZ

        itens = list_tasks_in_range(day_str, day_str)
        saida: list[dict] = []
        for t in itens:
            if t.get("type") != "event":
                continue
            task_id = t.get("series_task_id") or t["id"]
            if task_id in plano_ids:
                continue  # já aparece no plano/linha do dia como bloco de tempo

            # Duração padrão de 30 min quando o evento só tem hora de início.
            duracao = t.get("duration_min") or 30
            inicio = fim = None
            if t.get("start_at"):
                inicio = datetime.fromisoformat(t["start_at"]).astimezone(SP_TZ)
                fim = (
                    datetime.fromisoformat(t["end_at"]).astimezone(SP_TZ)
                    if t.get("end_at") else inicio + timedelta(minutes=duracao)
                )
            elif t.get("due_time"):
                inicio = datetime.fromisoformat(f"{t['due_date']}T{t['due_time']}").replace(tzinfo=SP_TZ)
                fim = inicio + timedelta(minutes=duracao)

            saida.append({
                "id": f"kaguya:{t['id']}",
                "title": t.get("title") or "(sem título)",
                "start": inicio.isoformat() if inicio else None,
                "end": fim.isoformat() if fim else None,
                "all_day": inicio is None,
                "calendar_id": "kaguya",
                "calendar_name": "Kaguya",
                "color": None,
                "context": t.get("context") or "personal",
                "location": "",
                "task_id": task_id,
                "is_virtual": bool(t.get("is_virtual")),
            })
        return saida
    except Exception:
        return []


def _free_time_for_day(
    day: date,
    eventos_tuplas: list,
    plano_work: list,
    plano_personal: list,
    habitos_duracoes: list,
) -> Optional[dict]:
    """Calcula os dois tempos livres de ``day`` (ver ``capacity.compute_free_time``).

    Para o dia de HOJE conta só o que ainda resta (a partir da hora atual). Devolve ``None`` se a
    agenda não puder ser lida (ex.: tabelas da spec 075 ainda não migradas) — o Meu Dia segue
    funcionando sem o bloco novo.
    """
    try:
        from agents.kaguya import capacity as _cap
        from agents.kaguya import tools_schedule as _sched
        from agents.kaguya.tz import now_sp as _now_sp

        schedule = _sched.get_day_schedule(day)
        now = _now_sp()
        a_partir_de = now.hour * 60 + now.minute if day == now.date() else None
        soma = lambda tarefas: sum(t.get("duration_min") or 0 for t in tarefas)   # noqa: E731
        result = _cap.compute_free_time(
            schedule,
            eventos=eventos_tuplas,
            estimado_work_min=soma(plano_work),
            estimado_personal_min=soma(plano_personal) + sum(d or 0 for d in habitos_duracoes),
            a_partir_de=a_partir_de,
        )
        result["day_is_work"] = schedule["works"]
        result["schedule"] = {
            "work": schedule["work"], "lunch": schedule["lunch"],
            "lunch_is_free": schedule["lunch_is_free"], "awake": schedule["awake"],
        }
        return result
    except Exception:
        return None


def list_my_day(date_str: Optional[str] = None) -> dict:
    """Monta o ritual do Meu Dia: plano, pendências de ontem, sugestões e capacity.

    Chamada pelo endpoint ``GET /api/tasks/my-day`` e pelas tools de Telegram.
    A capacity é calculada cruzando as estimativas das tarefas com os eventos do
    Google Calendar lidos via ``tools_calendar`` (MCP existente). Se o Calendar não
    responder, retorna ``capacity.calendar_ok = False`` e ``agenda_min = 0`` — nunca
    quebra a tela (FR-008 / SC-005).

    Args:
        date_str: Data no formato "YYYY-MM-DD". ``None`` = hoje (fuso SP).

    Returns:
        ``{date, plano, pendencias_ontem, sugestoes, capacity, plano_work, plano_personal,
        pendencias_ontem_work, pendencias_ontem_personal, sugestoes_work, sugestoes_personal,
        capacity_work, capacity_personal, eventos, habitos}`` — listagem direta (sem
        ``status``), pois cada seção pode ser vazia. Os campos ``_work``/``_personal`` são a
        divisão por contexto (spec 038); os campos sem sufixo (``plano``, ``capacity``, ...)
        continuam existindo intocados para a visão única (FR-010). ``habitos`` (spec 067) são
        os hábitos selecionados via ``add_habit_to_my_day`` para este dia — hábito NÃO
        selecionado é invisível aqui; sua ``duration_min`` entra em ``capacity``/
        ``capacity_personal`` (nunca ``capacity_work`` — hábitos não têm contexto) e não é
        afetada pelo modo férias (``hide_work``).
    """
    from agents.kaguya.capacity import compute_capacity, estimativa_da_tarefa
    from agents.kaguya.tools_tags import _attach_tags

    hoje = date.fromisoformat(date_str) if date_str else _today_sp()
    hoje_str = hoje.isoformat()
    # Ocorrências de experimento que passaram sem conclusão viram "não fiz" e a próxima nasce antes
    # de montar o dia (o job das 00:05 é a via principal; isto cobre o job fora do ar).
    if not date_str:
        from agents.kaguya.tools_experiments import _lazy_close  # noqa: PLC0415
        _lazy_close()
    janela_fim_str = (hoje + timedelta(days=7)).isoformat()   # janela das sugestões (≤7 dias)

    # Usa _qualified("t") pois há JOIN com task_projects (evita colunas ambíguas).
    # run_select() retorna dicts via RealDictCursor — indispensável para que _serialize_task
    # e o acesso a r["project_name"] funcionem. Abrir conn.cursor() sem factory retornaria
    # tuplas e causaria TypeError nos acessos por nome (era o bug do HTTP 500 no Meu Dia).
    campos = _qualified("t")

    # ── Plano de hoje: my_day_date == hoje, abertas (qualquer nível — fatia 025) ──
    # LEFT JOIN tasks mae: traz o título da tarefa-mãe para subtarefas mostrarem o badge.
    # Removido o filtro parent_id IS NULL: subtarefas explicitamente adicionadas ao Meu Dia
    # agora aparecem aqui. As sugestões também incluem subtarefas datadas (spec 028).
    # p.context (spec 038): herança do contexto Trabalho/Pessoal — nunca copiado em `tasks`.
    plano_rows = run_select(
        f"""
        SELECT {campos}, p.name AS project_name, p.context, mae.title AS parent_title
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN tasks mae ON mae.id = t.parent_id
        WHERE t.my_day_date = %(hoje)s
          AND t.completed_at IS NULL
          AND t.deleted_at IS NULL
          AND p.archived_at IS NULL
        ORDER BY t.start_at NULLS LAST, t.position
        """,
        {"hoje": hoje_str},
    )

    # ── Pendências de ontem: my_day_date < hoje, abertas (qualquer nível — fatia 025) ──
    pendencias_rows = run_select(
        f"""
        SELECT {campos}, p.name AS project_name, p.context, mae.title AS parent_title
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN tasks mae ON mae.id = t.parent_id
        WHERE t.my_day_date < %(hoje)s
          AND {overdue_sql()}
          AND t.completed_at IS NULL
          AND t.deleted_at IS NULL
          AND p.archived_at IS NULL
        ORDER BY t.my_day_date, t.position
        """,
        {"hoje": hoje_str},
    )

    # ── Sugestões: vencem em ≤7 dias, fora do plano de hoje, abertas (qualquer nível) ──
    # spec 028: subtarefas datadas também sugerem aqui. LEFT JOIN tasks mae traz o
    # título da mãe para a subtarefa mostrar o badge ↳ (igual ao plano/pendências).
    sugestoes_rows = run_select(
        f"""
        SELECT {campos}, p.name AS project_name, p.context, mae.title AS parent_title
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN task_columns c ON c.id = t.column_id
        LEFT JOIN tasks mae ON mae.id = t.parent_id
        WHERE ((t.due_date BETWEEN %(hoje)s AND %(janela_fim)s AND {chargeable_sql()})
               -- Aguardando: chegou o dia de cobrar (follow-up) → vira sugestão do dia.
               OR (t.gtd_status = 'waiting' AND t.follow_up_date IS NOT NULL AND t.follow_up_date <= %(hoje)s))
          AND (t.my_day_date IS NULL OR t.my_day_date != %(hoje)s)
          -- Evento e aniversário têm data fixa: moram no calendário e na linha do dia, não são "a fazer".
          AND t.type = 'task'
          AND t.completed_at IS NULL
          AND t.deleted_at IS NULL
          AND p.archived_at IS NULL
          AND p.deleted_at IS NULL
          AND (t.start_date IS NULL OR t.start_date <= %(hoje)s)
        ORDER BY t.due_date NULLS LAST, t.priority DESC
        """,
        {"hoje": hoje_str, "janela_fim": janela_fim_str},
    )

    # ── Atrasadas: venceram antes de hoje, nunca entraram no Meu Dia, ainda abertas ──
    # Visão para o usuário PUXAR o que quiser (botão "Puxar"). Fora daqui: evento (não se
    # conclui), o que já está no plano de hoje ou nas pendências de ontem, e o que não cobra
    # (Homolog/Blocked/Backlog, aguardando/algum dia — chargeable_sql).
    atrasadas_rows = run_select(
        f"""
        SELECT {campos}, p.name AS project_name, p.context, mae.title AS parent_title
        FROM tasks t
        JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN task_columns c ON c.id = t.column_id
        LEFT JOIN tasks mae ON mae.id = t.parent_id
        WHERE {OVERDUE_DATE_SQL} < %(hoje)s
          AND t.my_day_date IS NULL
          AND {chargeable_sql()}
          AND {overdue_sql()}
          AND t.completed_at IS NULL
          AND t.deleted_at IS NULL
          AND p.archived_at IS NULL
          AND p.deleted_at IS NULL
          AND (t.start_date IS NULL OR t.start_date <= %(hoje)s)
        ORDER BY t.due_date, t.priority DESC
        """,
        {"hoje": hoje_str},
    )

    # Serializa, anexa tags e assignees em bloco (sem N+1).
    # run_select já devolveu dicts — _serialize_task e r["project_name"] funcionam normalmente.
    # parent_title (novo) é injetado diretamente na tarefa serializada para o frontend.
    def _prepare(rows: list) -> list:
        """Converte as linhas do banco em itens serializáveis."""
        items = []
        for r in rows:
            item = _serialize_task(r)
            item["project_name"] = r["project_name"]
            # context (spec 038): herdado da lista atual — nunca persistido em `tasks`.
            item["context"] = r.get("context") or "personal"
            # parent_title: None para tarefas raízes, título da mãe para subtarefas.
            item["parent_title"] = r.get("parent_title")
            items.append(item)
        # Anexa tags e responsáveis em batch para evitar N+1.
        _attach_tags(items)
        _attach_assignees(items)
        return items

    plano = _prepare(plano_rows)
    pendencias = _prepare(pendencias_rows)
    sugestoes = _prepare(sugestoes_rows)
    atrasadas = _prepare(atrasadas_rows)

    # Partição por contexto (spec 038, US2) — pura filtragem em memória, sem query extra.
    def _split(items: list) -> tuple[list, list]:
        """Separar os itens em (trabalho, pessoal); tudo que não é trabalho conta como pessoal"""
        work = [t for t in items if t["context"] == "work"]
        personal = [t for t in items if t["context"] != "work"]
        return work, personal

    plano_work, plano_personal = _split(plano)
    pendencias_work, pendencias_personal = _split(pendencias)
    sugestoes_work, sugestoes_personal = _split(sugestoes)
    atrasadas_work, atrasadas_personal = _split(atrasadas)

    # ── Hábitos selecionados para o Meu Dia deste dia (spec 067) ──
    # Hábito NÃO selecionado é invisível aqui — `add_habit_to_my_day` é a única forma de
    # entrar. Sem contexto Trabalho/Pessoal (fora do escopo da spec 038): a duração entra
    # em `capacity`/`capacity_personal`, nunca em `capacity_work` (ver abaixo), e o modo
    # férias (`hide_work`) NÃO os filtra.
    habitos = run_select(
        """
        SELECT id, name, icon, duration_min
        FROM habits
        WHERE my_day_date = %(hoje)s AND archived_at IS NULL
        ORDER BY id
        """,
        {"hoje": hoje_str},
    )
    habitos_duracoes = [h.get("duration_min") for h in habitos]

    # ── Capacity: estimativas das tarefas + eventos do Google Calendar do dia ──
    # _gcal_events_for_day aplica as prefs de visibilidade salvas e calcula as tuplas
    # de minutos para o compute_capacity (total e por contexto). Nunca levanta — falha
    # → cal_ok=False.
    eventos_serial, eventos_tuplas, eventos_tuplas_work, eventos_tuplas_personal, cal_ok = (
        _gcal_events_for_day(hoje_str)
    )

    # Eventos criados na Kaguya (tarefas type="event"): vão para a Agenda/linha do dia e contam
    # como compromisso na capacity e no tempo livre, igual aos do Google.
    for ev in _kaguya_events_for_day(hoje_str, {t["id"] for t in plano}):
        eventos_serial.append(ev)
        if not ev["all_day"] and ev["start"] and ev["end"]:
            ini = datetime.fromisoformat(ev["start"])
            fim = datetime.fromisoformat(ev["end"])
            tupla = (ini.hour * 60 + ini.minute, fim.hour * 60 + fim.minute)
            if tupla[1] > tupla[0]:
                eventos_tuplas.append(tupla)
                (eventos_tuplas_work if ev["context"] == "work" else eventos_tuplas_personal).append(tupla)
    eventos_serial.sort(key=lambda e: (not e["all_day"], e["start"] or ""))

    # Hábitos selecionados entram na estimativa total e na de Pessoal (nunca na de
    # Trabalho — spec 067 decisão de produto, hábitos não têm contexto).
    estimativas = [estimativa_da_tarefa(t) for t in plano] + habitos_duracoes
    cap = compute_capacity(estimativas, eventos_tuplas, calendar_ok=cal_ok)
    cap["no_plano"] = len(plano)   # sobrescreve com a contagem real do plano (tarefas só)

    # Capacities por contexto: MESMO motor, MESMA janela padrão, só os insumos mudam
    # (research.md R6 — a soma de estimado_min/agenda_min/no_plano bate com o total;
    # livre_min/folga_min/excedeu são recalculados cada um contra a janela cheia).
    estimativas_work = [estimativa_da_tarefa(t) for t in plano_work]
    cap_work = compute_capacity(estimativas_work, eventos_tuplas_work, calendar_ok=cal_ok)
    cap_work["no_plano"] = len(plano_work)

    estimativas_personal = [estimativa_da_tarefa(t) for t in plano_personal] + habitos_duracoes
    cap_personal = compute_capacity(estimativas_personal, eventos_tuplas_personal, calendar_ok=cal_ok)
    cap_personal["no_plano"] = len(plano_personal)

    # Tempo livre v2 (spec 075): DOIS tempos livres — o do trabalho (expediente − almoço − compromissos)
    # e o geral (acordar→dormir − expediente − compromissos) — a partir da agenda do usuário. As chaves
    # antigas (capacity*) seguem iguais; `free_time` é aditivo e nunca derruba o Meu Dia.
    free_time = _free_time_for_day(hoje, eventos_tuplas, plano_work, plano_personal, habitos_duracoes)

    # Modo férias (spec 065): com hide_work=true, a visão "única" (plano/pendencias/
    # sugestoes/capacity/eventos) vira, de fato, só Pessoal — nunca uma mistura filtrada
    # em outro lugar. plano_work/etc. voltam vazios (mesma forma da resposta, sem quebrar
    # o frontend); hide_work=true é o sinal explícito para a UI não desenhar o bloco.
    hide_work = get_myday_prefs()["hide_work"]
    if hide_work:
        eventos_serial = [e for e in eventos_serial if e["context"] != "work"]
        return {
            "date": hoje_str,
            "plano": plano_personal,
            "pendencias_ontem": pendencias_personal,
            "sugestoes": sugestoes_personal,
            "capacity": cap_personal,
            "plano_work": [],
            "plano_personal": plano_personal,
            "pendencias_ontem_work": [],
            "pendencias_ontem_personal": pendencias_personal,
            "sugestoes_work": [],
            "sugestoes_personal": sugestoes_personal,
            "atrasadas": atrasadas_personal,
            "atrasadas_work": [],
            "atrasadas_personal": atrasadas_personal,
            "capacity_work": compute_capacity([], [], calendar_ok=cal_ok),
            "capacity_personal": cap_personal,
            "eventos": eventos_serial,
            "hide_work": True,
            "free_time": free_time,
            # Hábitos selecionados (spec 067) — NÃO filtrados pelo modo férias (sem contexto).
            "habitos": habitos,
        }

    return {
        "date": hoje_str,
        "plano": plano,
        "pendencias_ontem": pendencias,
        "sugestoes": sugestoes,
        "capacity": cap,
        # Divisão por contexto (spec 038, US2) — sempre presentes, podem ser listas vazias.
        "plano_work": plano_work,
        "plano_personal": plano_personal,
        "pendencias_ontem_work": pendencias_work,
        "pendencias_ontem_personal": pendencias_personal,
        "sugestoes_work": sugestoes_work,
        "sugestoes_personal": sugestoes_personal,
        # Atrasadas (due_date < hoje, fora do plano): o usuário puxa o que quiser.
        "atrasadas": atrasadas,
        "atrasadas_work": atrasadas_work,
        "atrasadas_personal": atrasadas_personal,
        "capacity_work": cap_work,
        "capacity_personal": cap_personal,
        # Eventos do Google Calendar do dia (já filtrados por visibilidade).
        # Usados pela timeline do Meu Dia. Lista vazia quando o Google não responde.
        "eventos": eventos_serial,
        "hide_work": False,
        "free_time": free_time,
        # Hábitos selecionados para o Meu Dia deste dia (spec 067) — [{id, name, icon, duration_min}].
        "habitos": habitos,
    }
