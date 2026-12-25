"""Rotas do guia da Nami (spec 092, US 8), sob ``/api/finances``.

Só traduz HTTP para as tools: o SQL fica em ``agents/nami/tools_guide.py``.

Usage:
    app.include_router(nami_guide.router, prefix="/api/finances", tags=["finances"])
"""

from fastapi import APIRouter, Depends

from agents.nami.tools_guide import get_guide, mark_tour_seen
from webapp.backend.deps import require_user
from webapp.backend.routers.finances import _check_result

router = APIRouter()


@router.get("/guide")
def guide_get(user: dict = Depends(require_user)) -> dict:
    """Dizer se o passeio já apareceu para o dono."""
    return _check_result(get_guide())


@router.post("/guide/tour-seen")
def guide_tour_seen(user: dict = Depends(require_user)) -> dict:
    """Marcar o passeio como visto: ele não aparece mais sozinho."""
    return _check_result(mark_tour_seen())
