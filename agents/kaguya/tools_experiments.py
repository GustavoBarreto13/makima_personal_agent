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

Convenções (iguais às outras tools):
    - Funções de **mutação** retornam ``{"status": "ok"|"error", ...}``.
    - Funções de **listagem/leitura** retornam o dado direto (lista/dict).
    - Acesso ao banco via ``agents.db`` (psycopg2 síncrono); "hoje" em **UTC-3**.
    - Exclusão é **hard delete** (D3) — o ``ON DELETE CASCADE`` apaga os check-ins junto.

Contrato REST: ``specs/029-tasks-tiny-experiments/contracts/api-experiments.md``.
Regras/estados: ``specs/029-tasks-tiny-experiments/data-model.md``.
"""

from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from agents.db import get_conn, run_select
from agents.kaguya import experiment_adherence as ADH
from agents.kaguya.tz import now_sp as _tz_now_sp, today_sp as _tz_today_sp

# Fuso do usuário (UTC-3). Toda derivação de "hoje" passa por aqui — nunca date.today() cru
# nem CURRENT_DATE (que seriam a data UTC do container). Regra mandatória do projeto.
_SP_TZ = ZoneInfo("America/Sao_Paulo")

# Sentinela para distinguir "campo não enviado" de "enviado como None (limpar)" no update.
_UNSET = object()

# Conjuntos válidos — validamos aqui para devolver erro amigável (400) antes do CHECK do banco.
_VALID_CADENCES = {"daily", "weekly"}
_VALID_VERDICTS = {"persist", "pause", "pivot"}
_VALID_LINK_TYPES = {"task", "habit"}

# Mapa estático item_type → (tabela, coluna de rótulo, filtro de item vivo, filtro de vinculável).
# Allow-list estrita: nunca interpolar entrada de usuário em identificadores SQL.
_LINK_TABLES = {
    "task": (
        "tasks",
        "title",
        "deleted_at IS NULL",
        "deleted_at IS NULL AND completed_at IS NULL AND parent_id IS NULL",
    ),
    "habit": (
        "habits",
        "name",
        "archived_at IS NULL",
        "archived_at IS NULL",
    ),
}

# Colunas persistidas de tiny_experiments (ordem estável nas respostas).
_EXP_FIELDS = [
    "id", "title", "why", "hypothesis", "cadence", "start_date", "end_date",
    "status", "paused_at", "paused_period_days", "verdict", "review",
    "goal_id", "created_at", "updated_at",
]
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
    )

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
        "goal_id": row.get("goal_id"),
        "goal_title": row.get("goal_title"),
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
# CRUD de experimentos (US1)
# ─────────────────────────────────────────────────────────────────────────────
def create_experiment(
    title: str,
    start_date: str,
    end_date: str,
    why: Optional[str] = None,
    hypothesis: Optional[str] = None,
    cadence: str = "daily",
) -> dict:
    """Cria um experimento novo (US1).

    Valida a fórmula (``title`` não-vazio), a cadência e a regra ``end_date >= start_date``
    (edge case da spec) antes de bater no CHECK do banco, devolvendo erro amigável (400).

    Args:
        title: A fórmula "Vou [ação] por [duração]" (obrigatória).
        start_date: Início em ``"AAAA-MM-DD"``.
        end_date: Fim em ``"AAAA-MM-DD"`` (≥ ``start_date``).
        why: Porquê/motivação (opcional).
        hypothesis: "talvez se eu __, então __" (opcional).
        cadence: ``"daily"`` (padrão) ou ``"weekly"``.

    Returns:
        ``{"status": "ok", "id": <int>}`` ou ``{"status": "error", "message": ...}``.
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

    rows = run_select(
        """
        INSERT INTO tiny_experiments (title, why, hypothesis, cadence, start_date, end_date)
        VALUES (%(title)s, %(why)s, %(hyp)s, %(cad)s, %(sd)s, %(ed)s)
        RETURNING id
        """,
        {"title": titulo, "why": why, "hyp": hypothesis, "cad": cadence,
         "sd": start_date, "ed": end_date},
    )
    return {"status": "ok", "id": rows[0]["id"], "message": f"Experimento '{titulo}' criado."}


