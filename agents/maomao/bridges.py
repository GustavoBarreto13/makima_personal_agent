"""Pontes da Maomao com outros agentes (spec 084).

Regra: a Maomao nunca escreve nas tabelas de outro agente. Aqui só existem leituras
(Violet) e, nas próximas fatias, chamadas às tools públicas da Nami e da Kaguya.

Usage:
    >>> from agents.maomao.bridges import get_violet_day_context
    >>> get_violet_day_context("2026-12-18")  # doctest: +SKIP
    {'available': False, 'emotions': []}
"""

from __future__ import annotations

import logging
import unicodedata
from datetime import date, timedelta

from agents.db import run_select

logger = logging.getLogger(__name__)


def get_violet_day_context(day: date) -> dict:
    """Ler (somente leitura) o que a Violet registrou no dia: emoções e intensidade.

    A Violet não guarda sono nem estresse como números; ela guarda registros emocionais
    (emoção + intensidade 0–10). Devolvemos isso como contexto; sono, estresse e cansaço
    continuam vindo do fallback opcional da própria Maomao.

    Args:
        day: Dia local consultado.

    Returns:
        ``{"available": bool, "emotions": [{"name", "intensity"}]}``. Se a Violet não tem
        nada no dia (ou o banco dela não responde), ``available`` é ``False`` e a lista vem
        vazia — a Maomao nunca insiste nem trava por causa disso.
    """
    try:
        # Junta registro emocional -> página do dia -> nome da emoção.
        rows = run_select(
            """
            SELECT e.name AS name, l.intensity AS intensity
              FROM journal_emotion_logs l
              JOIN journal_pages p ON p.id = l.page_id
              LEFT JOIN journal_emotions e ON e.id = l.emotion_id
             WHERE p.date = %(day)s
             ORDER BY l.created_at
            """,
            {"day": day},
        )
    except Exception:  # noqa: BLE001 — a ponte é opcional: qualquer falha vira "sem dados"
        logger.info("Maomao: contexto da Violet indisponível.", exc_info=True)
        return {"available": False, "emotions": []}

    emotions = [{"name": r.get("name") or "", "intensity": r.get("intensity")} for r in rows]
    return {"available": bool(emotions), "emotions": emotions}


def get_violet_range_context(start_day: date, end_day: date) -> dict[str, list[dict]]:
    """Ler (somente leitura) os registros emocionais da Violet num intervalo de dias.

    Faz UMA consulta para o período todo (em vez de uma por dia), usada na linha do tempo
    multifatorial das estatísticas e do relatório de consulta.

    Args:
        start_day: Primeiro dia (inclusive).
        end_day: Último dia (inclusive).

    Returns:
        ``{"AAAA-MM-DD": [{"name", "intensity"}]}``. Qualquer falha (Violet fora do ar, tabela
        ausente) vira ``{}`` — a Maomao nunca trava por causa da Violet.
    """
    try:
        rows = run_select(
            """
            SELECT p.date AS day, e.name AS name, l.intensity AS intensity
              FROM journal_emotion_logs l
              JOIN journal_pages p ON p.id = l.page_id
              LEFT JOIN journal_emotions e ON e.id = l.emotion_id
             WHERE p.date BETWEEN %(start)s AND %(end)s
             ORDER BY p.date, l.created_at
            """,
            {"start": start_day, "end": end_day},
        )
    except Exception:  # noqa: BLE001 — ponte opcional: falha silenciosa
        logger.info("Maomao: intervalo da Violet indisponível.", exc_info=True)
        return {}

    out: dict[str, list[dict]] = {}
    for r in rows:
        day = r.get("day")
        key = day.isoformat() if hasattr(day, "isoformat") else str(day)
        out.setdefault(key, []).append({"name": r.get("name") or "", "intensity": r.get("intensity")})
    return out


