"""Caixa de entrada (spec 099): `/api/inbox/*`. Fachada fina sobre `webapp/backend/inbox_store.py`."""

from __future__ import annotations

import uuid
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field

from webapp.backend import inbox_store
from webapp.backend.capture_store import CaptureError
from webapp.backend.deps import require_user

router = APIRouter()


def _run(action: Callable[..., Any], *args: Any) -> Any:
    """Executar e transformar a recusa em resposta HTTP com mensagem"""
    try:
        return action(*args)
    except CaptureError as e:
        raise HTTPException(status_code=e.status, detail=e.detail) from None


class AddBody(BaseModel):
    """Item a guardar."""

    kind: Literal["link", "text", "pdf", "image", "bank"]
    title: str = Field("", max_length=200)
    url: str | None = Field(None, max_length=2000)
    body: str | None = Field(None, max_length=100_000)
    attachment_id: str | None = None
    source: str = Field("", max_length=100)
    private: bool = False
    project_id: int | None = None


class EditBody(BaseModel):
    """Mudanças num item; só o que veio é trocado."""

    title: str | None = Field(None, max_length=200)
    project_id: int | None = None
    private: bool | None = None


class SendBody(BaseModel):
    """Destino e campos já revistos."""

    to: Literal["note", "task", "expense", "book", "movie", "series", "anime", "game", "place", "card", "meal"]
    fields: dict[str, Any] = Field(default_factory=dict)


class UndoBody(BaseModel):
    """`force` = a pessoa já viu que o item mudou e quer desfazer mesmo assim."""

    force: bool = False


@router.get("")
def list_items(status: Literal["open", "sent", "archived"] = "open", before: str | None = Query(None, max_length=40),
               user: dict = Depends(require_user)) -> dict:
    """Listar a caixa, do mais novo para o mais antigo"""
    return inbox_store.listing(user["email"], status, before)


@router.post("", status_code=201)
def add_item(body: AddBody, response: Response, idempotency_key: str | None = Header(None, max_length=100),
             user: dict = Depends(require_user)) -> dict:
    """Guardar um item. Repetido devolve o que já existe, com 200"""
    item, fresh = _run(inbox_store.add, user["email"], idempotency_key or str(uuid.uuid4()), body.model_dump())
    if not fresh:
        response.status_code = 200
        return {"existing": item}
    return {"item": item}


@router.get("/{item_id}")
def get_item(item_id: str, user: dict = Depends(require_user)) -> dict:
    """Abrir um item inteiro, com o conteúdo do protegido"""
    return _run(inbox_store.detail, user["email"], item_id)


@router.patch("/{item_id}")
def edit_item(item_id: str, body: EditBody, user: dict = Depends(require_user)) -> dict:
    """Trocar título, projeto ou a marca de saúde"""
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "project_id"}
    return _run(inbox_store.edit, user["email"], item_id, changes)


@router.post("/{item_id}/send")
def send_item(item_id: str, body: SendBody, user: dict = Depends(require_user)) -> dict:
    """Encaminhar ao agente dono"""
    return _run(inbox_store.send, user["email"], item_id, body.to, body.fields)


@router.post("/{item_id}/archive")
def archive_item(item_id: str, user: dict = Depends(require_user)) -> dict:
    """Tirar da caixa sem apagar"""
    return _run(inbox_store.put_away, user["email"], item_id, "archived")


@router.post("/{item_id}/delete")
def delete_item(item_id: str, user: dict = Depends(require_user)) -> dict:
    """Apagar; some de vez em 30 dias"""
    return _run(inbox_store.put_away, user["email"], item_id, "deleted")


@router.post("/{item_id}/undo")
def undo_item(item_id: str, body: UndoBody | None = None, user: dict = Depends(require_user)) -> dict:
    """Voltar o último passo; `409` se o item do agente mudou depois"""
    return _run(inbox_store.undo, user["email"], item_id, bool(body and body.force))