def list_experiments(include_completed: bool = False) -> list:
    """Lista os experimentos, já com os campos derivados (aderência etc.) e "hoje" em UTC-3.

    Por padrão traz só os ativos/pausados (usa o índice parcial ``idx_tiny_experiments_open``);
    ``include_completed=True`` inclui os concluídos (para a seção de "concluídos", US2).

    Carrega TODOS os check-ins dos experimentos listados numa única query (evita N+1) e calcula
    as métricas em memória pelo motor puro.

    Args:
        include_completed: Se ``True``, inclui também os experimentos concluídos.

    Returns:
        Lista de dicionários de experimento (ver :func:`_serialize_experiment`). É uma **listagem**.
    """
    where = "" if include_completed else "WHERE te.status <> 'completed'"
    exps = run_select(
        f"""
        SELECT {_EXP_COLUMNS_Q}, g.title AS goal_title
        FROM tiny_experiments te
        LEFT JOIN goals g ON g.id = te.goal_id
        {where}
        ORDER BY (te.status = 'completed'), te.start_date DESC, te.id DESC
        """
    )
    if not exps:
        return []

    # Puxa os check-ins de todos os experimentos de uma vez e agrupa por experimento.
    ids = [e["id"] for e in exps]
    logs = run_select(
        """
        SELECT id, experiment_id, period_date, done, feeling, note, auto_logged
        FROM tiny_experiment_logs
        WHERE experiment_id = ANY(%(ids)s)
        ORDER BY period_date
        """,
        {"ids": ids},
    )
    by_exp: dict[int, list] = {e["id"]: [] for e in exps}
    for l in logs:
        by_exp[l["experiment_id"]].append(l)

    # Contagem de tasks/hábitos vivos vinculados por experimento numa única query (evita N+1).
    link_rows = run_select(
        """
        SELECT l.experiment_id, l.item_type, COUNT(*) AS cnt
        FROM tiny_experiment_links l
        LEFT JOIN tasks t ON l.item_type = 'task' AND t.id = l.item_id
        LEFT JOIN habits h ON l.item_type = 'habit' AND h.id = l.item_id
        WHERE l.experiment_id = ANY(%(ids)s)
          AND (
              (l.item_type = 'task' AND t.id IS NOT NULL AND t.deleted_at IS NULL)
              OR (l.item_type = 'habit' AND h.id IS NOT NULL AND h.archived_at IS NULL)
          )
        GROUP BY l.experiment_id, l.item_type
        """,
        {"ids": ids},
    )
    counts: dict[int, dict[str, int]] = {e["id"]: {"task": 0, "habit": 0} for e in exps}
    for lr in link_rows:
        counts[lr["experiment_id"]][lr["item_type"]] = int(lr["cnt"])

    hoje = _today()
    # Na listagem o payload é enxuto (sem o array `logs`): calculamos as métricas a partir dos
    # check-ins do experimento e removemos o array anexado por `_serialize_experiment`.
    out = []
    for e in exps:
        item = _serialize_experiment(e, by_exp[e["id"]], today=hoje)
        item.pop("logs", None)
        item["linked_tasks_count"] = counts[e["id"]]["task"]
        item["linked_habits_count"] = counts[e["id"]]["habit"]
        out.append(item)
    return out


