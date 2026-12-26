"""Chat do app com o Hermes (SSE, Hermes simulado) e busca global da home. Sem banco, sem rede.

Execute com:
    pytest tests/test_chat_and_search.py -v
"""

import contextlib
import json
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from webapp.backend.deps import require_user
from webapp.backend.main import app
from webapp.backend.routers import chat as chat_router

# O login falso vem do fixture autouse do conftest.py raiz: nada é gravado no app ao importar.
client = TestClient(app, raise_server_exceptions=True)


# ─── nome da ferramenta → cartão ──────────────────────────────────────────────

def test_action_from_tool_escrita_vira_cartao():
    a = chat_router.action_from_tool("mcp_nami_create_transaction")
    assert a == {"agent": "nami", "tool": "create_transaction", "label": "Create transaction"}
    assert chat_router.action_from_tool("kaguya__complete_task")["agent"] == "kaguya"
    assert chat_router.action_from_tool("mcp_journal_upsert_bullet")["agent"] == "violet"  # escrever no diário também é ação


def test_action_from_tool_leitura_nao_vira_cartao():
    assert chat_router.action_from_tool("mcp_nami_get_month_plan") is None
    assert chat_router.action_from_tool("list_tasks_today") is None
    assert chat_router.action_from_tool("") is None


def test_verbos_novos_viram_cartao_e_leitura_com_verbo_de_escrita_nao():
    assert chat_router.action_from_tool("mcp__kaguya__remove_from_my_day_by_name")["tool"] == "remove_from_my_day_by_name"
    assert chat_router.action_from_tool("mcp__journal__escrever_no_diario")["agent"] == "violet"
    assert chat_router.action_from_tool("mcp__kaguya__archive_habit") is not None
    # só consulta o orçamento: não é "algo que foi feito"
    assert chat_router.action_from_tool("mcp__nami__check_category_budget") is None
    # nomes internos do Hermes (skill_view, tool_describe) nunca viram cartão
    assert chat_router.action_from_tool("skill_view") is None
    assert chat_router.action_from_tool("tool_describe") is None


def test_alias_de_dominio():
    assert chat_router.action_from_tool("mcp_journal_create_letter")["agent"] == "violet"


def test_consulta_identifica_o_agente_sem_virar_cartao():
    c = chat_router.consult_from_tool("mcp_kaguya_list_tasks_today")
    assert c == {"agent": "kaguya", "tool": "list_tasks_today", "label": "", "read": True}
    assert chat_router.consult_from_tool("mcp__nami__check_category_budget")["agent"] == "nami"
    assert chat_router.consult_from_tool("mcp_calendar_list_events")["agent"] == "kaguya"  # alias
    # escrita continua sendo de action_from_tool; nomes sem agente e internos do Hermes não contam
    assert chat_router.consult_from_tool("mcp_nami_create_transaction") is None
    assert chat_router.consult_from_tool("list_tasks_today") is None
    assert chat_router.consult_from_tool("skill_view") is None
    assert chat_router.consult_from_tool("") is None


# ─── endpoints ────────────────────────────────────────────────────────────────

def test_stream_desligado_responde_503(monkeypatch):
    monkeypatch.setattr(chat_router.config, "HERMES_API_URL", "")
    assert client.post("/api/chat/stream", json={"message": "oi"}).status_code == 503
    assert client.get("/api/chat/status").json() == {"enabled": False}


def test_stream_valida_mensagem_vazia():
    assert client.post("/api/chat/stream", json={"message": ""}).status_code == 422


def _frame(data: dict, event: str | None = None) -> str:
    return (f"event: {event}\n" if event else "") + f"data: {json.dumps(data)}\n\n"


