"""Proxy público dos webhooks agênticos do Hermes (spec 082, Fase 6).

Rota (SEM `require_user`: a credencial é um token POR ROTA, comparado em tempo constante):
    POST /api/hooks/{rota}  — repassa o JSON para o Hermes (rede interna) e devolve 202

Por que um proxy: o Hermes (porta 8644) só vive na rede interna do Docker e nunca deve ser exposto. O celular
(ou um script) fala com o `makima-web`, que já tem HTTPS; aqui validamos e repassamos.

Segurança (falha FECHADA — sem configuração, nada passa):
  * allowlist fixa de rotas (`ROTAS_PUBLICAS`), nunca qualquer nome;
  * `HOOK_TOKENS` = ``rota=token,rota2=token2``; rota sem token configurado responde 404 (finge que não existe);
  * comparação em tempo constante (`hmac.compare_digest`);
  * corpo limitado a 32 KB e taxa limitada por rota (janela de 1 minuto);
  * o conteúdo é só DADO para o Hermes: a rota de webhook dele tem lista fechada de tools (config.yaml).

Usage:
    app.include_router(hooks_router.router, prefix="/api/hooks", tags=["hooks"])
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import time
from collections import defaultdict, deque

import httpx
from fastapi import APIRouter, HTTPException, Request

logger = logging.getLogger("hooks")
router = APIRouter()

# Só estas rotas existem para fora. `infra-alerta` fica de fora de propósito: o Uptime Kuma fala direto com o
# Hermes pela rede interna.
ROTAS_PUBLICAS: tuple[str, ...] = ("banco", "leitura")

_MAX_BYTES = 32 * 1024
_LIMITE_POR_MINUTO = 30
_acessos: dict[str, deque[float]] = defaultdict(deque)


def _tokens() -> dict[str, str]:
    """Ler `HOOK_TOKENS` (``rota=token,rota2=token2``) a cada chamada, para mudar sem reiniciar o código.

    Returns:
        Mapa rota -> token, só com as rotas da allowlist e token não vazio.

    Example:
        >>> os.environ["HOOK_TOKENS"] = "banco=abc, leitura=def ,outra=zzz,leitura2="
        >>> sorted(_tokens().items())
        [('banco', 'abc'), ('leitura', 'def')]
    """
    out: dict[str, str] = {}
    for par in os.environ.get("HOOK_TOKENS", "").split(","):
        rota, _, token = par.partition("=")
        rota, token = rota.strip(), token.strip()
        if rota in ROTAS_PUBLICAS and token:
            out[rota] = token
    return out


def _dentro_do_limite(rota: str, agora: float | None = None) -> bool:
    """Contar a chamada na janela de 1 minuto e dizer se ainda cabe.

    Example:
        >>> _acessos.clear()
        >>> [_dentro_do_limite("banco", 100.0) for _ in range(31)].count(False)
        1
    """
    agora = time.monotonic() if agora is None else agora
    fila = _acessos[rota]
    while fila and agora - fila[0] > 60:
        fila.popleft()
    if len(fila) >= _LIMITE_POR_MINUTO:
        return False
    fila.append(agora)
    return True


def _segredo_da_rota(rota: str) -> str:
    """Segredo que o Hermes espera nessa rota (`HOOK_SECRET_<ROTA>`), o mesmo usado em `hermes_webhooks.sh`."""
    return os.environ.get(f"HOOK_SECRET_{rota.upper().replace('-', '_')}", "")


@router.post("/{rota}", status_code=202)
async def receber(rota: str, request: Request) -> dict:
    """Validar o token e repassar o corpo ao webhook do Hermes.

    Args:
        rota: Uma das `ROTAS_PUBLICAS`.
        request: Requisição (o token vem no cabeçalho `X-Hook-Token`; o corpo é JSON).

    Returns:
        ``{"status": "accepted"}`` — o Hermes processa depois; o resultado vira um aviso na Central.

    Raises:
        HTTPException: 404 rota/token não configurados; 401 token errado; 413 corpo grande; 400 JSON inválido;
            429 limite; 502 Hermes fora do ar.
    """
    esperado = _tokens().get(rota)
    if esperado is None:
        raise HTTPException(404, "Not found")  # não revela se a rota existe
    enviado = request.headers.get("x-hook-token", "")
    if not hmac.compare_digest(enviado.encode(), esperado.encode()):
        raise HTTPException(401, "Token inválido")
    if not _dentro_do_limite(rota):
        raise HTTPException(429, "Muitas chamadas; tente em um minuto")

    corpo = await request.body()
    if len(corpo) > _MAX_BYTES:
        raise HTTPException(413, "Corpo grande demais")
    try:
        json.loads(corpo)
    except ValueError:
        raise HTTPException(400, "O corpo precisa ser JSON")

    url = os.environ.get("HERMES_WEBHOOK_URL", "http://makima-hermes:8644").rstrip("/") + f"/webhooks/{rota}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            # `X-Gitlab-Token` é a forma de autenticação simples que o Hermes aceita (config do plano da spec 082).
            r = await client.post(url, content=corpo, headers={
                "Content-Type": "application/json", "X-Gitlab-Token": _segredo_da_rota(rota)})
    except httpx.HTTPError as exc:
        logger.warning("hooks: Hermes inacessível para %s: %s", rota, exc)
        raise HTTPException(502, "Hermes indisponível")
    if r.status_code >= 400:
        logger.warning("hooks: Hermes respondeu %s para %s", r.status_code, rota)
        raise HTTPException(502, "Hermes recusou")
    return {"status": "accepted"}
