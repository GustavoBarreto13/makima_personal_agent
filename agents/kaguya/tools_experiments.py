"""Camada de lógica — **Tiny Experiments** (spec 029).

Sétima peça da **camada de lógica única** da Kaguya (junto de ``tools_tasks``, ``tools_projects``,
``tools_tags``, ``tools_filters``, ``tools_kanban_views`` e ``tools_habits``). Aqui vive TODA a
regra de negócio dos experimentos; o webapp (router ``/api/tasks/experiments/*``) é uma fachada
fina sobre estas funções. **Webapp-first**: nesta fatia NENHUMA função é registrada no agente ADK
(research D6) — a fachada ``tools.py`` só re-exporta, deixando o ponto de extensão marcado.

O que é um "experimento": uma prática testável COM PRAZO ("Vou [ação] por [duração]"), com
check-ins periódicos (fez? / sensação 1–5 / nota) cuja **aderência perdoa falhas** (razão
simples, motor puro ``experiment_adherence``). Difere do hábito (contínuo, sem fim): tem
início/fim, pode ser **pausado/retomado** e encerra com uma **revisão** (veredicto +
aprendizado). Ver ``specs/029-tasks-tiny-experiments/``.

**Check-in = ocorrência.** Um experimento pode ter UMA tarefa recorrente (a série,
``tiny_experiments.series_id`` = ``tasks.series_id``) com a regra derivada dele (``fixed``,
``UNTIL`` = fim). Cada ocorrência é o check-in do seu período: concluir = "fiz"; virar o período
sem concluir = "não fiz" (a ocorrência é encerrada como ``skipped`` e a próxima nasce, ver
:func:`close_missed_experiment_occurrences`). Sem tarefa, o check-in continua manual.

Convenções (iguais às outras tools):
    - Funções de **mutação** retornam ``{"status": "ok"|"error", ...}``.
    - Funções de **listagem/leitura** retornam o dado direto (lista/dict).
    - Acesso ao banco via ``agents.db`` (psycopg2 síncrono); "hoje" em **UTC-3**.
    - Exclusão é **hard delete** (D3) — o ``ON DELETE CASCADE`` apaga os check-ins junto.

Contrato REST: ``specs/029-tasks-tiny-experiments/contracts/api-experiments.md``.
Regras/estados: ``specs/029-tasks-tiny-experiments/data-model.md``.
"""

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from agents.db import get_conn, run_select
from agents.kaguya import experiment_adherence as ADH
from agents.kaguya import experiment_analysis as EA
from agents.kaguya import recurrence as rec_engine
from agents.kaguya.goal_health import health_state
from agents.kaguya.tz import now_sp as _tz_now_sp, today_sp as _tz_today_sp

# Fuso do usuário (UTC-3). Toda derivação de "hoje" passa por aqui — nunca date.today() cru
# nem CURRENT_DATE (que seriam a data UTC do container). Regra mandatória do projeto.
_SP_TZ = ZoneInfo("America/Sao_Paulo")

# Sentinela para distinguir "campo não enviado" de "enviado como None (limpar)" no update.
_UNSET = object()

# Conjuntos válidos — validamos aqui para devolver erro amigável (400) antes do CHECK do banco.
_VALID_CADENCES = {"daily", "weekly"}
# No banco ficam os nomes de sempre; na tela eles são "Continuar", "Deixar ir" e "Mudar" (spec 113).
_VALID_VERDICTS = {"persist", "pause", "pivot"}
_VALID_COMPARE = {"better", "same", "worse"}
# Colunas persistidas de tiny_experiments (ordem estável nas respostas).
_EXP_FIELDS = [
    "id", "title", "why", "hypothesis", "cadence", "start_date", "end_date",
    "status", "paused_at", "paused_period_days", "verdict", "review",
    "goal_id", "series_id", "about_health", "review_surprise", "review_compare", "ai_reading", "closed_on",
    "close_snapshot", "created_at", "updated_at",
]
# A meta ligada entra na leitura só se não estiver na lixeira (spec 113).
_GOAL_JOIN = "LEFT JOIN goals g ON g.id = te.goal_id AND g.deleted_at IS NULL"
_GOAL_EXTRA = "g.id AS live_goal_id, g.title AS goal_title, g.value_area AS goal_area, g.about_health AS goal_health"
_EXP_COLUMNS = ", ".join(_EXP_FIELDS)
# Versão qualificada com alias `te` — usada nas queries que fazem LEFT JOIN em `goals`
# (Metas, spec 030), onde vários nomes de coluna colidem (id, title, why, status, review…).
_EXP_COLUMNS_Q = ", ".join(f"te.{f}" for f in _EXP_FIELDS)


# ─────────────────────────────────────────────────────────────────────────────
# Helpers internos
# ─────────────────────────────────────────────────────────────────────────────
def _today() -> date:
    """Retorna a data de "hoje" no fuso do usuário (UTC-3), nunca a data UTC do container."""
    return _tz_today_sp()


def _period_date(d: date, cadence: str) -> date:
    """Normaliza uma data para o início do período (segunda da semana p/ semanal). Ver motor puro."""
    return ADH.period_date_for(d, cadence)


def _serialize_experiment(row: dict, logs: Optional[list] = None, *, today: Optional[date] = None) -> dict:
    """Monta o dicionário de um experimento para a resposta: campos persistidos + derivados.

    Os campos derivados (aderência, ``logged_current``, ``days_remaining``, ``is_overdue``) vêm
    do motor puro :func:`experiment_adherence.summary`, calculados na leitura — nunca persistidos.
    Datas viram ``"YYYY-MM-DD"`` e timestamps ISO 8601 (contrato REST).

    Args:
        row: Linha de ``tiny_experiments`` (via ``run_select``).
        logs: Check-ins do experimento ``[{period_date, done, feeling, note}, ...]``. Quando
            fornecido, o campo ``logs`` (serializado) é anexado à resposta (usado no detalhe).
        today: Data de referência (padrão: hoje UTC-3).

    Returns:
        Dicionário do experimento pronto para o JSON da API.
    """
    ref = today or _today()
    # O motor só precisa de {period_date, done}; passamos os logs (ou lista vazia).
    log_rows = logs or []
    derived = ADH.summary(
        start_date=row["start_date"],
        end_date=row["end_date"],
        cadence=row["cadence"],
        status=row["status"],
        paused_at=row.get("paused_at"),
        paused_period_days=row.get("paused_period_days", 0),
        logs=[{"period_date": l["period_date"], "done": l["done"]} for l in log_rows],
        today=ref,
        closed_on=row.get("closed_on"),
    )
    # O experimento é de saúde se ele mesmo foi marcado assim ou se a meta dele é.
    own, goal = row.get("about_health"), health_state(row.get("goal_area"), row.get("goal_health"))

    out = {
        "id": row["id"],
        "title": row["title"],
        "why": row.get("why"),
        "hypothesis": row.get("hypothesis"),
        "cadence": row["cadence"],
        "start_date": row["start_date"].isoformat(),
        "end_date": row["end_date"].isoformat(),
        "status": row["status"],
        "verdict": row.get("verdict"),
        "review": row.get("review"),
        # Vínculo com uma Meta (spec 030) — opcional; `goal_title` vem do LEFT JOIN na leitura.
        "goal_id": row.get("live_goal_id"),
        "goal_title": row.get("goal_title"),
        "about_health": own,
        "is_health": True if own or goal else False if own is False or goal is False else None,
        # Respostas opcionais do fim e a leitura da IA, só se foi pedida (spec 113).
        "review_surprise": row.get("review_surprise"),
        "review_compare": row.get("review_compare"),
        "ai_reading": row.get("ai_reading"),
        "closed_on": row["closed_on"].isoformat() if row.get("closed_on") else None,
        # Série da tarefa do check-in ("check-in = ocorrência"); sem série o check-in é manual.
        "series_id": str(row["series_id"]) if row.get("series_id") else None,
        "has_task": bool(row.get("series_id")),
        # Derivados (não persistidos):
        "periods_done": derived["periods_done"],
        "periods_expected": derived["periods_expected"],
        "adherence_pct": derived["adherence_pct"],
        "logged_current": derived["logged_current"],
        "days_remaining": derived["days_remaining"],
        "is_overdue": derived["is_overdue"],
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }
    if logs is not None:
        # Detalhe: anexa os check-ins ordenados (o chamador já ordenou por period_date).
        out["logs"] = [_serialize_log(l) for l in log_rows]
        out["analysis"] = EA.analyze(log_rows, cadence=row["cadence"], done=derived["periods_done"],
                                     expected=derived["periods_expected"])
    return out


