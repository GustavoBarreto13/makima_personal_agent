"""RAG local (spec 085) — REST (/api/rag), registro do host MCP e agendador. Sem banco (tudo falso)."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from mcp_servers.makima.registry import AGGREGATE_EXCLUDED, DOMAINS
from scheduler.registry import JOBS
from webapp.backend.routers import rag as rag_router


def _cliente(monkeypatch, tokens="segredo-1,segredo-2"):
    if tokens is None:
        monkeypatch.delenv("RAG_API_TOKENS", raising=False)
    else:
        monkeypatch.setenv("RAG_API_TOKENS", tokens)
    rag_router._acessos.clear()
    app = FastAPI()
    app.include_router(rag_router.router, prefix="/api/rag")
    return TestClient(app)


def test_busca_sem_tokens_configurados_finge_que_nao_existe(monkeypatch):
    assert _cliente(monkeypatch, None).post("/api/rag/search", json={"query": "oi tudo"}).status_code == 404


def test_busca_exige_bearer_correto(monkeypatch):
    c = _cliente(monkeypatch)
    assert c.post("/api/rag/search", json={"query": "oi tudo"}).status_code == 401
    assert c.post("/api/rag/search", json={"query": "oi tudo"}, headers={"Authorization": "Bearer errado"}).status_code == 401


def test_busca_com_token_chama_a_porta_externa(monkeypatch):
    chamadas = []
    monkeypatch.setattr(rag_router.external_tools, "rag_search", lambda q, **kw: chamadas.append((q, kw)) or {"status": "vazio", "trechos": [], "mensagem": None})
    r = _cliente(monkeypatch).post("/api/rag/search", json={"query": "caixa d'água", "tema": "habitos", "top_k": 3}, headers={"Authorization": "Bearer segredo-2"})
    assert r.status_code == 200 and chamadas == [("caixa d'água", {"tema": "habitos", "tag": None, "top_k": 3, "consumidor": "api_rag"})]


def test_busca_valida_o_corpo_e_limita_a_taxa(monkeypatch):
    c = _cliente(monkeypatch)
    h = {"Authorization": "Bearer segredo-1"}
    assert c.post("/api/rag/search", json={"query": "x"}, headers=h).status_code == 422
    assert c.post("/api/rag/search", json={"query": "pergunta", "top_k": 99}, headers=h).status_code == 422
    monkeypatch.setattr(rag_router.external_tools, "rag_search", lambda q, **kw: {"status": "vazio", "trechos": [], "mensagem": None})
    codigos = [c.post("/api/rag/search", json={"query": "pergunta"}, headers=h).status_code for _ in range(rag_router._LIMITE_POR_MINUTO + 1)]
    assert codigos[-1] == 429 and codigos[0] == 200


def test_healthz_publico_so_diz_ok_ou_degradado(monkeypatch):
    c = _cliente(monkeypatch, None)
    monkeypatch.setattr(rag_router.external_tools, "rag_status", lambda: {"chunks": 10})
    monkeypatch.setattr(rag_router.embeddings, "saude", lambda: {"ok": True})
    assert c.get("/api/rag/healthz").json() == {"status": "ok"}
    monkeypatch.setattr(rag_router.embeddings, "saude", lambda: {"ok": False})
    assert c.get("/api/rag/healthz").json() == {"status": "degradado"}
    monkeypatch.setattr(rag_router.external_tools, "rag_status", lambda: (_ for _ in ()).throw(RuntimeError("banco fora")))
    assert c.get("/api/rag/healthz").status_code == 200


def test_dominio_rag_so_tem_leitura_e_fica_fora_do_agregado():
    nomes = {t.__name__ for t in DOMAINS["rag"]}
    assert nomes == {"rag_search", "rag_read_note", "rag_status"}
    assert "rag" in AGGREGATE_EXCLUDED


def test_jobs_do_rag_estao_agendados():
    assert {"sync_local_rag", "rag_daily_metrics", "rag_weekly_eval"} <= {j.name for j in JOBS}
