"""Camada de lógica — **Metas** (spec 030).

Oitava peça da **camada de lógica única** da Kaguya (junto de ``tools_tasks``, ``tools_projects``,
``tools_tags``, ``tools_filters``, ``tools_kanban_views``, ``tools_habits`` e ``tools_experiments``).
Aqui vive TODA a regra de negócio das metas; o webapp (router ``/api/tasks/goals/*``) é uma fachada
fina sobre estas funções. **Webapp-first**: nesta fatia NENHUMA função é registrada no agente ADK
(research D8) — a fachada ``tools.py`` só re-exporta, deixando o ponto de extensão marcado.

O que é uma "meta": a camada de **direção** com prazo à qual os experimentos/tarefas/hábitos (os
"movimentos") se vinculam. O progresso combina uma métrica-alvo (atual/alvo) e marcos
(concluídos/total), calculado na leitura pelo motor puro ``goal_progress`` — nunca persistido.
Encerra com uma **revisão** (desfecho + aprendizado). Ver ``specs/030-tasks-metas/``.

O **vínculo** é uma coluna ``goal_id`` (FK ``ON DELETE SET NULL``) em ``tiny_experiments``, ``tasks``
e ``habits`` — cardinalidade "um item ↔ no máximo uma meta" (D1). Excluir a meta manda ela para a
**lixeira** (``deleted_at``) e :func:`restore_goal` traz tudo de volta (spec 113).

**Spec 113**: a meta é do usuário. Nada aqui escreve, completa ou corrige o texto dele. A meta pode servir a uma
área dos valores (só a chave), ter ritmo por semana, uma versão mínima e registros por dia.

Convenções (iguais às outras tools):
    - Funções de **mutação** retornam ``{"status": "ok"|"error", ...}``.
    - Funções de **listagem/leitura** retornam o dado direto (lista/dict).
    - Acesso ao banco via ``agents.db``; "hoje" sempre em **UTC-3**.

Contrato REST: ``specs/030-tasks-metas/contracts/api-goals.md``.
Regras/estados: ``specs/030-tasks-metas/data-model.md``.
"""

import json
from datetime import date, datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from agents.db import get_conn, run_select
from agents.kaguya import goal_progress as GP
from agents.kaguya import goal_link_providers as GLP
from agents.kaguya import goal_week as GW
from agents.kaguya.goal_health import health_state
from agents.kaguya.tz import now_sp as _tz_now_sp, today_sp as _tz_today_sp

# Fuso do usuário (UTC-3) — toda derivação de "hoje"/prazo passa por aqui (nunca CURRENT_DATE).
_SP_TZ = ZoneInfo("America/Sao_Paulo")

# Sentinela para distinguir "campo não enviado" de "enviado como None (limpar)" no update.
_UNSET = object()

# Conjuntos válidos — validamos aqui para devolver erro amigável (400) antes do CHECK do banco.
_VALID_DECISIONS = {"continue", "change", "let_go"}
_VALID_LOG_KINDS = {"normal", "minimum"}
# As 12 áreas da Avaliação dos Valores (a avaliação mora na Violet; aqui só guardamos a chave).
VALUE_AREAS = ("familia", "intimidade", "parentalidade", "amizades", "carreira", "educacao", "lazer",
               "espiritualidade", "comunidade", "saude", "ambiente", "arte")
_VALID_ITEM_TYPES = {"experiment", "task", "habit"}

# Mapa item_type → (tabela, coluna de título, filtro de "vivo/ativo" para vínculo/movimentos).
_ITEM_TABLES = {
    "experiment": ("tiny_experiments", "title", "TRUE"),
    "task":       ("tasks",            "title", "deleted_at IS NULL"),
    "habit":      ("habits",           "name",  "archived_at IS NULL"),
}
# Filtro extra na lista de VINCULÁVEIS (itens em aberto/em andamento — não os já encerrados).
_LINKABLE_FILTER = {
    "experiment": "status <> 'completed'",
    "task":       "deleted_at IS NULL AND completed_at IS NULL AND parent_id IS NULL",
    "habit":      "archived_at IS NULL",
}

# Colunas persistidas de goals (ordem estável nas respostas).
_GOAL_FIELDS = [
    "id", "title", "why", "life_area", "metric_target", "metric_unit", "metric_current",
    "metric_mode", "deadline", "anti_goals", "accountability", "status", "outcome", "review",
    "value_area", "about_health", "weekly_target", "weekly_current", "minimum_text", "starter_text", "obstacle_text",
    "created_at", "updated_at",
]
_GOAL_COLUMNS = ", ".join(_GOAL_FIELDS)
_VALID_METRIC_MODES = {"manual", "auto"}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers internos
# ─────────────────────────────────────────────────────────────────────────────
def _today() -> date:
    """Retorna a data de "hoje" no fuso do usuário (UTC-3), nunca a data UTC do container."""
    return _tz_today_sp()


def _serialize_milestone(row: dict) -> dict:
    """Serializa um marco (``goal_milestones``) para o JSON."""
    return {"id": row["id"], "title": row["title"], "done": row["done"]}


def _external_links_by_provider(goal_id: int) -> dict[str, list[str]]:
    """Carrega os vínculos externos de uma meta, agrupados por ``provider_id``.

    Args:
        goal_id: Id da meta.

    Returns:
        Mapa ``{provider_id: [entity_id, ...]}`` (vazio se a meta não tem vínculos externos).
    """
    rows = run_select(
        "SELECT provider_id, entity_id FROM goal_external_links WHERE goal_id = %(g)s ORDER BY id",
        {"g": goal_id},
    )
    by_provider: dict[str, list[str]] = {}
    for r in rows:
        by_provider.setdefault(r["provider_id"], []).append(r["entity_id"])
    return by_provider


