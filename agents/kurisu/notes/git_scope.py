"""Escopo do espelho Git do Caderno (spec 080, fatia 5b) — motor PURO, sem banco nem rede.

Migrar um vault do Obsidian aos poucos significa ampliar, pasta por pasta, o que o espelho enxerga — sem mexer nos
caminhos do repositório (o LLM da wiki e o RAG dependem deles). Duas listas, por variável de ambiente:

* ``NOTES_GIT_INCLUDE`` — pastas (ou arquivos) do vault que entram no espelho; vazio = o vault inteiro. ``.`` vale para os
  arquivos soltos na raiz do vault. ``anexos`` liga as imagens/PDFs.
* ``NOTES_GIT_READONLY`` — dentro do escopo, pastas que só DESCEM: entram no Caderno, mas edição feita aqui nunca sobe
  (ex.: ``raw``, que o vault define como imutável).

Usage:
    >>> in_scope("wiki/concepts/x.md", ("wiki",))
    True
    >>> in_scope("raw/a.md", ("wiki",))
    False
    >>> is_readonly("raw/a.md", ("raw",))
    True
"""

from __future__ import annotations

import os
from typing import Iterable

from agents.kurisu.notes.paths import is_private

# Marcador de "arquivos soltos na raiz do vault" (não há pasta com esse nome).
ROOT = "."   # "arquivos soltos na raiz do vault"


def parse(raw: str) -> tuple[str, ...]:
    """``"dev, wiki_work/notes,."`` → ``("dev", "wiki_work/notes", ".")`` (sem repetição, sem barras nas pontas)."""
    # `dict.fromkeys` remove repetidos mantendo a ordem em que o usuário escreveu.
    out: list[str] = []
    for part in (raw or "").split(","):
        item = part.strip()
        if item in {".", "/"}:
            out.append(ROOT)
            continue
        item = item.strip("/")
        if item:
            out.append(item)
    return tuple(dict.fromkeys(out))


def env_scope() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(include, readonly)`` configurados no ambiente."""
    return parse(os.environ.get("NOTES_GIT_INCLUDE", "")), parse(os.environ.get("NOTES_GIT_READONLY", ""))


def matches(rel: str, prefixes: Iterable[str]) -> bool:
    """O caminho cai dentro de alguma das pastas? ``.`` (ROOT) vale para arquivos soltos na raiz."""
    # Comparação sem diferenciar maiúsculas (Windows/Obsidian); casa a pasta inteira ou um arquivo dentro dela.
    low = (rel or "").lower()
    for p in prefixes:
        if p == ROOT:
            if "/" not in low:
                return True
        elif low == p.lower() or low.startswith(p.lower() + "/"):
            return True
    return False


def in_scope(rel: str, include: tuple[str, ...]) -> bool:
    """O caminho (relativo ao vault) entra no espelho? Lista vazia = tudo, menos a pasta privada, que nunca sai da Makima."""
    return not is_private(rel) and (not include or matches(rel, include))


def is_readonly(rel: str, readonly: tuple[str, ...]) -> bool:
    """O caminho está numa pasta só de descida (o que o Caderno edita ali nunca sobe ao repositório)?"""
    return bool(readonly) and matches(rel, readonly)


def row_in_scope(row: dict, include: tuple[str, ...]) -> bool:
    """A nota entra no espelho? Vale o caminho rastreado (``git_path``) e, se a nota foi movida, também o caminho atual:
    nota movida para fora das pastas espelhadas fica quieta (o arquivo no repositório não é tocado)."""
    # `git_path` é onde a nota está no repositório; `path`, onde está agora no Caderno. As duas precisam estar no escopo.
    gp = row.get("git_path")
    return in_scope(gp or row["path"], include) and in_scope(row["path"], include)


def local_items(rows: list[dict], include: tuple[str, ...], readonly: tuple[str, ...]) -> list[dict]:
    """O que está pendente SÓ olhando o Caderno (sem perguntar ao GitHub): notas novas, editadas, movidas ou na lixeira.

    Cada item: ``{note_id, path, state}`` com ``state`` em ``new | changed | moved | trashed``. Notas fora do escopo e
    edições em pastas somente leitura não contam (nunca vão subir).
    """
    items: list[dict] = []
    for r in rows:
        gp = r.get("git_path")
        if not row_in_scope(r, include) or is_readonly(gp or r["path"], readonly):
            continue
        if r["deleted_at"] is None and is_readonly(r["path"], readonly):    # movida para uma pasta só de descida: não sobe
            continue
        if r["deleted_at"] is not None:
            if gp:
                items.append({"note_id": r["id"], "path": gp, "state": "trashed"})
            continue
        if gp is None:
            state = "new"
        elif r["git_synced_hash"] != r["content_hash"]:
            state = "changed"
        elif r["path"] != gp:
            state = "moved"
        else:
            continue
        items.append({"note_id": r["id"], "path": r["path"], "state": state})
    return items


def note_sync(row: dict, include: tuple[str, ...] | None = None, readonly: tuple[str, ...] | None = None) -> str | None:
    """Marca da nota na lista: ``"synced"``, ``"pending"`` ou ``None`` (fora do escopo, somente leitura editada, ou a linha
    não traz os campos do espelho)."""
    if "content_hash" not in row or "git_synced_hash" not in row:
        return None
    if include is None or readonly is None:
        include, readonly = env_scope()
    gp = row.get("git_path")
    if not row_in_scope(row, include):
        return None
    pending = gp is None or row["git_synced_hash"] != row["content_hash"] or row["path"] != gp
    if is_readonly(gp or row["path"], readonly) or is_readonly(row["path"], readonly):
        return None if pending else "synced"
    return "pending" if pending else "synced"
