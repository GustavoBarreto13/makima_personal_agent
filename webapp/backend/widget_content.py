"""O que cada widget do Android mostra e grava (spec 098).

O router `routers/widgets.py` só confere o token, a hora do toque e devolve o que sai daqui. Este módulo junta as
funções que o site já usa (Hoje, Kaguya, Maomao, Marin, Mai) e cuida de duas promessas dos widgets:

- **Privacidade**: item de saúde sai com `private: true` e o título neutro. A troca é feita aqui, no servidor, para o
  título de verdade nunca chegar ao celular.
- **Desfazer**: toda gravação devolve `undo = {"kind", "ref", "before"}`. O celular guarda isso sem olhar dentro e manda
  de volta para `undo()`, que confere se o item não mudou depois.

Usage:
    from webapp.backend import widget_content

    widget_content.day()
    done = widget_content.complete_task(12, at=None)
    widget_content.undo(email, done["undo"])
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Optional

from agents.db import run_select
from agents.kaguya.tz import SP_TZ, now_sp, today_sp

PRIVATE_TITLE = "Item privado"
CHANGED = "Isso mudou depois. Abra para ver."
_NO_REASON = "Não consegui concluir. Tente de novo."
# Listas maiores que isto não cabem num widget: o resto fica em "Mais N na Kaguya".
MAX_TOMORROW = 10
MAX_WORKS = 4


class WidgetError(Exception):
    """Recusa com uma frase para a pessoa.

    Attributes:
        message: O texto que aparece no pé do widget.
        status: Código HTTP. 409 quer dizer "mudou em outro lugar"; os outros, que o pedido não vale.
    """

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message, self.status = message, status


def _checked(result: Any) -> dict:
    """Transformar o erro devolvido por um agente em exceção"""
    if not isinstance(result, dict):
        raise WidgetError(_NO_REASON)
    if result.get("status") == "error" or result.get("error"):
        raise WidgetError(str(result.get("message") or result.get("error") or _NO_REASON))
    return result


def _stamp() -> str:
    """Hora desta resposta, em São Paulo: é o "Atualizado às 9:41" do widget"""
    return now_sp().isoformat(timespec="minutes")


# ─── Privacidade ─────────────────────────────────────────────────────────────

def is_private(*texts: Optional[str]) -> bool:
    """Dizer se algum destes textos tem sinal de saúde"""
    from webapp.backend.hub_search import is_health

    return is_health(" ".join(t for t in texts if t))


def task_rows(tasks: list[dict]) -> list[dict]:
    """Completar tarefas com lista, etiquetas e pagamento, trocando o título das privadas.

    Args:
        tasks: Tarefas de qualquer consulta da Kaguya, com `id` e `title`.

    Returns:
        `[{id, title, day, time, priority, list, tags, payment}]`. As privadas só têm `id`, `day`, `time`,
        `priority`, `payment` e `private`, com o título neutro.
    """
    from webapp.backend.hub_week import is_payment, private_ids
    from webapp.backend.hub_widgets import task_details

    ids = [t["id"] for t in tasks]
    details, hidden = task_details(ids), private_ids(ids)
    rows = []
    for t in tasks:
        more = details.get(t["id"]) or {}
        folder, tags = more.get("list"), list(more.get("tags") or [])
        row = {
            "id": t["id"], "day": t.get("due_date") or t.get("due"), "time": t.get("due_time"),
            "priority": t.get("priority") or 0, "payment": is_payment({**t, "project_name": (folder or {}).get("name")}),
        }
        # Nome da lista e etiqueta também entregam o assunto ("Consultas", "remédio"): entram na conferência.
        if t["id"] in hidden or is_private(t.get("title"), t.get("first_step"), (folder or {}).get("name"), *tags):
            rows.append({**row, "title": PRIVATE_TITLE, "private": True})
        else:
            rows.append({**row, "title": t.get("title") or "", "list": folder, "tags": tags[:2]})
    return rows


# ─── Tarefas ─────────────────────────────────────────────────────────────────

def day() -> dict:
    """Montar o "Meu dia": até três prioridades, o que sobra e amanhã, pela mesma regra do Hoje do app.

    Returns:
        `{priorities, more, more_count, tomorrow, updated_at}`.
    """
    from agents.kaguya.tools_views import list_view_tomorrow
    from webapp.backend.hub_focus import plan
    from webapp.backend.hub_week import day_tasks

    tasks = day_tasks()
    chosen = plan(tasks, today_sp().isoformat())
    by_id = {t["id"]: t for t in tasks}
    # Compromisso não se conclui: ele mora na agenda.
    tomorrow = [t for t in list_view_tomorrow() if t.get("type") != "event"][:MAX_TOMORROW]
    # Uma consulta só para as três partes: cada ida ao banco atrasa o widget.
    parts = [[by_id[i["task_id"]] for i in chosen["priorities"]], [by_id[i["task_id"]] for i in chosen["more"]], tomorrow]
    rows = iter(task_rows([t for part in parts for t in part]))
    priorities, more, later = ([next(rows) for _ in part] for part in parts)
    return {"priorities": priorities, "more": more, "more_count": chosen["more_count"], "tomorrow": later, "updated_at": _stamp()}


def complete_task(task_id: int, at: Optional[datetime]) -> dict:
    """Concluir uma tarefa na hora do toque.

    Args:
        task_id: Id da tarefa.
        at: Instante do toque; vazio usa a hora do servidor.

    Returns:
        `{"status": "ok", "undo"}`. Tarefa que já estava concluída volta com `undo` vazio: não foi este toque.

    Raises:
        WidgetError: 404 se ela não existe, 409 se há subtarefas abertas, 400 nos outros casos.
    """
    from agents.kaguya import tools_tasks

    rows = run_select(
        "SELECT t.completed_at IS NOT NULL AS done, EXISTS (SELECT 1 FROM task_recurrences r WHERE r.task_id = t.id AND r.active) AS had_rule "
        "FROM tasks t WHERE t.id = %(id)s AND t.deleted_at IS NULL", {"id": task_id})
    if not rows:
        raise WidgetError("Tarefa não encontrada.", 404)
    if rows[0]["done"]:
        return {"status": "ok", "undo": None}  # toque repetido não gera outra ocorrência de recorrente
    result = tools_tasks.complete_task(task_id, cascade=False, completed_at=at)
    if result.get("needs_cascade"):
        raise WidgetError("Tem subtarefas abertas — abra o app para concluir.", 409)
    if result.get("status") != "ok":
        raise WidgetError(result.get("message") or "Não foi possível concluir.")
    before = {"had_rule": bool(rows[0].get("had_rule")), "completed_at": _completed_at(task_id)}
    return {"status": "ok", "undo": {"kind": "task", "ref": task_id, "before": before}}


def _completed_at(task_id: int) -> Optional[str]:
    """Ler quando a tarefa foi concluída, como texto; vazio se ela está aberta"""
    rows = run_select("SELECT completed_at::text AS at FROM tasks WHERE id = %(id)s AND deleted_at IS NULL", {"id": task_id})
    return rows[0].get("at") if rows else None


def _undo_task(ref: Any, before: dict) -> None:
    """Reabrir a tarefa, desde que a conclusão ainda seja a deste toque"""
    from agents.kaguya.tools_tasks import undo_complete

    now = _completed_at(int(ref))
    if now is None:
        return  # já foi reaberta (ou apagada) em outro lugar
    if before.get("completed_at") and now != before["completed_at"]:
        raise WidgetError(CHANGED, 409)
    result = undo_complete(int(ref), had_rule=bool(before.get("had_rule")))
    if result.get("status") != "ok":
        raise WidgetError(CHANGED if result.get("conflict") else result.get("message") or _NO_REASON, 409 if result.get("conflict") else 400)


# ─── Hábitos ─────────────────────────────────────────────────────────────────

def _checkin(habit_id: int, day_: date) -> dict:
    """Ler como está o hábito neste dia: `{"existed", "value"}`"""
    rows = run_select("SELECT value FROM habit_checkins WHERE habit_id = %(id)s AND date = %(day)s", {"id": habit_id, "day": day_})
    value = rows[0]["value"] if rows else None
    return {"existed": bool(rows), "value": None if value is None else float(value)}


def set_habit(habit_id: int, day_: date, done: bool) -> dict:
    """Marcar ou desmarcar um hábito num dia.

    Args:
        habit_id: Id do hábito.
        day_: Dia do toque.
        done: `True` marca, `False` desmarca.

    Returns:
        `{"status": "ok", "undo"}`, com o estado anterior (inclusive o valor medido) em `before`.
    """
    from agents.kaguya import tools_habits

    before = _checkin(habit_id, day_)
    iso = day_.isoformat()
    _checked(tools_habits.check_in(habit_id, iso, None) if done else tools_habits.remove_check_in(habit_id, iso))
    return {"status": "ok", "undo": {"kind": "habit", "ref": habit_id, "before": {**before, "day": iso, "done": done}}}


def _undo_habit(ref: Any, before: dict) -> None:
    """Deixar o check-in como estava antes do toque"""
    from agents.kaguya import tools_habits

    habit_id, iso = int(ref), str(before["day"])
    now = _checkin(habit_id, date.fromisoformat(iso))
    # O toque deixou "marcado sem valor" ou "desmarcado". Qualquer outra coisa foi mexida depois.
    if now != {"existed": bool(before.get("done")), "value": None}:
        if now == {"existed": bool(before["existed"]), "value": before.get("value")}:
            return  # já está como antes
        raise WidgetError(CHANGED, 409)
    if before["existed"]:
        _checked(tools_habits.check_in(habit_id, iso, before.get("value")))
    else:
        _checked(tools_habits.remove_check_in(habit_id, iso))


# ─── Maomao ──────────────────────────────────────────────────────────────────

# Só estas quatro aparecem no widget; `pequena_dose` é um botão à parte.
MEALS = ("cafe_manha", "almoco", "cafe_tarde", "janta")
_NOTED = ("consumido", "resgate")


def _meals(day_: date) -> list[dict]:
    """Ler só bloco, situação e id das refeições do dia: comida e sintoma nem saem do banco"""
    return run_select("SELECT id, block, status FROM maomao_meals WHERE day = %(day)s AND NOT deleted ORDER BY id", {"day": day_})


def care() -> dict:
    """Ler o que o widget da Maomao pode mostrar.

    A lista de campos é fechada de propósito. Comida, sintoma, fase, suplemento, peso e emoção não saem daqui.

    Returns:
        `{day, blocks: [{block, state}], water_ml, bottles: [{id, volume_ml}], updated_at}`.
    """
    today = today_sp()
    states: dict[str, str] = {}
    for meal in _meals(today):
        if meal["status"] in _NOTED:
            states[meal["block"]] = "noted"
        elif meal["status"] == "planejado":
            states.setdefault(meal["block"], "planned")
    water = run_select("SELECT COALESCE(SUM(volume_ml), 0) AS ml FROM maomao_hydration_logs WHERE day = %(day)s AND NOT deleted", {"day": today})
    # A última garrafa usada vem primeiro: é a que o botão "+ garrafa" soma.
    bottles = run_select(
        "SELECT b.id, b.volume_ml FROM maomao_bottles b WHERE b.active ORDER BY "
        "(SELECT MAX(h.recorded_at) FROM maomao_hydration_logs h WHERE h.bottle_id = b.id AND NOT h.deleted) DESC NULLS LAST, b.volume_ml DESC, b.id")
    return {
        "day": today.isoformat(),
        "blocks": [{"block": b, "state": states.get(b, "open")} for b in MEALS],
        "water_ml": int(water[0]["ml"]),
        "bottles": [{"id": b["id"], "volume_ml": int(b["volume_ml"])} for b in bottles],
        "updated_at": _stamp(),
    }


def _meal_state(meal_id: int) -> Optional[dict]:
    """Ler a situação de uma refeição e a última mudança dela; vazio se foi apagada"""
    rows = run_select("SELECT status, updated_at::text AS updated_at, eaten_at::text AS eaten_at FROM maomao_meals WHERE id = %(id)s AND NOT deleted", {"id": meal_id})
    return dict(rows[0]) if rows else None


def note_meal(block: str, portion: Optional[str], day_: date, at: Optional[datetime]) -> dict:
    """Anotar uma refeição pelo widget.

    Se há uma planejada neste bloco, ela é confirmada (com a baixa do freezer que o app faria). Se a refeição já foi
    anotada em outro lugar, o toque vale como já feito, sem criar outra.

    Args:
        block: Bloco da Maomao, inclusive `pequena_dose`.
        portion: `tudo`, `metade` ou `poucas_garfadas`; ignorada quando havia plano.
        day_: Dia do toque.
        at: Instante do toque.

    Returns:
        `{"status": "ok", "undo"}`.
    """
    from agents.maomao import tools as maomao

    if block != "pequena_dose":
        meals = [m for m in _meals(day_) if m["block"] == block]
        if any(m["status"] in _NOTED for m in meals):
            return {"status": "ok", "undo": None}
        planned = next((m for m in meals if m["status"] == "planejado"), None)
        if planned:
            old = _meal_state(planned["id"]) or {}
            _checked(maomao.update_meal(planned["id"], status="consumido", at=at or now_sp()))
            before = {"planned": True, "eaten_at": old.get("eaten_at"), "updated_at": (_meal_state(planned["id"]) or {}).get("updated_at")}
            return {"status": "ok", "undo": {"kind": "meal", "ref": planned["id"], "before": before}}
    done = _checked(maomao.log_meal(block=block, portion_eaten=portion or "tudo", day=day_.isoformat(), source="webapp", at=at))
    meal_id = done["meal"]["id"]
    before = {"planned": False, "updated_at": (_meal_state(meal_id) or {}).get("updated_at")}
    return {"status": "ok", "undo": {"kind": "meal", "ref": meal_id, "before": before}}


def _undo_meal(ref: Any, before: dict) -> None:
    """Tirar a refeição anotada, ou devolver a planejada ao plano"""
    from agents.maomao import tools as maomao

    meal_id = int(ref)
    now = _meal_state(meal_id)
    if now is None or (before.get("planned") and now["status"] == "planejado"):
        return  # já foi desfeita
    # A pessoa completou a refeição depois (prato, como caiu): apagar levaria isso embora.
    if now["updated_at"] != before.get("updated_at"):
        raise WidgetError(CHANGED, 409)
    if not before.get("planned"):
        _checked(maomao.delete_meal(meal_id))
        return
    eaten = before.get("eaten_at")
    _checked(maomao.update_meal(meal_id, status="planejado", at=datetime.fromisoformat(eaten) if eaten else None))


def note_water(bottle_id: int, quantity: float, day_: date, at: Optional[datetime]) -> dict:
    """Somar uma garrafa inteira ou meia ao dia do toque.

    Returns:
        `{"status": "ok", "undo"}`.
    """
    from agents.maomao import tools as maomao

    done = _checked(maomao.log_hydration(bottle_id=bottle_id, quantity=quantity, day=day_.isoformat(), source="webapp", at=at))
    return {"status": "ok", "undo": {"kind": "water", "ref": done["log"]["id"], "before": {}}}


def _undo_water(ref: Any, _before: dict) -> None:
    """Tirar o registro de água. Se já foi tirado, o objetivo está cumprido."""
    from agents.maomao import tools as maomao

    maomao.delete_hydration(int(ref))


# ─── Agora ───────────────────────────────────────────────────────────────────

def now() -> dict:
    """Escolher até três sugestões para começar, pela mesma regra do Hoje.

    Vão todas juntas: o widget mostra uma por vez, e "Trocar" responde na hora, sem internet.

    Returns:
        `{"suggestions": [{task_id, title, first_step, minutes, list}], "focus", "updated_at"}`.
    """
    from webapp.backend.hub_focus import plan
    from webapp.backend.hub_week import day_tasks

    tasks = day_tasks()
    steps = plan(tasks, today_sp().isoformat())["first_steps"][:3]
    by_id = {t["id"]: t for t in tasks}
    out = []
    for step, row in zip(steps, task_rows([by_id[s["task_id"]] for s in steps])):
        item = {"task_id": row["id"], "title": row["title"], "minutes": step["minutes"]}
        if row.get("private"):
            item["private"] = True
        else:
            item |= {"first_step": step["first_step"], "list": (row["list"] or {}).get("name")}
        out.append(item)
    return {"suggestions": out, "focus": focus(), "updated_at": _stamp()}


def _moment(value: Any) -> Optional[datetime]:
    """Aceitar instante como texto ou data, sempre em São Paulo"""
    if value is None:
        return None
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    return value.astimezone(SP_TZ)


def focus() -> Optional[dict]:
    """Ler o foco em andamento, venha ele do celular ou do computador.

    Returns:
        `{id, task_id, title, started_at, ends_at, break_ends_at, paused_at, minutes}` ou `None`. Com as horas dos dois
        fins, o Android conta e toca sozinho, sem perguntar ao servidor. Sem pausa planejada, `break_ends_at` é nulo.
        O cronômetro traz também `count_up`.
    """
    from agents.kaguya.tools_focus import get_active_session
    from webapp.backend.hub_week import private_ids

    s = get_active_session()
    if not s:
        return None
    started, paused = _moment(s["started_at"]), _moment(s.get("paused_at"))
    title = s.get("task_title") or s.get("habit_name") or (s.get("activity") or {}).get("name") or "Foco"
    task_id = s.get("task_id")
    private = is_private(title) or bool(task_id and private_ids([task_id]))
    # Pausado, a hora do fim fica a de antes da pausa: o aparelho faz `ends_at - paused_at` para saber quanto falta.
    ends = started + timedelta(minutes=int(s["duration_planned_min"]))
    break_ends = ends + timedelta(minutes=int(s["break_planned_min"]))
    out = {"id": s["id"], "task_id": task_id, "title": PRIVATE_TITLE if private else title, "minutes": int(s["duration_planned_min"]),
           "started_at": started.isoformat(), "ends_at": ends.isoformat(), "break_ends_at": break_ends.isoformat() if break_ends > ends else None, "paused_at": paused.isoformat() if paused else None}
    # Cronômetro: o aparelho conta para cima, a partir de `started_at`, e não toca no fim.
    if s.get("count_up"):
        out["count_up"] = True
    return {**out, "private": True} if private else out


def start_focus(task_id: Optional[int], minutes: int, at: Optional[datetime]) -> dict:
    """Começar um foco curto, sem mudar a duração padrão da pessoa.

    Raises:
        WidgetError: 409 se já há um foco, ou se o toque ficou preso sem internet (começar atrasado contaria tempo errado).
    """
    from agents.kaguya.tools_focus import get_active_session, start_session

    if at is not None and now_sp() - at > timedelta(minutes=2):
        raise WidgetError("O foco não começou porque faltou internet. Toque de novo.", 409)
    if get_active_session():
        raise WidgetError("Já há um foco em andamento.", 409)
    s = _checked(start_session(task_id=task_id, focus_min=minutes, remember=False) | {})
    return {"status": "ok", "focus": focus(), "undo": {"kind": "focus_start", "ref": s["id"], "before": {}}}


def pause_focus(session_id: int, paused: bool) -> dict:
    """Pausar ou retomar o foco"""
    from agents.kaguya.tools_focus import pause_session

    _checked(pause_session(session_id, paused))
    return {"status": "ok", "focus": focus(), "undo": None}


def extend_focus(session_id: int) -> dict:
    """Dar mais 5 minutos ao foco"""
    from agents.kaguya.tools_focus import extend_session

    _checked(extend_session(session_id))
    return {"status": "ok", "focus": focus(), "undo": None}


def finish_focus(session_id: int) -> dict:
    """Encerrar o foco (a tarefa continua aberta)"""
    from agents.kaguya.tools_focus import finish_session

    done = _checked(finish_session(session_id))["session"]
    return {"status": "ok", "focus": None, "undo": {"kind": "focus_finish", "ref": session_id, "before": {"check_in": done["check_in_before"]}}}


def leave_focus(session_id: int, at: Optional[datetime]) -> dict:
    """Encerrar o foco travado porque a pessoa saiu do app e não voltou em 15 segundos (spec 112).

    Args:
        session_id: Número do foco.
        at: Hora em que ela saiu. Um envio atrasado não pode transformar a saída em foco concluído.
    """
    from agents.kaguya.tools_focus import leave_session

    done = _checked(leave_session(session_id, at))
    # Se o foco já tinha chegado ao fim, a árvore é da pessoa: não há o que desfazer.
    undo_ = {"kind": "focus_finish", "ref": session_id, "before": {}} if done["outcome"] == "cancelled" else None
    return {"status": "ok", "focus": focus(), "undo": undo_}


def _undo_focus_start(ref: Any, _before: dict) -> None:
    """Descartar o foco iniciado. Se ele já terminou, não há o que descartar."""
    from agents.kaguya.tools_focus import discard_session

    discard_session(int(ref))


def _undo_focus_finish(ref: Any, before: dict) -> None:
    """Voltar ao foco encerrado"""
    from agents.kaguya.tools_focus import reopen_session

    result = reopen_session(int(ref), before.get("check_in"))
    if result and result.get("status") == "error":
        raise WidgetError(result.get("message") or CHANGED, 409)


# ─── Continuar ───────────────────────────────────────────────────────────────

# Agente → (endereço no app, consulta das obras em andamento). Todas devolvem id, título, capa e última mudança.
_WORKS = {
    "frieren": ("/frieren/livro/", "SELECT id, title, cover_url AS cover, updated_at FROM books WHERE NOT deleted AND status = 'lendo'"),
    "marin": ("/marin/anime/", "SELECT id, title, poster_url AS cover, updated_at FROM anime WHERE NOT deleted AND status = 'assistindo'"),
    "mai": ("/mai/serie/", "SELECT id, title, poster_url AS cover, updated_at FROM series WHERE NOT deleted AND status = 'assistindo'"),
    "futaba": ("/futaba/jogo/", "SELECT id, title, cover_url AS cover, updated_at FROM games WHERE NOT deleted AND status IN ('jogando', 'continuo')"),
}
_WEEKDAYS = ("na segunda", "na terça", "na quarta", "na quinta", "na sexta", "no sábado", "no domingo")


def _played(day_: Optional[date]) -> str:
    """Escrever quando jogou pela última vez, sem contar os dias parados"""
    if day_ is None:
        return ""
    gap = (today_sp() - day_).days
    if gap <= 1:
        return "Jogado hoje" if gap <= 0 else "Jogado ontem"
    return f"Jogado {_WEEKDAYS[day_.weekday()]}" if gap < 7 else f"Jogado em {day_.day:02d}/{day_.month:02d}"


def _work(agent: str, row: dict) -> dict:
    """Montar uma obra: onde a pessoa está e o que o botão faz"""
    from webapp.backend.hub_week import _resume_action

    ref = str(row["id"])
    href = _WORKS[agent][0] + ref
    step = _resume_action(agent, ref)
    progress, action = "", {"type": "open", "label": "Abrir", "href": href}
    if agent == "frieren" and step:
        at, total = step["payload"]["at"], step["payload"]["total"]
        name = {"pages": "Página", "chapters": "Capítulo", "volumes": "Volume"}.get(step["payload"]["unit"], "Página")
        progress = f"{name} {at}" + (f" de {total}" if total else "")
        action["label"] = "Marcar página" if name == "Página" else f"Marcar {name.lower()}"
    elif agent == "futaba":
        progress = _played(run_select("SELECT last_played_date AS d FROM games WHERE id = %(id)s", {"id": ref})[0]["d"])
        action["label"] = "Registrar"
    elif agent == "marin":
        seen = run_select("SELECT episodes_watched AS at, episodes_total AS total FROM anime WHERE id = %(id)s", {"id": ref})[0]
        progress = f"Episódio {seen['at'] or 0}" + (f" de {seen['total']}" if seen["total"] else "")
        if step:
            episode = step["payload"]["episode"]
            action = {"type": "advance", "label": "+1 episódio", "href": href, "from": str(episode), "next": f"Episódio {episode}"}
    elif agent == "mai" and step:
        season, episode = step["payload"]["season"], step["payload"]["episode"]
        progress = f"A seguir: T{season} E{episode}"
        action = {"type": "advance", "label": "+1 episódio", "href": href, "from": f"{season}-{episode}", "next": f"T{season} E{episode}"}
    return {"agent": agent, "ref": ref, "title": row["title"], "progress": progress, "cover": row["cover"], "href": href, "action": action}


def works(agents: Optional[set[str]] = None, pinned: Optional[str] = None) -> dict:
    """Listar até quatro obras em andamento, da mexida mais recente para a mais antiga.

    Args:
        agents: Só estes agentes (vazio = todos).
        pinned: `agente:id` de uma obra que fica sempre em primeiro.

    Returns:
        `{"items", "errors", "updated_at"}`. Um agente fora do ar entra em `errors` e não derruba os outros.
    """
    found, errors = [], []
    for agent, (_href, sql) in _WORKS.items():
        if agents and agent not in agents:
            continue
        try:
            found += [{**r, "agent": agent} for r in run_select(f"{sql} ORDER BY updated_at DESC NULLS LAST LIMIT {MAX_WORKS}")]
        except Exception:  # noqa: BLE001 — tabela de um agente indisponível não esconde os outros
            errors.append(agent)
    # `False` vem antes de `True`: a fixada abre a lista. Sem data de mudança vai para o fim.
    found.sort(key=lambda r: (f"{r['agent']}:{r['id']}" != pinned, -(r["updated_at"].timestamp() if r["updated_at"] else 0)))
    items = []
    for r in found[:MAX_WORKS]:
        try:
            items.append(_work(r["agent"], r))
        except Exception:  # noqa: BLE001
            errors.append(r["agent"])
    return {"items": items, "errors": sorted(set(errors)), "updated_at": _stamp()}


def advance(agent: str, ref: str, start: str, day_: date) -> dict:
    """Marcar o próximo episódio, se a obra ainda está onde o widget mostrava.

    Args:
        agent: `mai` ou `marin`.
        ref: Id da obra.
        start: O `from` que veio na lista. É ele que impede somar por cima de um progresso feito em outro lugar.
        day_: Dia do toque.

    Raises:
        WidgetError: 409 se o progresso já é outro.
    """
    from webapp.backend.hub_week import _resume_action

    if agent not in ("mai", "marin"):
        raise WidgetError("Abra o app para registrar.")
    if not run_select(f"SELECT 1 FROM {'series' if agent == 'mai' else 'anime'} WHERE id = %(id)s AND NOT deleted", {"id": ref}):
        raise WidgetError("Não encontrei essa obra.", 404)
    step = _resume_action(agent, ref)
    at = step and step["payload"]
    if not at or start != (f"{at['season']}-{at['episode']}" if agent == "mai" else str(at["episode"])):
        raise WidgetError("O progresso já mudou em outro lugar.", 409)
    if agent == "marin":
        from agents.marin.tools import log_watch

        done = _checked(log_watch(ref, at["episode"], at["episode"], day_.isoformat()))
        return {"status": "ok", "undo": {"kind": "episode", "ref": f"marin:{ref}", "before": {"log_id": done["log_id"]}}}
    from agents.mai.tools import set_episode_watched

    _checked(set_episode_watched(ref, at["season"], at["episode"], True, watched_date=day_.isoformat()))
    before = {"season": at["season"], "episode": at["episode"], "after": _spot(ref)}
    return {"status": "ok", "undo": {"kind": "episode", "ref": f"mai:{ref}", "before": before}}


def _spot(series_id: str) -> Optional[str]:
    """Dizer em que episódio a série está (`temporada-episódio`); vazio quando não há próximo"""
    from webapp.backend.hub_week import _next_episode_mai

    ep = _next_episode_mai(series_id)
    return f"{ep['season']}-{ep['episode']}" if ep else None


def _undo_episode(ref: Any, before: dict) -> None:
    """Voltar um episódio, desde que ninguém tenha avançado depois"""
    agent, _, work = str(ref).partition(":")
    if agent == "marin":
        from agents.marin.tools import delete_watch_log

        rows = run_select(
            "SELECT EXISTS (SELECT 1 FROM watch_logs n WHERE n.anime_id = w.anime_id AND n.created_at > w.created_at) AS moved "
            "FROM watch_logs w WHERE w.id = %(id)s", {"id": before["log_id"]})
        if not rows:
            return  # a sessão já foi apagada
        if rows[0]["moved"]:
            raise WidgetError(CHANGED, 409)
        _checked(delete_watch_log(before["log_id"]))
        return
    from agents.mai.tools import set_episode_watched

    spot = _spot(work)
    if spot == f"{before['season']}-{before['episode']}":
        return  # já voltou
    if spot != before.get("after"):
        raise WidgetError(CHANGED, 409)
    _checked(set_episode_watched(work, int(before["season"]), int(before["episode"]), False))


# ─── Captura ─────────────────────────────────────────────────────────────────

_FORCE = {"task": "/tarefa ", "expense": "/gasto ", "income": "/receita ", "note": "/nota "}


def capture(email: str, key: str, kind: Optional[str], fields: Optional[dict], text: Optional[str], day_: date) -> dict:
    """Gravar o que foi escrito na janela da Captura.

    Com internet, a janela manda os campos que a pessoa conferiu. Sem internet, só existe o texto: ele é lido aqui, com
    "hoje" valendo o dia do toque ("amanhã" escrito ontem às 23h é hoje).

    Args:
        email: Dono do registro.
        key: Chave do envio; o registro nasce uma vez por chave.
        kind: Tipo escolhido, ou vazio para a Makima entender.
        fields: Campos conferidos ou, junto com `text`, o contexto do widget (lista e dia).
        text: Texto cru, quando não houve prévia.
        day_: Dia do toque.

    Returns:
        `{"status", "summary", "href", "undo"}`.

    Raises:
        WidgetError: O que falta para gravar, em uma frase.
    """
    from webapp.backend import capture_store
    from webapp.backend.routers.hub import capture_preview

    people: list[str] = []
    text = (text or "").strip()
    if not text and not fields:
        raise WidgetError("Escreva o que quer guardar.")
    if text:
        read = capture_preview(_FORCE.get(kind or "", "") + text, day_)
        if read["kind"] in _FORCE and (kind or read["confidence"] == "high"):
            # `fields` é o contexto do widget (a lista e o dia): só vale no que a pessoa não escreveu.
            kind, fields = read["kind"], {**(fields or {}), **{k: v for k, v in read["fields"].items() if v not in (None, "")}}
            people = [p["id"] for p in read["people"]]
        else:
            # Na dúvida vira nota: guardar no lugar errado é melhor do que perder, e a nota tem Desfazer.
            kind, fields = "note", {"body": text}
    if kind not in _FORCE:
        raise WidgetError("Escolha o que quer guardar.")
    try:
        item = capture_store.create(email, key, kind, fields, people or None)
    except capture_store.CaptureError as exc:
        raise WidgetError(exc.detail if isinstance(exc.detail, str) else exc.detail.get("message", _NO_REASON), exc.status) from exc
    done = {"expense": "Gasto salvo", "income": "Receita salva", "task": "Tarefa criada", "note": "Nota criada"}[item["kind"]]
    return {"status": "ok", "summary": done, "href": item["href"], "undo": {"kind": "capture", "ref": item["id"], "before": {}}}


# ─── Desfazer ────────────────────────────────────────────────────────────────

_UNDO = {
    "task": _undo_task, "habit": _undo_habit, "meal": _undo_meal, "water": _undo_water, "episode": _undo_episode,
    "focus_start": _undo_focus_start, "focus_finish": _undo_focus_finish,
}


def undo(email: str, kind: str, ref: Any, before: Optional[dict]) -> dict:
    """Voltar uma ação do widget ao estado de antes. Repetir não muda nada.

    Args:
        email: Dono do registro (só a captura precisa).
        kind: O `kind` que a gravação devolveu.
        ref: O `ref` que a gravação devolveu.
        before: O `before` que a gravação devolveu.

    Raises:
        WidgetError: 409 quando o item mudou depois.
    """
    if kind == "capture":
        from webapp.backend import capture_store

        try:
            capture_store.undo(email, str(ref))
        except capture_store.CaptureError as exc:
            raise WidgetError(CHANGED if exc.status == 409 else str(exc.detail), exc.status) from exc
        return {"status": "ok"}
    if kind not in _UNDO:
        raise WidgetError("Não sei desfazer isso. Abra o app.")
    try:
        _UNDO[kind](ref, before or {})
    except (KeyError, ValueError, TypeError) as exc:  # pedido malformado: recusa, não erro 500
        raise WidgetError(_NO_REASON) from exc
    return {"status": "ok"}


# ─── Agenda ──────────────────────────────────────────────────────────────────

_VALUE_RE = re.compile(r"\s*[(·–-]?\s*R\$\s*[\d.,]+\)?")


def month_window(month: str) -> tuple[date, int]:
    """Achar o primeiro domingo da grade e quantos dias ela tem.

    Args:
        month: `AAAA-MM`.

    Returns:
        `(primeiro dia, quantidade)`, sempre em semanas inteiras de domingo a sábado.

    Raises:
        WidgetError: 400 se o mês não existe.

    Example:
        >>> month_window("2026-12")
        (datetime.date(2026, 11, 29), 35)
    """
    try:
        first = date.fromisoformat(f"{month}-01")
    except ValueError:
        raise WidgetError("Mês inválido.") from None
    after = (first + timedelta(days=32)).replace(day=1)
    start = first - timedelta(days=(first.weekday() + 1) % 7)
    weeks = -(-(after - start).days // 7)  # divisão arredondada para cima
    return start, weeks * 7


def hide_private(days: list[dict], overdue: list[dict]) -> None:
    """Trocar na agenda o título do que é de saúde e tirar o valor das contas (altera as listas recebidas)"""
    from webapp.backend.hub_week import private_ids

    items = [i for d in days for i in d["items"]] + overdue
    hidden = private_ids([i["id"] for i in items if i.get("id") is not None])
    for i in items:
        if i.get("id") in hidden or is_private(i["title"], i.get("loc")):
            i.update(title=PRIVATE_TITLE, private=True)
            if "loc" in i:
                i["loc"] = None
        elif i.get("kind") == "bill":
            i["title"] = _VALUE_RE.sub("", i["title"]).strip()