def _resolve_external_movements(goal_id: int) -> dict[str, dict]:
    """Resolve o estado ATUAL dos vínculos externos de uma meta, agrupado por provedor.

    Chama ``goal_link_providers.resolve`` uma vez por provedor vinculado (best-effort — FR-008):
    se um provedor falhar/não existir, o grupo aparece com ``unavailable: True`` e a lista de
    itens fica vazia, sem afetar os demais grupos nem derrubar a consulta da meta.

    Args:
        goal_id: Id da meta.

    Returns:
        Mapa ``{provider_id: {"provider_name", "unavailable", "items": [...]}}``.
    """
    by_provider = _external_links_by_provider(goal_id)
    if not by_provider:
        return {}
    providers_by_id = {p["id"]: p["name"] for p in GLP.list_providers()}
    out: dict[str, dict] = {}
    for provider_id, ids in by_provider.items():
        resolved = GLP.resolve(provider_id, ids)
        out[provider_id] = {
            "provider_name": providers_by_id.get(provider_id, provider_id),
            "unavailable": resolved is None,
            "items": resolved or [],
        }
    return out


def _auto_metric_value(external_movements: dict[str, dict]) -> int:
    """Conta quantos itens vinculados (de qualquer provedor) estão ``done`` — R6.

    Provedores marcados ``unavailable`` não contribuem para a contagem (não há como saber o
    estado deles agora), mas também não derrubam a soma dos demais.

    Args:
        external_movements: Saída de :func:`_resolve_external_movements`.

    Returns:
        Quantidade de itens com ``done: True`` entre os resolvidos com sucesso.
    """
    return sum(
        1
        for group in external_movements.values()
        for item in group["items"]
        if item.get("done")
    )


def _check_plan_fields(fields: dict) -> Optional[dict]:
    """Conferir área de valor e ritmo antes do banco; devolve o erro amigável ou ``None``."""
    if fields.get("value_area") and fields["value_area"] not in VALUE_AREAS:
        return {"status": "error", "message": "Área de valor desconhecida."}
    for name, low in (("weekly_target", 1), ("weekly_current", 0)):
        value = fields.get(name)
        if value is not None and not low <= value <= 7:
            return {"status": "error", "message": f"Use de {low} a 7 dias por semana."}
    return None


def _tracking(rows: list[dict], today: date) -> dict[int, dict]:
    """Calcular semana, total feito e pergunta do mês de várias metas, com uma consulta por tabela.

    Args:
        rows: Linhas de ``goals``.
        today: Hoje, em São Paulo.

    Returns:
        Mapa ``{id da meta: {"week", "previous_week", "total_done", "review_invite", "last_review_id"}}``.
    """
    ids = {"ids": [r["id"] for r in rows]}
    logs: dict[int, dict] = {r["id"]: {} for r in rows}
    for l in run_select("SELECT goal_id, done_on, kind FROM goal_logs WHERE goal_id = ANY(%(ids)s)", ids):
        logs[l["goal_id"]][l["done_on"]] = l["kind"]
    weeks = {(w["goal_id"], w["week_start"]): w
             for w in run_select("SELECT goal_id, week_start, hard, note FROM goal_weeks WHERE goal_id = ANY(%(ids)s)", ids)}
    reviews = {r["goal_id"]: r for r in run_select(
        """SELECT DISTINCT ON (goal_id) goal_id, id, (created_at AT TIME ZONE 'America/Sao_Paulo')::date AS day
           FROM goal_reviews WHERE goal_id = ANY(%(ids)s) ORDER BY goal_id, id DESC""", ids)}
    monday = GW.monday_of(today)
    out = {}
    for row in rows:
        gid, created = row["id"], row["created_at"].astimezone(_SP_TZ).date()
        summaries = []
        for start in (monday, monday - timedelta(days=7)):
            said = weeks.get((gid, start)) or {}
            summaries.append(GW.week_summary(logs[gid], week_start=start, target=row.get("weekly_target"),
                                             hard=bool(said.get("hard"))))
        previous, note = summaries[1], (weeks.get((gid, monday - timedelta(days=7))) or {}).get("note")
        previous["note"] = note
        previous["ask"] = row["status"] == "active" and GW.ask_about_last_week(previous, created_on=created, note=note)
        review = reviews.get(gid) or {}
        out[gid] = {
            "week": summaries[0], "previous_week": previous, "total_done": len(logs[gid]),
            "logged_today": logs[gid].get(today), "last_review_id": review.get("id"),
            "review_invite": GW.review_invite(status=row["status"], created_on=created, deadline=row["deadline"],
                                              last_review=review.get("day"), today=today),
        }
    return out


def _serialize_goal(
    row: dict,
    milestones: Optional[list] = None,
    *,
    include_milestones: bool = False,
    today: Optional[date] = None,
    external_movements: Optional[dict] = None,
) -> dict:
    """Monta o dicionário de uma meta: campos persistidos + derivados (progresso, prazo).

    O progresso vem do motor puro :func:`goal_progress.progress` (métrica + marcos), calculado na
    leitura — nunca persistido. Em modo ``auto`` (``metric_mode == "auto"``), o valor da métrica
    IGNORA a coluna ``metric_current`` armazenada e usa a contagem ao vivo dos vínculos externos
    (R6) — por isso o chamador deve passar ``external_movements`` quando a meta estiver em modo
    automático (senão o valor automático aparece como 0). Datas viram ``"YYYY-MM-DD"`` e
    timestamps ISO 8601 (contrato REST).

    Args:
        row: Linha de ``goals`` (via ``run_select``; ``NUMERIC`` já vem como float).
        milestones: Marcos da meta ``[{id, title, done}, ...]`` — usados para contar (e, se
            ``include_milestones``, anexados). ``None``/vazio = meta sem marcos.
        include_milestones: Se ``True``, anexa o array ``milestones`` (usado no detalhe).
        today: Data de referência (padrão: hoje UTC-3).
        external_movements: Saída de :func:`_resolve_external_movements`, só necessária quando
            ``row["metric_mode"] == "auto"``.

    Returns:
        Dicionário da meta pronto para o JSON da API.
    """
    ref = today or _today()
    ms = milestones or []
    total = len(ms)
    done = sum(1 for m in ms if m["done"])
    metric_mode = row.get("metric_mode", "manual")
    metric_current = row.get("metric_current")
    if metric_mode == "auto":
        metric_current = _auto_metric_value(external_movements or {})
    prog = GP.progress(
        metric_target=row.get("metric_target"),
        metric_current=metric_current,
        milestones_done=done,
        milestones_total=total,
    )
    dl = GP.deadline_status(row["deadline"], row["status"], ref)

    out = {
        "id": row["id"],
        "title": row["title"],
        "why": row.get("why"),
        "life_area": row.get("life_area"),
        "metric_target": row.get("metric_target"),
        "metric_unit": row.get("metric_unit"),
        "metric_current": metric_current,
        "metric_mode": metric_mode,
        "deadline": row["deadline"].isoformat(),
        "anti_goals": row.get("anti_goals"),
        "accountability": row.get("accountability"),
        "status": row["status"],
        "outcome": row.get("outcome"),
        "review": row.get("review"),
        # Valores e semana (spec 113):
        **{k: row.get(k) for k in ("value_area", "about_health", "weekly_target", "weekly_current",
                                   "minimum_text", "starter_text", "obstacle_text")},
        "is_health": health_state(row.get("value_area"), row.get("about_health")),
        # Derivados (não persistidos):
        "metric_pct": prog["metric_pct"],
        "milestones_total": total,
        "milestones_done": done,
        "milestones_pct": prog["milestones_pct"],
        "progress_pct": prog["progress_pct"],
        "days_remaining": dl["days_remaining"],
        "is_overdue": dl["is_overdue"],
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }
    if include_milestones:
        out["milestones"] = [_serialize_milestone(m) for m in ms]
    return out


