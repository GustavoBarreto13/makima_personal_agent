"""Router dos botões da notificação push (tarefas da Kaguya e compras da Nami).

Rota (SEM `require_user`: a credencial é o token assinado de um item, ver `push_actions.py`):
    POST /api/push/action  — executa a ação de um botão em UMA tarefa ou em UMA compra

Usage:
    app.include_router(push_actions_router.router, prefix="/api/push", tags=["push"])
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agents.db import run_select
from agents.kaguya import reminder_undo, tools_tasks
from agents.nami import tools_inbox, tools_ritual
from webapp.backend.push_actions import (
    NOT_YET_MAX_AGE_SECONDS, ACTIONS_BY_KIND, VALID_ACTIONS, PushActionError, read_action_token, sign_action_token,
)

router = APIRouter()


class PushActionBody(BaseModel):
    """Corpo do POST: token recebido no push e ação tocada."""

    token: str
    action: str


@router.post("/action")
def run_push_action(body: PushActionBody) -> dict:
    """Executar a ação de um botão da notificação.

    Args:
        body: Token assinado e a ação. Tarefa: `complete`, `snooze_1h` ou `tomorrow`. Compra: `nami_accept`,
            `nami_ignore` ou `nami_undo` (este último com o `undo_token` devolvido pela ação anterior).
            Conta vencendo: `nami_paid`, que também devolve `link` para corrigir.

    Returns:
        `{"status": "ok", "message", "undo", "undo_token", "undo_action"}`; sem `undo_token` não há o que desfazer. Repetir um toque
        devolve ok sem fazer de novo.

    Raises:
        HTTPException: 400 ação inválida; 401 token inválido/vencido; 403 token de outro tipo; 404 item inexistente;
            409 quando a decisão precisa ser no app; 503 falha passageira, pode tentar de novo.
    """
    if body.action not in VALID_ACTIONS:
        raise HTTPException(status_code=400, detail="Ação inválida.")
    try:
        kind, id = read_action_token(body.token, NOT_YET_MAX_AGE_SECONDS if body.action == "nami_not_yet" else None)
    except PushActionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from exc
    if body.action not in ACTIONS_BY_KIND[kind]:
        raise HTTPException(status_code=403, detail="Esse botão não vale para este aviso. Abra o app.")
    if kind == "task":
        return _acao_da_tarefa(id, body.action)
    if kind == "task_undo":
        _conferir(reminder_undo.undo(id))
        return _feito("Desfeito", None)
    if kind == "nami_due" and body.action == "nami_not_yet":
        return _feito(_conferir(tools_ritual.not_yet_due(id))["message"], None)
    if kind == "nami_due":
        return _pagar_conta(id)
    if kind == "nami_due_undo":
        _conferir(tools_ritual.undo_due(id))
        return _feito("Desfeito", None)
    return _desfazer_compra(id) if kind == "nami_undo" else _acao_da_compra(id, body.action)


def _acao_da_tarefa(task_id: int, action: str) -> dict:
    """Concluir ou adiar a tarefa do lembrete, com recibo para o Desfazer"""
    before = None
    try:
        before = reminder_undo.snapshot(task_id)
    except Exception:  # noqa: BLE001 — sem o recibo a ação ainda vale; só não oferece Desfazer
        pass
    if action == "complete":
        # Já concluída? Toque repetido não pode reabrir nem gerar a próxima ocorrência de novo.
        rows = run_select(
            "SELECT completed_at IS NOT NULL AS done FROM tasks WHERE id = %(id)s AND deleted_at IS NULL",
            {"id": task_id},
        )
        if not rows:
            raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
        if rows[0]["done"]:
            return {"status": "ok", "message": "A tarefa já estava concluída."}
        result = tools_tasks.complete_task(task_id, cascade=False)
        if result.get("needs_cascade"):
            raise HTTPException(
                status_code=409, detail="Tem subtarefas abertas — abra o app para concluir."
            )
    elif action == "snooze_1h":
        result = tools_tasks.snooze_task(task_id, 60)
    else:
        result = tools_tasks.postpone_to_tomorrow(task_id)

    if result.get("status") != "ok":
        raise HTTPException(status_code=404, detail=result.get("message", "Não foi possível."))
    recibo = None
    try:
        recibo = reminder_undo.receipt(before, result.get("generated_task_id"))
    except Exception:  # noqa: BLE001 — a tarefa já foi gravada: um erro aqui não pode parecer que não foi
        pass
    return _feito(result.get("message", "Feito."), recibo, "task_undo")


def _conferir(result: dict) -> dict:
    """Trocar o erro de uma tool da Nami pelo código HTTP certo"""
    if result["status"] != "ok":
        raise HTTPException(status_code={"unavailable": 503, "not_found": 404}.get(result.get("code"), 409), detail=result["message"])
    return result


def _feito(message: str, recibo: str | None, kind: str = "nami_undo") -> dict:
    """Montar a resposta de um botão; com recibo, o aviso mostra "Desfazer" """
    return {"status": "ok", "message": message, "undo": recibo is not None,
            "undo_token": sign_action_token(recibo, kind) if recibo else None,
            "undo_action": ACTIONS_BY_KIND[kind][0] if recibo else None}


def _acao_da_compra(inbox_id: str, action: str) -> dict:
    """Confirmar ou ignorar uma compra com as mesmas funções da tela, sem nunca forçar um lançamento"""
    if action == "nami_accept":
        result = _conferir(tools_inbox.accept_inbox([inbox_id]))
        feitos, message = result["accepted"], "Lançado"
    else:
        result = _conferir(tools_inbox.ignore_inbox([inbox_id]))
        feitos, message = result["ignored"], "Ignorado"
    if feitos:
        return _feito(message, result["undo_ids"][0])

    # Não deu: olha como a compra está agora, para responder a verdade.
    atual = _conferir(tools_inbox.get_inbox_item(inbox_id))
    if atual["item"]["status"] != "pending":
        # Foi resolvida do outro jeito (outro botão ou o app): mostra isso e oferece o Desfazer certo.
        ja = "Já estava lançado" if atual["item"]["status"] == "accepted" else "Já estava ignorado"
        return _feito(ja, atual["undo_id"])
    if atual["can_accept"]:
        raise HTTPException(status_code=503, detail="Não consegui agora. Tente de novo.")
    raise HTTPException(status_code=409, detail="Confira no app.")


def _pagar_conta(alvo: str) -> dict:
    """Lançar o "Paguei" do aviso; `link` abre o lançamento no app para corrigir o valor"""
    r = _conferir(tools_ritual.pay_due(alvo))
    recibo, tx = r["undo_id"], r["transaction_id"]
    return {"status": "ok", "message": r["message"], "undo": recibo is not None,
            "undo_token": sign_action_token(recibo, "nami_due_undo") if recibo else None,
            "undo_action": "nami_undo" if recibo else None,
            "link": f"makima://nami/corrigir/{tx}" if tx else None}


def _desfazer_compra(recibo: str) -> dict:
    """Desfazer exatamente a ação do recibo; se a compra mudou depois, não mexe em nada"""
    if not _conferir(tools_inbox.restore_inbox([recibo]))["restored"]:
        raise HTTPException(status_code=409, detail="Isso já mudou. Confira no app.")
    return _feito("Voltou para Pra conferir", None)
