"""Rotas das metas da Nami: juntar, comprar e quitar dívida (spec 092, US 5).

Só traduz HTTP para as tools de ``agents.nami.tools_goals``: nenhuma conta e nenhum SQL moram aqui.

Usage:
    app.include_router(goals.router, prefix="/api/finances")
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from agents.nami import tools_goals as metas
from webapp.backend.deps import require_user
from webapp.backend.routers.finances import _check_result

router = APIRouter(prefix="/goals", dependencies=[Depends(require_user)])

# Teto igual ao da tool. `allow_inf_nan` barra "infinito", que quebraria a conta em centavos.
_Dinheiro = Field(default=0, ge=0, le=100_000_000, allow_inf_nan=False)
_Valor = Field(gt=0, le=100_000_000, allow_inf_nan=False)
_DATA = r"^\d{4}-\d{2}-\d{2}$"


class CriarMeta(BaseModel):
    """Dados de uma meta nova; na dívida e na viagem, nome e valor podem vir vazios."""

    name: str = Field(default="", max_length=80)
    valor: float = _Dinheiro
    tipo: Literal["juntar", "comprar", "divida"] = "juntar"
    data_alvo: Optional[str] = Field(default=None, pattern=_DATA)
    valor_semanal: float = _Dinheiro
    icon: str = Field(default="", max_length=40)
    parcelas: int = Field(default=0, ge=0, le=120)
    valor_parcela: float = _Dinheiro
    divida: str = Field(default="", max_length=100)
    trip_id: str = Field(default="", max_length=100)
    request_id: str = Field(default="", max_length=100)


class SimularMeta(BaseModel):
    """Dados de uma simulação; nada é gravado."""

    valor: float = _Dinheiro
    data_alvo: Optional[str] = Field(default=None, pattern=_DATA)
    valor_semanal: float = _Dinheiro
    goal: str = Field(default="", max_length=100)
    parcelas: int = Field(default=0, ge=0, le=120)
    valor_parcela: float = _Dinheiro
    divida: str = Field(default="", max_length=100)
    pagamentos: Optional[list[float]] = Field(default=None, min_length=2, max_length=2)


class EditarMeta(BaseModel):
    """Só os campos enviados mudam. ``data_alvo: null`` tira a data."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    valor: Optional[float] = Field(default=None, gt=0, le=100_000_000, allow_inf_nan=False)
    data_alvo: Optional[str] = Field(default=None, pattern=_DATA)
    valor_semanal: Optional[float] = Field(default=None, ge=0, le=100_000_000, allow_inf_nan=False)
    icon: Optional[str] = Field(default=None, max_length=40)
    parcelas: Optional[int] = Field(default=None, ge=0, le=120)
    valor_parcela: Optional[float] = Field(default=None, ge=0, le=100_000_000, allow_inf_nan=False)


class Separar(BaseModel):
    """Dinheiro que entrou na meta."""

    valor: float = _Valor
    data: Optional[str] = Field(default=None, pattern=_DATA)
    request_id: str = Field(default="", max_length=100)


class Tirar(BaseModel):
    """Dinheiro que saiu da meta; ``valor`` zero tira tudo."""

    valor: float = _Dinheiro
    encerrar: bool = False
    data: Optional[str] = Field(default=None, pattern=_DATA)
    request_id: str = Field(default="", max_length=100)


class Arquivar(BaseModel):
    """``arquivar: false`` traz a meta de volta."""

    arquivar: bool = True


class Desfazer(BaseModel):
    """Recibo devolvido pela ação."""

    undo_token: str = Field(min_length=1, max_length=100)


@router.get("")
def listar(response: Response, arquivadas: bool = False) -> dict:
    """Listar as metas com os dois livres e o que costuma sobrar"""
    response.headers["Cache-Control"] = "no-store"
    return _check_result(metas.list_goals(arquivadas))


@router.post("", status_code=201)
def criar(body: CriarMeta) -> dict:
    """Criar uma meta"""
    return _check_result(metas.create_goal(**{**body.model_dump(), "data_alvo": body.data_alvo or ""}))


# As rotas de nome fixo vêm antes de "/{goal_id}", senão "simulate" e "undo" seriam lidos como id.
@router.post("/simulate")
def simular(body: SimularMeta) -> dict:
    """Simular uma meta sem gravar"""
    return _check_result(metas.simulate_goal(**{**body.model_dump(), "data_alvo": body.data_alvo or ""}))


@router.post("/undo")
def desfazer(body: Desfazer) -> dict:
    """Desfazer qualquer ação de metas"""
    return _check_result(metas.undo_goal_action(body.undo_token))


@router.get("/{goal_id}")
def detalhar(goal_id: str) -> dict:
    """Mostrar uma meta com os últimos movimentos"""
    return _check_result(metas.get_goal(goal_id))


@router.patch("/{goal_id}")
def editar(goal_id: str, body: EditarMeta) -> dict:
    """Editar só os campos enviados"""
    campos = body.model_dump(exclude_unset=True)
    if "data_alvo" in campos:
        # Enviar null é diferente de não enviar: null tira a data.
        campos["data_alvo"] = campos["data_alvo"] or "sem_data"
    return _check_result(metas.update_goal(goal_id, **{k: v for k, v in campos.items() if v is not None}))


@router.post("/{goal_id}/entries", status_code=201)
def separar(goal_id: str, body: Separar) -> dict:
    """Registrar "Separei" """
    return _check_result(metas.add_to_goal(goal_id, body.valor, body.data or "", body.request_id))


@router.post("/{goal_id}/take", status_code=201)
def tirar(goal_id: str, body: Tirar) -> dict:
    """Tirar dinheiro da meta (usou ou precisou)"""
    return _check_result(metas.take_from_goal(goal_id, body.valor, body.encerrar, body.data or "", body.request_id))


@router.post("/{goal_id}/archive")
def arquivar(goal_id: str, body: Arquivar) -> dict:
    """Arquivar ou trazer de volta"""
    return _check_result(metas.archive_goal(goal_id, body.arquivar))


@router.post("/{goal_id}/celebrated")
def comemorada(goal_id: str) -> dict:
    """Marcar que a comemoração já apareceu"""
    return _check_result(metas.mark_goal_celebrated(goal_id))