def _fetch_goal(cur, goal_id: int) -> Optional[dict]:
    """Carrega uma linha de ``goals`` por id usando um cursor aberto (ou None)."""
    cur.execute(f"SELECT {_GOAL_COLUMNS} FROM goals WHERE id = %s AND deleted_at IS NULL", (goal_id,))
    row = cur.fetchone()
    return dict(zip(_GOAL_FIELDS, row)) if row else None


# ─────────────────────────────────────────────────────────────────────────────
# CRUD de metas (US1)
# ─────────────────────────────────────────────────────────────────────────────
def create_goal(
    title: str,
    deadline: str,
    why: Optional[str] = None,
    life_area: Optional[str] = None,
    metric_target: Optional[float] = None,
    metric_unit: Optional[str] = None,
    anti_goals: Optional[str] = None,
    accountability: Optional[str] = None,
    value_area: Optional[str] = None,
    about_health: Optional[bool] = None,
    weekly_target: Optional[int] = None,
    weekly_current: Optional[int] = None,
    minimum_text: Optional[str] = None,
    starter_text: Optional[str] = None,
    obstacle_text: Optional[str] = None,
    draft: bool = False,
) -> dict:
    """Cria uma meta nova (US1) com as palavras do usuário.

    O texto é gravado exatamente como veio: não reescreva, complete nem melhore a meta dele. Valida só o
    que não pode faltar (título e prazo) e os limites do ritmo.

    Args:
        title: Título específico (obrigatório).
        deadline: Prazo em ``"AAAA-MM-DD"`` (obrigatório).
        why: Porquê/motivação (opcional).
        life_area: Área da vida — etiqueta livre (opcional).
        metric_target: Métrica-alvo numérica (opcional).
        metric_unit: Unidade da métrica (opcional).
        anti_goals: O que evitar (opcional).
        accountability: Nota de responsabilização (opcional).
        value_area: Área dos valores a que a meta serve (ex.: ``"carreira"``, ``"lazer"``).
        about_health: Se a meta é sobre saúde (``None`` = não perguntado).
        weekly_target: Dias por semana, de 1 a 7.
        weekly_current: Dias por semana que já faz hoje, de 0 a 7.
        minimum_text: A versão mínima para uma semana ruim.
        starter_text: O começo de 2 minutos.
        obstacle_text: "Se travar, então…".
        draft: ``True`` guarda como rascunho (a pessoa quer testar antes).

    Returns:
        ``{"status": "ok", "id": <int>}`` ou ``{"status": "error", "message": ...}``.
    """
    if not (title or "").strip():
        return {"status": "error", "message": "O título da meta não pode ser vazio."}
    try:
        date.fromisoformat(deadline)
    except (TypeError, ValueError):
        return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    fields = {
        "why": why, "life_area": life_area, "metric_target": metric_target, "metric_unit": metric_unit,
        "anti_goals": anti_goals, "accountability": accountability, "value_area": value_area or None,
        "about_health": about_health, "weekly_target": weekly_target, "weekly_current": weekly_current,
        "minimum_text": minimum_text, "starter_text": starter_text, "obstacle_text": obstacle_text,
    }
    error = _check_plan_fields(fields)
    if error:
        return error

    # Os nomes das colunas vêm da lista fixa acima (nunca de fora), então montar o texto do SQL é seguro.
    params = {**fields, "title": title, "deadline": deadline, "status": "draft" if draft else "active"}
    rows = run_select(
        f"INSERT INTO goals ({', '.join(params)}) VALUES ({', '.join(f'%({k})s' for k in params)}) RETURNING id", params)
    return {"status": "ok", "id": rows[0]["id"], "message": "Rascunho guardado." if draft else "Meta criada."}


def list_goals(include_completed: bool = False, include_drafts: bool = False) -> list:
    """Lista as metas, já com os campos derivados (progresso etc.) e "hoje" em UTC-3.

    Por padrão traz só as ativas (usa o índice parcial ``idx_goals_active``);
    ``include_completed=True`` inclui as encerradas (para a seção de "encerradas", US3).
    Carrega TODOS os marcos das metas listadas numa única query (evita N+1).

    Args:
        include_completed: Se ``True``, inclui também as metas encerradas.
        include_drafts: Se ``True``, inclui também os rascunhos.

    Returns:
        Lista de dicionários de meta (sem o array ``milestones`` — payload enxuto). É uma **listagem**.
    """
    wanted = ["active"] + (["closed"] if include_completed else []) + (["draft"] if include_drafts else [])
    goals = run_select(
        f"""
        SELECT {_GOAL_COLUMNS} FROM goals
        WHERE deleted_at IS NULL AND status = ANY(%(wanted)s)
        ORDER BY (status = 'closed'), deadline, id
        """,
        {"wanted": wanted},
    )
    if not goals:
        return []

    ids = [g["id"] for g in goals]
    ms_rows = run_select(
        "SELECT id, goal_id, title, done FROM goal_milestones WHERE goal_id = ANY(%(ids)s) ORDER BY created_at, id",
        {"ids": ids},
    )
    by_goal: dict[int, list] = {g["id"]: [] for g in goals}
    for m in ms_rows:
        by_goal[m["goal_id"]].append(m)

    hoje = _today()
    tracking = _tracking(goals, hoje)
    # Métrica automática exige resolver os vínculos externos ao vivo — só feito para as metas
    # em modo "auto" (a maioria é manual; evita custo desnecessário no caso comum).
    return [
        {**_serialize_goal(
            g, by_goal[g["id"]], today=hoje,
            external_movements=_resolve_external_movements(g["id"]) if g.get("metric_mode") == "auto" else None,
        ), **tracking[g["id"]]}
        for g in goals
    ]


