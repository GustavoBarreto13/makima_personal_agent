"""Router dos aparelhos do app Android: sessões ativas e tokens de push.

Rotas (todas exigem login via `require_user`):
    GET    /api/devices            — aparelhos logados (tela "aparelhos conectados")
    DELETE /api/devices/{id}       — desconectar um aparelho (revoga o acesso dele)
    POST   /api/devices/push       — registrar o token FCM deste aparelho (notificações push)
    DELETE /api/devices/push/{id}  — remover o registro de push (ex.: ao sair do app)
    GET    /api/devices/handoff    — telas enviadas para este aparelho e as que ele enviou
    POST   /api/devices/handoff    — enviar a tela atual para outro aparelho
    POST   /api/devices/handoff/{id}/{answer} — aceitar, recusar, desfazer a recusa ou cancelar o envio

Usage:
    app.include_router(devices_router.router, prefix="/api/devices", tags=["devices"])
"""

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from webapp.backend import handoff, mobile_auth, push_store
from webapp.backend.deps import require_user

router = APIRouter()


@router.get("")
def list_connected_devices(user: dict = Depends(require_user)) -> dict:
    """Listar os aparelhos do usuário que ainda estão conectados.

    Returns:
        `{"devices": [{id, name, platform, created_at, last_used_at, current}]}`; `current` marca o
        aparelho que fez esta requisição (app Android ou Makima Desktop).
    """
    devices = mobile_auth.list_devices(user["email"])
    atual = user.get("did")  # só existe quando a requisição veio do app
    return {"devices": [{**d, "current": d["id"] == atual} for d in devices]}


class HandoffBody(BaseModel):
    """Corpo de `POST /api/devices/handoff`.

    Attributes:
        to_device: Aparelho que vai receber.
        path: Caminho da tela dentro da Makima.
        title: Nome da tela, mostrado na pergunta.
    """

    to_device: str
    path: str = Field(max_length=500)
    title: str = Field(default="", max_length=120)


@router.get("/handoff")
def list_handoffs(user: dict = Depends(require_user)) -> dict:
    """Listar o que espera resposta neste aparelho e o que ele enviou nas últimas 24 horas.

    Returns:
        `{"incoming": [{id, from_name, path, title}], "sent": [{id, to_name, title, status}]}`. No navegador
        comum, que não é um aparelho, as duas listas vêm vazias.
    """
    return handoff.pending_and_sent(user.get("did"))


@router.post("/handoff", status_code=201)
def send_handoff(body: HandoffBody, tasks: BackgroundTasks, user: dict = Depends(require_user)) -> dict:
    """Enviar uma tela para outro aparelho da mesma conta.

    Raises:
        HTTPException: 422 se o caminho não é uma tela da Makima; 404 se o destino não está conectado.
    """
    if not handoff.is_screen(body.path):
        raise HTTPException(status_code=422, detail="Esta tela não pode ser enviada.")
    devices = {d["id"]: d for d in mobile_auth.list_devices(user["email"])}
    here = user.get("did")
    target = devices.get(body.to_device)
    if target is None or body.to_device == here:
        raise HTTPException(status_code=404, detail="Este aparelho não está mais conectado.")
    sender = devices[here]["name"] if here in devices else "navegador"
    sent = handoff.create(user["email"], here, sender, body.to_device, body.path, body.title)
    if target["platform"] == "android":
        # Depois da resposta: o Google pode demorar, e o envio já está guardado.
        tasks.add_task(handoff.warn_phone, body.to_device)
    return {"status": "ok", "id": sent}


@router.post("/handoff/{handoff_id}/{answer}")
def answer_handoff(
    handoff_id: str,
    answer: Literal["accept", "refuse", "reopen", "cancel"],
    user: dict = Depends(require_user),
) -> dict:
    """Responder a um envio. `reopen` desfaz a recusa; `cancel` é de quem enviou.

    Raises:
        HTTPException: 409 se o envio já foi respondido, venceu ou não é deste aparelho.
    """
    if not handoff.answer(handoff_id, answer, user["email"], user.get("did")):
        raise HTTPException(status_code=409, detail="Este envio já foi respondido ou venceu.")
    return {"status": "ok"}


@router.delete("/{device_id}")
def disconnect_device(device_id: str, user: dict = Depends(require_user)) -> dict:
    """Desconectar um aparelho (o app dele perde o acesso em até ~1 minuto).

    Raises:
        HTTPException: 404 se o aparelho não é deste usuário (ou não existe).
    """
    # Só deixa revogar aparelhos do próprio e-mail — evita mexer em id alheio por tentativa.
    meus = {d["id"] for d in mobile_auth.list_devices(user["email"])}
    if device_id not in meus:
        raise HTTPException(status_code=404, detail="Aparelho não encontrado.")
    mobile_auth.revoke_device(device_id)
    # Quem enviou algo para ele fica sabendo que não vai chegar.
    handoff.refuse_all(device_id)
    return {"status": "ok"}


class PushRegisterBody(BaseModel):
    """Corpo de `POST /api/devices/push`.

    Attributes:
        fcm_token: Token entregue pelo Firebase ao app (identifica este aparelho).
        device_name: Nome amigável do aparelho.
    """

    fcm_token: str = Field(min_length=20, max_length=4096)
    device_name: str = "Android"


@router.post("/push", status_code=201)
def register_push(body: PushRegisterBody, user: dict = Depends(require_user)) -> dict:
    """Registrar (ou atualizar) o token de push deste aparelho. Pode ser chamado a cada abertura."""
    # `did` só existe quando a requisição veio do app; pelo site fica sem vínculo.
    push_id = push_store.register_token(body.fcm_token, body.device_name, user.get("did"))
    return {"status": "ok", "id": push_id}


@router.delete("/push/{push_id}")
def unregister_push(push_id: str, user: dict = Depends(require_user)) -> dict:
    """Remover um registro de push.

    Raises:
        HTTPException: 404 se o id não existe.
    """
    if not push_store.remove_push_device(push_id):
        raise HTTPException(status_code=404, detail="Registro de push não encontrado.")
    return {"status": "ok"}
