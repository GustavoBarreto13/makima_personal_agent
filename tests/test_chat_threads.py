"""Conversa dedicada a um aviso ("Conversar sobre isso", spec 082, fase 1). Sem banco e sem rede.

Execute com:
    pytest tests/test_chat_threads.py -v
"""

import contextlib
import json
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from webapp.backend import chat_threads
from webapp.backend.deps import require_user
from webapp.backend.main import app
from webapp.backend.routers import chat as chat_router

# O login falso vem do fixture autouse do conftest.py raiz: nada é gravado no app ao importar.
client = TestClient(app, raise_server_exceptions=True)

AVISO = {
    "id": 41, "kind": "makima_semana", "title": "Plano do fim de semana", "summary": "Resumo",
    "body": "Sexta livre, sábado churrasco.", "source_ref": "fechamento-sexta",
    "created_at": "2026-12-11T21:05:00+00:00",
}


@pytest.fixture(autouse=True)
def _hermes_ligado(monkeypatch):
    monkeypatch.setattr(chat_threads.config, "HERMES_API_URL", "http://hermes.test")
    monkeypatch.setattr(chat_router.config, "HERMES_API_URL", "http://hermes.test")


def _resp(status: int, body: dict | None = None) -> httpx.Response:
    return httpx.Response(status, json=body or {}, request=httpx.Request("GET", "http://hermes.test"))


# ─── funções puras ────────────────────────────────────────────────────────────

def test_ids_da_conversa():
    assert chat_threads.thread_id_for(41) == "aviso-41"
    assert chat_threads.session_id_for(41) == "app-aviso-41"
    assert chat_threads.notification_id_from_thread("aviso-41") == 41


@pytest.mark.parametrize("ruim", ["", "aviso-", "aviso-x", "aviso-1; DROP", "outro-3", "../aviso-1"])
def test_thread_id_malformado_e_recusado(ruim):
    assert chat_threads.notification_id_from_thread(ruim) is None


def test_contexto_leva_id_titulo_e_corpo():
    ctx = chat_threads.contexto_do_aviso(AVISO)
    assert ctx.startswith("[Sobre o aviso #41 «Plano do fim de semana»: Sexta livre")
    assert ctx.endswith("]\n\n")


def test_contexto_corta_corpo_gigante():
    ctx = chat_threads.contexto_do_aviso({**AVISO, "body": "x" * 50000})
    assert len(ctx) < chat_threads._MAX_CONTEXTO + 200


def test_escolhe_sessao_do_cron_pelo_titulo_e_horario():
    sessoes = [
        {"id": "nova", "title": "fechamento-sexta · Dec 18 18:00", "started_at": 3000},
        {"id": "certa", "title": "fechamento-sexta · Dec 11 18:00", "started_at": 2000},
        {"id": "outra", "title": "auditoria-domingo · Dec 11 19:00", "started_at": 2500},
    ]
    assert chat_threads.escolher_sessao_de_origem(sessoes, "fechamento-sexta", 2500) == "certa"
    # sem horário do aviso: a mais recente
    assert chat_threads.escolher_sessao_de_origem(sessoes, "fechamento-sexta", None) == "nova"
    assert chat_threads.escolher_sessao_de_origem(sessoes, "nao-existe", 2500) is None


# ─── open_thread ──────────────────────────────────────────────────────────────

def test_open_thread_reabre_se_a_sessao_ja_existe():
    with patch.object(chat_threads.httpx, "get", return_value=_resp(200)), \
         patch.object(chat_threads.httpx, "post") as post:
        info = chat_threads.open_thread(AVISO)
    assert info == {"thread_id": "aviso-41", "session_id": "app-aviso-41", "mode": "existing"}
    post.assert_not_called()