def _serialize_log(row: dict) -> dict:
    """Serializa um check-in (``tiny_experiment_logs``) para o JSON (datas como texto)."""
    return {
        "id": row["id"],
        "period_date": row["period_date"].isoformat(),
        "done": row["done"],
        "feeling": row.get("feeling"),
        "note": row.get("note"),
        "auto_logged": bool(row.get("auto_logged", False)),
        "task_id": row.get("task_id"),
    }


def _fetch_experiment(cur, experiment_id: int) -> Optional[dict]:
    """Carrega uma linha de ``tiny_experiments`` por id usando um cursor aberto (ou None)."""
    cur.execute(
        f"SELECT {_EXP_COLUMNS} FROM tiny_experiments WHERE id = %s", (experiment_id,)
    )
    row = cur.fetchone()
    if not row:
        return None
    # cursor comum devolve tupla → mapeia para dict pelos nomes das colunas.
    return dict(zip(_EXP_FIELDS, row))


# ─────────────────────────────────────────────────────────────────────────────
# Série da tarefa do check-in — regra, ocorrência viva, fechamento do "não fiz"
# ─────────────────────────────────────────────────────────────────────────────
def _rrule_for(cadence: str, start: date, end: date) -> str:
    """Regra da tarefa do check-in derivada do experimento (modo ``fixed``).

    ``daily`` → todo dia; ``weekly`` → toda semana no dia da semana do início. O fim é ``UNTIL``
    (não ``COUNT``): mudar as datas do experimento só reescreve o ``UNTIL`` da regra viva.
    """
    until = end.strftime("%Y%m%d")
    if cadence == "weekly":
        return f"FREQ=WEEKLY;BYDAY={rec_engine._WEEKDAY_CODES[start.weekday()]};UNTIL={until}"
    return f"FREQ=DAILY;UNTIL={until}"


def _period_end(d: date, cadence: str) -> date:
    """Último dia do período que contém ``d`` (o próprio dia; o domingo na semanal)."""
    return _period_date(d, cadence) + timedelta(days=6 if cadence == "weekly" else 0)


def _first_occurrence_on_or_after(cadence: str, start: date, end: date, ref: date) -> Optional[date]:
    """Primeira data da regra do experimento em ``ref`` ou depois (``None`` se já acabou)."""
    rule = rec_engine._rule(_rrule_for(cadence, start, end), start)
    nxt = rule.after(datetime(ref.year, ref.month, ref.day), inc=True)
    return nxt.date() if nxt else None


def _live_occurrence(cur, series_id) -> Optional[tuple]:
    """Ocorrência aberta da série ``(id, due_date)`` — a mais antiga se houver mais de uma."""
    cur.execute(
        "SELECT id, due_date FROM tasks WHERE series_id = %s AND parent_id IS NULL "
        "AND deleted_at IS NULL AND completed_at IS NULL ORDER BY due_date NULLS LAST, id LIMIT 1",
        (str(series_id),),
    )
    return cur.fetchone()


def _write_series_rule(cur, task_id: int, rrule: str, anchor: date) -> None:
    """Grava a regra do experimento na ocorrência viva (modo ``fixed``, âncora = início)."""
    cur.execute(
        """
        INSERT INTO task_recurrences (task_id, rrule, mode, anchor_date, active)
        VALUES (%s, %s, 'fixed', %s, TRUE)
        ON CONFLICT (task_id) DO UPDATE
            SET rrule = EXCLUDED.rrule, mode = 'fixed', anchor_date = EXCLUDED.anchor_date, active = TRUE
        """,
        (task_id, rrule, anchor),
    )


def _skip_occurrence_on_cursor(cur, task_id: int, due: Optional[date]) -> Optional[dict]:
    """Encerra uma ocorrência como "não fiz" e gera a próxima da série (mesma transação).

    A ocorrência ganha ``completed_at`` + ``skipped`` (sai das listas abertas, mas não conta como
    feita); as subtarefas abertas são fechadas junto. A próxima é calculada a partir do próprio
    vencimento, avançando uma ocorrência por vez.
    """
    from agents.kaguya.tools_tasks import (  # noqa: PLC0415 — lazy contra ciclo
        _DESCENDANTS_CTE, _generate_next_occurrence, _log_activity,
    )
    cur.execute(
        _DESCENDANTS_CTE + "UPDATE tasks SET completed_at = now(), updated_at = now() "
        "WHERE id IN (SELECT id FROM d) AND completed_at IS NULL",
        (task_id,),
    )
    cur.execute(
        "UPDATE tasks SET completed_at = now(), skipped = TRUE, updated_at = now() WHERE id = %s",
        (task_id,),
    )
    _log_activity(cur, task_id, "skipped", to_value=due)
    return _generate_next_occurrence(cur, task_id, completed_on=due)


# "Hoje" em que o fechamento preguiçoso já rodou neste processo (o job das 00:05 é a via principal).
_last_close_day: Optional[date] = None