def get_experiment(experiment_id: int) -> dict:
    """Busca um experimento específico com os campos derivados, check-ins (``logs``) e ``links``.

    Args:
        experiment_id: Id do experimento.

    Returns:
        Dicionário do experimento (incluindo ``logs`` ordenados por ``period_date`` e ``links``
        com tarefas e hábitos vinculados), ou ``{"status": "error", ...}`` se não existir.
    """
    rows = run_select(
        f"""
        SELECT {_EXP_COLUMNS_Q}, g.title AS goal_title
        FROM tiny_experiments te
        LEFT JOIN goals g ON g.id = te.goal_id
        WHERE te.id = %(id)s
        """,
        {"id": experiment_id},
    )
    if not rows:
        return {"status": "error", "message": "Experimento não encontrado."}
    logs = run_select(
        """
        SELECT id, experiment_id, period_date, done, feeling, note, auto_logged
        FROM tiny_experiment_logs
        WHERE experiment_id = %(id)s
        ORDER BY period_date
        """,
        {"id": experiment_id},
    )
    hoje = _today()
    out = _serialize_experiment(rows[0], logs, today=hoje)
    links = _links_for_experiment(experiment_id, today=hoje)
    out["links"] = links
    out["linked_tasks_count"] = len(links["tasks"])
    out["linked_habits_count"] = len(links["habits"])
    return out


def update_experiment(
    experiment_id: int,
    title=_UNSET,
    why=_UNSET,
    hypothesis=_UNSET,
    cadence=_UNSET,
    start_date=_UNSET,
    end_date=_UNSET,
) -> dict:
    """Edita um experimento (PATCH parcial — só os campos enviados são aplicados).

    Usa a sentinela :data:`_UNSET` para distinguir "não enviado" de "enviado como None"
    (``why``/``hypothesis`` podem ser limpos com ``None``). Datas e cadência, quando enviadas,
    são revalidadas considerando os valores finais (novos + atuais do banco).

    Args:
        experiment_id: Id do experimento.
        title: Nova fórmula (não pode ser vazia se enviada).
        why: Novo porquê (``None`` limpa).
        hypothesis: Nova hipótese (``None`` limpa).
        cadence: Nova cadência (``"daily"``/``"weekly"``).
        start_date: Novo início (``"AAAA-MM-DD"``).
        end_date: Novo fim (``"AAAA-MM-DD"``).

    Returns:
        Dicionário de status. Erro se nada mudar, algo for inválido ou o id não existir.
    """
    atual = run_select(
        "SELECT start_date, end_date, cadence FROM tiny_experiments WHERE id = %(id)s",
        {"id": experiment_id},
    )
    if not atual:
        return {"status": "error", "message": "Experimento não encontrado."}

    sets, params = [], {"id": experiment_id}

    if title is not _UNSET:
        t = (title or "").strip()
        if not t:
            return {"status": "error", "message": "A fórmula do experimento não pode ser vazia."}
        sets.append("title = %(title)s"); params["title"] = t
    if why is not _UNSET:
        sets.append("why = %(why)s"); params["why"] = why
    if hypothesis is not _UNSET:
        sets.append("hypothesis = %(hyp)s"); params["hyp"] = hypothesis
    if cadence is not _UNSET:
        if cadence not in _VALID_CADENCES:
            return {"status": "error", "message": "Cadência inválida: use 'daily' ou 'weekly'."}
        sets.append("cadence = %(cad)s"); params["cad"] = cadence

    # Datas: valida end >= start com a mistura de novo + existente.
    if start_date is not _UNSET or end_date is not _UNSET:
        try:
            sd = date.fromisoformat(start_date) if start_date is not _UNSET else atual[0]["start_date"]
            ed = date.fromisoformat(end_date) if end_date is not _UNSET else atual[0]["end_date"]
        except (TypeError, ValueError):
            return {"status": "error", "message": "Datas inválidas: use o formato AAAA-MM-DD."}
        if ed < sd:
            return {"status": "error", "message": "Data de fim antes do início."}
        if start_date is not _UNSET:
            sets.append("start_date = %(sd)s"); params["sd"] = start_date
        if end_date is not _UNSET:
            sets.append("end_date = %(ed)s"); params["ed"] = end_date

    if not sets:
        return {"status": "error", "message": "Nada para atualizar."}

    sets.append("updated_at = now()")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE tiny_experiments SET {', '.join(sets)} WHERE id = %(id)s", params
            )
            if cur.rowcount == 0:
                return {"status": "error", "message": "Experimento não encontrado."}
    return {"status": "ok", "message": "Experimento atualizado."}