def test_open_thread_faz_fork_da_sessao_de_origem():
    def fake_get(url, **kw):
        if url.endswith("/api/sessions/app-aviso-41"):
            return _resp(404)
        return _resp(200, {"data": [{"id": "cron_x", "title": "fechamento-sexta · Dec 11 18:00", "started_at": 1}]})

    with patch.object(chat_threads.httpx, "get", side_effect=fake_get), \
         patch.object(chat_threads.httpx, "post", return_value=_resp(201)) as post:
        info = chat_threads.open_thread(AVISO)
    assert info["mode"] == "fork"
    url = post.call_args.args[0]
    assert url == "http://hermes.test/api/sessions/cron_x/fork"
    assert post.call_args.kwargs["json"]["id"] == "app-aviso-41"


def test_open_thread_sem_origem_cria_sessao_vazia():
    def fake_get(url, **kw):
        return _resp(404) if "app-aviso" in url else _resp(200, {"data": []})

    with patch.object(chat_threads.httpx, "get", side_effect=fake_get), \
         patch.object(chat_threads.httpx, "post", return_value=_resp(201)) as post:
        info = chat_threads.open_thread({**AVISO, "source_ref": None})
    assert info["mode"] == "empty"
    assert post.call_args.args[0] == "http://hermes.test/api/sessions"


def test_open_thread_409_e_tratado_como_existente():
    with patch.object(chat_threads.httpx, "get", side_effect=lambda u, **k: _resp(404) if "app-aviso" in u else _resp(200, {"data": []})), \
         patch.object(chat_threads.httpx, "post", return_value=_resp(409)):
        assert chat_threads.open_thread(AVISO)["mode"] == "existing"


def test_open_thread_erro_do_hermes_levanta():
    with patch.object(chat_threads.httpx, "get", side_effect=lambda u, **k: _resp(404) if "app-aviso" in u else _resp(200, {"data": []})), \
         patch.object(chat_threads.httpx, "post", return_value=_resp(500)):
        with pytest.raises(RuntimeError):
            chat_threads.open_thread(AVISO)


def test_open_thread_hermes_fora_do_ar_levanta():
    with patch.object(chat_threads.httpx, "get", side_effect=httpx.ConnectError("sem rota")):
        with pytest.raises(RuntimeError):
            chat_threads.open_thread(AVISO)


# ─── endpoints ────────────────────────────────────────────────────────────────

def test_threads_aviso_inexistente_404():
    with patch("notifications.store.get", return_value=None):
        assert client.post("/api/chat/threads", json={"notification_id": 999}).status_code == 404


def test_threads_abre_e_devolve_titulo():
    with patch("notifications.store.get", return_value=AVISO), \
         patch.object(chat_router.chat_threads, "open_thread", return_value={"thread_id": "aviso-41", "session_id": "app-aviso-41", "mode": "fork"}):
        r = client.post("/api/chat/threads", json={"notification_id": 41})
    assert r.status_code == 200
    assert r.json() == {"thread_id": "aviso-41", "session_id": "app-aviso-41", "mode": "fork",
                        "title": "Plano do fim de semana", "kind": "makima_semana"}


def test_threads_hermes_fora_vira_502():
    with patch("notifications.store.get", return_value=AVISO), \
         patch.object(chat_router.chat_threads, "open_thread", side_effect=RuntimeError("x")):
        assert client.post("/api/chat/threads", json={"notification_id": 41}).status_code == 502


def test_threads_status_diz_se_ja_existe():
    with patch.object(chat_router.chat_store, "thread_has_messages", return_value=True):
        assert client.get("/api/chat/threads/41").json() == {"thread_id": "aviso-41", "exists": True}


def _sse_ok() -> bytes:
    frame = f"data: {json.dumps({'choices': [{'delta': {'content': 'Porque sim.'}}]})}\n\n"
    return (frame + "data: [DONE]\n\n").encode()