def close_missed_experiment_occurrences(today: Optional[date] = None, *, force: bool = False) -> dict:
    """Fecha as ocorrências cujo período já passou sem conclusão: o período vira "não fiz".

    Para cada experimento ativo/pausado com série, enquanto a ocorrência aberta tiver o período
    encerrado (diária: antes de hoje; semanal: semana anterior), grava o check-in ``done=False``
    (sem sobrescrever um registro existente), encerra a ocorrência como ``skipped`` e gera a
    próxima. Experimento **pausado** só avança a série, sem registrar (o período pausado já sai
    da aderência). Idempotente; roda no job ``experiment_missed`` (00:05) e preguiçosamente na
    leitura (uma vez por dia por processo, ou sempre com ``force``).

    Returns:
        ``{"status": "ok", "skipped": int, "generated": [task_id, ...]}``.
    """
    global _last_close_day
    ref = today or _today()
    if not force and today is None and _last_close_day == ref:
        return {"status": "ok", "skipped": 0, "generated": []}

    skipped, touched = 0, []
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, cadence, start_date, end_date, status, series_id FROM tiny_experiments "
                "WHERE series_id IS NOT NULL AND status IN ('active', 'paused') ORDER BY id"
            )
            for exp_id, cadence, start, end, status, series_id in cur.fetchall():
                for _ in range(400):  # teto: nunca um laço infinito se a série estiver estranha
                    live = _live_occurrence(cur, series_id)
                    if not live or live[1] is None or _period_end(live[1], cadence) >= ref:
                        break
                    task_id, due = live
                    if status == "active" and start <= due <= end:
                        cur.execute(
                            """
                            INSERT INTO tiny_experiment_logs (experiment_id, period_date, done, auto_logged, task_id)
                            VALUES (%s, %s, FALSE, TRUE, %s)
                            ON CONFLICT (experiment_id, period_date) DO NOTHING
                            """,
                            (exp_id, _period_date(due, cadence), task_id),
                        )
                    gen = _skip_occurrence_on_cursor(cur, task_id, due)
                    skipped += 1
                    touched.append(task_id)
                    if not gen:
                        break
                    touched.append(gen["generated_task_id"])
    if today is None:
        _last_close_day = ref
    _push_tasks(touched)
    return {"status": "ok", "skipped": skipped, "generated": touched}


def _lazy_close() -> None:
    """Fechamento preguiçoso na leitura: nunca derruba a tela se algo der errado."""
    try:
        close_missed_experiment_occurrences()
    except Exception:  # noqa: BLE001 — leitura não pode falhar por causa do fechamento
        pass


def _push_tasks(task_ids: list) -> None:
    """Espelha as tarefas tocadas no Google Calendar (best-effort, fora da transação)."""
    if not task_ids:
        return
    try:
        from agents.kaguya import gcal_sync as _gs  # noqa: PLC0415
        for tid in dict.fromkeys(task_ids):
            _gs.push_task(tid)
    except Exception:  # noqa: BLE001
        pass


def _checkin_from_occurrence_on_cursor(cur, task_id: int) -> list[int]:
    """Concluir uma ocorrência da série de um experimento ativo = check-in "fiz" do período DELA.

    Chamada por ``_complete_task_on_cursor`` (mesma transação). O período é o do ``due_date`` da
    ocorrência (concluir atrasado marca o dia certo), não o de hoje. Preserva sensação e nota.

    Returns:
        Ids dos experimentos que receberam o check-in.
    """
    cur.execute("SELECT series_id, due_date FROM tasks WHERE id = %s", (task_id,))
    row = cur.fetchone()
    if not row or row[0] is None:
        return []
    series_id, due = row
    d = due or _today()
    cur.execute(
        "SELECT id, cadence, start_date, end_date FROM tiny_experiments "
        "WHERE series_id = %s AND status = 'active'",
        (str(series_id),),
    )
    synced = []
    for exp_id, cadence, start, end in cur.fetchall():
        if not (start <= d <= end):
            continue
        cur.execute(
            """
            INSERT INTO tiny_experiment_logs (experiment_id, period_date, done, auto_logged, task_id)
            VALUES (%s, %s, TRUE, TRUE, %s)
            ON CONFLICT (experiment_id, period_date)
            DO UPDATE SET done = TRUE, task_id = EXCLUDED.task_id, updated_at = now()
            """,
            (exp_id, _period_date(d, cadence), task_id),
        )
        synced.append(exp_id)
    return synced


def _undo_checkin_on_cursor(cur, task_id: int) -> None:
    """Reabrir a ocorrência desfaz o check-in que ela gerou.

    Sem sensação nem nota, o registro some (o período volta a "sem registro"); com reflexão, o
    texto é preservado e o período vira "não fiz" até a ocorrência ser concluída de novo.
    """
    cur.execute(
        "DELETE FROM tiny_experiment_logs WHERE task_id = %s AND feeling IS NULL AND note IS NULL",
        (task_id,),
    )
    cur.execute(
        "UPDATE tiny_experiment_logs SET done = FALSE, updated_at = now() WHERE task_id = %s",
        (task_id,),
    )


def _task_summary(cur, series_id) -> Optional[dict]:
    """Resumo da tarefa do check-in para a UI: a ocorrência aberta (ou a última, se a série acabou)."""
    if not series_id:
        return None
    cur.execute(
        """
        SELECT t.id, t.title, t.due_date, t.due_time, t.completed_at, t.project_id, p.name,
               r.rrule, r.active
        FROM tasks t
        LEFT JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN task_recurrences r ON r.task_id = t.id
        WHERE t.series_id = %s AND t.parent_id IS NULL AND t.deleted_at IS NULL
        ORDER BY (t.completed_at IS NOT NULL), t.due_date DESC NULLS LAST, t.id DESC
        LIMIT 1
        """,
        (str(series_id),),
    )
    r = cur.fetchone()
    if not r:
        return None
    tid, title, due, due_time, completed_at, project_id, project_name, rrule, active = r
    return {
        "id": tid,
        "title": title,
        "due_date": due.isoformat() if due else None,
        "due_time": due_time.strftime("%H:%M") if due_time else None,
        "completed": completed_at is not None,
        "project_id": project_id,
        "project_name": project_name,
        "recurrence_text": rec_engine.describe_rrule(rrule) if rrule and active else None,
    }