def send_shopping_to_nami(items: list[dict | str], list_name: str = "Mercado") -> dict:
    """Enviar itens de compra para a lista da Nami (a Maomao só usa as tools públicas dela).

    A Nami separa itens por vírgula, então cada item é limpo (sem vírgulas) antes de
    juntar tudo numa frase só. Se já existe outra lista ativa (ex.: "Farmácia") e a
    "Mercado" ainda não existe, ela é criada antes — senão a Nami recusaria o envio.
    Itens que já estão pendentes na lista não duplicam (a própria Nami cuida disso).

    Args:
        items: Itens como dicionário (``name``/``qty``/``unit``) ou texto simples.
        list_name: Nome da lista de destino (padrão ``"Mercado"``).

    Returns:
        ``{"status": "ok", "sent_count", "list_name", "items", "message"}`` ou
        ``{"status": "error", "message"}`` em português.

    Example:
        >>> send_shopping_to_nami([])
        {'status': 'error', 'message': 'Não há itens para enviar para a Nami.'}
    """
    from agents.maomao import models_pure as M  # noqa: PLC0415 — evita ciclo de import

    # Agrupa pelo nome: o mesmo ingrediente em unidades diferentes vira UMA linha ("Arroz (2 xíc + 500g)"),
    # porque a Nami descarta o segundo item de mesmo nome.
    groups: dict[str, dict] = {}
    for item in items or []:
        if isinstance(item, dict):
            name = " ".join(str(item.get("name", "")).replace(",", " ").split())
            part = M.shopping_line({**item, "name": name})[len(name):].strip() if name else ""
        else:
            # Texto solto do MCP ("Arroz 2 xícaras"): separa nome e quantidade como a Nami faz.
            from agents.nami.tools_shopping import _parse_item_text  # noqa: PLC0415

            name, part = _parse_item_text(" ".join(str(item).replace(",", " ").split()))
        if not name:
            continue
        group = groups.setdefault(name.lower(), {"name": name, "parts": []})
        if part and part not in group["parts"]:
            group["parts"].append(part)
    lines = [
        g["name"] if not g["parts"]
        else f"{g['name']} {g['parts'][0]}" if len(g["parts"]) == 1
        else f"{g['name']} ({' + '.join(g['parts'])})"
        for g in groups.values()
    ]
    if not lines:
        return {"status": "error", "message": "Não há itens para enviar para a Nami."}

    target = (list_name or "Mercado").strip() or "Mercado"
    try:
        # Import lazy: a Nami é outro agente e só é carregada quando realmente usamos a ponte.
        from agents.nami import tools_shopping as nami  # noqa: PLC0415
        from agents.nami.tools import _norm  # noqa: PLC0415

        # Lista de destino por IGUALDADE exata do nome (a busca por prefixo da Nami confundiria
        # "Mercado" com "Mercado do mês"); se não existe, cria e usa o id direto.
        active = nami.list_shopping_lists("ativa").get("lists", [])
        match = next((l for l in active if _norm(l["name"]) == _norm(target)), None)
        if match:
            list_id = match["id"]
        else:
            created = nami.create_shopping_list(target)
            if created.get("status") == "error":
                return {"status": "error", "message": created.get("message", "Não consegui criar a lista na Nami.")}
            list_id = created["id"]
        res = nami.add_shopping_items(items=", ".join(lines), list_id=list_id)
    except Exception:  # noqa: BLE001 — a Nami pode estar fora do ar; nunca vaza detalhe técnico
        logger.warning("Maomao: falha ao enviar compras para a Nami.", exc_info=True)
        return {"status": "error", "message": "Não consegui falar com a Nami agora. Tente de novo em instantes."}

    if res.get("status") != "ok":
        return {"status": "error", "message": res.get("message", "A Nami não aceitou os itens.")}
    created_items = res.get("items", [])
    return {
        "status": "ok",
        "sent_count": len(created_items),
        "list_name": res.get("list_name", target),
        "items": created_items,
        "message": res.get("message", ""),
    }


# ─────────────────────────────────────────────────────────────────────────────
# KAGUYA — experimentos semanais ("Tiny Experiments") da Nutrição (US7)
# ─────────────────────────────────────────────────────────────────────────────
# A Maomao NÃO tem motor próprio de experimentos: tudo é delegado às tools públicas da Kaguya.
# Como a Kaguya não tem "tag" em experimentos, os da Nutrição são os que têm a tarefa de check-in
# (série) dentro da lista "Nutrição".

NUTRITION_PROJECT_NAME = "Nutrição"

# Respostas aceitas para "fiz / não fiz" (sem acento, minúsculas, espaço vira "_").
_DONE_WORDS = {"fiz", "sim", "done", "parcial", "feito", "true", "1", "ok", "fiz_um_pouco"}
_NOT_DONE_WORDS = {"nao_fiz", "nao", "pulado", "pulei", "false", "0", "skip", "skipped"}
# Aliases em português dos veredictos da Kaguya (persist/pause/pivot).
_VERDICT_ALIASES = {
    "persist": "persist", "manter": "persist", "continuar": "persist", "persistir": "persist",
    "pause": "pause", "pausar": "pause", "pausa": "pause",
    "pivot": "pivot", "adaptar": "pivot", "mudar": "pivot", "pivotar": "pivot",
}


