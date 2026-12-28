"""Router dos botões da notificação push (tarefas da Kaguya e compras da Nami).

Rota (SEM `require_user`: a credencial é o token assinado de um item, ver `push_actions.py`):
    POST /api/push/action  — executa a ação de um botão em UMA tarefa ou em UMA compra

Usage:
    app.include_router(push_actions_router.router, prefix="/api/push", tags=["push"])
"""

import json
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from agents.db import run_select
from agents.kaguya import reminder_undo, tools_focus, tools_tasks
from agents.nami import tools_inbox, tools_ritual
from notifications import store
from scheduler.notify_channels import subject_of
from webapp.backend.push_actions import (
    NOT_YET_MAX_AGE_SECONDS, ACTIONS_BY_KIND, VALID_ACTIONS, PushActionError, read_action_token, sign_action_token,
)

log = logging.getLogger("webapp.push_actions")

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
            Conta vencendo: `nami_paid`, que também devolve `link` para corrigir. Aviso comum: `snooze_notice`.

    Returns:
        `{"status", "message", "undo", "undo_token", "undo_action"}`; sem `undo_token` não há o que desfazer.
        `status` é `done_before` quando o item já estava resolvido, e nada é gravado de novo.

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
    if kind == "notice":
        return _adiar_aviso(id, body.action)
    if kind == "notice_undo":
        if not store.unsnooze(int(id)):
            raise HTTPException(status_code=409, detail="Este aviso já repetiu.")
        return _feito("Desfeito", None)
    if kind == "focus_undo":
        result = tools_focus.discard_session(int(id))
        if result.get("status") != "ok":
            raise HTTPException(status_code=409, detail="Esse foco já terminou.")
        return _feito("Desfeito", None)
    done = _agir(kind, id, body.action)
    # Resolvido aqui: o aviso sai dos outros aparelhos. "Focar" não resolve a tarefa.
    if body.action != "focus":
        _marcar(kind, id)
    return done


def _marcar(kind: str, id: int | str) -> None:
    """Contar à Central que o item foi resolvido ou voltou; a ação já foi gravada, então uma falha aqui não aparece como erro"""
    try:
        if kind == "task_undo":
            store.reopen(f"task:{json.loads(id)['before']['id']}")
        elif kind == "nami_undo":
            store.reopen(f"nami_inbox:{str(id).split('~')[0]}")
        elif not kind.endswith("undo"):
            store.resolve(subject_of({"kind": kind, "id": id}))
    except Exception as exc:  # noqa: BLE001
        log.warning("não consegui marcar um aviso como resolvido (%s)", type(exc).__name__)


def _adiar_aviso(notice_id: str, action: str) -> dict:
    """"Depois": repete o aviso uma vez, daqui a 1 hora, sem mexer no item"""
    if action == "open":
        return _feito("Abra o app.", None)
    result = store.snooze(int(notice_id))
    if result == "missing":
        raise HTTPException(status_code=404, detail="Este aviso não existe mais.")
    if result == "ok":
        return _feito("Lembro em 1 hora", notice_id, "notice_undo")
    return {**_feito("Já foi resolvido." if result == "done" else "Esse aviso já foi adiado.", None), "status": "done_before"}


def _focar(task_id: int) -> dict:
    """Começar um foco na tarefa do lembrete, com a duração que a pessoa usa"""
    prefs = tools_focus.get_focus_prefs()
    session = tools_focus.start_session(task_id, None, prefs["focus_min"], prefs["break_min"], remember=False)
    if session.get("status") == "error":
        now = tools_focus.get_active_session()
        if now and now["task_id"] == task_id:
            return {**_feito("O foco já está correndo.", None), "status": "done_before"}
        raise HTTPException(status_code=409, detail="Já há outro foco em andamento. Toque para abrir.")
    ends = datetime.fromisoformat(session["started_at"]) + timedelta(minutes=session["duration_planned_min"])
    # Com o número e a hora do fim, o celular mostra o relógio do foco sem esperar outra mensagem.
    return {**_feito("Foco iniciado", str(session["id"]), "focus_undo"), "focus": {"id": session["id"], "ends_at": ends.isoformat()}}


def _agir(kind: str, id: int | str, action: str) -> dict:
    """Executar o botão de uma tarefa, compra ou conta"""
    if kind == "task":
        return _acao_da_tarefa(id, action)
    if kind == "task_undo":
        _conferir(reminder_undo.undo(id))
        return _feito("Desfeito", None)
    if kind == "nami_due" and action == "nami_not_yet":
        return _feito(_conferir(tools_ritual.not_yet_due(id))["message"], None)
    if kind == "nami_due":
        return _pagar_conta(id)
    if kind == "nami_due_undo":
        _conferir(tools_ritual.undo_due(id))
        return _feito("Desfeito", None)
    return _desfazer_compra(id) if kind == "nami_undo" else _acao_da_compra(id, action)


def _acao_da_tarefa(task_id: int, action: str) -> dict:
    """Concluir ou adiar a tarefa do lembrete, com recibo para o Desfazer"""
    # Já concluída? Toque repetido não pode reabrir, adiar nem gerar a próxima ocorrência de novo.
    rows = run_select("SELECT completed_at IS NOT NULL AS done FROM tasks WHERE id = %(id)s AND deleted_at IS NULL", {"id": task_id})
    if not rows:
        raise HTTPException(status_code=404, detail="Tarefa não encontrada.")
    if rows[0]["done"]:
        return {**_feito("A tarefa já estava concluída.", None), "status": "done_before"}
    if action == "focus":
        return _focar(task_id)
    before = None
    try:
        before = reminder_undo.snapshot(task_id)
    except Exception:  # noqa: BLE001 — sem o recibo a ação ainda vale; só não oferece Desfazer
        pass
    if action == "complete":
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
        return {**_feito(ja, atual["undo_id"]), "status": "done_before"}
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