# ─────────────────────────────────────────────────────────────────────────────
# CRUD de experimentos (US1)
# ─────────────────────────────────────────────────────────────────────────────
def create_experiment(
    title: str,
    start_date: str,
    end_date: str,
    why: Optional[str] = None,
    hypothesis: Optional[str] = None,
    cadence: str = "daily",
    create_task: bool = False,
    task_title: Optional[str] = None,
    due_time: Optional[str] = None,
    project_id: Optional[int] = None,
    goal_id: Optional[int] = None,
    about_health: Optional[bool] = None,
) -> dict:
    """Cria um experimento novo (US1) — opcionalmente já com a tarefa do check-in.

    Com ``create_task=True``, na MESMA transação cria a tarefa recorrente cujas ocorrências são
    os check-ins: "vou acordar cedo por 5 dias" (diário, 07→11/12) vira uma tarefa que acontece 5
    vezes, uma por dia. A regra é ``fixed`` com ``UNTIL`` no fim do experimento (semanal: no dia da
    semana do início); a tarefa e o experimento ganham o mesmo ``series_id``.

    Args:
        title: A fórmula "Vou [ação] por [duração]" (obrigatória).
        start_date: Início em ``"AAAA-MM-DD"``.
        end_date: Fim em ``"AAAA-MM-DD"`` (≥ ``start_date``).
        why: Porquê/motivação (opcional).
        hypothesis: "talvez se eu __, então __" (opcional).
        cadence: ``"daily"`` (padrão) ou ``"weekly"``.
        create_task: Se ``True``, cria a tarefa do check-in junto.
        task_title: Título da tarefa (padrão: a fórmula do experimento).
        due_time: Horário das ocorrências ``"HH:MM"`` (opcional).
        project_id: Lista da tarefa (padrão: Inbox).
        goal_id: Meta (ou rascunho) a que ele pertence (opcional).
        about_health: Se é sobre saúde (``None`` = não perguntado). Os dados de saúde não saem da Makima.

    Returns:
        ``{"status": "ok", "id": <int>, "task_id"?: <int>}`` ou ``{"status": "error", ...}``.
    """
    titulo = (title or "").strip()
    if not titulo:
        return {"status": "error", "message": "A fórmula do experimento não pode ser vazia."}
    if cadence not in _VALID_CADENCES:
        return {"status": "error", "message": "Cadência inválida: use 'daily' ou 'weekly'."}
    try:
        sd = date.fromisoformat(start_date)
        ed = date.fromisoformat(end_date)
    except (TypeError, ValueError):
        return {"status": "error", "message": "Datas inválidas: use o formato AAAA-MM-DD."}
    if ed < sd:
        return {"status": "error", "message": "Data de fim antes do início."}
    if due_time and not create_task:
        due_time = None

    task_id = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            if goal_id is not None:
                cur.execute("SELECT 1 FROM goals WHERE id = %s AND deleted_at IS NULL", (goal_id,))
                if not cur.fetchone():
                    return {"status": "error", "message": "Meta não encontrada."}
            series_id = str(uuid.uuid4()) if create_task else None
            cur.execute(
                """
                INSERT INTO tiny_experiments (title, why, hypothesis, cadence, start_date, end_date, series_id,
                                              goal_id, about_health)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (titulo, why, hypothesis, cadence, sd, ed, series_id, goal_id, about_health),
            )
            exp_id = cur.fetchone()[0]
            if create_task:
                res = _insert_checkin_task(
                    cur, (task_title or "").strip() or titulo, sd, due_time, project_id, series_id,
                )
                if res.get("status") == "error":
                    conn.rollback()
                    return res
                task_id = res["id"]
                _write_series_rule(cur, task_id, _rrule_for(cadence, sd, ed), sd)

    _push_tasks([task_id] if task_id else [])
    out = {"status": "ok", "id": exp_id, "message": f"Experimento '{titulo}' criado."}
    if task_id:
        out["task_id"] = task_id
        out["message"] = f"Experimento '{titulo}' criado, com a tarefa do check-in."
    return out


def _insert_checkin_task(cur, title: str, due: date, due_time: Optional[str],
                         project_id: Optional[int], series_id: str) -> dict:
    """Insere a 1ª ocorrência da tarefa do check-in (lista escolhida ou Inbox, fim da lista)."""
    from agents.kaguya.tools_tasks import (  # noqa: PLC0415 — lazy contra ciclo
        _POSITION_STEP, _first_column_id, _get_inbox_id, _log_activity,
    )
    if project_id is not None:
        cur.execute("SELECT id FROM task_projects WHERE id = %s AND archived_at IS NULL", (project_id,))
        if not cur.fetchone():
            return {"status": "error", "message": "Lista não encontrada."}
    else:
        project_id = _get_inbox_id(cur)
    if due_time:
        try:
            datetime.strptime(due_time, "%H:%M")
        except ValueError:
            return {"status": "error", "message": "Horário inválido: use HH:MM."}
    cur.execute(
        "SELECT COALESCE(MAX(position), 0) + %s FROM tasks WHERE project_id = %s AND parent_id IS NULL",
        (_POSITION_STEP, project_id),
    )
    position = cur.fetchone()[0]
    cur.execute(
        """
        INSERT INTO tasks (project_id, column_id, title, type, priority, due_date, due_time, position, series_id)
        VALUES (%s, %s, %s, 'task', 0, %s, %s, %s, %s)
        RETURNING id
        """,
        (project_id, _first_column_id(cur, project_id), title, due, due_time or None, position, series_id),
    )
    tid = cur.fetchone()[0]
    _log_activity(cur, tid, "created", to_value=project_id)
    return {"status": "ok", "id": tid}


def attach_experiment_task(experiment_id: int, task_id: int) -> dict:
    """Usa uma tarefa existente como a tarefa do check-in do experimento.

    A repetição da tarefa passa a ser a do experimento (``fixed``, ``UNTIL`` no fim) e o
    vencimento vai para o 1º período a partir de hoje (ou do início). Um experimento tem no
    máximo uma tarefa.

    Args:
        experiment_id: Id do experimento (ativo ou pausado, ainda sem tarefa).
        task_id: Id da tarefa (aberta, de nível raiz).

    Returns:
        Dicionário de status.
    """
    global _last_close_day
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] == "completed":
                return {"status": "error", "message": "Este experimento já foi concluído."}
            if exp["series_id"]:
                return {"status": "error", "message": "Este experimento já tem a tarefa do check-in."}
            cur.execute(
                "SELECT series_id, parent_id, completed_at, deleted_at, start_at, end_at FROM tasks WHERE id = %s", (task_id,)
            )
            t = cur.fetchone()
            if not t or t[3] is not None or t[2] is not None:
                return {"status": "error", "message": "Tarefa não encontrada ou já concluída."}
            if t[1] is not None:
                return {"status": "error", "message": "Subtarefas não podem ser o check-in de um experimento."}
            series_id = str(t[0]) if t[0] else str(uuid.uuid4())
            start_at, end_at = t[4], t[5]
            cur.execute(
                "SELECT 1 FROM tiny_experiments WHERE series_id = %s AND id <> %s", (series_id, experiment_id)
            )
            if cur.fetchone():
                return {"status": "error", "message": "Esta tarefa já é o check-in de outro experimento."}
            due = _first_occurrence_on_or_after(
                exp["cadence"], exp["start_date"], exp["end_date"], max(exp["start_date"], _today()),
            )
            if due is None:
                return {"status": "error", "message": "O experimento já terminou — não há mais períodos."}
            new_start = start_at
            new_end = end_at
            if start_at is not None:
                start_local = start_at.astimezone(_SP_TZ) if start_at.tzinfo is not None else start_at
                delta = timedelta(days=(due - start_local.date()).days)
                new_start = start_local + delta
                if end_at is not None:
                    end_local = end_at.astimezone(_SP_TZ) if end_at.tzinfo is not None else end_at
                    new_end = new_start + (end_local - start_local)
            cur.execute(
                "UPDATE tasks SET series_id = %s, due_date = %s, start_at = %s, end_at = %s, updated_at = now() WHERE id = %s",
                (series_id, due, new_start, new_end, task_id),
            )
            _write_series_rule(cur, task_id, _rrule_for(exp["cadence"], exp["start_date"], exp["end_date"]),
                               exp["start_date"])
            cur.execute(
                "UPDATE tiny_experiments SET series_id = %s, updated_at = now() WHERE id = %s",
                (series_id, experiment_id),
            )
    _last_close_day = None
    _push_tasks([task_id])
    return {"status": "ok", "id": experiment_id, "task_id": task_id,
            "message": "A tarefa agora é o check-in do experimento."}


def detach_experiment_task(experiment_id: int) -> dict:
    """Desfaz o vínculo com a tarefa do check-in (a tarefa e a repetição dela continuam).

    Os check-ins já registrados ficam; daqui em diante o check-in volta a ser manual.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE tiny_experiments SET series_id = NULL, updated_at = now() "
                "WHERE id = %s AND series_id IS NOT NULL",
                (experiment_id,),
            )
            if cur.rowcount == 0:
                return {"status": "error", "message": "Este experimento não tem tarefa vinculada."}
    return {"status": "ok", "id": experiment_id, "message": "Tarefa desvinculada do experimento."}


