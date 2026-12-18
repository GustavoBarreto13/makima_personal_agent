"""Host Starlette único do makima-mcp: um FastMCP por domínio, montado sob /mcp/<domínio>.

Consumido pelo Hermes (ou qualquer cliente MCP compatível) via HTTP streamável. Ver
specs/064-hermes-multicanal/contracts/mcp-servers.md para o contrato completo.

Rodar localmente (fora de Docker):
    uvicorn mcp_servers.makima.app:app --host 0.0.0.0 --port 8090
"""

import functools
import inspect
import logging
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, Callable

import anyio
import anyio.to_thread
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from mcp_servers.makima.auth import BearerAuthMiddleware
from mcp_servers.makima.registry import (
    AGGREGATE_EXCLUDED,
    AGGREGATE_PREFIX,
    DOMAINS,
    tool_annotations,
)

# O FastMCP do SDK liga por padrão uma proteção anti-DNS-rebinding que só aceita o
# header Host como 127.0.0.1/localhost — rejeita com 421 qualquer outro hostname,
# inclusive o nome de serviço do Docker Compose (ex.: "makima-mcp:8090") que o Hermes
# usa de verdade para chegar aqui (confirmado em produção: initialize devolvia 421
# "Invalid Host header" via http://makima-mcp:8090).
#
# Desligamos essa checagem neste host porque a defesa que ela oferece (impedir que uma
# página maliciosa no navegador de alguém force requisições autenticadas a um servidor
# interno via DNS rebinding) já é coberta por duas camadas mais fortes aqui: (1) o
# domínio "/mcp/kaguya" exposto publicamente (via Traefik/Dokploy) tem o Host header
# determinado pelo próprio Traefik, não por um atacante; (2) aplicação — o
# BearerAuthMiddleware (auth.py) envolve TODO o app e roda antes de qualquer sub-app de
# domínio ser alcançado, então uma requisição sem o token correto nunca chega perto do
# código de negócio, independente do header Host. Nenhum cliente aqui é um navegador.
_INSECURE_TRANSPORT = TransportSecuritySettings(enable_dns_rebinding_protection=False)

logger = logging.getLogger(__name__)

# Nossas tools são funções SÍNCRONAS (psycopg2, requests, Gemini). O FastMCP chama função
# síncrona direto no event loop, e o uvicorn tem um processo só: uma tool lenta (o
# Conselho do Dia leva ~90s) travava todos os domínios (13 hoje) e o /healthz juntos. Por isso cada
# tool roda numa thread separada (`_run_in_thread`), com teto de threads e de tempo.

# Quantas tools rodam ao mesmo tempo. Cada uma pega uma conexão do pool do Postgres
# (agents/db.py), então este número fica abaixo do tamanho do pool.
_TOOL_LIMITER = anyio.CapacityLimiter(8)

# Tempo máximo de uma tool comum, em segundos. O Hermes desiste em 300s; respondendo
# antes, o modelo recebe uma mensagem útil em vez de um erro genérico de conexão.
_DEFAULT_TIMEOUT_S = 30.0

# Tools que chamam IA ou APIs externas lentas (MyAnimeList, TMDB) ganham mais tempo.
_SLOW_TIMEOUT_S = 150.0
_SLOW_TOOLS = frozenset({
    "summarize_person_memory",
    "leitura_emocional",
    "preparar_conselho_do_dia",
    "refresh_anime_metadata",
    "sync_metadata",
})


def _timeout_for(name: str) -> float:
    """Devolver o tempo máximo (segundos) que a tool `name` pode levar.

    Args:
        name: Nome da função da tool.

    Returns:
        150s para geração por IA (`gerar_*`), sincronizações (`sync_*`) e as tools de
        `_SLOW_TOOLS`; 30s para o resto.

    Example:
        >>> _timeout_for("gerar_conselho_do_dia")
        150.0
        >>> _timeout_for("list_accounts")
        30.0
    """
    if name.startswith(("gerar_", "sync_")) or name in _SLOW_TOOLS:
        return _SLOW_TIMEOUT_S
    return _DEFAULT_TIMEOUT_S


