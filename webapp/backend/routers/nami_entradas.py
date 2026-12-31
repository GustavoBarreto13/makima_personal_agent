"""Rotas das entradas da Nami: boletos do e-mail, conta que chegou e importação de arquivo (spec 092, US 2, 9 e 11).

Mesmo prefixo das outras rotas da Nami (`/api/finances`). Toda a regra e todo o SQL ficam nas tools.

    GET   /entradas                     boletos esperando e contas com o valor deste mês
    POST  /entradas/undo                desfaz valor de conta, importação ou "ignorar as antigas"
    GET   /boletos                      boletos aceitos, para abrir o PDF
    PATCH /boletos/{id}                 completa ou corrige um boleto
    POST  /boletos/{id}/accept|ignore   "Criar lembrete" e "Ignorar"
    POST  /boletos/undo                 desfaz um dos dois
    GET   /boletos/{id}/pdf             o PDF guardado na Makima
    POST  /importar                     prévia (gravar=false) ou importação (CSV, OFX, Excel, PDF ou imagem)
    POST  /inbox/ignore-old             ignora as pendências de antes de uma data

Usage:
    app.include_router(nami_entradas.router, prefix="/api/finances", tags=["finances"])
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from agents.nami.extrato import MAX_BYTES
from agents.nami.tools_boletos import accept_boleto, edit_boleto, get_boleto_pdf, ignore_boleto, list_boletos, undo_boleto
from agents.nami.tools_entradas import desfazer_entrada, list_contas_atualizadas
from agents.nami.tools_importar import ignore_old_inbox, importar
from webapp.backend.deps import require_user
from webapp.backend.routers.finances import _check_result

router = APIRouter()


class _Corpo(BaseModel):
    """Base dos corpos: campo desconhecido é erro, para um nome digitado errado não passar calado"""

    model_config = ConfigDict(extra="forbid")


class BoletoPatch(_Corpo):
    """Campos que o dono pode completar num boleto; só o que vier muda"""

    cobrador: Optional[str] = Field(default=None, max_length=80)
    valor: Optional[float] = Field(default=None, gt=0, le=1_000_000, allow_inf_nan=False)
    vencimento: Optional[date] = None
    saude: Optional[Literal["sim", "nao", "duvida"]] = None


class UndoBody(_Corpo):
    """Recibo devolvido pela ação, sem mudar"""

    undo_token: str = Field(min_length=1, max_length=100)


class IgnoreOldBody(_Corpo):
    """Ignorar as pendências de antes deste dia"""

    antes_de: date


@router.get("/entradas")
def entradas_endpoint(limit: int = Query(default=3, ge=1, le=50), user: dict = Depends(require_user)) -> dict:
    """Boletos esperando e contas que ganharam o valor deste mês"""
    boletos = _check_result(list_boletos(limit=limit))
    contas = _check_result(list_contas_atualizadas())
    return {"status": "ok", "boletos": boletos["items"], "boletos_total": boletos["total"], "drive_ligado": boletos["drive_ligado"],
            "contas": contas["items"]}


@router.post("/entradas/undo")
def entradas_undo_endpoint(body: UndoBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer valor de conta, importação ou "ignorar as antigas"; repetir não muda nada"""
    return _check_result(desfazer_entrada(body.undo_token))


@router.post("/boletos/undo")
def boleto_undo_endpoint(body: UndoBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer "Criar lembrete" ou "Ignorar"; repetir não muda nada"""
    return _check_result(undo_boleto(body.undo_token))


@router.get("/boletos")
def boletos_endpoint(status: Literal["pending", "accepted", "ignored"] = "accepted", limit: int = Query(default=3, ge=1, le=50),
                     user: dict = Depends(require_user)) -> dict:
    """Boletos por situação; a tela usa os aceitos para abrir o PDF na hora de pagar"""
    return _check_result(list_boletos(status, limit))


@router.patch("/boletos/{boleto_id}")
def boleto_patch_endpoint(boleto_id: str, body: BoletoPatch, user: dict = Depends(require_user)) -> dict:
    """Completar ou corrigir um boleto antes de aceitar"""
    enviados = body.model_dump(exclude_unset=True)
    campos = {c: v for c, v in enviados.items() if v is not None}
    # Vazio de propósito (null) limpa o campo: é assim que o Desfazer devolve o que estava em branco.
    if limpar := [c for c, v in enviados.items() if v is None and c != "saude"]:
        campos["limpar"] = limpar
    if "vencimento" in campos:
        campos["vencimento"] = campos["vencimento"].isoformat()
    return _check_result(edit_boleto(boleto_id, **campos))


@router.post("/boletos/{boleto_id}/accept")
def boleto_accept_endpoint(boleto_id: str, user: dict = Depends(require_user)) -> dict:
    """ "Criar lembrete": guarda o PDF e lembra; se é conta fixa, só atualiza o valor do mês"""
    return _check_result(accept_boleto(boleto_id))


@router.post("/boletos/{boleto_id}/ignore")
def boleto_ignore_endpoint(boleto_id: str, user: dict = Depends(require_user)) -> dict:
    """Tirar o boleto da caixa"""
    return _check_result(ignore_boleto(boleto_id))


@router.get("/boletos/{boleto_id}/pdf")
def boleto_pdf_endpoint(boleto_id: str, user: dict = Depends(require_user)) -> Response:
    """Baixar o PDF guardado na Makima"""
    r = _check_result(get_boleto_pdf(boleto_id))
    # O arquivo veio de fora: sempre baixa (nunca abre dentro da Makima) e não fica em cache.
    return Response(r["pdf"], media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(r['nome'])}", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/importar")
def importar_endpoint(arquivo: UploadFile = File(...), account_id: str = Form(default="", max_length=100), card_id: str = Form(default="", max_length=100),
                      gravar: bool = Form(default=False), user: dict = Depends(require_user)) -> dict:
    """Prévia ou importação de uma fatura ou extrato (CSV, OFX, Excel, PDF ou imagem)"""
    # Lê só até o limite: um arquivo gigante não enche a memória.
    conteudo = arquivo.file.read(MAX_BYTES + 1)
    if len(conteudo) > MAX_BYTES:
        raise HTTPException(413, "O arquivo passa de 5 MB. Exporte um período menor.")
    return _check_result(importar(conteudo, arquivo.filename or "arquivo", account_id=account_id, card_id=card_id, gravar=gravar))


@router.post("/inbox/ignore-old")
def ignore_old_endpoint(body: IgnoreOldBody, user: dict = Depends(require_user)) -> dict:
    """Ignorar de uma vez as pendências antigas"""
    return _check_result(ignore_old_inbox(body.antes_de.isoformat()))
