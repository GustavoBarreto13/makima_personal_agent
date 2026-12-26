"""Dados dos widgets da área de trabalho: detalhes de cada tarefa, busca com filtros e hábitos (spec 093, história 11).

Os itens saem no mesmo formato de `events[]` do Hoje, para o site desenhar tudo com a mesma linha. Tarefa marcada como
privada nunca sai daqui; o que só parece saúde sai com `private: true`, e o widget esconde o título.

Usage:
    from webapp.backend.hub_widgets import find_tasks
    find_tasks(when="hoje", priorities={3})
"""

from datetime import date, timedelta

from agents.db import run_select
from agents.kaguya.tz import today_sp

# Teto de tarefas por resposta: o widget é pequeno e a Kaguya mostra o resto.
MAX_TASKS = 100
# Períodos aceitos no filtro "Quando".
WHEN = ("hoje", "amanha", "semana", "sem-data", "todas")


def task_details(ids: list[int]) -> dict[int, dict]:
    """Buscar lista, prioridade, espaço e etiquetas de várias tarefas numa consulta só

    Args:
        ids: Ids das tarefas.

    Returns:
        Por id: `list` (`id`, `name`, `color`), `priority` (0 a 3), `space` (`work` ou `personal`) e `tags` (nomes).
    """
    if not ids:
        return {}
    rows = run_select("""SELECT t.id, t.priority, p.id AS list_id, p.name, p.color, p.context,
            COALESCE(array_agg(g.name ORDER BY LOWER(g.name)) FILTER (WHERE g.id IS NOT NULL), '{}') AS tags
        FROM tasks t JOIN task_projects p ON p.id = t.project_id
        LEFT JOIN task_tag_links l ON l.task_id = t.id LEFT JOIN task_tags g ON g.id = l.tag_id
        WHERE t.id = ANY(%s) GROUP BY t.id, p.id""", (ids,))
    return {r["id"]: {"list": {"id": r["list_id"], "name": r["name"], "color": r["color"]}, "priority": r["priority"] or 0,
                      "space": r["context"] or "personal", "tags": list(r["tags"])} for r in rows}


def mark_private(items: list[dict]) -> list[dict]:
    """Marcar com `private` o que parece saúde, olhando também o nome da lista e das etiquetas"""
    from webapp.backend.hub_search import is_health

    def text(item: dict) -> str:
        """Juntar tudo o que apareceria escrito na linha."""
        return " ".join([item["title"], item.get("first_step") or "", (item.get("list") or {}).get("name") or "", *(item.get("tags") or [])])

    return [{**i, "private": True} if is_health(text(i)) else i for i in items]


def in_period(task: dict, when: str, today: str) -> bool:
    """Dizer se a tarefa cabe no período escolhido

    "Hoje" junta o que vence até hoje, o prazo final até hoje e o que foi separado no Meu Dia.

    Example:
        >>> in_period({"due_date": None, "my_day_date": "2026-12-26"}, "hoje", "2026-12-26")
        True
        >>> in_period({"due_date": "2026-12-27"}, "hoje", "2026-12-26")
        False
    """
    due = task.get("due_date")
    if when == "todas":
        return True
    if when == "sem-data":
        return not due
    if when == "amanha":
        return due == (date.fromisoformat(today) + timedelta(days=1)).isoformat()
    now = bool(due and due <= today or task.get("deadline") and task["deadline"] <= today or task.get("my_day_date") == today)
    if when == "hoje":
        return now
    return now or bool(due and due <= (date.fromisoformat(today) + timedelta(days=6)).isoformat())


def find_tasks(when: str = "hoje", list_id: int | None = None, tag: str | None = None, priorities: set[int] | None = None,
               space: str | None = None, saved: int | None = None) -> dict:
    """Listar as tarefas abertas que passam em todos os filtros

    Args:
        when: Um dos períodos de `WHEN`.
        list_id: Só desta lista.
        tag: Só com esta etiqueta.
        priorities: Só com uma destas prioridades (0 = sem prioridade).
        space: `work` ou `personal`.
        saved: Filtro salvo da Kaguya usado como ponto de partida.

    Returns:
        `date` (hoje em São Paulo), `items` (até `MAX_TASKS`, por dia, horário e prioridade) e `total`.
    """
    from agents.kaguya.tools_filters import list_tasks_by_filter
    from agents.kaguya.tools_views import list_view_all
    from webapp.backend.hub_week import is_payment, private_ids

    today = today_sp().isoformat()
    rows = list_tasks_by_filter(saved, space)["tasks"] if saved else list_view_all(space)
    # Compromisso não se conclui (mora na agenda), e tarefa adiada só volta no dia dela.
    rows = [t for t in rows if t.get("type") != "event" and (t.get("start_date") or "") <= today and in_period(t, when, today)]
    details = task_details([t["id"] for t in rows])
    hidden = private_ids([t["id"] for t in rows])
    items = []
    for task in rows:
        more = details.get(task["id"])
        if not more or task["id"] in hidden:
            continue
        if list_id is not None and more["list"]["id"] != list_id or tag and tag not in more["tags"] or priorities and more["priority"] not in priorities:
            continue
        payment = is_payment(task)
        due = task.get("due_date")
        # O que passou da data entra em hoje, sem apontar atraso.
        day = today if in_period(task, "hoje", today) else due
        items.append({"id": f"task-{task['id']}", "agent": "kaguya", "title": task["title"], "day": day,
                      "time": task.get("due_time") if due == day else None, "task": None if payment else task["id"], "payment": payment,
                      "href": "/nami/recorrentes" if payment else f"/kaguya/tarefa/{task['id']}", **more})
    items.sort(key=lambda i: (i["day"] or "9999", i["time"] or "99:99", -i["priority"], i["id"]))
    return {"date": today, "items": mark_private(items[:MAX_TASKS]), "total": len(items)}


def filter_options() -> dict:
    """Listar o que dá para escolher nos filtros: listas, etiquetas em uso e filtros salvos da Kaguya"""
    from agents.kaguya.tools_projects import get_sidebar
    from agents.kaguya.tools_tags import list_tags_with_counts
    from webapp.backend.hub_search import is_health

    def option(key: object, name: str) -> dict:
        """Montar uma opção; `private` evita escrever o nome dela no widget fechado."""
        return {"id": str(key), "name": name, "private": is_health(name)}

    side = get_sidebar()
    return {"lists": [option(p["id"], p["name"]) for p in side["projects"]],
            "tags": [option(t["name"], t["name"]) for t in list_tags_with_counts() if t["open_count"]],
            "saved": [option(f["id"], f["name"]) for f in side["filters"]]}


def habits_today() -> dict:
    """Listar todos os hábitos ativos, feitos ou não, no formato das linhas do Hoje

    Returns:
        `date` e `items`. `done` = já feito hoje; `auto` = quem marcou foi outro agente, então não dá para desmarcar aqui.
    """
    from agents.kaguya.tools_habits import list_habits

    today = today_sp().isoformat()
    items = [{"id": f"habit-{h['id']}", "agent": "kaguya", "title": h["name"], "href": "/kaguya/habitos", "day": today, "habit": h["id"],
              "target": h.get("target_value"), "unit": h.get("unit"), "value": h.get("today_value"), "icon": h.get("icon"), "color": h.get("color"),
              "times": h["freq_num"], "every": h["freq_den"], "my_day": h["in_my_day"], "done": h["done_today"],
              "auto": h["done_today_source"] in ("auto", "both")} for h in list_habits()]
    return {"date": today, "items": mark_private(items)}