def _hermes_sse() -> bytes:
    """Formato REAL do api_server do Hermes: texto em chunks OpenAI + ferramentas em `event: hermes.tool.progress`."""
    frames = [
        _frame({"choices": [{"delta": {"content": "Feito. "}}]}),
        _frame({"tool": "mcp_nami_create_transaction", "label": "create_transaction", "toolCallId": "c1", "status": "running"}, "hermes.tool.progress"),
        _frame({"tool": "mcp_nami_create_transaction", "toolCallId": "c1", "status": "completed"}, "hermes.tool.progress"),
        _frame({"tool": "mcp_nami_get_month_plan", "label": "get_month_plan", "toolCallId": "c2", "status": "running"}, "hermes.tool.progress"),
        _frame({"tool": "_thinking", "toolCallId": "c3", "status": "running"}, "hermes.tool.progress"),
        _frame({"choices": [{"delta": {"content": "Lancei R$ 32."}}]}),
    ]
    return ("".join(frames) + "data: [DONE]\n\n").encode()


def _events(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.strip().split("\n\n"):
        ev, data = block.split("\n", 1)
        out.append((ev.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def test_stream_ok_encaminha_texto_cartao_e_salva(monkeypatch):
    monkeypatch.setattr(chat_router.config, "HERMES_API_URL", "http://hermes.test")
    saved: list[tuple] = []
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["auth"], seen["session"] = str(req.url), req.headers.get("authorization"), req.headers.get("x-hermes-session-id")
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, content=_hermes_sse(), headers={"content-type": "text/event-stream"})

    real_stream = httpx.stream
    transport = httpx.MockTransport(handler)

    @contextlib.contextmanager
    def fake_stream(method, url, **kw):
        with httpx.Client(transport=transport) as c, c.stream(method, url, **kw) as resp:
            yield resp

    monkeypatch.setattr(chat_router.config, "HERMES_API_KEY", "segredo")
    with patch.object(chat_router.httpx, "stream", fake_stream), \
         patch.object(chat_router.chat_store, "add_message", side_effect=lambda *a, **k: saved.append(a) or len(saved)), \
         patch.object(chat_router.chat_store, "list_messages", return_value=[]), \
         patch.object(chat_router.chat_store, "session_anchor", return_value=("2026-12-08", 1)):
        r = client.post("/api/chat/stream", json={"message": "lança 32 no ifood"})
    assert real_stream is not None
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = _events(r.text)
    assert [e for e, _ in ev] == ["delta", "action", "action", "delta", "done"]
    assert ev[1][1]["agent"] == "nami"
    # a leitura vira só "consultou a Nami" (retrato na resposta), sem estado de cartão
    assert ev[2][1] == {"agent": "nami", "tool": "get_month_plan", "label": "", "read": True, "call_id": "c2"}
    assert seen["url"] == "http://hermes.test/v1/chat/completions" and seen["auth"] == "Bearer segredo"
    # Sessão do dia (data + 1ª mensagem de hoje) e só a mensagem nova no corpo.
    assert seen["session"] == "app:test@example.com:2026-12-08:1" and seen["body"]["stream"] is True
    assert seen["body"]["messages"] == [{"role": "user", "content": "lança 32 no ifood"}]
    # gravou a pergunta e a resposta completa, com o cartão
    assert saved[0][1] == "user" and saved[1][1] == "assistant"
    assert saved[1][2] == "Feito. Lancei R$ 32." and saved[1][3][0]["tool"] == "create_transaction"


def test_stream_hermes_fora_do_ar_vira_evento_de_erro_sem_salvar_resposta(monkeypatch):
    monkeypatch.setattr(chat_router.config, "HERMES_API_URL", "http://hermes.test")
    saved: list[tuple] = []
    apagadas: list[int] = []

    def boom(method, url, **kw):
        raise httpx.ConnectError("sem rota")

    with patch.object(chat_router.httpx, "stream", boom), \
         patch.object(chat_router.chat_store, "add_message", side_effect=lambda *a, **k: saved.append(a) or 7), \
         patch.object(chat_router.chat_store, "list_messages", return_value=[]), \
         patch.object(chat_router.chat_store, "session_anchor", return_value=("2026-12-08", 7)), \
         patch.object(chat_router.chat_store, "delete_message", side_effect=lambda e, i: apagadas.append(i)):
        r = client.post("/api/chat/stream", json={"message": "oi"})
    assert r.status_code == 200
    ev = _events(r.text)
    assert ev == [("error", {"message": "Não consegui falar com a Makima agora. Tente de novo em instantes."})]
    assert [s[1] for s in saved] == ["user"]  # só a pergunta
    assert apagadas == [7]  # e ela sai do histórico para não ficar sem resposta


def test_historico_e_limpar():
    with patch.object(chat_router.chat_store, "list_messages", return_value=[{"id": 1, "role": "user", "content": "oi", "actions": [], "created_at": "x"}]):
        assert client.get("/api/chat/history").json()["messages"][0]["content"] == "oi"
    with patch.object(chat_router.chat_store, "clear_messages", return_value=3):
        assert client.delete("/api/chat/history").json() == {"status": "ok", "removed": 3}


# ─── busca global ─────────────────────────────────────────────────────────────

R = "webapp.backend.hub_search"


def test_busca_curta_nao_consulta_nada():
    with patch(f"{R}.run_select") as m:
        assert client.get("/api/hub/search?q=a").json()["results"] == []
    m.assert_not_called()


def _linha(id_, label, context="", day="2026-12-01"):
    """Linha no formato que toda fonte da busca devolve."""
    return {"id": id_, "label": label, "context": context, "text": label, "day": day}


def test_busca_junta_fontes_isola_falha_e_respeita_filtros():
    def fake(sql, params=None):
        if "FROM people" in sql:
            return [_linha("p1", "Beatriz")]
        if "FROM books" in sql:
            return [_linha("b1", "Duna")]
        if "FROM tasks" in sql:
            raise RuntimeError("tabela fora do ar")
        return []

    with patch(f"{R}.run_select", side_effect=fake), patch(f"{R}._by_meaning", return_value=[]):
        body = client.get("/api/hub/search?q=du").json()
        so_livros = client.get("/api/hub/search?q=du&kind=book").json()
    labels = {r["label"]: r for r in body["results"]}
    assert labels["Beatriz"]["href"] == "/komi/pessoa/p1" and labels["Duna"]["href"] == "/frieren/livro/b1"
    assert body["errors"] == ["Tarefas"]
    # Com filtro, a fonte quebrada nem é consultada: nada de aviso sobre o que a pessoa não pediu.
    assert [r["label"] for r in so_livros["results"]] == ["Duna"] and so_livros["errors"] == []


def test_busca_escapa_curingas():
    with patch(f"{R}.run_select", return_value=[]) as m, patch(f"{R}._by_meaning", return_value=[]):
        client.get("/api/hub/search?q=50%25_x")
    assert m.call_args_list[0].args[1]["q"] == "%50\\%\\_x%"


def test_pagamento_conjunto_exige_resultado_estruturado():
    tool = {"tool": "mcp_kaguya_complete_payment_task", "toolCallId": "a"}
    for result, expected in [(None, None), ({"status": "error"}, "failed"),
                             ({"status": "ok"}, None), ({"status": "ok", "tx_id": 45}, "confirmed")]:
        frames = _frame(dict(tool, status="running"), "hermes.tool.progress")
        frames += _frame(dict(tool, status="completed", result=result), "hermes.tool.progress")
        frames += _frame({"choices": [{"delta": {"content": "Resposta"}}]}) + "data: [DONE]\n\n"
        with patch.object(chat_router.httpx, "stream") as stream, patch.object(chat_router.chat_store, "add_message", return_value=2) as add:
            stream.return_value.__enter__.return_value = httpx.Response(200, content=frames.encode())
            events = _events("".join(chat_router._stream_hermes("owner", "oi", "sid", 1)))
            assert events[-1][0] == "done"
            actions = add.call_args.args[3]
            assert len(actions) == 1 and actions[0].get("state") == expected


def test_sessao_indisponivel_nao_consulta_mensagens():
    with patch.object(chat_router.chat_store, "sessions", return_value=[]), \
         patch.object(chat_router.chat_store, "list_messages") as messages:
        response = client.get("/api/chat/history?thread_id=s-" + "a" * 32)
        assert response.status_code == 404
        messages.assert_not_called()