def _rodar_stream(payload: dict, *, ja_tem_mensagens: bool):
    """Chama /stream com o Hermes simulado; devolve (resposta, o que o Hermes recebeu, o que foi gravado)."""
    seen: dict = {}
    saved: list[tuple] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen["session"] = req.headers.get("x-hermes-session-id")
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, content=_sse_ok(), headers={"content-type": "text/event-stream"})

    transport = httpx.MockTransport(handler)

    @contextlib.contextmanager
    def fake_stream(method, url, **kw):
        with httpx.Client(transport=transport) as c, c.stream(method, url, **kw) as resp:
            yield resp

    with patch("notifications.store.get", return_value=AVISO), \
         patch.object(chat_router.httpx, "stream", fake_stream), \
         patch.object(chat_router.chat_threads, "open_thread", return_value={"mode": "fork"}), \
         patch.object(chat_router.chat_store, "thread_has_messages", return_value=ja_tem_mensagens), \
         patch.object(chat_router.chat_store, "add_message", side_effect=lambda *a, **k: saved.append((a, k)) or len(saved)), \
         patch.object(chat_router.chat_store, "session_anchor", return_value=("2026-12-11", 5)):
        r = client.post("/api/chat/stream", json=payload)
    return r, seen, saved


def test_stream_da_conversa_usa_a_sessao_do_aviso_e_poe_contexto_na_primeira_mensagem():
    r, seen, saved = _rodar_stream({"message": "por que sugeriu isso?", "thread_id": "aviso-41"}, ja_tem_mensagens=False)
    assert r.status_code == 200
    assert seen["session"] == "app-aviso-41"
    # o Hermes recebe o contexto + a pergunta; o histórico do app guarda só a pergunta
    assert seen["body"]["messages"][0]["content"].startswith("[Sobre o aviso #41")
    assert seen["body"]["messages"][0]["content"].endswith("por que sugeriu isso?")
    assert saved[0][0][2] == "por que sugeriu isso?" and saved[0][1]["thread_id"] == "aviso-41"
    assert saved[1][0][1] == "assistant" and saved[1][1]["thread_id"] == "aviso-41"


def test_stream_da_conversa_nao_repete_contexto_nas_seguintes():
    _, seen, _ = _rodar_stream({"message": "e sábado?", "thread_id": "aviso-41"}, ja_tem_mensagens=True)
    assert seen["body"]["messages"][0]["content"] == "e sábado?"


def test_stream_thread_id_invalido_422():
    with patch.object(chat_router.chat_store, "add_message") as add:
        r = client.post("/api/chat/stream", json={"message": "oi", "thread_id": "aviso-x"})
    assert r.status_code == 422
    add.assert_not_called()


def test_stream_aviso_anexado_no_chat_do_dia_vai_de_contexto():
    r, seen, saved = _rodar_stream({"message": "lança esse?", "about_notification_id": 41}, ja_tem_mensagens=False)
    assert r.status_code == 200
    # continua na sessão DO DIA (não na do aviso)
    assert seen["session"] == "app:test@example.com:2026-12-11:5"
    assert seen["body"]["messages"][0]["content"].startswith("[Sobre o aviso #41")
    assert saved[0][0][2] == "lança esse?" and saved[0][1].get("thread_id") is None


def test_stream_aviso_anexado_inexistente_404():
    with patch("notifications.store.get", return_value=None), \
         patch.object(chat_router.chat_store, "add_message") as add:
        r = client.post("/api/chat/stream", json={"message": "oi", "about_notification_id": 999})
    assert r.status_code == 404
    add.assert_not_called()


# ─── fotos na mensagem (spec 099) ─────────────────────────────────────────────

def test_foto_protegida_e_recusada_antes_de_gravar():
    from agents.kurisu.notes import attachments

    pid = "0" * 8 + "-0000-4000-8000-" + "0" * 12
    row = {"id": pid, "private": True, "gcs_key": "x"}
    with patch.object(attachments, "_find", return_value=row), patch.object(attachments, "_bucket") as bucket, \
            patch.object(chat_router.chat_store, "add_message") as grava:
        resp = client.post("/api/chat/stream", json={"message": "olha", "images": [pid]})
    assert resp.status_code == 400
    bucket.assert_not_called()
    grava.assert_not_called()