def delete_experiment(experiment_id: int) -> dict:
    """Exclui um experimento (**hard delete** — D3); o ``ON DELETE CASCADE`` apaga os check-ins.

    Args:
        experiment_id: Id do experimento.

    Returns:
        Dicionário de status (erro se não existir).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tiny_experiments WHERE id = %s", (experiment_id,))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Experimento não encontrado."}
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
    """Registra (ou atualiza) o check-in de um período — **upsert** por ``(experiment_id, period_date)``.

    Há **um único check-in por período** (FR-006): refazer o de hoje **atualiza** os campos em
    vez de duplicar. Backfill aceito (FR-005): ``period_date`` pode ser corrente ou passado,
    desde que dentro de ``[start_date, end_date]``. Na cadência semanal a data é normalizada
    para a **segunda-feira** da semana antes de gravar (D2).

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

    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            # Backfill dentro do intervalo do experimento (FR-005).
            if d < exp["start_date"] or d > exp["end_date"]:
                return {"status": "error", "message": "Data fora do período do experimento."}
            # Normaliza para o início do período (segunda, na cadência semanal).
            pd = _period_date(d, exp["cadence"])
            cur.execute(
                """
                INSERT INTO tiny_experiment_logs (experiment_id, period_date, done, feeling, note, auto_logged)
                VALUES (%s, %s, %s, %s, %s, FALSE)
                ON CONFLICT (experiment_id, period_date)
                DO UPDATE SET done = EXCLUDED.done, feeling = EXCLUDED.feeling,
                              note = EXCLUDED.note, auto_logged = FALSE, updated_at = now()
                """,
                (experiment_id, pd, done, feeling, note),
            )
    return {"status": "ok", "id": experiment_id, "message": "Check-in registrado."}


def remove_log(experiment_id: int, period_date: str) -> dict:
    """Remove o check-in de um período (desfaz o registro).

    Aceita a data corrente ou já normalizada; normaliza pela cadência antes de apagar (para
    casar o ``period_date`` armazenado nas semanais).

    Args:
        experiment_id: Id do experimento.
        period_date: Dia do check-in em ``"AAAA-MM-DD"``.

    Returns:
        Dicionário de status (erro se não havia check-in naquele período).
    """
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

    Some do "Meu Dia" enquanto pausado (FR-014). Erro amigável se já estiver pausado ou concluído.

    Args:
        experiment_id: Id do experimento.

    Returns:
        Dicionário de status.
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
    """Retoma um experimento pausado (``paused → active``): acumula os dias pausados (D4).

    No resume: ``paused_period_days += (hoje - paused_at)`` e ``paused_at = NULL``. Esses dias
    saem do cálculo de aderência (FR-017). Erro amigável se não estiver pausado.

    Args:
        experiment_id: Id do experimento.

    Returns:
        Dicionário de status.
    """
    hoje = _today()
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] != "paused":
                return {"status": "error", "message": "O experimento não está pausado."}
            # Acumula os dias da pausa que está sendo encerrada.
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
def review_experiment(experiment_id: int, verdict: str, review: str) -> dict:
    """Encerra um experimento com a revisão: veredicto + aprendizado (US2, FR-010).

    Grava ``verdict`` e ``review`` e seta ``status = 'completed'`` (terminal). Permite
    encerramento antecipado (antes do ``end_date``). Se o experimento estiver **pausado** ao
    concluir, fecha o intervalo de pausa em aberto (acumula em ``paused_period_days``) **antes**
    de a aderência final ser calculada. Erro se já estiver concluído.

    Args:
        experiment_id: Id do experimento.
        verdict: ``"persist"`` | ``"pause"`` | ``"pivot"``.
        review: Texto do aprendizado registrado.

    Returns:
        Dicionário de status.
    """
    if verdict not in _VALID_VERDICTS:
        return {"status": "error", "message": "Veredicto inválido: use persist, pause ou pivot."}
    hoje = _today()
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] == "completed":
                return {"status": "error", "message": "Este experimento já foi concluído."}
            # Se pausado, fecha o intervalo aberto antes de concluir (aderência final correta).
            extra_pausa = 0
            if exp["status"] == "paused" and exp["paused_at"]:
                extra_pausa = max(0, (hoje - exp["paused_at"]).days)
            cur.execute(
                """
                UPDATE tiny_experiments
                SET status = 'completed', verdict = %s, review = %s, paused_at = NULL,
                    paused_period_days = paused_period_days + %s, updated_at = now()
                WHERE id = %s
                """,
                (verdict, review, extra_pausa, experiment_id),
            )
    return {"status": "ok", "id": experiment_id, "message": "Experimento concluído."}


