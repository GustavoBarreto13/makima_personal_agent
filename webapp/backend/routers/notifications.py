"""Router da Central de Avisos (spec 078): tudo que os agentes enviam, para ler, arquivar e configurar.

Rotas (todas exigem login via `require_user`):
    GET   /api/notifications                       — lista paginada (view, read, agent, kind, cursor)
    GET   /api/notifications/unread-count          — contador do sino (notificações) + newsletters não lidas
    POST  /api/notifications/desktop               — avisos novos para o Makima Desktop, uma vez por computador
    GET   /api/notifications/device-prefs          — o que este aparelho mostra e até quando está em silêncio
    PUT   /api/notifications/device-prefs          — liga ou desliga tipos e o silêncio, só neste aparelho
    GET   /api/notifications/prefs                 — tipos de aviso + canais extras de cada um
    PUT   /api/notifications/prefs/{kind}          — troca os canais extras de um tipo
    GET   /api/notifications/newsletters           — remetentes de newsletter
    POST  /api/notifications/newsletters/{id}/hide|unhide|unsubscribe
    POST  /api/notifications/bulk                  — ler/não ler/arquivar em lote (devolve os ids afetados)
    GET   /api/notifications/{id}                  — um aviso inteiro (com o corpo)
    PATCH /api/notifications/{id}                  — marcar lida/não lida, arquivar/desarquivar

Usage:
    app.include_router(notifications_router.router, prefix="/api/notifications", tags=["notifications"])
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from notifications import desktop, newsletter, prefs, store
from notifications.kinds import VALID_CHANNELS
from webapp.backend.deps import require_user

# Todas as rotas daqui exigem login (Depends(require_user)); o prefixo /api/notifications é posto no main.py.
router = APIRouter()


class StateBody(BaseModel):
    """Corpo de `PATCH /{id}`: só os campos enviados mudam."""

    read: bool | None = None
    archived: bool | None = None


class BulkBody(BaseModel):
    """Corpo de `POST /bulk`.

    Attributes:
        action: o que fazer.
        ids: avisos explícitos (têm prioridade).
        view: sem `ids`, vale para esta visão (ex.: "marcar todas como lidas" em Notificações).
        agent: restringe a um agente.
    """

    action: Literal["read", "unread", "archive", "unarchive", "archive_read"]
    ids: list[int] | None = Field(default=None, max_length=500)
    view: Literal["notifications", "newsletters", "archived", "unread", "all"] | None = None
    agent: str | None = None


class PrefsBody(BaseModel):
    """Corpo de `PUT /prefs/{kind}`: canais extras (a central está sempre ligada)."""

    channels: list[str]


@router.get("")
def list_notifications(
    view: Literal["notifications", "newsletters", "archived", "unread", "all"] = "notifications",
    agent: str | None = None,
    kind: str | None = None,
    read: bool | None = None,
    subject: str | None = Query(None, max_length=200),
    state: Literal["open", "decision", "archived"] | None = None,
    group: Literal["subject"] | None = None,
    limit: int = Query(40, ge=1, le=100),
    cursor: int | None = None,
    user: dict = Depends(require_user),
) -> dict:
    """Lista os avisos (sem o corpo), do mais novo para o mais antigo. Com `group=subject`, um por assunto, com `more`."""
    # Só repassa os filtros: a regra de cada visão (lidas, arquivadas, newsletters) vive em notifications/store.py.
    return store.list_(view, agent=agent, kind=kind, read=read, subject=subject, state=state, group=group == "subject", limit=limit, cursor=cursor)


@router.post("/desktop")
def claim_for_desktop(user: dict = Depends(require_user)) -> dict:
    """Entrega ao Makima Desktop os avisos que este computador ainda não mostrou (spec 093)."""
    # `did` identifica o aparelho; só o programa instalado tem. Sem ele não há como evitar repetição.
    if not user.get("did"):
        raise HTTPException(status_code=400, detail="Só o programa instalado recebe estes avisos.")
    return {"items": desktop.claim(user["did"])}


@router.get("/unread-count")
def unread_count(user: dict = Depends(require_user)) -> dict:
    """Contador do sino. Nunca derruba a página: sem banco, devolve zero."""
    # Sem banco o sino mostra zero em vez de dar erro, porque ele é chamado em TODAS as páginas.
    try:
        return store.unread_count()
    except Exception:  # noqa: BLE001 — o sino aparece em todas as páginas
        return {"total": 0, "by_agent": {}, "newsletters": 0}


class DevicePrefsBody(BaseModel):
    """Corpo de `PUT /device-prefs`: só o que veio muda.

    Attributes:
        kinds: Tipos a ligar ou desligar neste aparelho. `quiet_all` diz se o silêncio cala também os lembretes com hora.
        quiet_minutes: Silêncio a partir de agora, em minutos; 0 acaba com ele.
    """

    kinds: dict[str, bool] = Field(default_factory=dict, max_length=60)
    quiet_minutes: int | None = Field(default=None, ge=0, le=24 * 60)


def _this_device(user: dict) -> str:
    """Achar o aparelho da sessão; o navegador comum não é um"""
    if not user.get("did"):
        raise HTTPException(status_code=400, detail="Isto vale só no app do celular ou no programa do computador.")
    return user["did"]


@router.get("/device-prefs")
def get_device_prefs(user: dict = Depends(require_user)) -> dict:
    """O que este aparelho mostra."""
    return prefs.device_prefs(_this_device(user))


@router.put("/device-prefs")
def put_device_prefs(body: DevicePrefsBody, user: dict = Depends(require_user)) -> dict:
    """Muda o que este aparelho mostra. Os outros aparelhos e canais continuam como estão."""
    try:
        return prefs.set_device_prefs(_this_device(user), body.kinds, body.quiet_minutes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/prefs")
def get_prefs(user: dict = Depends(require_user)) -> dict:
    """Tipos de aviso e os canais extras de cada um (tela de Canais)."""
    return {"kinds": prefs.list_prefs(), "channels": list(VALID_CHANNELS)}


@router.put("/prefs/{kind}")
def put_prefs(kind: str, body: PrefsBody, user: dict = Depends(require_user)) -> dict:
    """Troca os canais extras de um tipo de aviso."""
    try:
        return {"kind": kind, "channels": prefs.set_channels(kind, body.channels)}
    except ValueError as exc:
        # Canal inválido é erro do cliente (400), não do servidor.
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/newsletters")
def list_newsletters(user: dict = Depends(require_user)) -> dict:
    """Remetentes de newsletter com estado (ativa / oculta / descadastrada)."""
    return {"senders": newsletter.list_senders()}


@router.post("/newsletters/{sender_id}/hide")
def hide_newsletter(sender_id: int, user: dict = Depends(require_user)) -> dict:
    """Para de mostrar as edições deste remetente na central (só na Makima)."""
    if not newsletter.set_hidden(sender_id, True):
        raise HTTPException(status_code=404, detail="Remetente não encontrado.")
    return {"status": "ok"}


@router.post("/newsletters/{sender_id}/unhide")
def unhide_newsletter(sender_id: int, user: dict = Depends(require_user)) -> dict:
    """Volta a mostrar este remetente."""
    if not newsletter.set_hidden(sender_id, False):
        raise HTTPException(status_code=404, detail="Remetente não encontrado.")
    return {"status": "ok"}


@router.post("/newsletters/{sender_id}/unsubscribe")
def unsubscribe_newsletter(sender_id: int, user: dict = Depends(require_user)) -> dict:
    """Descadastra (one-click quando o remetente permite; senão devolve o link para abrir) e oculta."""
    resultado = newsletter.unsubscribe(sender_id)
    # `missing` = remetente inexistente; os outros desfechos (one-click feito / link a abrir) voltam como estão.
    if resultado["action"] == "missing":
        raise HTTPException(status_code=404, detail=resultado["message"])
    return resultado


@router.post("/bulk")
def bulk_update(body: BulkBody, user: dict = Depends(require_user)) -> dict:
    """Ação em lote; devolve os ids que mudaram (o app usa para o Desfazer)."""
    # Devolve os ids de fato alterados para o app montar o "Desfazer" só sobre eles.
    ids = store.bulk(body.action, ids=body.ids, view=body.view, agent=body.agent)
    return {"ids": ids, "count": len(ids)}


@router.get("/{notification_id}")
def get_notification(notification_id: int, user: dict = Depends(require_user)) -> dict:
    """Um aviso inteiro, com o corpo já sanitizado."""
    item = store.get(notification_id)
    if not item:
        raise HTTPException(status_code=404, detail="Aviso não encontrado.")
    return item


@router.patch("/{notification_id}")
def update_notification(
    notification_id: int, body: StateBody, user: dict = Depends(require_user)
) -> dict:
    """Marca como lida/não lida e/ou arquiva/desarquiva."""
    item = store.set_state(notification_id, read=body.read, archived=body.archived)
    if not item:
        raise HTTPException(status_code=404, detail="Aviso não encontrado.")
    return item
