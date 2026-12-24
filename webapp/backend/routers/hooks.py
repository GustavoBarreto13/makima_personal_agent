"""Porta pública dos webhooks: repassa ao Hermes (spec 082, Fase 6) ou entrega à Nami (spec 092).

Rota (SEM `require_user`: a credencial é um token POR ROTA, comparado em tempo constante):
    POST /api/hooks/banco   — a própria Nami lê a notificação e cria uma pendência; o Hermes NÃO recebe nada
    POST /api/hooks/{rota}  — `leitura` e `github`: repassa o JSON para o Hermes (rede interna) e devolve 202

Por que um proxy: o Hermes (porta 8644) só vive na rede interna do Docker e nunca deve ser exposto. O celular
(ou um script) fala com o `makima-web`, que já tem HTTPS; aqui validamos e repassamos.

Segurança (falha FECHADA — sem configuração, nada passa):
  * allowlist fixa de rotas (`ROTAS_PUBLICAS`), nunca qualquer nome;
  * a rota `github` não usa `X-Hook-Token` (o GitHub não deixa criar cabeçalho próprio): a credencial é a assinatura
    `X-Hub-Signature-256` (HMAC-SHA256 do corpo com `HOOK_SECRET_GITHUB`), conferida aqui e de novo pelo Hermes;
  * `HOOK_TOKENS` = ``rota=token,rota2=token2``; rota sem token configurado responde 404 (finge que não existe);
  * comparação em tempo constante (`hmac.compare_digest`);
  * corpo limitado a 32 KB e taxa limitada por rota (janela de 1 minuto);
  * o conteúdo é só DADO para o Hermes: a rota de webhook dele tem lista fechada de tools (config.yaml).

Usage:
    app.include_router(hooks_router.router, prefix="/api/hooks", tags=["hooks"])
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from collections import defaultdict, deque

import httpx
import psycopg2
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from agents.nami.inbox_push import avisar_compra
from agents.nami.tools_inbox import receive_notification

logger = logging.getLogger("hooks")
router = APIRouter()

# Só estas rotas existem para fora. `infra-alerta` fica de fora de propósito: o Uptime Kuma fala direto com o
# Hermes pela rede interna.
ROTAS_PUBLICAS: tuple[str, ...] = ("banco", "leitura", "github")

_MAX_BYTES = 32 * 1024
# O evento `workflow_run` do GitHub passa fácil de 32 KB (repositório, commit, autor, links), por isso o limite é maior.
_MAX_BYTES_POR_ROTA: dict[str, int] = {"github": 256 * 1024}
# Cabeçalhos do GitHub que o Hermes precisa receber intactos (assinatura, tipo do evento e id da entrega).
_CABECALHOS_GITHUB = ("x-hub-signature-256", "x-github-event", "x-github-delivery")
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


def _assinatura_github_valida(corpo: bytes, enviada: str, segredo: str) -> bool:
    """Conferir a assinatura `X-Hub-Signature-256` do GitHub em tempo constante.

    Args:
        corpo: Corpo cru da requisição (a assinatura vale para os bytes exatos, não para o JSON reescrito).
        enviada: Valor do cabeçalho, no formato ``sha256=<hex>``.
        segredo: Segredo configurado no webhook do repositório (`HOOK_SECRET_GITHUB`).

    Returns:
        True só se o segredo existe e a assinatura bate.

    Example:
        >>> import hashlib, hmac as _h
        >>> sig = "sha256=" + _h.new(b"s", b"{}", hashlib.sha256).hexdigest()
        >>> _assinatura_github_valida(b"{}", sig, "s")
        True
        >>> _assinatura_github_valida(b"{}", sig, "outro")
        False
        >>> _assinatura_github_valida(b"{}", "", "s")
        False
        >>> _assinatura_github_valida(b"{}", sig, "")
        False
    """
    if not segredo:
        return False  # sem segredo configurado nada passa (falha fechada)
    esperada = "sha256=" + hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(enviada.encode(), esperada.encode())


async def _entregar_a_nami(dados: object, depois: BackgroundTasks) -> dict:
    """Passar a notificação do banco para a caixa "Pra conferir" da Nami.

    A resposta é sempre a mesma, para quem está de fora não saber se a notificação era de compra. O texto nunca vai
    para o log, nem a mensagem do erro, que poderia citá-lo.

    Args:
        dados: JSON recebido (`app`, `titulo`, `texto` e, opcional, `quando`).
        depois: Fila do FastAPI que roda DEPOIS da resposta. O aviso no celular vai nela: se demorar ou falhar, o hook já
            respondeu e a pendência já está gravada.

    Returns:
        ``{"status": "accepted"}``.

    Raises:
        HTTPException: 400 se o JSON não for um objeto; 503 se o banco de dados não responder (o celular tenta de novo).
    """
    if not isinstance(dados, dict):
        raise HTTPException(400, "O corpo precisa ser um objeto JSON")
    app, titulo, texto = (str(dados.get(campo) or "") for campo in ("app", "titulo", "texto"))
    try:
        # As tools da Nami são síncronas: rodam numa thread para não travar os outros pedidos.
        nova = await run_in_threadpool(receive_notification, app, titulo, texto, dados.get("quando"))
    except psycopg2.Error as exc:
        logger.warning("hooks: a Nami não conseguiu gravar (%s)", type(exc).__name__)
        raise HTTPException(503, "Tente de novo em instantes") from None
    if nova["id"]:      # None = não era movimentação ou é aviso repetido do banco
        depois.add_task(avisar_compra, nova["id"])
    return {"status": "accepted"}


@router.post("/{rota}", status_code=202)
async def receber(rota: str, request: Request, depois: BackgroundTasks) -> dict:
    """Validar o token e entregar o corpo à Nami (`banco`) ou ao webhook do Hermes (as outras rotas).

    Args:
        rota: Uma das `ROTAS_PUBLICAS` (`github` autentica por assinatura HMAC, as outras por `X-Hook-Token`).
        request: Requisição (o token vem no cabeçalho `X-Hook-Token`; o corpo é JSON).
        depois: Tarefas que o FastAPI roda depois de responder (preenchido por ele).

    Returns:
        ``{"status": "accepted"}`` — quem recebeu processa; o resultado aparece no app.

    Raises:
        HTTPException: 404 rota/token não configurados; 401 token ou assinatura errados; 413 corpo grande; 400 JSON inválido;
            429 limite; 502 Hermes fora do ar; 503 banco de dados fora do ar (só na rota `banco`).
    """
    eh_github = rota == "github"
    if eh_github:
        # GitHub: a credencial é a assinatura do corpo, não um token. Sem `HOOK_SECRET_GITHUB` a rota "não existe".
        if rota not in ROTAS_PUBLICAS or not _segredo_da_rota(rota):
            raise HTTPException(404, "Not found")
    else:
        esperado = _tokens().get(rota)
        if esperado is None:
            raise HTTPException(404, "Not found")  # não revela se a rota existe
        enviado = request.headers.get("x-hook-token", "")
        if not hmac.compare_digest(enviado.encode(), esperado.encode()):
            raise HTTPException(401, "Token inválido")
    if not _dentro_do_limite(rota):
        raise HTTPException(429, "Muitas chamadas; tente em um minuto")

    corpo = await request.body()
    if len(corpo) > _MAX_BYTES_POR_ROTA.get(rota, _MAX_BYTES):
        raise HTTPException(413, "Corpo grande demais")
    if eh_github and not _assinatura_github_valida(
            corpo, request.headers.get("x-hub-signature-256", ""), _segredo_da_rota(rota)):
        raise HTTPException(401, "Assinatura inválida")
    try:
        dados = json.loads(corpo)
    except ValueError:
        raise HTTPException(400, "O corpo precisa ser JSON")
    if rota == "banco":
        return await _entregar_a_nami(dados, depois)

    url = os.environ.get("HERMES_WEBHOOK_URL", "http://makima-hermes:8644").rstrip("/") + f"/webhooks/{rota}"
    # Para o GitHub repassamos os cabeçalhos dele (o Hermes confere a assinatura de novo e filtra pelo tipo do
    # evento); para as outras rotas usamos o `X-Gitlab-Token`, a forma simples de autenticação que o Hermes aceita.
    if eh_github:
        cabecalhos = {nome: request.headers[nome] for nome in _CABECALHOS_GITHUB if nome in request.headers}
    else:
        cabecalhos = {"X-Gitlab-Token": _segredo_da_rota(rota)}
    cabecalhos["Content-Type"] = "application/json"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, content=corpo, headers=cabecalhos)
    except httpx.HTTPError as exc:
        logger.warning("hooks: Hermes inacessível para %s: %s", rota, exc)
        raise HTTPException(502, "Hermes indisponível")
    if r.status_code >= 400:
        logger.warning("hooks: Hermes respondeu %s para %s", r.status_code, rota)
        raise HTTPException(502, "Hermes recusou")
    return {"status": "accepted"}