def _run_in_thread(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Embrulhar uma tool síncrona numa função async que roda em thread, com timeout.

    `functools.wraps` copia nome, docstring e `__wrapped__`: o FastMCP lê a assinatura
    da função original (inspect segue `__wrapped__`), então o schema que o Hermes vê
    não muda nada. Tools que já são async passam direto.

    Args:
        fn: A função da tool, como está no `toolset.py` do agente.

    Returns:
        Uma função async com o mesmo nome, docstring e parâmetros.
    """
    if inspect.iscoroutinefunction(fn):
        return fn

    timeout = _timeout_for(fn.__name__)

    @functools.wraps(fn)
    async def _wrapper(**kwargs: Any) -> Any:
        """Roda a tool numa thread, com limite de concorrência e timeout; erro/timeout vira ``{status: error}``."""
        try:
            with anyio.fail_after(timeout):
                # abandon_on_cancel: se estourar o tempo, a resposta volta já e a
                # thread termina sozinha em segundo plano (Python não mata thread).
                return await anyio.to_thread.run_sync(
                    functools.partial(fn, **kwargs),
                    limiter=_TOOL_LIMITER,
                    abandon_on_cancel=True,
                )
        except TimeoutError:
            logger.warning("tool %s passou de %ss", fn.__name__, timeout)
            # Dict com status/hint no mesmo formato de erro que as tools já usam:
            # o modelo entende e explica ao usuário em vez de tentar de novo às cegas.
            return {
                "status": "error",
                "message": f"A operação demorou mais de {int(timeout)}s e foi interrompida.",
                "hint": "Pode ter sido gravada mesmo assim: confira antes de repetir.",
            }

    return _wrapper


async def _healthz(_request):
    return JSONResponse({"status": "ok"})


def _build_domain_app(name: str, tools: list):
    """Cria um FastMCP para um domínio, registra suas tools e devolve o app HTTP.

    ``streamable_http_path="/"`` é necessário porque o app resultante é montado sob
    ``/mcp/<domínio>`` no host Starlette — sem isso, o path efetivo duplicaria "mcp"
    (``/mcp/<domínio>/mcp``).
    """
    # stateless_http=True: o servidor NÃO guarda sessão entre requisições. Assim, quando o
    # makima-mcp reinicia num redeploy, o Hermes (que lembrava um id de sessão antigo) não
    # recebe mais "404 Session terminated" — cada chamada é independente. Nossas tools são
    # simples pergunta/resposta (nenhuma depende de sessão), então não perdemos nada.
    server = FastMCP(
        name,
        streamable_http_path="/",
        transport_security=_INSECURE_TRANSPORT,
        stateless_http=True,
    )
    for tool in tools:
        # Cada tool roda em thread com timeout (ver _run_in_thread).
        server.tool()(_run_in_thread(tool))
    return server.streamable_http_app()


def _build_aggregate_app():
    """Criar o servidor único ``/mcp/makima`` com as tools de TODOS os agentes.

    Feito para o claude.ai/Claude Duet, que aceita uma URL por conector. Cada tool vai com
    o prefixo do agente (``nami_create_transaction``) porque nomes como ``log_watch`` se
    repetem entre Akane, Marin e Mai. A descrição ganha o rótulo ``[Agente]`` e as
    anotações (somente leitura / destrutiva) para o cliente saber quando confirmar.
    Os endpoints por domínio continuam existindo, intactos.
    """
    server = FastMCP(
        "makima",
        streamable_http_path="/",
        transport_security=_INSECURE_TRANSPORT,
        stateless_http=True,
    )
    for dominio, tools in DOMAINS.items():
        # Domínios internos (avisos) ficam de fora.
        if dominio in AGGREGATE_EXCLUDED:
            continue
        prefixo, rotulo = AGGREGATE_PREFIX[dominio]
        for tool in tools:
            doc = inspect.getdoc(tool) or ""
            server.tool(
                name=f"{prefixo}_{tool.__name__}",
                description=f"[{rotulo}] {doc}",
                annotations=tool_annotations(tool.__name__),
            )(_run_in_thread(tool))
    return server.streamable_http_app()


def _build_calendar_app():
    """Reaproveita o FastMCP já existente do Calendar (mcp_servers/calendar/server.py).

    Único domínio que não vem de um toolset.py de agente — só muda de transporte
    (stdio → HTTP streamável); as tools em si não mudam.
    """
    from mcp_servers.calendar.server import mcp as calendar_mcp

    # As tools do Calendar também são síncronas (API do Google pode travar): em vez de
    # servir o FastMCP original, criamos um novo com as MESMAS funções, passando pelo
    # mesmo embrulho de thread + timeout dos outros domínios. O nome do servidor
    # ("google_calendar") continua igual.
    funcoes = [tool.fn for tool in calendar_mcp._tool_manager.list_tools()]
    return _build_domain_app(calendar_mcp.name, funcoes)


def _build_domain_apps() -> dict:
    """Montar um app HTTP por domínio + o do Calendar.

    A ponte legada (/mcp/legacy, Etapa E2) deixou de ser montada em dez/2026: não
    roteava mais nada desde a E6 e carregava o ADK inteiro na memória deste processo.
    O módulo legacy.py só é apagado na Etapa E7.
    """
    apps = {name: _build_domain_app(name, tools) for name, tools in DOMAINS.items()}
    apps["calendar"] = _build_calendar_app()
    # Endpoint único para o claude.ai (tools com prefixo de agente).
    apps["makima"] = _build_aggregate_app()
    return apps


_domain_apps = _build_domain_apps()


@asynccontextmanager
async def _lifespan(_app: Starlette):
    """Compõe o lifespan de todos os sub-apps MCP (o Starlette não propaga lifespan de apps montados)."""
    # Cada FastMCP.streamable_http_app() carrega seu próprio session manager via
    # lifespan — Starlette não propaga lifespan de apps montados (Mount) automaticamente,
    # então compomos todos manualmente num único AsyncExitStack (padrão documentado do
    # SDK oficial para hospedar múltiplos servidores MCP num só processo).
    async with AsyncExitStack() as stack:
        for sub_app in _domain_apps.values():
            await stack.enter_async_context(sub_app.router.lifespan_context(sub_app))
        yield


class _TrailingSlashMiddleware:
    """Trata ``/mcp/<domínio>`` (sem barra) como ``/mcp/<domínio>/``, sem redirecionar.

    Sem isso, o ``Mount`` do Starlette responde ``307`` para a versão com barra. Vários
    clientes não seguem esse redirecionamento, ou seguem sem o header ``Authorization``. O
    conector personalizado do claude.ai/Claude Duet, por exemplo, tira a barra da URL
    cadastrada e desiste no 307. Reescrever o caminho aqui, antes do roteamento, faz as
    duas formas chegarem no mesmo servidor MCP.

    É ASGI puro (não ``BaseHTTPMiddleware``) para não interferir no streaming das
    respostas do MCP.
    """

    def __init__(self, app) -> None:
        # ``app`` é o próximo elemento da pilha (o middleware de auth e depois o roteador).
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        # Só mexe em requisições HTTP cujo caminho é exatamente um domínio montado.
        if scope["type"] == "http" and scope["path"] in _MOUNT_PATHS:
            # Copia o scope (é um dict compartilhado) e acrescenta a barra final no
            # caminho decodificado e no cru, que o Starlette também usa para rotear.
            scope = dict(scope, path=scope["path"] + "/")
            if scope.get("raw_path"):
                scope["raw_path"] = scope["raw_path"].split(b"?")[0] + b"/"
        await self.app(scope, receive, send)


# Caminhos exatos dos domínios montados (ex.: "/mcp/kaguya"), consultados a cada requisição.
_MOUNT_PATHS = frozenset(f"/mcp/{name}" for name in _domain_apps)


app = Starlette(
    routes=[
        Route("/healthz", _healthz),
        *(Mount(f"/mcp/{name}", app=sub_app) for name, sub_app in _domain_apps.items()),
    ],
    # A ordem importa: o primeiro da lista é o mais externo. A barra é acrescentada antes
    # da autenticação, que então vê o mesmo caminho que o roteador.
    middleware=[Middleware(_TrailingSlashMiddleware), Middleware(BearerAuthMiddleware)],
    lifespan=_lifespan,
)