def get_goal(goal_id: int) -> dict:
    """Busca uma meta com os derivados, os ``milestones`` e os ``movements`` (US1 + US2).

    Args:
        goal_id: Id da meta.

    Returns:
        Dicionário da meta (com ``milestones`` ordenados e ``movements`` agrupados por tipo), ou
        ``{"status": "error", ...}`` se não existir (o router converte em 400).
    """
    rows = run_select(f"SELECT {_GOAL_COLUMNS} FROM goals WHERE id = %(id)s AND deleted_at IS NULL", {"id": goal_id})
    if not rows:
        return {"status": "error", "message": "Meta não encontrada."}
    milestones = run_select(
        "SELECT id, title, done FROM goal_milestones WHERE goal_id = %(id)s ORDER BY created_at, id",
        {"id": goal_id},
    )
    # Uma única resolução dos vínculos externos serve tanto a métrica automática (R6) quanto a
    # exibição em movements.external — evita chamar o provedor duas vezes.
    external = _resolve_external_movements(goal_id)
    out = _serialize_goal(rows[0], milestones, include_milestones=True, external_movements=external)
    out.update(_tracking(rows, _today())[goal_id])
    out["movements"] = _movements_for_goal(goal_id)
    out["movements"]["external"] = external
    return out


def update_goal(
    goal_id: int,
    title=_UNSET,
    why=_UNSET,
    life_area=_UNSET,
    metric_target=_UNSET,
    metric_unit=_UNSET,
    metric_current=_UNSET,
    deadline=_UNSET,
    anti_goals=_UNSET,
    accountability=_UNSET,
    value_area=_UNSET,
    about_health=_UNSET,
    weekly_target=_UNSET,
    weekly_current=_UNSET,
    minimum_text=_UNSET,
    starter_text=_UNSET,
    obstacle_text=_UNSET,
    draft=_UNSET,
) -> dict:
    """Edita uma meta (PATCH parcial — só os campos enviados são aplicados).

    Use só as palavras do usuário. Usa a sentinela :data:`_UNSET` para distinguir "não enviado" de
    "enviado como None" (campos opcionais podem ser limpos com ``None``). ``metric_current`` atualiza o
    valor atual (FR-005). ``deadline``, quando enviado, é revalidado.

    Args:
        goal_id: Id da meta.
        title/why/life_area/metric_target/metric_unit/metric_current/deadline/anti_goals/accountability:
            campos a atualizar (ver contrato).
        value_area/about_health/weekly_target/weekly_current/minimum_text/starter_text/obstacle_text:
            plano da meta (ver :func:`create_goal`).
        draft: ``False`` transforma o rascunho em meta; ``True`` volta a rascunho.

    Returns:
        ``{"status": "ok", "message", "previous"}``, com os valores de antes dos campos enviados (para o
        Desfazer: basta editar de novo com eles). Erro se nada mudar, algo for inválido, o id não
        existir, ou se ``metric_current`` for enviado numa meta em modo automático (FR-003/AC3 — use
        :func:`set_metric_mode` para voltar a manual antes de editar).
    """
    sent = {k: v for k, v in {
        "title": title, "deadline": deadline, "why": why, "life_area": life_area, "metric_target": metric_target,
        "metric_unit": metric_unit, "metric_current": metric_current, "anti_goals": anti_goals,
        "accountability": accountability, "value_area": value_area, "about_health": about_health,
        "weekly_target": weekly_target, "weekly_current": weekly_current, "minimum_text": minimum_text,
        "starter_text": starter_text, "obstacle_text": obstacle_text,
    }.items() if v is not _UNSET}
    if not sent and draft is _UNSET:
        return {"status": "error", "message": "Nada para atualizar."}
    if "title" in sent and not (title or "").strip():
        return {"status": "error", "message": "O título da meta não pode ser vazio."}
    if "deadline" in sent:
        try:
            date.fromisoformat(deadline)
        except (TypeError, ValueError):
            return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    if "value_area" in sent:
        sent["value_area"] = value_area or None
    error = _check_plan_fields(sent)
    if error:
        return error

    with get_conn() as conn:
        with conn.cursor() as cur:
            goal = _fetch_goal(cur, goal_id)
            if not goal:
                return {"status": "error", "message": "Meta não encontrada."}
            if "metric_current" in sent and goal["metric_mode"] == "auto":
                return {
                    "status": "error",
                    "message": "Esta meta está em modo automático — o valor vem dos itens vinculados. "
                               "Mude para manual antes de editar o valor atual.",
                }
            # Foto dos campos que vão mudar, já no formato que esta mesma função aceita de volta.
            previous = {k: goal[k] for k in sent}
            if "deadline" in previous:
                previous["deadline"] = goal["deadline"].isoformat()
            for k in ("metric_target", "metric_current"):
                if previous.get(k) is not None:
                    previous[k] = float(previous[k])
            if draft is not _UNSET:
                if goal["status"] == "closed":
                    return {"status": "error", "message": "Esta meta já foi encerrada."}
                previous["draft"] = goal["status"] == "draft"
                sent["status"] = "draft" if draft else "active"
            cur.execute(
                f"UPDATE goals SET {', '.join(f'{k} = %({k})s' for k in sent)}, updated_at = now() WHERE id = %(id)s",
                {**sent, "id": goal_id},
            )
    return {"status": "ok", "message": "Meta atualizada.", "previous": previous}