def get_task_experiment(task_id: int) -> dict:
    """O experimento de que esta tarefa é o check-in, e os experimentos que ainda não têm tarefa.

    Alimenta a seção "Experimento" do painel da tarefa. É uma **leitura**.

    Returns:
        ``{"experiment": {"id", "title", "status", "cadence"} | None, "available": [...]}``.
    """
    rows = run_select(
        """
        SELECT te.id, te.title, te.status, te.cadence, te.start_date, te.end_date
        FROM tasks t JOIN tiny_experiments te ON te.series_id = t.series_id
        WHERE t.id = %(t)s AND t.series_id IS NOT NULL
        ORDER BY te.id DESC LIMIT 1
        """,
        {"t": task_id},
    )
    experiment = None
    if rows:
        r = rows[0]
        experiment = {"id": r["id"], "title": r["title"], "status": r["status"], "cadence": r["cadence"],
                      "start_date": r["start_date"].isoformat(), "end_date": r["end_date"].isoformat()}
    available = [] if experiment else [
        {"id": r["id"], "title": r["title"], "status": r["status"], "cadence": r["cadence"],
         "start_date": r["start_date"].isoformat(), "end_date": r["end_date"].isoformat()}
        for r in run_select(
            """
            SELECT id, title, status, cadence, start_date, end_date FROM tiny_experiments
            WHERE series_id IS NULL AND status <> 'completed' AND end_date >= %(hoje)s
            ORDER BY start_date DESC, id DESC
            """,
            {"hoje": _today()},
        )
    ]
    return {"experiment": experiment, "available": available}


def list_experiments(include_completed: bool = False) -> list:
    """Lista os experimentos, já com os campos derivados (aderência etc.) e "hoje" em UTC-3.

    Por padrão traz só os ativos/pausados (usa o índice parcial ``idx_tiny_experiments_open``);
    ``include_completed=True`` inclui os concluídos. Antes de ler, fecha os períodos vencidos das
    tarefas de check-in (preguiçoso). Carrega TODOS os check-ins numa única query (evita N+1).

    Args:
        include_completed: Se ``True``, inclui também os experimentos concluídos.

    Returns:
        Lista de dicionários de experimento (ver :func:`_serialize_experiment`), cada um com
        ``task`` (a ocorrência aberta da tarefa do check-in, ou ``None``). É uma **listagem**.
    """
    _lazy_close()
    where = "" if include_completed else "WHERE te.status <> 'completed'"
    exps = run_select(
        f"""
        SELECT {_EXP_COLUMNS_Q}, {_GOAL_EXTRA}
        FROM tiny_experiments te
        {_GOAL_JOIN}
        {where}
        ORDER BY (te.status = 'completed'), te.start_date DESC, te.id DESC
        """
    )
    if not exps:
        return []

    ids = [e["id"] for e in exps]
    logs = run_select(
        """
        SELECT id, experiment_id, period_date, done, feeling, note, auto_logged, task_id
        FROM tiny_experiment_logs
        WHERE experiment_id = ANY(%(ids)s)
        ORDER BY period_date
        """,
        {"ids": ids},
    )
    by_exp: dict[int, list] = {e["id"]: [] for e in exps}
    for l in logs:
        by_exp[l["experiment_id"]].append(l)

    # Ocorrência aberta de cada série numa query só (para "Fiz hoje" concluir a tarefa certa).
    series = [str(e["series_id"]) for e in exps if e.get("series_id")]
    live: dict[str, dict] = {}
    if series:
        for r in run_select(
            """
            SELECT DISTINCT ON (series_id) series_id, id, due_date
            FROM tasks
            WHERE series_id::text = ANY(%(s)s) AND parent_id IS NULL
              AND deleted_at IS NULL AND completed_at IS NULL
            ORDER BY series_id, due_date NULLS LAST, id
            """,
            {"s": series},
        ):
            live[str(r["series_id"])] = {
                "id": r["id"], "due_date": r["due_date"].isoformat() if r["due_date"] else None,
            }

    hoje = _today()
    out = []
    for e in exps:
        item = _serialize_experiment(e, by_exp[e["id"]], today=hoje)
        item.pop("logs", None)
        item.pop("analysis", None)
        item["task"] = live.get(str(e["series_id"])) if e.get("series_id") else None
        out.append(item)
    return out


def get_experiment(experiment_id: int) -> dict:
    """Busca um experimento com os derivados, os check-ins (``logs``), a linha do tempo e a tarefa.

    ``periods`` é a linha do tempo de ``start..end`` (motor puro :func:`experiment_adherence.timeline`:
    ``done | missed | today | future | paused | empty``); ``task`` é o resumo da tarefa do check-in
    (ou ``None`` quando o check-in é manual). Fecha antes os períodos vencidos (preguiçoso).

    Args:
        experiment_id: Id do experimento.

    Returns:
        Dicionário do experimento, ou ``{"status": "error", ...}`` se não existir.
    """
    _lazy_close()
    rows = run_select(
        f"""
        SELECT {_EXP_COLUMNS_Q}, {_GOAL_EXTRA}
        FROM tiny_experiments te
        {_GOAL_JOIN}
        WHERE te.id = %(id)s
        """,
        {"id": experiment_id},
    )
    if not rows:
        return {"status": "error", "message": "Experimento não encontrado."}
    row = rows[0]
    logs = run_select(
        """
        SELECT id, experiment_id, period_date, done, feeling, note, auto_logged, task_id
        FROM tiny_experiment_logs
        WHERE experiment_id = %(id)s
        ORDER BY period_date
        """,
        {"id": experiment_id},
    )
    hoje = _today()
    out = _serialize_experiment(row, logs, today=hoje)
    out["periods"] = ADH.timeline(
        start_date=row["start_date"], end_date=row["end_date"], cadence=row["cadence"],
        status=row["status"], paused_at=row.get("paused_at"), logs=logs, today=hoje,
    )
    with get_conn() as conn:
        with conn.cursor() as cur:
            out["task"] = _task_summary(cur, row.get("series_id"))
    return out


