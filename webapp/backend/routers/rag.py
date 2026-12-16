"""Porta REST do RAG local (spec 085): busca na biblioteca de conhecimento para clientes externos e saúde do índice.

Rotas (prefixo ``/api/rag``):
    POST /search   — Bearer ``RAG_API_TOKENS``; devolve os trechos da biblioteca (mesmo recorte do ``/mcp/rag/``)
    GET  /healthz  — pública, só ``ok``/``degradado`` (o Uptime Kuma monitora; nenhum conteúdo, nenhum número)

Segurança (falha FECHADA): sem ``RAG_API_TOKENS`` configurado a busca responde 404 (finge que não existe); comparação
em tempo constante; corpo limitado; taxa limitada por token (60 buscas/minuto). A busca só enxerga os corpora de
``RAG_EXTERNAL_CORPORA`` (padrão: biblioteca) — a mesma regra do ``/mcp/rag/``.
"""

from __future__ import annotations

import hmac
import logging
import os
import time
from collections import defaultdict, deque

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from agents.kurisu.rag_local import embeddings, external_tools

logger = logging.getLogger("rag_api")
router = APIRouter()

# Teto de buscas por token por minuto: protege o embedding/banco de um cliente em loop.
_LIMITE_POR_MINUTO = 60
# Janela deslizante em memória: token -> instantes (monotônicos) das últimas buscas. Zera no restart, o que é aceitável aqui.
_acessos: dict[str, deque[float]] = defaultdict(deque)


class BuscaBody(BaseModel):
    """Corpo de ``POST /api/rag/search``."""

    query: str = Field(..., min_length=2, max_length=1000)
    tema: str | None = Field(None, max_length=80)
    tag: str | None = Field(None, max_length=80)
    top_k: int = Field(5, ge=1, le=20)


def _tokens() -> list[str]:
    """Ler ``RAG_API_TOKENS`` (separados por vírgula) a cada chamada — vazio = rota desligada."""
    return [t.strip() for t in os.environ.get("RAG_API_TOKENS", "").split(",") if t.strip()]


def _autenticar(request: Request) -> str:
    """Validar o Bearer e a taxa. Devolve o token aceito (usado só como chave da taxa).

    Raises:
        HTTPException: 404 sem tokens configurados; 401 token ausente/errado; 429 excedeu o limite.
    """
    tokens = _tokens()
    # Falha FECHADA: sem token configurado a rota finge não existir (404), em vez de ficar aberta.
    if not tokens:
        raise HTTPException(status_code=404, detail="Not Found")
    cabecalho = request.headers.get("authorization", "")
    # Aceita só o formato `Bearer <token>`; qualquer outra coisa vira vazio e cai no 401.
    enviado = cabecalho[7:].strip() if cabecalho.lower().startswith("bearer ") else ""
    # compare_digest compara em tempo constante: não vaza, pelo tempo de resposta, quantos caracteres batem.
    aceito = next((t for t in tokens if enviado and hmac.compare_digest(enviado, t)), None)
    if aceito is None:
        logger.warning("rag_api: 401 (path=%s)", request.url.path)
        raise HTTPException(status_code=401, detail="Não autorizado")
    # monotonic não pula quando o relógio do servidor é ajustado, ao contrário de time.time().
    agora = time.monotonic()
    janela = _acessos[aceito]
    # Descarta acessos com mais de 60s: sobram só os do último minuto.
    while janela and agora - janela[0] > 60:
        janela.popleft()
    if len(janela) >= _LIMITE_POR_MINUTO:
        raise HTTPException(status_code=429, detail="Muitas buscas — tente em instantes")
    janela.append(agora)
    return aceito


@router.post("/search")
def buscar(body: BuscaBody, request: Request) -> dict:
    """Buscar trechos na biblioteca de conhecimento (contrato igual ao ``rag_search`` do MCP)."""
    # Autentica ANTES de tocar no índice; `consumidor` marca no log de buscas que veio da API externa.
    _autenticar(request)
    return external_tools.rag_search(body.query, tema=body.tema, tag=body.tag, top_k=body.top_k, consumidor="api_rag")


@router.get("/healthz")
def saude() -> dict:
    """Saúde do RAG para o monitor: ``ok`` só se o banco responde, o índice tem pedaços e o makima-embed está de pé."""
    # Começa pessimista: só vira ok se as duas checagens passarem. A rota é pública, por isso devolve só ok/degradado.
    banco = embed = False
    try:
        banco = external_tools.rag_status()["chunks"] > 0
    except Exception:  # noqa: BLE001 — saúde nunca levanta erro
        pass
    try:
        embed = bool(embeddings.saude()["ok"])
    except Exception:  # noqa: BLE001
        pass
    return {"status": "ok" if banco and embed else "degradado"}