def _error(message: str) -> dict:
    """Montar a resposta de erro padrão (mensagem curta e acolhedora, sem detalhe técnico)."""
    return {"status": "error", "message": message}


def _fold(text: object) -> str:
    """Normalizar texto livre: minúsculas, sem acento, espaços viram ``_`` (para comparar aliases)."""
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return "_".join(plain.lower().split())


def _find_project_id() -> int | None:
    """Achar a lista "Nutrição" por igualdade EXATA do nome (sem prefixo: "Nutrição esportiva" não vale).

    Raises:
        Exception: Se o banco falhar (quem precisa de "falhar fechado" deixa subir).
    """
    rows = run_select(
        "SELECT id FROM task_projects WHERE LOWER(TRIM(name)) = %(name)s "
        "AND archived_at IS NULL AND deleted_at IS NULL ORDER BY id LIMIT 1",
        {"name": NUTRITION_PROJECT_NAME.lower()},
    )
    return rows[0]["id"] if rows else None


def _get_nutrition_project_id(create: bool = False) -> int | None:
    """Achar (ou criar, se ``create=True``) a lista "Nutrição" da Kaguya.

    Args:
        create: ``True`` cria a lista quando não existe uma com esse nome exato.

    Returns:
        O id da lista, ou ``None`` se não existe (e não era para criar) ou a Kaguya falhou.
    """
    try:
        project_id = _find_project_id()
        if project_id is None and create:
            # Import lazy: a Kaguya só é carregada quando a ponte é realmente usada.
            from agents.kaguya import tools_projects as kaguya_projects  # noqa: PLC0415

            created = kaguya_projects.create_project(name=NUTRITION_PROJECT_NAME)
            if created.get("status") == "ok":
                project_id = created.get("id")
        return project_id
    except Exception:  # noqa: BLE001 — Kaguya fora do ar nunca quebra a Maomao
        logger.warning("Maomao: não consegui acessar a lista 'Nutrição' da Kaguya.", exc_info=True)
        return None


def _nutrition_series_ids(project_id: int) -> set[str]:
    """Ler os ``series_id`` das tarefas da lista Nutrição (inclui concluídas e já encerradas)."""
    rows = run_select(
        "SELECT DISTINCT series_id::text AS sid FROM tasks "
        "WHERE project_id = %(pid)s AND series_id IS NOT NULL",
        {"pid": project_id},
    )
    return {r["sid"] for r in rows}


def _series_titles(project_id: int, series: list[str]) -> dict[str, str]:
    """Título da tarefa de check-in de cada série (é a "ação mínima" do dia)."""
    rows = run_select(
        "SELECT DISTINCT ON (series_id) series_id::text AS sid, title FROM tasks "
        "WHERE project_id = %(pid)s AND series_id::text = ANY(%(s)s) "
        "ORDER BY series_id, (completed_at IS NOT NULL), due_date DESC NULLS LAST, id DESC",
        {"pid": project_id, "s": series},
    )
    return {r["sid"]: r["title"] for r in rows}


def _iso(value: object) -> object:
    """Datas viram texto ISO; o resto passa como está."""
    return value.isoformat() if hasattr(value, "isoformat") else value


def _slim_experiment(exp: dict, task_title: str | None = None) -> dict:
    """Reduzir o experimento ao que a Maomao mostra.

    Fica de fora de propósito: ``adherence_pct``, ``periods_expected`` e ``is_overdue`` (atraso).
    ``action`` é a ação mínima diária (título da tarefa de check-in, ou o "porquê"), só quando
    é diferente do título do experimento.
    """
    keys = ("id", "title", "hypothesis", "why", "cadence", "start_date", "end_date", "status",
            "verdict", "review", "periods_done", "logged_current", "days_remaining", "series_id", "task")
    out = {k: _iso(exp.get(k)) for k in keys}
    title = (exp.get("title") or "").strip()
    action = next((c.strip() for c in (task_title, exp.get("why")) if c and c.strip() and c.strip() != title), None)
    out["action"] = action
    return out


