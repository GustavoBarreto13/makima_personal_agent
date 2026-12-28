"""Router dos aparelhos do app Android: sessões ativas e tokens de push.

Rotas (todas exigem login via `require_user`):
    GET    /api/devices            — aparelhos logados (tela "aparelhos conectados")
    POST   /api/devices/{id}/unlock — deixar OUTRO aparelho da conta criar um código novo da Makima (10 min, spec 100)
    POST   /api/devices/me/unlock/use — este aparelho usa essa permissão, uma vez
    DELETE /api/devices/{id}       — desconectar um aparelho (revoga o acesso dele)
    POST   /api/devices/push       — registrar o token FCM deste aparelho (notificações push)
    DELETE /api/devices/push/{id}  — remover o registro de push (ex.: ao sair do app)
    GET    /api/devices/handoff    — telas enviadas para este aparelho e as que ele enviou
    POST   /api/devices/handoff    — enviar a tela atual, ou um item da caixa de entrada, para outro aparelho
    POST   /api/devices/handoff/{id}/{answer} — aceitar, guardar, recusar, desfazer a recusa ou cancelar o envio
    GET/PUT /api/devices/resume    — onde a pessoa parou numa nota ou conversa, em outro aparelho (spec 103)
    PATCH  /api/devices/{id}       — nome e o que o aparelho aceita receber
    PUT    /api/devices/only-active — avisar só no aparelho em uso
    POST   /api/devices/active     — este aparelho está em uso (só conta com a opção ligada)

Usage:
    app.include_router(devices_router.router, prefix="/api/devices", tags=["devices"])
"""

from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from webapp.backend import handoff, mobile_auth, push_store, resume
from webapp.backend import inbox_store
from webapp.backend.capture_store import CaptureError
from webapp.backend.deps import require_user

router = APIRouter()


@router.get("")
def list_connected_devices(user: dict = Depends(require_user)) -> dict:
    """Listar os aparelhos do usuário que ainda estão conectados.

    Returns:
        `{"devices": [{id, name, platform, created_at, last_used_at, accepts_items, accepts_push, current}], "only_active"}`; `current` marca o
        aparelho que fez esta requisição (app Android ou Makima Desktop).
    """
    devices = mobile_auth.list_devices(user["email"])
    atual = user.get("did")  # só existe quando a requisição veio do app
    return {"devices": [{**d, "current": d["id"] == atual} for d in devices], "only_active": handoff.only_active(user["email"])}


class HandoffBody(BaseModel):
    """Corpo de `POST /api/devices/handoff`.

    Attributes:
        to_device: Aparelho que vai receber.
        path: Caminho da tela dentro da Makima.
        title: Nome da tela, mostrado na pergunta.
        inbox_id: Item da caixa de entrada, no lugar da tela.
    """

    to_device: str
    path: str = Field(default="", max_length=500)
    inbox_id: str | None = Field(default=None, max_length=100)
    title: str = Field(default="", max_length=120)


@router.get("/handoff")
def list_handoffs(user: dict = Depends(require_user)) -> dict:
    """Listar o que espera resposta neste aparelho e o que ele enviou nas últimas 24 horas.

    Returns:
        `{"incoming": [{id, from_name, path, title, kind, inbox_id, private, gone}], "sent": [{id, to_name, title, kind, status}],
        "only_active"}`. No navegador
        comum, que não é um aparelho, as duas listas vêm vazias.
    """
    return {**handoff.pending_and_sent(user.get("did")), "only_active": handoff.only_active(user["email"])}


@router.post("/handoff", status_code=201)
def send_handoff(body: HandoffBody, tasks: BackgroundTasks, user: dict = Depends(require_user)) -> dict:
    """Enviar uma tela, ou um item da caixa de entrada, para outro aparelho da mesma conta.

    Raises:
        HTTPException: 422 se o caminho não é uma tela da Makima; 404 se o destino não está conectado ou o item não existe;
            409 se o destino não recebe conteúdo.
    """
    if not body.inbox_id and not handoff.is_screen(body.path):
        raise HTTPException(status_code=422, detail="Esta tela não pode ser enviada.")
    devices = {d["id"]: d for d in mobile_auth.list_devices(user["email"])}
    here = user.get("did")
    target = devices.get(body.to_device)
    if target is None or body.to_device == here:
        raise HTTPException(status_code=404, detail="Este aparelho não está mais conectado.")
    sender = devices[here]["name"] if here in devices else "navegador"
    path, title = body.path, body.title
    if body.inbox_id:
        if not target["accepts_items"]:
            raise HTTPException(status_code=409, detail="Este aparelho não recebe conteúdo. Dá para mudar em Preferências, Aparelhos.")
        try:
            item = inbox_store.detail(user["email"], body.inbox_id)
        except CaptureError as exc:
            raise HTTPException(status_code=404, detail="Este item não está mais nos Guardados.") from exc
        # O endereço serve a um programa antigo, que só sabe abrir telas. Título de saúde não é copiado.
        path, title = "/", "" if item["private"] else item["title"][:120]
    sent = handoff.create(user["email"], here, sender, body.to_device, path, title, body.inbox_id)
    if target["platform"] == "android":
        # Depois da resposta: o Google pode demorar, e o envio já está guardado.
        tasks.add_task(handoff.warn_phone, body.to_device)
    return {"status": "ok", "id": sent}