# ─────────────────────────────────────────────────────────────────────────────
# Lembrete no "Meu Dia" — US3
# ─────────────────────────────────────────────────────────────────────────────
def list_experiments_due_today() -> list:
    """Experimentos ativos cuja cadência cai hoje e ainda **sem** check-in no período (US3).

    Regras (FR-013/FR-014): só ``active``, dentro do intervalo ``[start, end]``, cadência
    caindo hoje (diária sempre; semanal quando ainda não há check-in nesta semana corrente) e
    sem check-in no período corrente. Payload mínimo (id, title, cadence). Pausados/concluídos/
    fora do intervalo **não** aparecem (o filtro por status + intervalo cuida disso).

    Returns:
        Lista mínima ``[{"id", "title", "cadence"}]``. É uma **listagem**.
    """
    hoje = _today()
    segunda = ADH.monday_of(hoje)
    # NOT EXISTS: sem check-in no período corrente. O período corrente depende da cadência —
    # diária = hoje; semanal = a segunda-feira desta semana (via CASE).
    rows = run_select(
        """
        SELECT e.id, e.title, e.cadence
        FROM tiny_experiments e
        WHERE e.status = 'active'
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
    return [{"id": r["id"], "title": r["title"], "cadence": r["cadence"]} for r in rows]


# ─────────────────────────────────────────────────────────────────────────────
# Vínculo N:N com Tarefas e Hábitos (Checkpoints) + Sync automático
# ─────────────────────────────────────────────────────────────────────────────
def _links_for_experiment(experiment_id: int, *, today: Optional[date] = None) -> dict:
    """Agrega tarefas e hábitos vinculados a um experimento, com status vivo para a UI.

    Tarefas deletadas e hábitos arquivados são filtrados — nunca quebram a tela. Tarefas
    concluídas permanecem visíveis (como histórico de checkpoints concluídos), listadas
    depois das abertas. Import lazy de ``tools_habits`` para evitar ciclos.
    """
    from agents.kaguya.tools_habits import get_habit  # noqa: PLC0415 — lazy contra ciclo

    ref = today or _today()
    task_rows = run_select(
        """
        SELECT t.id, t.title, t.completed_at, t.due_date, t.due_time, t.my_day_date,
               EXISTS (
                   SELECT 1 FROM task_recurrences r
                   WHERE r.task_id = t.id AND r.active
               ) AS is_recurring
        FROM tiny_experiment_links l
        JOIN tasks t ON t.id = l.item_id
        WHERE l.experiment_id = %(e)s
          AND l.item_type = 'task'
          AND t.deleted_at IS NULL
        ORDER BY (t.completed_at IS NOT NULL), t.due_date NULLS LAST,
                 t.completed_at DESC NULLS LAST, t.id DESC
        """,
        {"e": experiment_id},
    )
    tasks = [
        {
            "id": t["id"],
            "title": t["title"],
            "completed": t["completed_at"] is not None,
            "due_date": t["due_date"].isoformat() if t.get("due_date") else None,
            "due_time": t["due_time"].strftime("%H:%M") if t.get("due_time") else None,
            "completed_at": t["completed_at"].isoformat() if t.get("completed_at") else None,
            "is_recurring": bool(t.get("is_recurring")),
            "in_my_day": t.get("my_day_date") == ref,
        }
        for t in task_rows
    ]

    habits = []
    habit_rows = run_select(
        """
        SELECT h.id
        FROM tiny_experiment_links l
        JOIN habits h ON h.id = l.item_id
        WHERE l.experiment_id = %(e)s
          AND l.item_type = 'habit'
          AND h.archived_at IS NULL
        ORDER BY l.id
        """,
        {"e": experiment_id},
    )
    for r in habit_rows:
        h = get_habit(r["id"])
        if h.get("status") == "error":
            continue
        habits.append(
            {
                "id": h["id"],
                "name": h["name"],
                "consistency": h["consistency"],
                "done_today": bool(h.get("done_today")),
                "target_value": h.get("target_value"),
                "unit": h.get("unit"),
            }
        )

    return {"tasks": tasks, "habits": habits}


def link_experiment_item(experiment_id: int, item_type: str, item_id: int) -> dict:
    """Vincula uma tarefa ou hábito a um Tiny Experiment (relação N:N, idempotente).

    Concluir uma tarefa vinculada ou fazer check-in num hábito vinculado marca automaticamente
    o período correspondente do experimento como cumprido (``done=True``), preservando
    sensação e nota para reflexão manual.

    Args:
        experiment_id: Id do experimento (não pode estar concluído).
        item_type: ``"task"`` ou ``"habit"``.
        item_id: Id da tarefa ou hábito.

    Returns:
        Dicionário de status (``ok`` ou ``error``).
    """
    if item_type not in _VALID_LINK_TYPES:
        return {"status": "error", "message": "Tipo de item inválido: use 'task' ou 'habit'."}
    table, _title, alive, _linkable = _LINK_TABLES[item_type]
    with get_conn() as conn:
        with conn.cursor() as cur:
            exp = _fetch_experiment(cur, experiment_id)
            if not exp:
                return {"status": "error", "message": "Experimento não encontrado."}
            if exp["status"] == "completed":
                return {
                    "status": "error",
                    "message": "Não é possível vincular itens a um experimento concluído.",
                }
            cur.execute(f"SELECT 1 FROM {table} WHERE id = %s AND {alive}", (item_id,))
            if not cur.fetchone():
                return {"status": "error", "message": "Item não encontrado ou indisponível para vínculo."}
            cur.execute(
                """
                INSERT INTO tiny_experiment_links (experiment_id, item_type, item_id)
                VALUES (%s, %s, %s)
                ON CONFLICT (experiment_id, item_type, item_id) DO NOTHING
                """,
                (experiment_id, item_type, item_id),
            )
    return {"status": "ok", "message": "Item vinculado ao experimento."}


def unlink_experiment_item(experiment_id: int, item_type: str, item_id: int) -> dict:
    """Remove o vínculo entre um Tiny Experiment e uma tarefa ou hábito.

    A tarefa ou o hábito permanecem intactos na sua seção de origem.

    Args:
        experiment_id: Id do experimento.
        item_type: ``"task"`` ou ``"habit"``.
        item_id: Id da tarefa ou hábito.

    Returns:
        Dicionário de status (erro se o vínculo não existir).
    """
    if item_type not in _VALID_LINK_TYPES:
        return {"status": "error", "message": "Tipo de item inválido: use 'task' ou 'habit'."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM tiny_experiment_links
                WHERE experiment_id = %s AND item_type = %s AND item_id = %s
                """,
                (experiment_id, item_type, item_id),
            )
            if cur.rowcount == 0:
                return {"status": "error", "message": "Vínculo não encontrado."}
    return {"status": "ok", "message": "Item desvinculado do experimento."}