def update_experiment(
    experiment_id: int,
    title=_UNSET,
    why=_UNSET,
    hypothesis=_UNSET,
    cadence=_UNSET,
    start_date=_UNSET,
    end_date=_UNSET,
    about_health=_UNSET,
) -> dict:
    """Edita um experimento (PATCH parcial — só os campos enviados são aplicados).

    Usa a sentinela :data:`_UNSET` para distinguir "não enviado" de "enviado como None"
    (``why``/``hypothesis`` podem ser limpos com ``None``). Datas e cadência, quando enviadas,
    são revalidadas considerando os valores finais. Com tarefa do check-in, mudar datas ou
    cadência reescreve a regra da ocorrência aberta (novo ``UNTIL``/dia da semana).

    Returns:
        Dicionário de status. Erro se nada mudar, algo for inválido ou o id não existir.
    """
    atual = run_select(
        "SELECT start_date, end_date, cadence, series_id FROM tiny_experiments WHERE id = %(id)s",
        {"id": experiment_id},
    )
    if not atual:
        return {"status": "error", "message": "Experimento não encontrado."}
    cur_row = atual[0]

    sets, params = [], {"id": experiment_id}
    final_cad = cur_row["cadence"]
    sd, ed = cur_row["start_date"], cur_row["end_date"]

    if title is not _UNSET:
        t = (title or "").strip()
        if not t:
            return {"status": "error", "message": "A fórmula do experimento não pode ser vazia."}
        sets.append("title = %(title)s"); params["title"] = t
    if why is not _UNSET:
        sets.append("why = %(why)s"); params["why"] = why
    if hypothesis is not _UNSET:
        sets.append("hypothesis = %(hyp)s"); params["hyp"] = hypothesis
    if about_health is not _UNSET:
        sets.append("about_health = %(health)s"); params["health"] = about_health
    if cadence is not _UNSET:
        if cadence not in _VALID_CADENCES:
            return {"status": "error", "message": "Cadência inválida: use 'daily' ou 'weekly'."}
        sets.append("cadence = %(cad)s"); params["cad"] = cadence
        final_cad = cadence

    if start_date is not _UNSET or end_date is not _UNSET:
        try:
            sd = date.fromisoformat(start_date) if start_date is not _UNSET else sd
            ed = date.fromisoformat(end_date) if end_date is not _UNSET else ed
        except (TypeError, ValueError):
            return {"status": "error", "message": "Datas inválidas: use o formato AAAA-MM-DD."}
        if ed < sd:
            return {"status": "error", "message": "Data de fim antes do início."}
        if start_date is not _UNSET:
            sets.append("start_date = %(sd)s"); params["sd"] = sd
        if end_date is not _UNSET:
            sets.append("end_date = %(ed)s"); params["ed"] = ed

    if not sets:
        return {"status": "error", "message": "Nada para atualizar."}

    rule_changed = cur_row["series_id"] and (
        cadence is not _UNSET or start_date is not _UNSET or end_date is not _UNSET
    )
    touched = []
    sets.append("updated_at = now()")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE tiny_experiments SET {', '.join(sets)} WHERE id = %(id)s", params
            )
            if cur.rowcount == 0:
                return {"status": "error", "message": "Experimento não encontrado."}
            if rule_changed:
                live = _live_occurrence(cur, cur_row["series_id"])
                if live:
                    task_id, due = live
                    # Ocorrência fora do novo intervalo (ou do dia da semana) vai para o 1º período válido.
                    ref = max(sd, _today())
                    if due and due > ref:
                        ref = due
                    nxt = _first_occurrence_on_or_after(final_cad, sd, ed, ref)
                    if nxt and nxt != due:
                        # O horário reservado da ocorrência acompanha a data nova. Import aqui dentro: os dois módulos se usam.
                        from agents.kaguya.tools_tasks import block_to_day_sql  # noqa: PLC0415
                        cur.execute(
                            f"UPDATE tasks SET due_date = %(day)s, {block_to_day_sql()}, updated_at = now() WHERE id = %(id)s",
                            {"day": nxt, "id": task_id},
                        )
                    _write_series_rule(cur, task_id, _rrule_for(final_cad, sd, ed), sd)
                    touched.append(task_id)
    _push_tasks(touched)
    return {"status": "ok", "message": "Experimento atualizado."}


def delete_experiment(experiment_id: int, with_task: bool = False) -> dict:
    """Exclui um experimento (**hard delete** — D3); o ``ON DELETE CASCADE`` apaga os check-ins.

    A tarefa do check-in fica (com a repetição limitada ao fim do experimento): excluir o
    experimento nunca apaga tarefas. A exceção é ``with_task=True``, usado pelo Desfazer da criação:
    aí a tarefa que nasceu junto também vai para a lixeira.
    """
    removed = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tiny_experiments WHERE id = %s RETURNING series_id", (experiment_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Experimento não encontrado."}
            if with_task and row[0]:
                removed = _trash_live_task(cur, row[0])
    _remove_event(removed)
    return {"status": "ok", "message": "Experimento excluído."}