def _read_nutrition_experiments(project_id: int) -> list[dict]:
    """Leitura PURA (só SELECT) dos experimentos da Nutrição: nada é fechado nem escrito na Kaguya."""
    from agents.maomao import models_pure as M  # noqa: PLC0415

    series = sorted(_nutrition_series_ids(project_id))
    if not series:
        return []
    rows = run_select(
        "SELECT id, title, why, hypothesis, cadence, start_date, end_date, status, verdict, review, "
        "series_id::text AS series_id FROM tiny_experiments WHERE series_id::text = ANY(%(s)s) "
        "ORDER BY (status = 'completed'), start_date DESC, id DESC",
        {"s": series},
    )
    if not rows:
        return []
    logs = run_select(
        "SELECT experiment_id, period_date, done FROM tiny_experiment_logs WHERE experiment_id = ANY(%(ids)s)",
        {"ids": [r["id"] for r in rows]},
    )
    titles = _series_titles(project_id, series)
    today = M.today_local()
    out = []
    for r in rows:
        mine = [l for l in logs if l["experiment_id"] == r["id"]]
        item = {
            **r,
            "periods_done": sum(1 for l in mine if l["done"]),
            "logged_current": any(l["period_date"] == today for l in mine),
            "days_remaining": max(0, (r["end_date"] - today).days),
            "task": None,
        }
        out.append(_slim_experiment(item, titles.get(r["series_id"])))
    return out


def _strict_nutrition_experiments(read_only: bool = False) -> list[dict]:
    """Listar experimentos da Nutrição; qualquer falha do banco SOBE (para quem precisa falhar fechado)."""
    project_id = _find_project_id()
    if project_id is None:
        return []
    if read_only:
        return _read_nutrition_experiments(project_id)
    series = _nutrition_series_ids(project_id)
    if not series:
        return []
    from agents.kaguya import tools_experiments as kaguya_exp  # noqa: PLC0415

    titles = _series_titles(project_id, sorted(series))
    return [
        _slim_experiment(e, titles.get(str(e["series_id"])))
        for e in kaguya_exp.list_experiments(include_completed=True)
        if e.get("series_id") and str(e["series_id"]) in series
    ]


def list_nutrition_experiments(read_only: bool = False) -> list[dict]:
    """Listar os experimentos da Nutrição (ativos e concluídos), do mais novo para o mais antigo.

    Args:
        read_only: ``True`` lê direto do banco só com SELECT (usado em ``/stats`` e ``/report``).
            ``False`` usa a listagem da Kaguya, que também fecha períodos vencidos (escreve).

    Returns:
        Lista de experimentos enxutos. Lista vazia se a lista "Nutrição" ainda não existe ou se a
        Kaguya não está disponível (ex.: banco de teste sem as tabelas dela).
    """
    try:
        return _strict_nutrition_experiments(read_only=read_only)
    except Exception:  # noqa: BLE001 — falha silenciosa: /stats e /report seguem sem experimentos
        logger.info("Maomao: experimentos da Kaguya indisponíveis.", exc_info=True)
        return []


def _find_nutrition_experiment(experiment_id: int) -> dict | None:
    """Achar um experimento pelo id, só se ele pertence à Nutrição (nunca mexe nos de outras áreas)."""
    return next((e for e in list_nutrition_experiments() if e["id"] == experiment_id), None)


def create_nutrition_experiment(title: str, hypothesis: str = "", action: str = "", days: int = 7) -> dict:
    """Criar um experimento diário da Nutrição na Kaguya (no máximo um ativo por vez).

    Args:
        title: A frase do experimento (ex.: "Vou comer algo leve ao acordar por 7 dias").
        hypothesis: "Talvez se eu __, então __" (opcional).
        action: Texto curto da tarefa diária de check-in (vazio = o próprio título).
        days: Duração em dias, de 1 a 30 (padrão 7).

    Returns:
        ``{"status": "ok", "experiment", "message"}`` ou ``{"status": "error", "message"}``.
    """
    from agents.maomao import models_pure as M  # noqa: PLC0415 — evita ciclo de import

    title = " ".join((title or "").split())
    if not title:
        return _error("Dê um nome curto ao experimento para eu criar.")
    try:
        days = max(1, min(int(days), 30))
    except (TypeError, ValueError):
        days = 7
    start = M.today_local()
    end = start + timedelta(days=days - 1)
    try:
        from agents.db import get_conn  # noqa: PLC0415
        from agents.kaguya import tools_experiments as kaguya_exp  # noqa: PLC0415

        # A trava vale até o fim da transação: duas criações simultâneas não passam juntas pela
        # checagem "só um ativo". O experimento é gravado (e confirmado) pela Kaguya ainda dentro dela.
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext('maomao_nutrition_experiment'))")
            # Falha fechado: se não conseguir conferir os ativos, NÃO cria (não finge lista vazia).
            if any(e["status"] != "completed" for e in _strict_nutrition_experiments()):
                return _error("Você já tem um experimento em andamento. Que tal concluir ou revisar ele antes de começar outro?")
            project_id = _get_nutrition_project_id(create=True)
            if project_id is None:
                return _error("Não consegui falar com a Kaguya agora. Tente de novo em instantes.")
            res = kaguya_exp.create_experiment(
                title=title, start_date=start.isoformat(), end_date=end.isoformat(),
                hypothesis=(hypothesis or "").strip() or None, cadence="daily",
                create_task=True, task_title=(action or "").strip() or title, project_id=project_id,
                about_health=True,  # experimento da Nutrição é sempre de saúde: não sai da Makima
            )
    except Exception:  # noqa: BLE001
        logger.warning("Maomao: falha ao criar experimento na Kaguya.", exc_info=True)
        return _error("Não consegui falar com a Kaguya agora. Tente de novo em instantes.")
    if res.get("status") != "ok":
        return _error(res.get("message", "A Kaguya não aceitou o experimento."))

    experiment = _find_nutrition_experiment(res["id"])
    return {"status": "ok", "experiment": experiment, "message": f"Experimento criado por {days} dias. Sem pressa."}


