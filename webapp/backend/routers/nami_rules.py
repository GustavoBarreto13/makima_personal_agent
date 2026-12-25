"""Rotas de "Minhas regras" da Nami (spec 092, US 12 e 13), sob ``/api/finances``.

Só traduz HTTP para as tools: a regra de negócio e o SQL ficam em ``agents/nami``.

Usage:
    app.include_router(nami_rules.router, prefix="/api/finances", tags=["finances"])
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from agents.nami.tools_instructions import list_instructions, remove_instruction, save_instruction, undo_instruction
from agents.nami.tools_tips import answer_tip_suggestion, list_tips, pause_tips, remove_tip
from webapp.backend.deps import require_user
from webapp.backend.routers.finances import _check_result

router = APIRouter()


class RuleBody(BaseModel):
    """Regra ou instrução nova, ou a correção de uma que existe (``id``)."""

    tipo: Literal["folga", "gasto_dia_a_dia", "ritmo", "ordem", "gasto_protegido", "conversa"]
    texto: str = Field(default="", max_length=200)
    valor: Optional[float] = Field(default=None, ge=0, le=100_000_000, allow_inf_nan=False)
    id: str = Field(default="", max_length=80)


class PauseBody(BaseModel):
    """Pausar ou retomar a leitura semanal da base."""

    pausar: bool


class AnswerBody(BaseModel):
    """Resposta à sugestão da semana: aplicar ou "Agora não"."""

    aplicar: bool


class UndoBody(BaseModel):
    """Token devolvido pela ação que se quer desfazer."""

    undo_token: str = Field(min_length=1, max_length=80)


@router.get("/rules")
def rules_list(user: dict = Depends(require_user)) -> dict:
    """Listar regras, gastos protegidos, instruções de conversa e as últimas mudanças."""
    return _check_result(list_instructions())


@router.post("/rules")
def rules_save(body: RuleBody, user: dict = Depends(require_user)) -> dict:
    """Criar ou mudar uma regra (com Desfazer)."""
    return _check_result(save_instruction(body.tipo, body.texto, body.valor, body.id))


# Antes de "/rules/{id}": "undo" não pode ser lido como o nome de uma regra.
@router.post("/rules/undo")
def rules_undo(body: UndoBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer uma mudança em "Minhas regras"."""
    return _check_result(undo_instruction(body.undo_token))


@router.delete("/rules/{instruction_id}")
def rules_remove(instruction_id: str, user: dict = Depends(require_user)) -> dict:
    """Tirar uma instrução, ou voltar uma regra ao padrão (com Desfazer)."""
    return _check_result(remove_instruction(instruction_id))


# ─── Dicas da base e sugestão da semana. O Desfazer é o mesmo de cima ("/rules/undo") ───

@router.get("/tips")
def tips_list(user: dict = Depends(require_user)) -> dict:
    """Listar as dicas, se a leitura está pausada e a sugestão desta semana."""
    return _check_result(list_tips())


@router.post("/tips/pause")
def tips_pause(body: PauseBody, user: dict = Depends(require_user)) -> dict:
    """Pausar ou retomar a leitura semanal."""
    return _check_result(pause_tips(body.pausar))


@router.post("/tips/suggestion/{suggestion_id}")
def tips_answer(suggestion_id: str, body: AnswerBody, user: dict = Depends(require_user)) -> dict:
    """Aplicar ou dispensar a sugestão da semana."""
    return _check_result(answer_tip_suggestion(suggestion_id, body.aplicar))


@router.delete("/tips/{tip_id}")
def tips_remove(tip_id: str, user: dict = Depends(require_user)) -> dict:
    """Tirar uma dica; ela não volta."""
    return _check_result(remove_tip(tip_id))
