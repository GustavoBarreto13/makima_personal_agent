"""Sugestão de lazer do Hoje (spec 101): até três itens do próprio catálogo, conforme o tempo e a disposição.

A regra é pura e previsível: primeiro o que já está em andamento, depois o que está na lista de espera, só o que cabe no tempo.
Nenhum gosto pessoal sai da Makima. Cada catálogo é lido sozinho: um agente fora do ar some da lista e não derruba os outros.

Usage:
    from webapp.backend.leisure_pick import suggest
    suggest(minutes=30, light=True)
"""

from __future__ import annotations

import logging

from agents.db import run_select

log = logging.getLogger(__name__)

# Quantas opções aparecem por vez: mais que três vira outra decisão.
MAX_ITEMS = 3
# Quanto tempo reservar quando o catálogo não diz.
_EPISODE = {"mai": 45, "marin": 24}
_MOVIE_MIN, _READING_MIN, _GAME_MIN = 120, 30, 60
# Gêneros que pedem mais de quem assiste ou joga. Aparecem em "tanto faz", nunca em "algo leve".
_HEAVY = ("drama", "terror", "horror", "guerra", "war", "thriller", "suspense", "crime", "mistério", "mystery", "souls", "documentário", "documentary")

# Uma consulta fixa por agente. `going` = já começou; o resto está na lista de espera da pessoa.
_QUERIES = {
    "frieren": "SELECT id::text AS ref, title, cover_url AS cover, status = 'lendo' AS going, NULL::int AS minutes, ARRAY[genre] AS genres, "
               "updated_at FROM books WHERE NOT deleted AND status IN ('lendo', 'quero_ler')",
    "akane": "SELECT id::text AS ref, title, poster_url AS cover, FALSE AS going, runtime AS minutes, genres, updated_at "
             "FROM movies WHERE NOT deleted AND status = 'watchlist'",
    "marin": "SELECT id::text AS ref, title, poster_url AS cover, status = 'assistindo' AS going, "
             "CASE WHEN media_type = 'movie' THEN 110 END AS minutes, genres, updated_at "
             "FROM anime WHERE NOT deleted AND status IN ('assistindo', 'quero_assistir') AND airing_status IS DISTINCT FROM 'nao_lancado'",
    "mai": "SELECT id::text AS ref, title, poster_url AS cover, status = 'assistindo' AS going, NULL::int AS minutes, genres, updated_at "
           "FROM series WHERE NOT deleted AND status IN ('assistindo', 'quero_assistir') AND series_status IS DISTINCT FROM 'nao_lancada'",
    "futaba": "SELECT id::text AS ref, title, cover_url AS cover, status IN ('jogando', 'continuo') AS going, NULL::int AS minutes, genres, "
              "updated_at FROM games WHERE NOT deleted AND status IN ('jogando', 'continuo', 'backlog')",
}
_HREF = {"frieren": "/frieren/livro/", "akane": "/akane/filme/", "marin": "/marin/anime/", "mai": "/mai/serie/", "futaba": "/futaba/jogo/"}


def _minutes(item: dict) -> int:
    """Dizer quanto tempo a próxima sessão pede"""
    default = {"frieren": _READING_MIN, "akane": _MOVIE_MIN, "futaba": _GAME_MIN, **_EPISODE}
    return item.get("minutes") or default[item["agent"]]


def _light(item: dict) -> bool:
    """Dizer se o item é leve: nenhum gênero pesado, e curto o bastante para largar no meio"""
    genres = " ".join(g for g in item.get("genres") or [] if g).lower()
    return _minutes(item) <= 60 and not any(word in genres for word in _HEAVY)


def _reason(item: dict) -> str:
    """Explicar a sugestão em poucas palavras"""
    if item["agent"] == "frieren":
        return "Continuar a leitura" if item["going"] else "Está na sua lista"
    if item["agent"] == "akane":
        return f"Filme de {_minutes(item)} min"
    if item["agent"] == "futaba":
        return "Você está jogando" if item["going"] else "Está na sua lista"
    return "Mais um episódio" if item["going"] else "Começar o primeiro"


def pick(items: list[dict], minutes: int, light: bool = False, skip: set[str] | None = None) -> list[dict]:
    """Escolher até três itens que cabem no tempo

    Args:
        items: Catálogo misturado; cada um com `agent`, `ref`, `title`, `going`, `minutes` e `genres`. O mais recente vem antes.
        minutes: Quanto tempo a pessoa tem.
        light: Só o que é leve.
        skip: Itens já mostrados, como `agente:id`. Quando não sobra nenhum novo, a lista volta vazia.

    Returns:
        Os escolhidos: em andamento antes da lista de espera, sem repetir agente enquanto houver outro.

    Example:
        >>> livro = {"agent": "frieren", "ref": "1", "title": "Livro", "going": True}
        >>> filme = {"agent": "akane", "ref": "2", "title": "Filme", "going": False, "minutes": 140}
        >>> [i["title"] for i in pick([filme, livro], 30)]
        ['Livro']
    """
    fits = [i for i in items if _minutes(i) <= minutes and (not light or _light(i)) and f"{i['agent']}:{i['ref']}" not in (skip or set())]
    # `sorted` mantém a ordem de chegada (a mais recente primeiro) dentro de cada grupo.
    ordered = sorted(fits, key=lambda i: not i["going"])
    chosen: list[dict] = []
    agents: set[str] = set()
    for item in ordered:
        if item["agent"] not in agents:
            agents.add(item["agent"])
            chosen.append(item)
    # Faltou agente diferente: completa com os próximos da fila.
    chosen += [i for i in ordered if not any(i is c for c in chosen)]
    return chosen[:MAX_ITEMS]


def suggest(minutes: int, light: bool = False, skip: set[str] | None = None) -> dict:
    """Ler os catálogos e devolver as sugestões prontas para a tela

    Returns:
        `{"items": [{"agent", "ref", "title", "cover", "reason", "href"}], "errors": [agentes que não responderam]}`.
    """
    items, errors = [], []
    for agent, query in _QUERIES.items():
        try:
            rows = run_select(f"SELECT * FROM ({query}) s ORDER BY going DESC, updated_at DESC NULLS LAST LIMIT 40")
            items += [{**r, "agent": agent} for r in rows]
        except Exception:  # noqa: BLE001 — um catálogo fora do ar não derruba os outros
            log.warning("lazer: %s indisponível", agent, exc_info=True)
            errors.append(agent)
    return {"items": [{"agent": i["agent"], "ref": i["ref"], "title": i["title"], "cover": i["cover"], "reason": _reason(i),
                       "href": _HREF[i["agent"]] + i["ref"]} for i in pick(items, minutes, light, skip)], "errors": errors}
