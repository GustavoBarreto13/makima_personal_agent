"""Testes de mcp_servers/makima/ — registry, auth e montagem do host MCP (spec 064 E1/E2).

Cobre a parte de lógica nova não-trivial citada em specs/064-hermes-multicanal/plan.md:
o registro dinâmico de tools por domínio (registry.py + app.py) e a exigência de bearer
token (auth.py). Usa Starlette TestClient — não sobe um processo uvicorn de verdade.
"""

import os

os.environ.setdefault("MAKIMA_MCP_TOKEN", "test-token")

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route
from starlette.testclient import TestClient

from mcp_servers.makima.auth import BearerAuthMiddleware
from mcp_servers.makima.registry import DOMAINS


def _dummy_app():
    async def _ok(request):
        return PlainTextResponse("ok")

    return Starlette(
        routes=[Route("/ping", _ok)],
        middleware=[Middleware(BearerAuthMiddleware)],
    )


def test_registry_has_all_migrated_domains_with_callables():
    # Etapa E6 migrou os 7 domínios que faltavam além de nami/kaguya (E1) — todos devem
    # estar em DOMAINS com pelo menos uma tool, todas callables.
    expected_domains = {
        "nami", "kaguya", "frieren", "akane", "komi", "marin", "mai", "lucy", "kurisu",
    }
    assert expected_domains <= DOMAINS.keys()
    for name, tools in DOMAINS.items():
        assert len(tools) > 0, f"domínio {name} sem tools"
        assert all(callable(tool) for tool in tools), f"domínio {name} tem tool não-callable"


def test_registry_excludes_on_cursor_variants():
    # *_on_cursor recebem um cursor psycopg2 aberto — não são serializáveis por MCP e
    # devem continuar privadas (data-model.md).
    for tools in DOMAINS.values():
        assert all(not tool.__name__.endswith("_on_cursor") for tool in tools)


def test_auth_middleware_rejects_missing_header():
    client = TestClient(_dummy_app())
    resp = client.get("/ping")
    assert resp.status_code == 401


def test_auth_middleware_rejects_wrong_token():
    client = TestClient(_dummy_app())
    resp = client.get("/ping", headers={"Authorization": "Bearer wrong-token"})
    assert resp.status_code == 401


def test_auth_middleware_accepts_correct_token():
    client = TestClient(_dummy_app())
    resp = client.get("/ping", headers={"Authorization": "Bearer test-token"})
    assert resp.status_code == 200
    assert resp.text == "ok"


def _dummy_multi_domain_app():
    # Simula o shape real: /mcp/kaguya e /mcp/nami, para testar o escopo por domínio do
    # token externo sem precisar montar os FastMCP de verdade.
    async def _ok(request):
        return PlainTextResponse("ok")

    return Starlette(
        routes=[
            Route("/mcp/kaguya/ping", _ok),
            Route("/mcp/nami/ping", _ok),
        ],
        middleware=[Middleware(BearerAuthMiddleware)],
    )


def test_external_token_allowed_on_scoped_domain(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "ext-token")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "kaguya")
    client = TestClient(_dummy_multi_domain_app())
    resp = client.get("/mcp/kaguya/ping", headers={"Authorization": "Bearer ext-token"})
    assert resp.status_code == 200


def test_external_token_forbidden_on_other_domain(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "ext-token")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "kaguya")
    client = TestClient(_dummy_multi_domain_app())
    resp = client.get("/mcp/nami/ping", headers={"Authorization": "Bearer ext-token"})
    assert resp.status_code == 403


def test_internal_token_still_allowed_on_any_domain(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "ext-token")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "kaguya")
    client = TestClient(_dummy_multi_domain_app())
    resp = client.get("/mcp/nami/ping", headers={"Authorization": "Bearer test-token"})
    assert resp.status_code == 200


def test_external_tokens_empty_rejects_blank_bearer(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "")
    client = TestClient(_dummy_multi_domain_app())
    resp = client.get("/mcp/kaguya/ping", headers={"Authorization": "Bearer "})
    assert resp.status_code == 401


def test_external_tokens_list_with_spaces(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "a, b")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "kaguya")
    client = TestClient(_dummy_multi_domain_app())
    resp = client.get("/mcp/kaguya/ping", headers={"Authorization": "Bearer b"})
    assert resp.status_code == 200


def test_external_domains_custom_list(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "ext-token")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "kaguya,frieren")
    client = TestClient(_dummy_multi_domain_app())
    resp_kaguya = client.get("/mcp/kaguya/ping", headers={"Authorization": "Bearer ext-token"})
    assert resp_kaguya.status_code == 200


