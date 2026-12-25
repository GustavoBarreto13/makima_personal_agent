"""Rotas do ritual da semana da Nami (spec 092, US 7), sob `/api/finances`.

Rotas:
    GET   /review         — dia e hora do aviso semanal
    PATCH /review         — muda (o `undo_token` vai para `POST /setup/undo`, que já desfaz as preferências da Nami)
    GET   /payments/{id}  — um lançamento pelo id, para abrir a correção a partir do aviso "Pagou a luz?"

Usage:
    app.include_router(nami_ritual_router.router, prefix="/api/finances", tags=["finances"])
"""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agents.nami.tools_ritual import get_payment, get_weekly_review, set_weekly_review
from webapp.backend.deps import require_user
from webapp.backend.routers.finances import _check_result

router = APIRouter()


class ReviewBody(BaseModel):
    """Mudança na preferência do aviso semanal; campo ausente fica como está.

    Attributes:
        on: Ligado ou desligado.
        dow: Dia da semana, 0 = segunda … 6 = domingo.
        time: Hora ``HH:MM`` em São Paulo.
    """

    on: bool | None = None
    dow: int | None = Field(default=None, ge=0, le=6)
    time: str | None = Field(default=None, pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")


@router.get("/review")
def review_get_endpoint(user: dict = Depends(require_user)) -> dict:
    """Ler o dia e a hora do aviso semanal."""
    return _check_result(get_weekly_review())


@router.patch("/review")
def review_patch_endpoint(body: ReviewBody, user: dict = Depends(require_user)) -> dict:
    """Mudar o aviso semanal; devolve `undo_token`."""
    return _check_result(set_weekly_review(**body.model_dump()))


@router.get("/payments/{transaction_id}")
def payment_get_endpoint(transaction_id: str, user: dict = Depends(require_user)) -> dict:
    """Ler um lançamento pelo id (404 se ele não existe mais)."""
    return _check_result(get_payment(transaction_id.replace("\x00", "")))
