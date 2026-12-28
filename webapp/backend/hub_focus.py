"""Primeiro passo e três prioridades da tela Hoje (spec 097, decisão D14).

Regra PURA (sem banco, sem rede, sem IA): recebe as tarefas do dia já lidas e devolve o que a tela mostra. O Gustavo tem
TDAH e depressão, então a regra começa por algo leve, mostra no máximo três coisas e nunca fala em atraso.

Usage:
    >>> tarefas = [{"id": 1, "title": "Relatório", "due": "2026-12-25", "effort": 3}, {"id": 2, "title": "Ligar", "due": "2026-12-25", "effort": 1}]
    >>> r = plan(tarefas, today="2026-12-25")
    >>> r["first_steps"][0]["title"], [t["task_id"] for t in r["priorities"]], r["more_count"]
    ('Ligar', [2, 1], 0)
"""

from __future__ import annotations

# Limite da spec (FR-030): três coisas à vista, contando o destaque. Em "Baixa energia", uma ação e uma alternativa.
MAX_VISIBLE = 3
MAX_LIGHT = 2
# Quantas das recolhidas vão junto para a tela abrir na hora. Quem quiser todas abre a Kaguya.
MAX_MORE = 10
# Minutos supostos quando a tarefa não tem estimativa, pelo esforço (1 = rápida, 2 = média, 3 = pede energia).
MINUTES_BY_EFFORT = {1: 15, 2: 30, 3: 60}
# Tarefa ainda não avaliada conta como média.
DEFAULT_EFFORT = 2


def _effort(task: dict) -> int:
    """Devolver o esforço da tarefa, ou o médio quando ninguém avaliou."""
    return task.get("effort") or DEFAULT_EFFORT


def _minutes(task: dict) -> int:
    """Devolver quanto a tarefa deve levar: a estimativa da pessoa ou, sem ela, a do esforço."""
    return task.get("duration_min") or MINUTES_BY_EFFORT[_effort(task)]


def _for_today(task: dict, today: str) -> bool:
    """Dizer se a tarefa é mesmo de hoje: vence hoje, tem prazo final até hoje ou foi separada para o dia."""
    return task.get("due") == today or task.get("my_day") == today or bool(task.get("deadline") and task["deadline"] <= today)


def _reason(task: dict, today: str, free_min: int | None, next_time: str | None) -> str:
    """Explicar em poucas palavras por que a tarefa foi sugerida, sem cobrar nem contar atraso."""
    if free_min is not None and next_time and _minutes(task) <= free_min <= 120:
        return f"Cabe antes das {next_time}"
    if task.get("effort") == 1:
        return "É rápida"
    if task.get("my_day") == today:
        return "Você separou para hoje"
    if _for_today(task, today):
        return "É para hoje"
    return "Boa para começar"


def plan(tasks: list[dict], today: str, free_min: int | None = None, next_time: str | None = None, light: bool = False,
         focus: dict | None = None) -> dict:
    """Escolher o primeiro passo e as prioridades do dia

    Primeiro passo: cabe no tempo livre, depois é de hoje, depois pede menos esforço. Na Baixa energia, o esforço vem na frente.
    Prioridades: o primeiro passo mais as tarefas mais importantes, para algo leve não esconder o que tem prazo.

    Args:
        tasks: Tarefas abertas do dia, com `id`, `title` e, se houver, `due`, `due_time`, `deadline`, `my_day`, `effort`,
            `duration_min`, `priority` e `first_step`.
        today: Data de hoje em São Paulo (AAAA-MM-DD).
        free_min: Minutos até o próximo compromisso; None quando não há nenhum.
        next_time: Horário desse compromisso (HH:MM).
        light: Se a pessoa ligou a Baixa energia.
        focus: Foco em andamento (`task_id` da tarefa dele, se houver). Ele ocupa o destaque e conta no limite.

    Returns:
        Dicionário com `first_steps`, `priorities`, `more` (até dez das recolhidas) e `more_count` (quantas são ao todo).

    Example:
        >>> plan([], today="2026-12-25")
        {'first_steps': [], 'priorities': [], 'more': [], 'more_count': 0}
    """
    limit = (MAX_LIGHT if light else MAX_VISIBLE) - (1 if focus else 0)
    if focus:
        # A tarefa em foco já está no destaque: não aparece de novo embaixo.
        tasks = [t for t in tasks if t["id"] != focus.get("task_id")]

    def ease(task: dict) -> tuple:
        """Ordem do primeiro passo; `False` vem antes de `True`, e o id desempata para a tela não trocar sozinha."""
        fits = free_min is None or _minutes(task) <= free_min
        rest = (not fits, not _for_today(task, today), _effort(task))
        return ((_effort(task), *rest[:2]) if light else rest) + (_minutes(task), -(task.get("priority") or 0), task["id"])

    def weight(task: dict) -> tuple:
        """Ordem das outras prioridades: de hoje, mais importante, com horário mais cedo."""
        return (not _for_today(task, today), -(task.get("priority") or 0), task.get("due_time") or "99:99", task["id"])

    def show(task: dict) -> dict:
        """Montar o que a tela precisa de cada tarefa."""
        return {"task_id": task["id"], "title": task["title"], "first_step": task.get("first_step"), "minutes": _minutes(task),
                "reason": _reason(task, today, free_min, next_time), "href": f"/kaguya/tarefa/{task['id']}"}

    steps = sorted(tasks, key=ease)[:limit]
    # Na Baixa energia, a segunda opção é a próxima mais leve; nos outros dias, são as que mais importam.
    others = steps[1:] if light else sorted((t for t in tasks if t not in steps[:1]), key=weight)
    shown = (steps[:1] + others)[:limit]
    left = sorted((t for t in tasks if t not in shown), key=weight)
    return {"first_steps": [show(t) for t in steps], "priorities": [show(t) for t in shown],
            "more": [show(t) for t in left[:MAX_MORE]], "more_count": len(left)}