@router.post("/handoff/{handoff_id}/{answer}")
def answer_handoff(
    handoff_id: str,
    answer: Literal["accept", "save", "unsave", "refuse", "reopen", "cancel"],
    user: dict = Depends(require_user),
) -> dict:
    """Responder a um envio. `reopen` desfaz a recusa; `cancel` é de quem enviou.

    Raises:
        HTTPException: 409 se o envio já foi respondido, venceu ou não é deste aparelho.
    """
    if not handoff.answer(handoff_id, answer, user["email"], user.get("did")):
        raise HTTPException(status_code=409, detail="Este envio já foi respondido ou venceu.")
    return {"status": "ok"}


class NotePosition(BaseModel):
    """Lugar numa nota: a letra do topo da tela e um trecho curto, para a pessoa reconhecer."""

    pos: int = Field(ge=0)
    snippet: str = Field(default="", max_length=80)


class PdfPosition(BaseModel):
    """Lugar num PDF: a página e quanto dela já passou (0 a 1)."""

    page: int = Field(ge=1)
    offset: float = Field(default=0, ge=0, le=1)


class ChatPosition(BaseModel):
    """Lugar numa conversa: a mensagem do topo da tela."""

    message_id: int = Field(ge=1)
    # Já estava no fim: o outro aparelho não tem o que oferecer.
    end: bool = False


_POSITIONS = {"note": NotePosition, "pdf": PdfPosition, "chat": ChatPosition}


class ResumeBody(BaseModel):
    """Corpo de `PUT /api/devices/resume`. A posição depende do tipo do item."""

    kind: Literal["note", "pdf", "chat"]
    ref: str = Field(min_length=1, max_length=100)
    position: NotePosition | PdfPosition | ChatPosition

    @model_validator(mode="after")
    def _same_kind(self) -> "ResumeBody":
        """Recusar a posição de um tipo no lugar de outro"""
        if not isinstance(self.position, _POSITIONS[self.kind]):
            raise ValueError("Posição de outro tipo de item.")
        return self


@router.get("/resume")
def get_resume(kind: Literal["note", "pdf", "chat"], ref: str, user: dict = Depends(require_user)) -> dict | None:
    """Onde a pessoa parou em outro aparelho: `{position, device_name, updated_at}`, ou `null` se não há o que oferecer."""
    return resume.find(user["email"], user.get("did"), kind, ref)


@router.put("/resume", status_code=204)
def put_resume(body: ResumeBody, user: dict = Depends(require_user)) -> None:
    """Guardar onde a pessoa parou. Item do diário ou de saúde responde igual, sem gravar."""
    resume.save(user["email"], user.get("did"), body.kind, body.ref, body.position.model_dump())


class OnlyActiveBody(BaseModel):
    """Corpo de `PUT /api/devices/only-active`."""

    on: bool


@router.put("/only-active")
def put_only_active(body: OnlyActiveBody, user: dict = Depends(require_user)) -> dict:
    """Avisar só no aparelho em uso. Vale para a conta toda; lembrete com hora marcada sempre vai ao celular."""
    handoff.set_only_active(user["email"], body.on)
    return {"only_active": body.on}


@router.post("/active", status_code=204)
def mark_active(user: dict = Depends(require_user)) -> None:
    """Dizer que este aparelho está em uso. Sem a opção ligada, nada é gravado."""
    handoff.mark_active(user["email"], user.get("did"))


class EditDeviceBody(BaseModel):
    """Corpo de `PATCH /api/devices/{id}`: só o que veio muda."""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    accepts_items: bool | None = None
    accepts_push: bool | None = None


@router.patch("/{device_id}")
def edit_device(device_id: str, body: EditDeviceBody, user: dict = Depends(require_user)) -> dict:
    """Mudar o nome ou o que o aparelho aceita, devolvendo `previous` para o Desfazer.

    Raises:
        HTTPException: 404 se o aparelho não é deste usuário.
    """
    changes = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump(exclude_none=True).items()}
    if changes.get("name") == "":
        raise HTTPException(status_code=422, detail="O nome não pode ficar vazio.")
    previous = handoff.edit_device(user["email"], device_id, changes)
    if previous is None:
        raise HTTPException(status_code=404, detail="Aparelho não encontrado.")
    return {**changes, "previous": previous}


@router.post("/me/unlock/use")
def use_unlock(user: dict = Depends(require_user)) -> dict:
    """Usar a permissão de criar outro código neste aparelho. Serve uma vez; o código em si nunca passa por aqui.

    Raises:
        HTTPException: 404 se ninguém liberou, se passaram 10 minutos ou se a permissão já foi usada.
    """
    if not user.get("did") or not mobile_auth.use_unlock(user["did"]):
        raise HTTPException(status_code=404, detail="Este celular ainda não foi liberado.")
    return {"status": "ok"}


@router.post("/{device_id}/unlock")
def allow_unlock(device_id: str, user: dict = Depends(require_user)) -> dict:
    """Deixar outro aparelho desta conta criar um código novo da Makima, por 10 minutos.

    Raises:
        HTTPException: 403 se é o próprio aparelho (quem está trancado não pode se liberar); 404 se ele não é desta conta.
    """
    if device_id == user.get("did"):
        raise HTTPException(status_code=403, detail="Libere por outro aparelho.")
    if device_id not in {d["id"] for d in mobile_auth.list_devices(user["email"]) if d["platform"] == "android"}:
        raise HTTPException(status_code=404, detail="Aparelho não encontrado.")
    mobile_auth.allow_unlock(device_id)
    return {"status": "ok", "minutes": mobile_auth.UNLOCK_MINUTES}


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