def test_external_token_path_prefix_confusion_is_forbidden(monkeypatch):
    # /mcp/kaguyaX não deve contar como o domínio "kaguya" (confusão de prefixo).
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "ext-token")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "kaguya")

    async def _ok(request):
        return PlainTextResponse("ok")

    app = Starlette(
        routes=[Route("/mcp/kaguyaX/ping", _ok)],
        middleware=[Middleware(BearerAuthMiddleware)],
    )
    client = TestClient(app)
    resp = client.get("/mcp/kaguyaX/ping", headers={"Authorization": "Bearer ext-token"})
    assert resp.status_code == 403


def test_healthz_does_not_require_token():
    import mcp_servers.makima.app as app_module

    client = TestClient(app_module.app)
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_app_mounts_one_route_per_domain_plus_calendar():
    # Import isolado (fora do topo do arquivo) para dar tempo do MAKIMA_MCP_TOKEN
    # default já estar setado antes do módulo carregar suas dependências.
    import mcp_servers.makima.app as app_module

    mounted_paths = {route.path for route in app_module.app.routes}
    for domain in DOMAINS:
        assert f"/mcp/{domain}" in mounted_paths
    assert "/mcp/calendar" in mounted_paths


def test_domain_apps_disable_dns_rebinding_protection():
    # Regressão: o FastMCP do SDK liga por padrão uma checagem de Host header que só
    # aceita 127.0.0.1/localhost — em produção isso rejeitava (421) o hostname real do
    # Docker Compose (makima-mcp:8090) que o Hermes usa para chegar aqui. A proteção é
    # redundante neste host (rede interna + BearerAuthMiddleware já cobre o mesmo risco)
    # e precisa continuar desligada em todo domínio, ou o handshake MCP quebra de novo.
    import mcp_servers.makima.app as app_module  # noqa: F401 — garante o módulo carregado

    from starlette.testclient import TestClient

    # TestClient só dispara o lifespan (que inicializa o session manager do FastMCP)
    # quando usado como context manager — fora dele, o handshake falha com
    # "Task group is not initialized", independente do fix de Host header.
    with TestClient(app_module.app) as client:
        resp = client.post(
            "/mcp/nami/",
            headers={
                "Host": "makima-mcp:8090",
                "Authorization": "Bearer test-token",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={
                "jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                           "clientInfo": {"name": "test", "version": "1"}},
            },
        )
    assert resp.status_code == 200, resp.text


def test_domain_path_without_trailing_slash_is_served_without_redirect():
    """``/mcp/<domínio>`` sem barra deve chegar no domínio direto, sem ``307``.

    Regressão: o conector personalizado do claude.ai/Claude Duet tira a barra da URL
    cadastrada e não segue o redirecionamento do ``Mount``, então a conexão falhava com
    "Couldn't reach … MCP" mesmo com o token certo.

    Usa um app falso com o mesmo ``Mount`` e os mesmos middlewares do ``app.py``: o app
    real só pode ter o lifespan do FastMCP iniciado uma vez por processo, e outro teste
    deste arquivo já faz isso.
    """
    import mcp_servers.makima.app as app_module

    # Sub-app falso que só responde 200 na raiz, como o FastMCP com streamable_http_path="/".
    async def _root(_request):
        return JSONResponse({"ok": True})

    sub_app = Starlette(routes=[Route("/", _root, methods=["POST"])])
    fake = Starlette(
        routes=[Mount("/mcp/kaguya", app=sub_app)],
        middleware=[
            Middleware(app_module._TrailingSlashMiddleware),
            Middleware(BearerAuthMiddleware),
        ],
    )
    client = TestClient(fake)
    headers = {"Authorization": "Bearer test-token"}
    for path in ("/mcp/kaguya", "/mcp/kaguya/", "/mcp/kaguya?x=1"):
        resp = client.post(path, headers=headers, follow_redirects=False)
        # Sem barra e com barra respondem igual: 200, nunca 307.
        assert resp.status_code == 200, (path, resp.status_code)

    # Sem token continua 401 também no caminho sem barra (a auth vê o mesmo caminho).
    assert client.post("/mcp/kaguya", follow_redirects=False).status_code == 401


# ---------------------------------------------------------------------------
# Endpoint agregado /mcp/makima (claude.ai / Claude Duet)
# ---------------------------------------------------------------------------
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path

from mcp_servers.makima.registry import (
    AGGREGATE_EXCLUDED,
    AGGREGATE_PREFIX,
    tool_annotations,
)

# Cabeçalhos que o transporte MCP exige em toda chamada.
_MCP_HEADERS = {
    "Authorization": "Bearer test-token",
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


_CACHE_TOOLS: list[dict] = []


def _listar_tools_agregado(caminho: str = "/mcp/makima") -> list[dict]:
    """Chamar `tools/list` num agregado novo e devolver as tools.

    Monta um app só com `_build_aggregate_app()` (o `app` global já é iniciado por outros
    testes e o gerenciador de sessão do MCP só inicia uma vez por instância). Passa pelo
    `_TrailingSlashMiddleware`, então `/mcp/makima` sem barra também é testado.
    """
    from mcp_servers.makima import app as host

    if not _CACHE_TOOLS:
        sub = host._build_aggregate_app()

        # Sem o lifespan do sub-app o MCP responde "Task group is not initialized".
        @asynccontextmanager
        async def _lifespan(_a):
            async with sub.router.lifespan_context(sub):
                yield

        mini = Starlette(
            routes=[Mount("/mcp/makima", app=sub)],
            middleware=[Middleware(host._TrailingSlashMiddleware)],
            lifespan=_lifespan,
        )
        with TestClient(mini) as client:
            for c in ("/mcp/makima", "/mcp/makima/"):
                resp = client.post(
                    c, headers=_MCP_HEADERS,
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                )
                assert resp.status_code == 200, c
                # A resposta vem como evento SSE: "event: message\ndata: {json}".
                _CACHE_TOOLS.append(json.loads(resp.text.split("data: ", 1)[1])["result"]["tools"])
    return _CACHE_TOOLS[0]


def test_agregado_lista_todas_as_tools_dos_agentes_sem_repetir():
    tools = _listar_tools_agregado()
    esperado = sum(len(t) for d, t in DOMAINS.items() if d not in AGGREGATE_EXCLUDED)
    nomes = [t["name"] for t in tools]
    assert len(nomes) == esperado
    assert len(set(nomes)) == len(nomes), "nome de tool repetido no agregado"
    # Limite de nome de tool do Claude: 64 caracteres, só [a-z0-9_].
    assert all(len(n) <= 64 and re.fullmatch(r"[a-z0-9_]+", n) for n in nomes)


def test_agregado_funciona_sem_barra_final():
    # Regressão do commit 764bc70: o claude.ai tira a barra e não segue o 307.
    assert _listar_tools_agregado("/mcp/makima")


def test_agregado_nao_expoe_o_dominio_avisos():
    nomes = {t["name"] for t in _listar_tools_agregado()}
    assert "avisos_enviar_aviso" not in nomes and "enviar_aviso" not in nomes


def test_agregado_prefixa_cada_tool_com_o_agente():
    nomes = {t["name"] for t in _listar_tools_agregado()}
    assert "nami_create_transaction" in nomes
    assert "violet_upsert_bullet" in nomes  # journal vira "violet"
    assert {"akane_log_watch", "marin_log_watch", "mai_log_watch"} <= nomes


def test_anotacoes_de_leitura_e_destrutiva():
    assert tool_annotations("list_accounts").readOnlyHint is True
    assert tool_annotations("delete_task").destructiveHint is True
    assert tool_annotations("create_task").readOnlyHint is False
    assert tool_annotations("plan_my_day").readOnlyHint is True  # override


def test_token_externo_escopado_ao_dominio_makima(monkeypatch):
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_TOKENS", "ext")
    monkeypatch.setenv("MAKIMA_MCP_EXTERNAL_DOMAINS", "makima")

    async def _ok(request):
        return PlainTextResponse("ok")

    app = Starlette(
        routes=[Route("/mcp/makima/ping", _ok), Route("/mcp/nami/ping", _ok)],
        middleware=[Middleware(BearerAuthMiddleware)],
    )
    c = TestClient(app)
    h = {"Authorization": "Bearer ext"}
    assert c.get("/mcp/makima/ping", headers=h).status_code == 200
    assert c.get("/mcp/nami/ping", headers=h).status_code == 403


def test_todo_prefixo_do_registry_cobre_os_dominios_expostos():
    assert set(DOMAINS) - AGGREGATE_EXCLUDED <= set(AGGREGATE_PREFIX)


def test_skills_do_claude_ai_citam_so_tools_que_existem():
    # Impede a skill de ensinar uma tool que o servidor não tem (ou que foi renomeada).
    nomes = {t["name"] for t in _listar_tools_agregado()}
    prefixos = {p for p, _ in AGGREGATE_PREFIX.values()}
    raiz = Path(__file__).resolve().parent.parent / "claude_ai" / "skills"
    erros = []
    for skill in raiz.glob("*/SKILL.md"):
        for citado in re.findall(r"`([a-z0-9_]+)(?:\(|`)", skill.read_text(encoding="utf-8")):
            # `marin_` sozinho (prefixo citado em tabela) não é nome de tool.
            if citado.endswith("_"):
                continue
            if citado.split("_", 1)[0] in prefixos and citado not in nomes:
                erros.append(f"{skill.parent.name}: {citado}")
    assert not erros, erros