def delete_goal(goal_id: int) -> dict:
    """Manda uma meta para a lixeira. Nada é perdido: :func:`restore_goal` traz tudo de volta.

    Os itens ligados (experimentos, tarefas, hábitos) continuam onde estão; enquanto a meta estiver na
    lixeira, eles aparecem sem meta.

    Args:
        goal_id: Id da meta.

    Returns:
        Dicionário de status (erro se não existir).
    """
    return _set_trashed(goal_id, True)


def restore_goal(goal_id: int) -> dict:
    """Traz de volta uma meta excluída, com marcos, registros, semanas e itens ligados (Desfazer).

    Args:
        goal_id: Id da meta.

    Returns:
        Dicionário de status (erro se ela não estiver na lixeira).
    """
    return _set_trashed(goal_id, False)


def _set_trashed(goal_id: int, trashed: bool) -> dict:
    """Pôr na lixeira ou tirar dela; erro se a meta não estiver no estado esperado."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE goals SET deleted_at = {'now()' if trashed else 'NULL'}, updated_at = now() "
                f"WHERE id = %s AND deleted_at IS {'NULL' if trashed else 'NOT NULL'}", (goal_id,))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Meta não encontrada."}
    return {"status": "ok", "message": "Meta excluída." if trashed else "Meta de volta."}


# ─────────────────────────────────────────────────────────────────────────────
# Registros e semana (spec 113)
# ─────────────────────────────────────────────────────────────────────────────
def _active_goal(cur, goal_id: int) -> Optional[dict]:
    """Conferir que a meta existe e está ativa; devolve o erro amigável ou ``None``."""
    goal = _fetch_goal(cur, goal_id)
    if not goal:
        return {"status": "error", "message": "Meta não encontrada."}
    if goal["status"] != "active":
        return {"status": "error", "message": "Só dá para registrar numa meta ativa."}
    return None


def log_goal(goal_id: int, done_on: Optional[str] = None, kind: str = "normal") -> dict:
    """Registra que a meta foi feita num dia (a versão normal ou a mínima; as duas contam igual).

    Há um registro por dia. Fazer o completo no mesmo dia substitui o mínimo, nunca o contrário.

    Args:
        goal_id: Id da meta.
        done_on: Dia ``"AAAA-MM-DD"`` (vazio = hoje). Não pode ser no futuro.
        kind: ``"normal"`` ou ``"minimum"`` (o mínimo de uma semana ruim).

    Returns:
        ``{"status": "ok", "done_on", "previous"}``: ``previous`` é o registro que já havia no dia
        (``None`` se não havia), para o Desfazer.
    """
    if kind not in _VALID_LOG_KINDS:
        return {"status": "error", "message": "Tipo inválido: use normal ou minimum."}
    try:
        day = date.fromisoformat(done_on) if done_on else _today()
    except (TypeError, ValueError):
        return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    if day > _today():
        return {"status": "error", "message": "Esse dia ainda não chegou."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            error = _active_goal(cur, goal_id)
            if error:
                return error
            cur.execute("SELECT kind FROM goal_logs WHERE goal_id = %s AND done_on = %s", (goal_id, day))
            row = cur.fetchone()
            cur.execute(
                """INSERT INTO goal_logs (goal_id, done_on, kind) VALUES (%s, %s, %s)
                   ON CONFLICT (goal_id, done_on) DO UPDATE SET kind = EXCLUDED.kind WHERE EXCLUDED.kind = 'normal'""",
                (goal_id, day, kind))
    return {"status": "ok", "message": "Registrado.", "done_on": day.isoformat(), "previous": row[0] if row else None}


def remove_goal_log(goal_id: int, done_on: str, restore: Optional[str] = None) -> dict:
    """Tira o registro de um dia, ou devolve o que havia antes (Desfazer de :func:`log_goal`).

    Args:
        goal_id: Id da meta.
        done_on: Dia ``"AAAA-MM-DD"``.
        restore: O ``previous`` devolvido pelo registro: ``"minimum"``/``"normal"`` volta a ele; vazio apaga.

    Returns:
        Dicionário de status.
    """
    if restore and restore not in _VALID_LOG_KINDS:
        return {"status": "error", "message": "Tipo inválido: use normal ou minimum."}
    try:
        day = date.fromisoformat(done_on)
    except (TypeError, ValueError):
        return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            if restore:
                cur.execute("UPDATE goal_logs SET kind = %s WHERE goal_id = %s AND done_on = %s", (restore, goal_id, day))
            else:
                cur.execute("DELETE FROM goal_logs WHERE goal_id = %s AND done_on = %s", (goal_id, day))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Não havia registro nesse dia."}
    return {"status": "ok", "message": "Registro desfeito."}


def set_goal_week(goal_id: int, week_start: str, hard=_UNSET, note=_UNSET) -> dict:
    """Marca a semana atual ou a anterior como difícil (vale o mínimo) ou guarda o que atrapalhou.

    Args:
        goal_id: Id da meta.
        week_start: Qualquer dia da semana ``"AAAA-MM-DD"`` (vira a segunda-feira dela).
        hard: ``True`` marca como difícil; ``False`` desmarca.
        note: O que atrapalhou (``""`` = prefere não responder; ``None`` = volta a não respondido).

    Returns:
        ``{"status": "ok", "previous": {"hard", "note"}}``, para o Desfazer.
    """
    try:
        monday = GW.monday_of(date.fromisoformat(week_start))
    except (TypeError, ValueError):
        return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    this_week = GW.monday_of(_today())
    if monday not in (this_week, this_week - timedelta(days=7)):
        return {"status": "error", "message": "Só dá para mudar esta semana ou a passada."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            error = _active_goal(cur, goal_id)
            if error:
                return error
            cur.execute("SELECT hard, note FROM goal_weeks WHERE goal_id = %s AND week_start = %s", (goal_id, monday))
            row = cur.fetchone()
            previous = {"hard": bool(row and row[0]), "note": row[1] if row else None}
            new = {"hard": previous["hard"] if hard is _UNSET else bool(hard),
                   "note": previous["note"] if note is _UNSET else note}
            cur.execute(
                """INSERT INTO goal_weeks (goal_id, week_start, hard, note) VALUES (%s, %s, %s, %s)
                   ON CONFLICT (goal_id, week_start) DO UPDATE SET hard = EXCLUDED.hard, note = EXCLUDED.note""",
                (goal_id, monday, new["hard"], new["note"]))
    return {"status": "ok", "message": "Semana atualizada.", "previous": previous}


# ─────────────────────────────────────────────────────────────────────────────
# Marcos (US1)
# ─────────────────────────────────────────────────────────────────────────────
def add_milestone(goal_id: int, title: str) -> dict:
    """Adiciona um marco a uma meta.

    Args:
        goal_id: Id da meta.
        title: Nome do marco (não-vazio).

    Returns:
        ``{"status": "ok", "id": <int>}`` ou erro.
    """
    t = (title or "").strip()
    if not t:
        return {"status": "error", "message": "O nome do marco não pode ser vazio."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            if not _fetch_goal(cur, goal_id):
                return {"status": "error", "message": "Meta não encontrada."}
            cur.execute(
                "INSERT INTO goal_milestones (goal_id, title) VALUES (%s, %s) RETURNING id",
                (goal_id, t),
            )
            mid = cur.fetchone()[0]
    return {"status": "ok", "id": mid, "message": "Marco adicionado."}


def update_milestone(milestone_id: int, title=_UNSET, done=_UNSET) -> dict:
    """Edita um marco (renomear e/ou concluir/reabrir — FR-005).

    Args:
        milestone_id: Id do marco.
        title: Novo nome (opcional).
        done: Novo estado concluído/pendente (opcional).

    Returns:
        Dicionário de status.
    """
    sets, params = [], {"id": milestone_id}
    if title is not _UNSET:
        t = (title or "").strip()
        if not t:
            return {"status": "error", "message": "O nome do marco não pode ser vazio."}
        sets.append("title = %(title)s"); params["title"] = t
    if done is not _UNSET:
        sets.append("done = %(done)s"); params["done"] = bool(done)
    if not sets:
        return {"status": "error", "message": "Nada para atualizar."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE goal_milestones SET {', '.join(sets)} WHERE id = %(id)s", params)
            if cur.rowcount == 0:
                return {"status": "error", "message": "Marco não encontrado."}
    return {"status": "ok", "message": "Marco atualizado."}


def delete_milestone(milestone_id: int) -> dict:
    """Remove um marco.

    Args:
        milestone_id: Id do marco.

    Returns:
        Dicionário de status (erro se não existir).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM goal_milestones WHERE id = %s", (milestone_id,))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Marco não encontrado."}
    return {"status": "ok", "message": "Marco removido."}


