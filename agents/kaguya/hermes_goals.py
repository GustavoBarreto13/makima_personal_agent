"""Metas e experimentos para fora da Makima: chat do Hermes, resumo da manhã e Conselho (spec 113).

As funções têm os mesmos nomes das de ``tools_goals``/``tools_experiments`` porque são elas que o Hermes vê.
A diferença é uma só: o que é de saúde não sai. No chat, aparece que existe um item, sem o conteúdo. No que é
enviado sozinho (``goals_for_auto``, ``experiments_for_auto``), fica de fora também o que ainda não sabemos.

Usage:
    from agents.kaguya.hermes_goals import goals_for_auto
"""

from functools import wraps
from typing import Callable

from agents.kaguya import tools_experiments as E
from agents.kaguya import tools_goals as G

HIDDEN = "Item de saúde (só no app)"


def _mask(item: dict) -> dict:
    """Trocar um item de saúde por um aviso de que ele existe, sem nenhum conteúdo."""
    if not item.get("is_health"):
        return item
    return {"id": item["id"], "title": HIDDEN, "status": item["status"], "is_health": True}


def _mask_goal(goal: dict) -> dict:
    """Esconder a meta de saúde e, nas outras, os experimentos ligados que forem de saúde."""
    movements = goal.get("movements")
    if movements:
        goal = {**goal, "movements": {**movements, "experiments": [_mask(e) for e in movements["experiments"]]}}
    return _mask(goal)


def _outward(tool: Callable, mask: Callable[[dict], dict]) -> Callable:
    """Embrulhar uma leitura para o Hermes: mesmo nome, mesma descrição, sem conteúdo de saúde."""
    @wraps(tool)
    def wrapper(*args, **kwargs):
        out = tool(*args, **kwargs)
        return [mask(i) for i in out] if isinstance(out, list) else mask(out)
    return wrapper


list_goals = _outward(G.list_goals, _mask_goal)
get_goal = _outward(G.get_goal, _mask_goal)
list_experiments = _outward(E.list_experiments, _mask)
get_experiment = _outward(E.get_experiment, _mask)
list_experiments_due_today = _outward(E.list_experiments_due_today, _mask)
# Editar devolve os valores antigos (para o Desfazer da tela). O chat não precisa deles, e podem ser de saúde.
update_goal = _outward(G.update_goal, lambda r: {k: v for k, v in r.items() if k != "previous"})


def goals_for_auto() -> list[dict]:
    """Metas ativas que podem entrar em texto automático: só as que com certeza não são de saúde."""
    return [g for g in G.list_goals() if g.get("is_health") is False]


def experiments_for_auto() -> list[dict]:
    """Experimentos abertos que podem entrar em texto automático (mesma regra das metas)."""
    return [e for e in E.list_experiments() if e.get("is_health") is False]