def list_experiment_linkable_items(item_type: str, experiment_id: Optional[int] = None) -> list:
    """Lista tarefas abertas ou hábitos ativos que podem ser vinculados a um experimento.

    Quando ``experiment_id`` é informado, cada item traz ``already_linked: bool`` para a UI
    destacar ou filtrar os itens já vinculados a este experimento.

    Args:
        item_type: ``"task"`` ou ``"habit"``.
        experiment_id: Id do experimento (opcional).

    Returns:
        Lista ``[{"id", "label", "already_linked"}]``. É uma **listagem**.
    """
    if item_type not in _VALID_LINK_TYPES:
        return []
    table, title_col, _alive, where = _LINK_TABLES[item_type]
    rows = run_select(
        f"SELECT id, {title_col} AS label FROM {table} WHERE {where} ORDER BY id DESC"
    )
    linked_ids: set[int] = set()
    if experiment_id is not None:
        linked_rows = run_select(
            """
            SELECT item_id FROM tiny_experiment_links
            WHERE experiment_id = %(e)s AND item_type = %(t)s
            """,
            {"e": experiment_id, "t": item_type},
        )
        linked_ids = {r["item_id"] for r in linked_rows}
    return [
        {"id": r["id"], "label": r["label"], "already_linked": r["id"] in linked_ids}
        for r in rows
    ]