def list_goal_areas() -> list:
    """Contagem de metas **ativas** por área da vida (SC-006).

    Metas sem área caem no grupo ``null``. Serve ao apoio à decisão "menos é mais".

    Returns:
        Lista ``[{"life_area": str|None, "active_count": int}]`` ordenada por contagem. É uma **listagem**.
    """
    rows = run_select(
        """
        SELECT life_area, COUNT(*) AS active_count
        FROM goals WHERE status = 'active' AND deleted_at IS NULL
        GROUP BY life_area
        ORDER BY active_count DESC, life_area NULLS LAST
        """
    )
    return [{"life_area": r["life_area"], "active_count": int(r["active_count"])} for r in rows]


# ─────────────────────────────────────────────────────────────────────────────
# Vínculo de movimentos (US2)
# ─────────────────────────────────────────────────────────────────────────────
def _movements_for_goal(goal_id: int) -> dict:
    """Agrega os itens vinculados a uma meta, agrupados por tipo, cada um com status mínimo (FR-009).

    Reusa os serializadores das outras camadas (``get_experiment``/``get_habit``) para o status
    derivado (aderência/consistência). Itens removidos/arquivados são filtrados — não quebram a
    tela (edge case). Import lazy para evitar qualquer ciclo de import.

    Args:
        goal_id: Id da meta.

    Returns:
        ``{"experiments": [...], "tasks": [...], "habits": [...]}``.
    """
    from agents.kaguya.tools_experiments import get_experiment  # lazy — evita ciclo
    from agents.kaguya.tools_habits import get_habit            # lazy — evita ciclo

    # Experimentos (qualquer status): status + aderência via motor da 029.
    experiments = []
    for r in run_select("SELECT id FROM tiny_experiments WHERE goal_id = %(g)s ORDER BY id", {"g": goal_id}):
        e = get_experiment(r["id"])
        if e.get("status") == "error":
            continue
        experiments.append({"id": e["id"], "title": e["title"], "status": e["status"],
                            "is_health": e["is_health"], "adherence_pct": e["adherence_pct"],
                            # O que ficou do experimento aparece ao lado da meta (spec 113, FR-030).
                            "verdict": e["verdict"], "review": e["review"], "review_surprise": e["review_surprise"]})

    # Tarefas vivas: aberta/concluída.
    tasks = [
        {"id": t["id"], "title": t["title"], "completed": t["completed_at"] is not None}
        for t in run_select(
            "SELECT id, title, completed_at FROM tasks WHERE goal_id = %(g)s AND deleted_at IS NULL ORDER BY id",
            {"g": goal_id},
        )
    ]

    # Hábitos ativos: consistência via motor "caixa d'água".
    habits = []
    for r in run_select("SELECT id FROM habits WHERE goal_id = %(g)s AND archived_at IS NULL ORDER BY id", {"g": goal_id}):
        h = get_habit(r["id"])
        if h.get("status") == "error":
            continue
        habits.append({"id": h["id"], "name": h["name"], "consistency": h["consistency"]})

    return {"experiments": experiments, "tasks": tasks, "habits": habits}


