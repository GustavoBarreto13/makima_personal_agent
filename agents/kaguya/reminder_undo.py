"""Desfazer dos botões do lembrete: Concluir, Adiar 1h e Amanhã (spec 093, história 7).

O aviso não tem tela para guardar o estado anterior. Por isso ele viaja num recibo, que o servidor assina
(`webapp/backend/push_actions.py`). O recibo só vale enquanto a tarefa está como o botão a deixou: usar duas
vezes, ou depois de mexer nela em outro lugar, não muda nada.

Usage:
    before = snapshot(42)
    complete_task(42)
    recibo = receipt(before, generated_task_id=None)
    undo(recibo)  # → {"status": "ok"}
"""

import json

from agents.db import run_dml, run_select

# Campos que os botões mudam.
_SQL = (
    "SELECT id, column_id, due_date::text, due_time::text, start_at::text, end_at::text, completed_at::text "
    "FROM tasks WHERE id = %(id)s AND deleted_at IS NULL"
)
_WHEN = ("due_date", "due_time", "start_at", "end_at")


def snapshot(task_id: int) -> dict | None:
    """Ler como a tarefa está agora; `None` se ela não existe"""
    rows = run_select(_SQL, {"id": task_id})
    return dict(rows[0]) if rows else None


def receipt(before: dict | None, generated_task_id: int | None = None) -> str | None:
    """Montar o recibo depois da ação, com o antes e o depois.

    Args:
        before: O que `snapshot` devolveu antes da ação.
        generated_task_id: Próxima ocorrência criada ao concluir uma tarefa que se repete.

    Returns:
        O recibo em texto, ou `None` se não há o que desfazer.
    """
    after = snapshot(before["id"]) if before else None
    if not after or after == before:
        return None
    return json.dumps({"before": before, "after": after, "next": generated_task_id}, separators=(",", ":"))


def undo(text: str) -> dict:
    """Voltar a tarefa para como estava antes do botão.

    Args:
        text: Recibo devolvido por `receipt`.

    Returns:
        `{"status": "ok"}` ou erro, sem mudar nada, se a tarefa já está diferente.
    """
    data = json.loads(text)
    before, after, generated = data["before"], data["after"], data["next"]
    changed = {"status": "error", "code": "changed", "message": "A tarefa já mudou. Confira na Makima."}
    if snapshot(before["id"]) != after:
        return changed
    if after["completed_at"]:
        from agents.kaguya.tools_bulk import undo_bulk_update

        # A próxima da série já foi feita: desfazer agora apagaria esse registro
        following = snapshot(generated) if generated else None
        if generated and (not following or following["completed_at"]):
            return changed
        return undo_bulk_update({
            "kind": "reopen", "ids": [before["id"]], "pairs": [[before["id"], generated]] if generated else [],
            "columns": [{"id": before["id"], "column_id": before["column_id"]}],
        })
    # A comparação dentro do UPDATE garante que só um de dois cliques simultâneos vale
    sets = ", ".join(f"{f} = %(b_{f})s" for f in _WHEN)
    same = " AND ".join(f"{f}::text IS NOT DISTINCT FROM %(a_{f})s" for f in _WHEN)
    params = {"id": before["id"], **{f"b_{f}": before[f] for f in _WHEN}, **{f"a_{f}": after[f] for f in _WHEN}}
    if run_dml(f"UPDATE tasks SET {sets}, updated_at = now() WHERE id = %(id)s AND {same}", params) != 1:
        return changed
    try:
        from agents.kaguya import gcal_sync

        gcal_sync.push_task(before["id"])
    except Exception:  # noqa: BLE001 — o espelho do Google é um extra e não pode desfazer o Desfazer
        pass
    return {"status": "ok"}
