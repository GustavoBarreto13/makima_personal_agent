"""Conteúdo próprio dos modos Trabalho e Estudos do Hoje (spec 101): um projeto ou um caderno num bloco só.

Só leitura. As tarefas passam pelo mesmo filtro dos widgets e as notas pelo mesmo da busca, então nada marcado como privado,
de saúde ou do diário sai daqui.

Usage:
    from webapp.backend.hub_modes import project, study
    project(11); study("Faculdade")
"""

from __future__ import annotations

import logging

from agents.db import run_select
from webapp.backend.hub_search import BY_KIND, href, like, visible

log = logging.getLogger(__name__)

# O bloco é um resumo: o resto se vê no agente dono.
MAX_TASKS, MAX_NOTES = 5, 3


def _notes(where: str, params: dict) -> list[dict]:
    """Ler as notas mais recentes que passam na condição, sem as privadas"""
    source = BY_KIND["note"]
    rows = run_select(f"SELECT s.id, s.label, s.context, s.day FROM ({source.sql}) s JOIN kurisu_notes n ON n.id = s.id "
                      f"WHERE {where} ORDER BY n.updated_at DESC LIMIT 20", params)
    return [{"id": r["id"], "title": r["label"], "href": href(source, r["id"])} for r in visible(source, rows)[:MAX_NOTES]]


def project(list_id: int) -> dict | None:
    """Juntar tarefas e notas de uma lista da Kaguya

    As notas são as que citam uma tarefa da lista ou têm o nome dela no título.

    Returns:
        `{"id", "name", "tasks", "total", "notes", "errors"}`, ou None se a lista não existe mais.
    """
    from webapp.backend.hub_widgets import find_tasks  # noqa: PLC0415 — a Kaguya é pesada e só entra quando o modo pede

    rows = run_select("SELECT id, name FROM task_projects WHERE id = %(id)s AND deleted_at IS NULL AND archived_at IS NULL", {"id": list_id})
    if not rows:
        return None
    name, errors, notes = rows[0]["name"], [], []
    found = find_tasks("todas", list_id)
    try:
        notes = _notes("n.title_norm LIKE %(q)s OR EXISTS (SELECT 1 FROM kurisu_note_refs r "
                       "JOIN tasks t ON t.id::text = r.entity_id WHERE r.note_id = s.id AND r.agent = 'kaguya' AND t.project_id = %(id)s)",
                       {"q": like(name), "id": list_id})
    except Exception:  # noqa: BLE001 — sem as notas, as tarefas continuam
        log.warning("modo Trabalho: notas indisponíveis", exc_info=True)
        errors.append("notas")
    return {"id": list_id, "name": name, "tasks": found["items"][:MAX_TASKS], "total": found["total"], "notes": notes, "errors": errors}


def study(folder: str) -> dict | None:
    """Trazer o material recente de um caderno, contando as pastas de dentro. Sem caderno, vale o Caderno inteiro

    Returns:
        `{"folder", "name", "notes"}`, ou None se o caderno não existe mais ou é privado.
    """
    if folder:
        source = BY_KIND["notebook"]
        inside = run_select(f"SELECT * FROM ({source.sql}) s WHERE id = %(f)s OR starts_with(id, %(f)s || '/')", {"f": folder})
        if not visible(source, inside):
            return None
    where = "(s.context = %(f)s OR starts_with(s.context, %(f)s || '/'))" if folder else "TRUE"
    return {"folder": folder, "name": folder.rsplit("/", 1)[-1], "notes": _notes(where, {"f": folder})}


def notebooks() -> list[dict]:
    """Listar os cadernos que dá para escolher, sem os privados e o das notas do dia"""
    source = BY_KIND["notebook"]
    return [{"id": r["id"], "name": r["label"], "context": r["context"]}
            for r in visible(source, run_select(f"SELECT id, label, context, day FROM ({source.sql}) s ORDER BY label"))]