def link_movement(goal_id: int, item_type: str, item_id: int) -> dict:
    """Vincula um item de execução (experimento/tarefa/hábito) a uma meta (US2).

    Seta a coluna ``goal_id`` na tabela do item. Reatribuição sobrescreve (cardinalidade D1 — um
    item só pertence a uma meta). Valida que a meta e o item existem e que o item está vivo/ativo
    (edge case: vincular item arquivado/removido → erro).

    Args:
        goal_id: Id da meta.
        item_type: ``"experiment"`` | ``"task"`` | ``"habit"``.
        item_id: Id do item.

    Returns:
        Dicionário de status.
    """
    if item_type not in _VALID_ITEM_TYPES:
        return {"status": "error", "message": "Tipo de item inválido."}
    table, _title, alive = _ITEM_TABLES[item_type]
    with get_conn() as conn:
        with conn.cursor() as cur:
            if not _fetch_goal(cur, goal_id):
                return {"status": "error", "message": "Meta não encontrada."}
            # Só vincula itens vivos/ativos (o filtro `alive` varia por tipo).
            cur.execute(f"UPDATE {table} SET goal_id = %s WHERE id = %s AND {alive}", (goal_id, item_id))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Item não encontrado ou indisponível para vínculo."}
    return {"status": "ok", "message": "Item vinculado à meta."}


def unlink_movement(item_type: str, item_id: int) -> dict:
    """Desvincula um item de execução de sua meta (seta ``goal_id = NULL``) — US2.

    O item continua existindo intacto na sua seção de origem (FR-010).

    Args:
        item_type: ``"experiment"`` | ``"task"`` | ``"habit"``.
        item_id: Id do item.

    Returns:
        Dicionário de status.
    """
    if item_type not in _VALID_ITEM_TYPES:
        return {"status": "error", "message": "Tipo de item inválido."}
    table, _title, _alive = _ITEM_TABLES[item_type]
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"UPDATE {table} SET goal_id = NULL WHERE id = %s AND goal_id IS NOT NULL", (item_id,))
            if cur.rowcount == 0:
                return {"status": "error", "message": "Item não estava vinculado."}
    return {"status": "ok", "message": "Item desvinculado."}


def list_linkable_items(item_type: str) -> list:
    """Lista itens de um tipo que podem ser vinculados a uma meta (US2).

    Traz os itens vivos/em andamento do tipo pedido, cada um com ``linked_goal_id`` (a meta a que
    já pertence, se houver) para a UI avisar que vincular vai **reatribuir** (cardinalidade D1).

    Args:
        item_type: ``"experiment"`` | ``"task"`` | ``"habit"``.

    Returns:
        Lista ``[{"id", "label", "linked_goal_id"}]``. É uma **listagem**.
    """
    if item_type not in _VALID_ITEM_TYPES:
        return []
    table, title_col, _alive = _ITEM_TABLES[item_type]
    where = _LINKABLE_FILTER[item_type]
    rows = run_select(
        # Meta na lixeira não conta como vínculo: o item aparece livre.
        f"SELECT id, {title_col} AS label, (SELECT g.id FROM goals g WHERE g.id = {table}.goal_id AND g.deleted_at IS NULL) "
        f"AS linked_goal_id FROM {table} WHERE {where} ORDER BY id DESC"
    )
    return [{"id": r["id"], "label": r["label"], "linked_goal_id": r["linked_goal_id"]} for r in rows]


# ─────────────────────────────────────────────────────────────────────────────
# Vínculo externo (cross-agent) + métrica automática — spec 036
# ─────────────────────────────────────────────────────────────────────────────
def list_goal_link_providers() -> list:
    """Lista os provedores de vínculo de meta registrados (ex.: livros da Frieren).

    Returns:
        Lista ``[{"id", "name"}, ...]``. É uma **listagem**.
    """
    return GLP.list_providers()


def search_goal_link_items(provider_id: str, query: str) -> list:
    """Busca itens vinculáveis num provedor (US1 — passo 1 do picker de vínculo).

    Args:
        provider_id: Chave do provedor (ver :func:`list_goal_link_providers`).
        query: Texto de busca.

    Returns:
        Lista de itens do provedor, ou ``[]`` se o provedor não existir/falhar (best-effort —
        FR-008). É uma **listagem**.
    """
    result = GLP.search(provider_id, query)
    return result or []


def link_external_item(goal_id: int, provider_id: str, entity_id: str) -> dict:
    """Vincula um item de outro agente a uma meta (US1).

    Idempotente (``ON CONFLICT DO NOTHING``) — vincular o mesmo item duas vezes não duplica.
    Não exclusivo: o mesmo item pode ser vinculado a mais de uma meta (edge case do spec).

    Args:
        goal_id: Id da meta.
        provider_id: Chave do provedor (ex.: ``"frieren_books"``).
        entity_id: Id da entidade no domínio dono (ex.: uuid do livro).

    Returns:
        Dicionário de status (erro se a meta não existir).
    """
    if not run_select("SELECT 1 FROM goals WHERE id = %(id)s AND deleted_at IS NULL", {"id": goal_id}):
        return {"status": "error", "message": "Meta não encontrada."}
    run_select(
        """
        INSERT INTO goal_external_links (goal_id, provider_id, entity_id)
        VALUES (%(g)s, %(p)s, %(e)s)
        ON CONFLICT (goal_id, provider_id, entity_id) DO NOTHING
        RETURNING id
        """,
        {"g": goal_id, "p": provider_id, "e": entity_id},
    )
    return {"status": "ok", "message": "Item vinculado à meta."}


def unlink_external_item(goal_id: int, provider_id: str, entity_id: str) -> dict:
    """Desvincula um item externo de uma meta (US1).

    O item de origem (ex.: o livro na Frieren) permanece intacto — só o vínculo é removido
    (FR-011).

    Args:
        goal_id: Id da meta.
        provider_id: Chave do provedor.
        entity_id: Id da entidade vinculada.

    Returns:
        Dicionário de status (erro se o vínculo não existir).
    """
    affected = _delete_external_link(goal_id, provider_id, entity_id)
    if affected == 0:
        return {"status": "error", "message": "Vínculo não encontrado."}
    return {"status": "ok", "message": "Item desvinculado."}