def list_task_experiments(task_id: int) -> list:
    """Experimentos que uma tarefa pode integrar, com ``linked`` marcando os que já a têm como checkpoint.

    Traz os experimentos ativos/pausados e, dos concluídos, só os que já estão vinculados
    (para a UI mostrar e permitir desvincular). É uma **listagem** — alimenta a seção
    "Experimentos" do painel da tarefa.

    Args:
        task_id: Id da tarefa.

    Returns:
        Lista ``[{"id", "title", "status", "linked"}]``, vinculados primeiro.
    """
    return run_select(
        """
        SELECT te.id, te.title, te.status,
               (l.experiment_id IS NOT NULL) AS linked
        FROM tiny_experiments te
        LEFT JOIN tiny_experiment_links l
               ON l.experiment_id = te.id AND l.item_type = 'task' AND l.item_id = %(t)s
        WHERE te.status <> 'completed' OR l.experiment_id IS NOT NULL
        ORDER BY (l.experiment_id IS NULL), te.start_date DESC, te.id DESC
        """,
        {"t": task_id},
    )


def _sync_experiment_logs_for_item_on_cursor(
    cur, item_type: str, item_id: int, event_date: date
) -> list[int]:
    """Sincroniza check-ins automáticos em experimentos ativos vinculados a um item.

    Chamada dentro da mesma transação de conclusão de tarefa (``_complete_task_on_cursor``)
    ou check-in de hábito (``_check_in_on_cursor``). Apenas experimentos ``active`` cujo
    intervalo ``[start_date, end_date]`` contém ``event_date`` são atualizados.

    No upsert: preserva ``feeling``, ``note`` e ``auto_logged`` caso já exista registro no
    período (nunca apaga reflexão manual do usuário).

    Returns:
        Lista de ids dos experimentos sincronizados.
    """
    if item_type not in _VALID_LINK_TYPES:
        return []
    cur.execute(
        """
        SELECT te.id, te.cadence
        FROM tiny_experiment_links l
        JOIN tiny_experiments te ON te.id = l.experiment_id
        WHERE l.item_type = %s AND l.item_id = %s
          AND te.status = 'active'
          AND te.start_date <= %s AND te.end_date >= %s
        """,
        (item_type, item_id, event_date, event_date),
    )
    synced: list[int] = []
    for exp_id, cadence in cur.fetchall():
        pd = _period_date(event_date, cadence)
        cur.execute(
            """
            INSERT INTO tiny_experiment_logs (experiment_id, period_date, done, auto_logged)
            VALUES (%s, %s, TRUE, TRUE)
            ON CONFLICT (experiment_id, period_date)
            DO UPDATE SET done = TRUE, updated_at = now()
            """,
            (exp_id, pd),
        )
        synced.append(exp_id)
    return synced


