"""Rotas do modo sem internet (spec 102): o índice do que guardar e o pedido em lote.

As respostas são as mesmas das telas: cada endereço do lote passa pela própria rota da tela, com o login de quem pediu.
Assim uma tela nova, ou uma regra nova de privacidade, vale aqui sem ninguém lembrar de repetir.

Endpoints:
    GET  /api/offline/manifest  — endereços e versões por agente
    POST /api/offline/batch     — conteúdo de até 100 endereços da lista
    GET  /api/offline/index     — itens que a busca sem internet pode mostrar, já sem os privados

Usage (registrado em main.py):
    app.include_router(offline_router.router, prefix="/api/offline", tags=["offline"])
"""

import asyncio
import gzip
import json
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from webapp.backend import offline_catalog
from webapp.backend.deps import require_user

log = logging.getLogger("webapp.offline")
router = APIRouter()

# Quantas telas o servidor monta ao mesmo tempo num lote: a primeira cópia não pode deixar o site lento.
_PARALLEL = 3


class BatchBody(BaseModel):
    """Corpo de `POST /batch`

    Attributes:
        paths: Endereços do índice, no máximo 100.
    """

    paths: list[str] = Field(min_length=1, max_length=100)


def _packed(request: Request, body: dict) -> Response:
    """Responder comprimido quando o app aceita: as notas passam de 40 MB em texto"""
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    headers = {"Cache-Control": "no-store"}
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(gzip.compress(raw, 5), media_type="application/json", headers={**headers, "Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
    return Response(raw, media_type="application/json", headers=headers)


@router.get("/manifest")
async def get_manifest(request: Request, agent: str | None = None, user: dict = Depends(require_user)) -> Response:
    """Índice do que pode ser guardado, com a versão de cada endereço (`agent` = um agente só)"""
    if agent and agent not in offline_catalog.CATALOG:
        raise HTTPException(status_code=400, detail="Agente desconhecido.")
    return _packed(request, await run_in_threadpool(offline_catalog.manifest, {agent} if agent else None))


@router.post("/batch")
async def post_batch(body: BatchBody, request: Request, user: dict = Depends(require_user)) -> Response:
    """Conteúdo de vários endereços de uma vez

    Returns:
        `{"entries": [{"path", "data"}], "gone": [endereço]}`. O que falhou agora não vem em lugar nenhum, e o app tenta na próxima.

    Raises:
        HTTPException: 400 se algum endereço não fizer parte da lista. O endereço não vai para o registro do servidor.
    """
    if not all([await run_in_threadpool(offline_catalog.allowed, p) for p in body.paths]):
        raise HTTPException(status_code=400, detail="Endereço fora da lista do modo sem internet.")
    # O mesmo login do pedido, por cabeçalho (app) ou cookie (site).
    login = {k: request.headers[k] for k in ("authorization", "cookie") if k in request.headers}
    slots = asyncio.Semaphore(_PARALLEL)
    entries, gone = [], []

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app, raise_app_exceptions=False), base_url="http://offline", headers=login) as inside:
        async def read(path: str) -> None:
            async with slots:
                answer = await inside.get(path)
            if answer.status_code == 200:
                entries.append({"path": path, "data": answer.json()})
            elif answer.status_code == 404:
                gone.append(path)
            else:
                log.warning("Lote sem internet: uma tela respondeu %s", answer.status_code)

        await asyncio.gather(*(read(p) for p in body.paths))
    return _packed(request, {"entries": entries, "gone": gone})


@router.get("/index")
def get_index(request: Request, hide: str = "", user: dict = Depends(require_user)) -> Response:
    """Itens que a busca sem internet pode mostrar, com as mesmas exclusões da busca de hoje (sem diário, saúde e pasta Privado)"""
    from webapp.backend.hub_search import offline_index  # noqa: PLC0415

    return _packed(request, {"items": offline_index({a for a in hide.split(",") if a})})