def log_nutrition_experiment(experiment_id: int, outcome: object, day: str = "", note: str = "") -> dict:
    """Registrar o check-in do dia de um experimento da Nutrição.

    Args:
        experiment_id: Id do experimento (precisa ser da Nutrição).
        outcome: ``True``/``False`` ou texto: ``fiz``/``sim``/``done``/``parcial`` (feito) e
            ``nao_fiz``/``nao``/``pulado`` (não feito).
        day: Data ``AAAA-MM-DD`` (vazio = hoje).
        note: Observação livre opcional.

    Returns:
        ``{"status": "ok", "experiment", "message"}`` ou erro em português.
    """
    from agents.maomao import models_pure as M  # noqa: PLC0415

    if isinstance(outcome, bool):
        done = outcome
    else:
        word = _fold(outcome)
        if word in _DONE_WORDS:
            done = True
        elif word in _NOT_DONE_WORDS:
            done = False
        else:
            return _error("Responda com 'fiz' ou 'não fiz'.")
    try:
        period = M.parse_day(day).isoformat()
    except M.ValidationError as exc:
        return _error(str(exc))
    if _find_nutrition_experiment(experiment_id) is None:
        return _error("Não encontrei esse experimento na Nutrição.")
    try:
        from agents.kaguya import tools_experiments as kaguya_exp  # noqa: PLC0415

        res = kaguya_exp.log_experiment(experiment_id, period, done, note=(note or "").strip() or None)
    except Exception:  # noqa: BLE001
        logger.warning("Maomao: falha ao registrar check-in na Kaguya.", exc_info=True)
        return _error("Não consegui falar com a Kaguya agora. Tente de novo em instantes.")
    if res.get("status") != "ok":
        return _error(res.get("message", "Não consegui registrar agora."))
    return {"status": "ok", "experiment": _find_nutrition_experiment(experiment_id),
            "message": "Anotado. Qualquer resposta ajuda a aprender."}


def review_nutrition_experiment(experiment_id: int, verdict: str, review: str = "") -> dict:
    """Encerrar um experimento da Nutrição com a revisão semanal.

    Args:
        experiment_id: Id do experimento (precisa ser da Nutrição).
        verdict: ``persist``/``pause``/``pivot`` (ou ``manter``/``pausar``/``adaptar``).
        review: O que você aprendeu, em uma frase.

    Returns:
        ``{"status": "ok", "experiment", "message"}`` ou erro em português.
    """
    code = _VERDICT_ALIASES.get(_fold(verdict))
    if code is None:
        return _error("Escolha entre manter, pausar ou adaptar.")
    if _find_nutrition_experiment(experiment_id) is None:
        return _error("Não encontrei esse experimento na Nutrição.")
    try:
        from agents.kaguya import tools_experiments as kaguya_exp  # noqa: PLC0415

        res = kaguya_exp.review_experiment(experiment_id, code, (review or "").strip())
    except Exception:  # noqa: BLE001
        logger.warning("Maomao: falha ao revisar experimento na Kaguya.", exc_info=True)
        return _error("Não consegui falar com a Kaguya agora. Tente de novo em instantes.")
    if res.get("status") != "ok":
        return _error(res.get("message", "Não consegui concluir agora."))
    return {"status": "ok", "experiment": _find_nutrition_experiment(experiment_id),
            "message": "Revisão guardada. Observar com curiosidade já é cuidado."}