def _delete_external_link(goal_id: int, provider_id: str, entity_id: str) -> int:
    """Remove uma linha de ``goal_external_links``; devolve quantas linhas foram afetadas.

    Isolado numa função própria (em vez de inline em :func:`unlink_external_item`) só para manter
    o padrão de cursor explícito usado no resto do módulo.

    Args:
        goal_id: Id da meta.
        provider_id: Chave do provedor.
        entity_id: Id da entidade vinculada.

    Returns:
        Número de linhas removidas (0 ou 1 — a UNIQUE garante no máximo uma).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM goal_external_links WHERE goal_id = %s AND provider_id = %s AND entity_id = %s",
                (goal_id, provider_id, entity_id),
            )
            return cur.rowcount


def set_metric_mode(goal_id: int, mode: str) -> dict:
    """Alterna o modo da métrica de uma meta entre ``"manual"`` e ``"auto"`` (R7).

    ``manual → auto``: só troca o modo — a leitura passa a calcular o valor ao vivo. ``auto →
    manual``: calcula o valor automático uma última vez e o grava em ``metric_current`` antes de
    trocar o modo (edge case do spec: "o último valor calculado vira o valor manual inicial").

    Args:
        goal_id: Id da meta.
        mode: ``"manual"`` | ``"auto"``.

    Returns:
        Dicionário de status (erro se o modo for inválido ou a meta não existir).
    """
    if mode not in _VALID_METRIC_MODES:
        return {"status": "error", "message": "Modo inválido: use manual ou auto."}
    goal_rows = run_select("SELECT metric_mode FROM goals WHERE id = %(id)s", {"id": goal_id})
    if not goal_rows:
        return {"status": "error", "message": "Meta não encontrada."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            if mode == "manual" and goal_rows[0]["metric_mode"] == "auto":
                # Congela o último valor calculado antes de voltar a ser editável (edge case).
                frozen = _auto_metric_value(_resolve_external_movements(goal_id))
                cur.execute(
                    "UPDATE goals SET metric_mode = 'manual', metric_current = %s, updated_at = now() WHERE id = %s",
                    (frozen, goal_id),
                )
            else:
                cur.execute(
                    "UPDATE goals SET metric_mode = %s, updated_at = now() WHERE id = %s",
                    (mode, goal_id),
                )
    return {"status": "ok", "message": "Modo da métrica atualizado."}


# ─────────────────────────────────────────────────────────────────────────────
# Revisão / encerramento (US3)
# ─────────────────────────────────────────────────────────────────────────────
def review_goal(goal_id: int, decision: Optional[str] = None, feels_good: Optional[bool] = None,
                note: Optional[str] = None, new_deadline: Optional[str] = None) -> dict:
    """Guarda a resposta à pergunta leve sobre a meta ("está te fazendo bem? ainda faz sentido?").

    Nada é obrigatório. Sem ``decision``, a pergunta só é dispensada até o mês seguinte. "Continuar" e
    "mudar" mantêm a meta ativa; "deixar ir" encerra, sem julgamento. A escolha é sempre do usuário.

    Args:
        goal_id: Id da meta.
        decision: ``"continue"`` | ``"change"`` | ``"let_go"`` (vazio = deixar para depois).
        feels_good: Se está fazendo bem (opcional).
        note: O que ficou de aprendizado (opcional).
        new_deadline: Novo prazo ``"AAAA-MM-DD"``, ao continuar (opcional).

    Returns:
        ``{"status": "ok", "review_id": <int>}``; o id serve para :func:`undo_goal_review`.
    """
    if decision is not None and decision not in _VALID_DECISIONS:
        return {"status": "error", "message": "Escolha inválida: use continue, change ou let_go."}
    if new_deadline:
        try:
            date.fromisoformat(new_deadline)
        except (TypeError, ValueError):
            return {"status": "error", "message": "Data inválida: use o formato AAAA-MM-DD."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            goal = _fetch_goal(cur, goal_id)
            if not goal:
                return {"status": "error", "message": "Meta não encontrada."}
            if goal["status"] != "active":
                return {"status": "error", "message": "Só dá para revisar uma meta ativa."}
            # Como a meta estava antes: é o que o Desfazer devolve.
            previous = {"status": goal["status"], "outcome": goal["outcome"], "review": goal["review"],
                        # O prazo só entra se esta resposta vai mudá-lo (ver undo_goal_review).
                        "deadline": goal["deadline"].isoformat() if new_deadline else None}
            cur.execute(
                "INSERT INTO goal_reviews (goal_id, feels_good, note, decision, previous) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (goal_id, feels_good, note, decision, json.dumps(previous)))
            review_id = cur.fetchone()[0]
            if decision == "let_go":
                cur.execute("UPDATE goals SET status = 'closed', outcome = 'let_go', review = %s, updated_at = now() "
                            "WHERE id = %s", (note, goal_id))
            elif new_deadline:
                cur.execute("UPDATE goals SET deadline = %s, updated_at = now() WHERE id = %s", (new_deadline, goal_id))
    return {"status": "ok", "id": goal_id, "review_id": review_id,
            "message": "Meta encerrada." if decision == "let_go" else "Anotado."}


def undo_goal_review(goal_id: int, review_id: int) -> dict:
    """Desfaz a última resposta sobre a meta; serve também para reabrir uma meta encerrada.

    Args:
        goal_id: Id da meta.
        review_id: O id devolvido por :func:`review_goal` (ou o ``last_review_id`` da meta).

    Returns:
        Dicionário de status. Erro se houver uma resposta mais nova: desfazer fora de ordem apagaria o que
        veio depois.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, decision, previous FROM goal_reviews WHERE goal_id = %s ORDER BY id DESC LIMIT 1", (goal_id,))
            row = cur.fetchone()
            if not row or row[0] != review_id:
                return {"status": "error", "message": "Só dá para desfazer a última resposta."}
            before = row[2]
            # Só mexe na meta se a resposta mexeu: dispensar a pergunta não pode voltar um prazo editado depois.
            if row[1] == "let_go":
                cur.execute("UPDATE goals SET status = %s, outcome = %s, review = %s, updated_at = now() WHERE id = %s",
                            (before["status"], before["outcome"], before["review"], goal_id))
            elif before.get("deadline"):
                cur.execute("UPDATE goals SET deadline = %s, updated_at = now() WHERE id = %s", (before["deadline"], goal_id))
            cur.execute("DELETE FROM goal_reviews WHERE id = %s", (review_id,))
    return {"status": "ok", "message": "Desfeito."}