# ─────────────────────────────────────────────────────────────────────────────
# Check-ins (o tracker) — US1
# ─────────────────────────────────────────────────────────────────────────────
def log_experiment(
    experiment_id: int,
    period_date: str,
    done: bool,
    feeling: Optional[int] = None,
    note: Optional[str] = None,
) -> dict:
    """Registra (ou corrige) o check-in de um período — **upsert** por ``(experiment_id, period_date)``.

    Há **um único check-in por período**. Backfill aceito dentro de ``[start_date, end_date]``; na
    cadência semanal a data é normalizada para a **segunda-feira**.

    Com tarefa do check-in, a ocorrência do período acompanha: "fiz" num período que ainda tem a
    ocorrência aberta a **conclui**; "não fiz" a encerra como pulada (e a próxima nasce); corrigir um
    período já fechado só troca o ``skipped`` da ocorrência (feita ↔ não feita).

    Args:
        experiment_id: Id do experimento.
        period_date: Dia do check-in em ``"AAAA-MM-DD"`` (dentro do intervalo do experimento).
        done: Fez? (obrigatório).
        feeling: Sensação 1–5 (opcional).
        note: Nota livre (opcional).

    Returns:
        ``{"status": "ok", ...}`` ou ``{"status": "error", "message": ...}``.
    """
    if feeling is not None and not (1 <= feeling <= 5):
        return {"status": "error", "message": "Sensação inválida: use um valor de 1 a 5."}
    try:
        d = date.fromisoformat(period_date)
    except (TypeError, ValueError):
        return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}

    touched = []
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if d < exp["start_date"] or d > exp["end_date"]:
                return {"status": "error", "message": "Data fora do período do experimento."}
            pd = _period_date(d, exp["cadence"])
            cur.execute(
                """
                INSERT INTO tiny_experiment_logs (experiment_id, period_date, done, feeling, note, auto_logged)
                VALUES (%s, %s, %s, %s, %s, FALSE)
                ON CONFLICT (experiment_id, period_date)
                DO UPDATE SET done = EXCLUDED.done, feeling = EXCLUDED.feeling,
                              note = EXCLUDED.note, auto_logged = FALSE, updated_at = now()
                RETURNING task_id
                """,
                (experiment_id, pd, done, feeling, note),
            )
            log_task = cur.fetchone()[0]
            if exp["series_id"]:
                touched = _sync_occurrence_with_log(cur, exp, pd, done, log_task)
    _push_tasks(touched)
    return {"status": "ok", "id": experiment_id, "message": "Check-in registrado."}


def _sync_occurrence_with_log(cur, exp: dict, pd: date, done: bool, log_task: Optional[int]) -> list:
    """Deixa a ocorrência do período coerente com o check-in corrigido à mão (mesma transação)."""
    from agents.kaguya.tools_tasks import _complete_task_on_cursor  # noqa: PLC0415 — lazy contra ciclo
    p_end = _period_end(pd, exp["cadence"])
    live = _live_occurrence(cur, exp["series_id"])
    if live and live[1] is not None and pd <= live[1] <= p_end:
        task_id, due = live
        cur.execute("UPDATE tiny_experiment_logs SET task_id = %s WHERE experiment_id = %s AND period_date = %s",
                    (task_id, exp["id"], pd))
        if done:
            res = _complete_task_on_cursor(cur, task_id, cascade=True)
        else:
            res = _skip_occurrence_on_cursor(cur, task_id, due) or {}
        nxt = res.get("generated_task_id")
        return [task_id] + ([nxt] if nxt else [])
    # Período já fechado: a ocorrência dele (pelo vínculo do log ou pelo vencimento) troca de lado.
    task_id = log_task
    if task_id is None:
        cur.execute(
            "SELECT id FROM tasks WHERE series_id = %s AND parent_id IS NULL AND deleted_at IS NULL "
            "AND completed_at IS NOT NULL AND due_date BETWEEN %s AND %s ORDER BY id DESC LIMIT 1",
            (str(exp["series_id"]), pd, p_end),
        )
        r = cur.fetchone()
        task_id = r[0] if r else None
    if task_id is None:
        return []
    cur.execute("UPDATE tasks SET skipped = %s, updated_at = now() WHERE id = %s AND completed_at IS NOT NULL",
                (not done, task_id))
    cur.execute("UPDATE tiny_experiment_logs SET task_id = %s WHERE experiment_id = %s AND period_date = %s",
                (task_id, exp["id"], pd))
    return [task_id]


def remove_log(experiment_id: int, period_date: str) -> dict:
    """Remove o check-in de um período (desfaz o registro). A ocorrência da tarefa não muda."""
    try:
        d = date.fromisoformat(period_date)
    except (TypeError, ValueError):
        return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            pd = _period_date(d, exp["cadence"])
            cur.execute(
                "DELETE FROM tiny_experiment_logs WHERE experiment_id = %s AND period_date = %s",
                (experiment_id, pd),
            )
            if cur.rowcount == 0:
                return {"status": "error", "message": "Não havia check-in nesse período."}
    return {"status": "ok", "id": experiment_id, "message": "Check-in removido."}


# ─────────────────────────────────────────────────────────────────────────────
# Pausar / retomar — US1 (D4)
# ─────────────────────────────────────────────────────────────────────────────
def pause_experiment(experiment_id: int) -> dict:
    """Pausa um experimento ativo (``active → paused``): grava ``paused_at = hoje`` (D4).

    Some do "Meu Dia" enquanto pausado. Com tarefa do check-in, os períodos que passarem na pausa
    avançam a série sem registrar "não fiz".
    """
    hoje = _today()
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] != "active":
                return {"status": "error", "message": "Só é possível pausar um experimento ativo."}
            cur.execute(
                "UPDATE tiny_experiments SET status = 'paused', paused_at = %s, updated_at = now() "
                "WHERE id = %s",
                (hoje, experiment_id),
            )
    return {"status": "ok", "id": experiment_id, "message": "Experimento pausado."}


def resume_experiment(experiment_id: int) -> dict:
    """Retoma um experimento pausado (``paused → active``): acumula os dias pausados (D4)."""
    hoje = _today()
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] != "paused":
                return {"status": "error", "message": "O experimento não está pausado."}
            dias = (hoje - exp["paused_at"]).days if exp["paused_at"] else 0
            cur.execute(
                "UPDATE tiny_experiments SET status = 'active', paused_at = NULL, "
                "paused_period_days = paused_period_days + %s, updated_at = now() WHERE id = %s",
                (max(0, dias), experiment_id),
            )
    return {"status": "ok", "id": experiment_id, "message": "Experimento retomado."}


# ─────────────────────────────────────────────────────────────────────────────
# Revisão / encerramento — US2
# ─────────────────────────────────────────────────────────────────────────────
def _trash_live_task(cur, series_id) -> Optional[int]:
    """Encerrar a série do check-in: a ocorrência aberta vai para a lixeira e a repetição desliga.

    Returns:
        Id da tarefa enviada para a lixeira, ou ``None`` se não havia ocorrência aberta.
    """
    live = _live_occurrence(cur, series_id)
    if not live:
        return None
    cur.execute("UPDATE task_recurrences SET active = FALSE WHERE task_id = %s", (live[0],))
    cur.execute("UPDATE tasks SET deleted_at = now(), updated_at = now() WHERE id = %s", (live[0],))
    return live[0]


def _remove_event(task_id: Optional[int]) -> None:
    """Tirar o espelho da tarefa do Google Calendar (acessório: falhar aqui não atrapalha nada)."""
    if not task_id:
        return
    try:
        from agents.kaguya import gcal_sync as _gs  # noqa: PLC0415
        _gs.remove_task_event(task_id)
    except Exception:  # noqa: BLE001
        pass