def _unsync_experiment_logs_for_item_on_cursor(
    cur, item_type: str, item_id: int, event_date: date
) -> list[int]:
    """Desfaz check-ins automáticos ao reabrir tarefa ou remover check-in de hábito.

    Regra conservadora: só remove o log do período quando:
      1. ``auto_logged = TRUE`` (nunca apaga check-in manual ou editado),
      2. ``feeling IS NULL AND note IS NULL`` (nunca apaga reflexão), e
      3. Nenhum outro item vinculado ao experimento sustenta o mesmo período.

    Pressupõe que a mutação de origem (``completed_at = NULL`` ou ``DELETE habit_checkins``)
    já foi executada no cursor corrente.

    Returns:
        Lista de ids dos experimentos cujo log automático foi removido.
    """
    if item_type not in _VALID_LINK_TYPES:
        return []
    cur.execute(
        """
        SELECT te.id, te.cadence
        FROM tiny_experiment_links l
        JOIN tiny_experiments te ON te.id = l.experiment_id
        WHERE l.item_type = %s AND l.item_id = %s
          AND te.status = 'active'
          AND te.start_date <= %s AND te.end_date >= %s
        """,
        (item_type, item_id, event_date, event_date),
    )
    unsynced: list[int] = []
    for exp_id, cadence in cur.fetchall():
        pd = _period_date(event_date, cadence)
        cur.execute(
            """
            SELECT id FROM tiny_experiment_logs
            WHERE experiment_id = %s AND period_date = %s
              AND auto_logged = TRUE
              AND feeling IS NULL AND note IS NULL
            """,
            (exp_id, pd),
        )
        log_row = cur.fetchone()
        if not log_row:
            continue
        p_start = pd
        p_end = pd + timedelta(days=6) if cadence == "weekly" else pd

        # Verifica se ainda há alguma outra tarefa vinculada concluída neste período (UTC-3).
        cur.execute(
            """
            SELECT 1
            FROM tiny_experiment_links l
            JOIN tasks t ON t.id = l.item_id
            WHERE l.experiment_id = %s AND l.item_type = 'task'
              AND t.deleted_at IS NULL AND t.completed_at IS NOT NULL
              AND (t.completed_at AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %s AND %s
            LIMIT 1
            """,
            (exp_id, p_start, p_end),
        )
        if cur.fetchone():
            continue

        # Verifica se ainda há algum hábito vinculado cumprido neste período.
        cur.execute(
            """
            SELECT 1
            FROM tiny_experiment_links l
            JOIN habits h ON h.id = l.item_id
            JOIN habit_checkins hc ON hc.habit_id = h.id
            WHERE l.experiment_id = %s AND l.item_type = 'habit'
              AND h.archived_at IS NULL
              AND hc.date BETWEEN %s AND %s
              AND (h.target_value IS NULL OR (hc.value IS NOT NULL AND hc.value >= h.target_value))
            LIMIT 1
            """,
            (exp_id, p_start, p_end),
        )
        if cur.fetchone():
            continue

        cur.execute("DELETE FROM tiny_experiment_logs WHERE id = %s", (log_row[0],))
        unsynced.append(exp_id)
    return unsynced


def _copy_experiment_links_for_next_occurrence(
    cur, old_task_id: int, new_task_id: int, next_due: Optional[date]
) -> None:
    """Propaga vínculos de experimentos abertos ao gerar a próxima ocorrência recorrente.

    Mantém o vínculo na ocorrência anterior (como histórico) e copia para ``new_task_id``
    apenas para experimentos não concluídos cujo ``end_date`` ainda alcança ``next_due``.
    """
    cur.execute(
        """
        INSERT INTO tiny_experiment_links (experiment_id, item_type, item_id)
        SELECT l.experiment_id, 'task', %s
        FROM tiny_experiment_links l
        JOIN tiny_experiments te ON te.id = l.experiment_id
        WHERE l.item_type = 'task' AND l.item_id = %s
          AND te.status <> 'completed'
          AND (%s::date IS NULL OR te.end_date >= %s::date)
        ON CONFLICT (experiment_id, item_type, item_id) DO NOTHING
        """,
        (new_task_id, old_task_id, next_due, next_due),
    )
