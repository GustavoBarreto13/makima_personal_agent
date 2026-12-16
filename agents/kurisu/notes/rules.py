"""Regras PURAS do Caderno (sem banco): quando guardar versão, cópia de conflito, árvores e trecho de busca.

Ficam separadas de ``tools.py`` para serem testáveis sem PostgreSQL.

Usage:
    >>> from datetime import datetime, timezone
    >>> conflict_title('Aulas', datetime(2026, 12, 3, 21, 5, tzinfo=timezone.utc))
    'Aulas (conflito 2026-12-03 1805)'
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable
from zoneinfo import ZoneInfo

from agents.kurisu.notes.paths import fold_preserving, normalize

# O usuário está em UTC-3: datas mostradas ao usuário (ex.: título de conflito) usam este fuso, nunca UTC.
SP = ZoneInfo("America/Sao_Paulo")
# Salvar a cada tecla geraria milhares de versões; 10 min agrupa uma sessão de escrita numa só versão.
SNAPSHOT_EVERY = timedelta(minutes=10)
VALID_SOURCES = {"web", "git", "ai", "hermes", "agent", "restore"}
USER_SOURCES = {"web", "ai", "hermes", "agent"}  # origens que a API aceita do cliente


def now_utc() -> datetime:
    """Instante atual em UTC; isolado numa função para os testes poderem trocar o relógio."""
    return datetime.now(timezone.utc)


def should_snapshot(last_snapshot_at: datetime | None, last_source: str | None, new_source: str, now: datetime) -> bool:
    """Guardar o texto ANTERIOR como versão? Sim se nunca guardou, se passaram >= 10 min ou se a origem mudou."""
    if last_snapshot_at is None:
        return True
    # Troca de origem (ex.: web → git) sempre guarda: é o ponto onde o texto "mudou de mãos" e dá para voltar.
    if last_source and last_source != new_source:
        return True
    return (now - last_snapshot_at) >= SNAPSHOT_EVERY


def conflict_title(title: str, now: datetime) -> str:
    """Título da cópia de conflito, na hora local de São Paulo (``Aulas (conflito 2026-12-03 1805)``)."""
    local = now.astimezone(SP)
    return f"{title} (conflito {local:%Y-%m-%d %H%M})"


SPACES = ("personal", "work")
DEFAULT_SPACE = "personal"   # a raiz (e toda pasta sem espaço salvo em lugar nenhum da cadeia) é Pessoal


def clean_space(space: str | None) -> str | None:
    """``'personal'``/``'work'`` passam; ``'all'``, vazio ou qualquer outra coisa = sem filtro (``None``)."""
    return space if space in SPACES else None


def effective_space(folder: str, explicit: dict[str, str] | None) -> str:
    """Espaço de uma pasta: o da própria se tiver, senão o da mãe mais próxima que tiver, senão Pessoal.

    Args:
        folder: Caminho da pasta (``''`` = raiz, sempre Pessoal).
        explicit: ``{caminho: 'personal'|'work'}`` só das pastas com espaço escolhido (``kurisu_folder_prefs``).
    """
    explicit = explicit or {}
    path = folder
    # Sobe pela cadeia de pastas-mãe até achar um espaço escolhido (herança, como no Obsidian com pastas).
    while path:
        if explicit.get(path) in SPACES:
            return explicit[path]
        i = path.rfind("/")
        path = path[:i] if i >= 0 else ""
    return DEFAULT_SPACE


def folders_in_space(space: str, folders: Iterable[str], explicit: dict[str, str] | None) -> list[str]:
    """Das ``folders`` dadas (sem repetir), as que pertencem ao ``space`` pedido."""
    return sorted({f for f in folders if effective_space(f, explicit) == space})


def _sort_nodes(nodes: list[dict], rank: dict[str, int] | None = None) -> None:
    """Ordem manual primeiro (posição menor antes); quem não tem posição vem depois, em ordem alfabética."""
    rank = rank or {}
    # Chave em tupla: grupo 0 = tem posição manual; grupo 1 = sem posição, ordenado por nome sem acento.
    nodes.sort(key=lambda n: (0, rank[n["path"]], "") if n["path"] in rank else (1, 0, normalize(n["name"])))
    for n in nodes:
        _sort_nodes(n["children"], rank)


def build_folder_tree(note_folders: Iterable[str], empty_folders: Iterable[str] = (), rank: dict[str, int] | None = None,
                      spaces: dict[str, str] | None = None) -> list[dict]:
    """Árvore de pastas. ``count`` = notas na pasta e subpastas; ``direct`` = só as que estão
    diretamente nela (é o que a lista mostra ao abrir a pasta); pastas vazias entram com 0.

    Args:
        note_folders: Uma entrada por nota ativa (a pasta dela; ``''`` na raiz é ignorada).
        empty_folders: Caminhos de ``kurisu_folders`` (podem estar vazios).
        rank: ``{caminho: posição}`` da ordem manual entre irmãs (caminho sem posição vai depois, alfabético).
        spaces: ``{caminho: espaço}`` só das pastas com espaço escolhido; cada nó ganha ``space`` (o escolhido
            ou ``None``) e ``effective_space`` (o que vale, com herança).
    """
    by_path: dict[str, dict] = {}
    roots: list[dict] = []

    def ensure(path: str) -> dict:
        """Devolve o nó do caminho, criando-o (e as pastas-mãe que faltarem) na árvore."""
        node = by_path.get(path)
        if node:
            return node
        i = path.rfind("/")
        node = {"name": path if i < 0 else path[i + 1:], "path": path, "count": 0, "direct": 0,
                "space": (spaces or {}).get(path), "effective_space": effective_space(path, spaces), "children": []}
        by_path[path] = node
        if i < 0:
            roots.append(node)
        else:
            ensure(path[:i])["children"].append(node)
        return node

    for folder in empty_folders:
        if folder:
            ensure(folder)
    for folder in note_folders:
        if not folder:
            continue
        # Cada nota conta na pasta dela e em todas as pastas-mãe ("A/B" soma em "A" e em "A/B").
        parts = folder.split("/")
        for n in range(1, len(parts) + 1):
            ensure("/".join(parts[:n]))["count"] += 1
        by_path[folder]["direct"] += 1
    _sort_nodes(roots, rank)
    return roots


def build_tag_tree(tag_lists: Iterable[Iterable[str]], rank: dict[str, int] | None = None) -> list[dict]:
    """Árvore de tags. ``count`` = notas distintas com a tag ou alguma subtag (uma contagem por nota por nó).

    ``rank`` = ``{tag: posição}`` da ordem manual entre irmãs (mesma regra das pastas).
    """
    by_path: dict[str, dict] = {}
    roots: list[dict] = []

    def ensure(path: str) -> dict:
        """Devolve o nó do caminho, criando-o (e as pastas-mãe que faltarem) na árvore."""
        node = by_path.get(path)
        if node:
            return node
        i = path.rfind("/")
        node = {"name": path if i < 0 else path[i + 1:], "path": path, "count": 0, "children": []}
        by_path[path] = node
        if i < 0:
            roots.append(node)
        else:
            ensure(path[:i])["children"].append(node)
        return node

    for tags in tag_lists:
        # Conjunto de prefixos: uma nota com #a/b/c e #a/b não pode contar duas vezes no nó "a/b".
        prefixes: set[str] = set()
        for tag in tags:
            parts = tag.split("/")
            for n in range(1, len(parts) + 1):
                prefixes.add("/".join(parts[:n]))
        for p in prefixes:
            ensure(p)["count"] += 1
    _sort_nodes(roots, rank)
    return roots


def snippet(body: str, query: str, radius: int = 60) -> str:
    """Trecho do texto em volta da primeira ocorrência (sem diferenciar acento/caixa) da consulta."""
    q = normalize(query)
    text = " ".join(body.split())
    if not q:
        return text[: radius * 2]
    # Comparar sem acento/caixa mas manter o comprimento, para o índice achado valer no texto original.
    folded = fold_preserving(text)
    i = folded.find(q.split()[0]) if q.split() else -1
    if i < 0:
        return text[: radius * 2].strip()
    start = max(0, i - radius)
    end = min(len(text), i + len(q) + radius)
    return ("…" if start > 0 else "") + text[start:end].strip() + ("…" if end < len(text) else "")


def tsquery_prefix(query: str) -> str | None:
    """Expressão para ``to_tsquery('portuguese', …)`` com prefixo em cada termo (``calc:* & lim:*``).

    Só passam letras e dígitos (nada de operador do tsquery vindo do usuário). ``None`` se não sobrou termo.
    """
    import re

    terms = re.findall(r"[^\W_]+", normalize(query))
    return " & ".join(f"{t}:*" for t in terms) if terms else None
