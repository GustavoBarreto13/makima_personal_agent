"""Pergunta sobre um envio cuja resposta se perdeu (spec 102).

Endpoints:
    GET /api/idempotency/{key}  — gravou, está em andamento ou nunca chegou

Usage (registrado em main.py):
    app.include_router(idempotency_router.router, prefix="/api/idempotency", tags=["offline"])
"""

from fastapi import APIRouter, Depends, Path

from webapp.backend import idempotency
from webapp.backend.deps import require_user

router = APIRouter()


@router.get("/{key}")
def get_state(key: str = Path(max_length=100), user: dict = Depends(require_user)) -> dict:
    """Estado de um envio desta conta: `done` (com a resposta), `running` ou `unknown`"""
    return idempotency.look(key, user["email"])