def review_experiment(experiment_id: int, verdict: str, review: Optional[str] = None,
                      surprise: Optional[str] = None, compare: Optional[str] = None) -> dict:
    """Encerra um experimento. Quem escolhe o caminho é o usuário; nenhum texto é obrigatório.

    Se estiver pausado, fecha o intervalo de pausa antes da conta final. Com tarefa do check-in, a série
    acaba: a ocorrência aberta vai para a lixeira e a regra é desativada. Guarda uma foto de como tudo
    estava, para :func:`reopen_experiment` desfazer.

    Args:
        experiment_id: Id do experimento.
        verdict: ``"persist"`` (continuar) | ``"pivot"`` (mudar) | ``"pause"`` (deixar ir).
        review: O que aprendeu (opcional).
        surprise: O que surpreendeu (opcional).
        compare: Fazer foi ``"better"``, ``"same"`` ou ``"worse"`` do que imaginava (opcional).

    Returns:
        Dicionário de status.
    """
    if verdict not in _VALID_VERDICTS:
        return {"status": "error", "message": "Escolha inválida: use persist, pause ou pivot."}
    if compare is not None and compare not in _VALID_COMPARE:
        return {"status": "error", "message": "Comparação inválida: use better, same ou worse."}
    hoje = _today()
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] == "completed":
                return {"status": "error", "message": "Este experimento já foi concluído."}
            extra_pausa = 0
            if exp["status"] == "paused" and exp["paused_at"]:
                extra_pausa = max(0, (hoje - exp["paused_at"]).days)
            removed = _trash_live_task(cur, exp["series_id"]) if exp["series_id"] else None
            snapshot = {
                "status": exp["status"], "paused_period_days": exp["paused_period_days"], "task_id": removed,
                "paused_at": exp["paused_at"].isoformat() if exp["paused_at"] else None,
            }
            cur.execute(
                """
                UPDATE tiny_experiments
                SET status = 'completed', verdict = %s, review = %s, review_surprise = %s, review_compare = %s,
                    paused_at = NULL, paused_period_days = paused_period_days + %s, closed_on = %s,
                    close_snapshot = %s, updated_at = now()
                WHERE id = %s
                """,
                (verdict, review, surprise, compare, extra_pausa, hoje, json.dumps(snapshot), experiment_id),
            )
    _remove_event(removed)
    return {"status": "ok", "id": experiment_id, "message": "Experimento concluído."}


def reopen_experiment(experiment_id: int) -> dict:
    """Reabre um experimento encerrado (Desfazer): volta a situação, a pausa e a tarefa de antes.

    Os registros nunca saem do lugar e as respostas escritas continuam guardadas. A tarefa só volta se foi
    o próprio encerramento que a mandou para a lixeira.

    Args:
        experiment_id: Id do experimento.

    Returns:
        Dicionário de status (erro se ele não estiver encerrado).
    """
    global _last_close_day
    task_id = None
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] != "completed":
                return {"status": "error", "message": "Este experimento não está encerrado."}
            # Os encerrados antes desta entrega não têm foto: voltam ativos, sem a tarefa.
            before = exp["close_snapshot"] or {}
            cur.execute(
                """
                UPDATE tiny_experiments
                SET status = %s, paused_at = %s, paused_period_days = %s, verdict = NULL, closed_on = NULL,
                    close_snapshot = NULL, updated_at = now()
                WHERE id = %s
                """,
                (before.get("status", "active"), before.get("paused_at"),
                 before.get("paused_period_days", exp["paused_period_days"]), experiment_id),
            )
            if before.get("task_id"):
                cur.execute("UPDATE tasks SET deleted_at = NULL, updated_at = now() WHERE id = %s AND deleted_at IS NOT NULL",
                            (before["task_id"],))
                if cur.rowcount:
                    task_id = before["task_id"]
                    cur.execute("UPDATE task_recurrences SET active = TRUE WHERE task_id = %s", (task_id,))
    # A tarefa pode voltar com um dia já vencido: a próxima leitura confere de novo.
    _last_close_day = None
    _push_tasks([task_id] if task_id else [])
    return {"status": "ok", "id": experiment_id, "message": "Experimento reaberto."}


def set_ai_reading(experiment_id: int, reading: Optional[dict]) -> dict:
    """Guarda (ou tira, com ``None``) a leitura da IA que o usuário pediu para um experimento."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tiny_experiments SET ai_reading = %s, updated_at = now() WHERE id = %s",
                        (json.dumps(reading) if reading else None, experiment_id))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Experimento não encontrado."}
    return {"status": "ok", "message": "Leitura guardada." if reading else "Leitura retirada."}


def list_experiments_to_review() -> list:
    """Experimentos que já terminaram, ainda sem revisão e com o convite não dispensado.

    Returns:
        Lista ``[{"id", "title", "end_date"}]``, do mais recente para o mais antigo. É uma **listagem**.
    """
    rows = run_select(
        "SELECT id, title, end_date FROM tiny_experiments WHERE status = 'active' AND end_date < %(hoje)s "
        "AND invite_dismissed_at IS NULL ORDER BY end_date DESC, id DESC", {"hoje": _today()})
    return [{"id": r["id"], "title": r["title"], "end_date": r["end_date"].isoformat()} for r in rows]


def set_review_invite(experiment_id: int, dismissed: bool) -> dict:
    """Dispensa o convite para ver o resultado de um experimento, ou traz o convite de volta (Desfazer)."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE tiny_experiments SET invite_dismissed_at = CASE WHEN %s THEN now() END WHERE id = %s",
                        (dismissed, experiment_id))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Experimento não encontrado."}
    return {"status": "ok", "message": "Convite dispensado." if dismissed else "Convite de volta."}


# ─────────────────────────────────────────────────────────────────────────────
# Lembrete no "Meu Dia" — US3
# ─────────────────────────────────────────────────────────────────────────────
def list_experiments_due_today() -> list:
    """Experimentos ativos cuja cadência cai hoje e ainda **sem** check-in no período (US3).

    Só os de check-in **manual**: quem tem tarefa já aparece no Meu Dia pela própria ocorrência
    (não duplicar). Payload mínimo (id, title, cadence). É uma **listagem**.
    """
    hoje = _today()
    segunda = ADH.monday_of(hoje)
    rows = run_select(
        """
        SELECT e.id, e.title, e.cadence, e.status, e.about_health, g.value_area, g.about_health AS goal_health
        FROM tiny_experiments e
        LEFT JOIN goals g ON g.id = e.goal_id AND g.deleted_at IS NULL
        WHERE e.status = 'active' AND e.series_id IS NULL
          AND e.start_date <= %(hoje)s AND e.end_date >= %(hoje)s
          AND NOT EXISTS (
            SELECT 1 FROM tiny_experiment_logs l
            WHERE l.experiment_id = e.id
              AND l.period_date = CASE WHEN e.cadence = 'weekly' THEN %(seg)s ELSE %(hoje)s END
          )
        ORDER BY e.start_date, e.id
        """,
        {"hoje": hoje, "seg": segunda},
    )
    return [{"id": r["id"], "title": r["title"], "cadence": r["cadence"], "status": r["status"],
             "is_health": bool(r["about_health"] or health_state(r["value_area"], r["goal_health"]))} for r in rows]
