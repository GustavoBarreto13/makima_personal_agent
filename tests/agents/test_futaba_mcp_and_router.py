"""Testes de contrato MCP, router /api/games, idempotência e scheduler da Futaba."""

from __future__ import annotations

import inspect

from fastapi.testclient import TestClient

from agents.futaba.toolset import TOOLS
from mcp_servers.makima.registry import AGGREGATE_PREFIX, DOMAINS
from scheduler.registry import JOBS
from webapp.backend.idempotency import is_eligible
from webapp.backend.main import app


def test_nenhuma_tool_futaba_usa_args_ou_kwargs():
    assert len(TOOLS) >= 20
    for fn in TOOLS:
        sig = inspect.signature(fn)
        for p in sig.parameters.values():
            assert p.kind not in (
                inspect.Parameter.VAR_POSITIONAL,
                inspect.Parameter.VAR_KEYWORD,
            ), f"Tool {fn.__name__} usa *args ou **kwargs!"


def test_futaba_registrada_no_mcp_registry():
    assert "futaba" in DOMAINS
    assert "futaba" in AGGREGATE_PREFIX
    assert len(DOMAINS["futaba"]) == len(TOOLS)


def test_idempotencia_e_scheduler_futaba():
    assert is_eligible("POST", "/api/games/logs") is True
    assert is_eligible("GET", "/api/games/logs") is False
    job_names = {j.name for j in JOBS}
    assert "futaba_steam_sync" in job_names
    assert "futaba_xbox_sync" in job_names


def test_router_games_exige_autenticacao():
    client = TestClient(app)
    resp = client.get("/api/games/home")
    assert resp.status_code == 401
