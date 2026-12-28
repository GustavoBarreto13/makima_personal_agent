"""Avisos, foco, silêncio e trava (spec 100) contra um PostgreSQL descartável.

Protege o que a pessoa não consegue conferir sozinha: aviso resolvido não grava de novo, "Depois" repete uma vez, o silêncio de um
aparelho não muda os outros, agente trancado não aparece nem em quantidade e a liberação do código serve uma vez só.

Execute com:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
    pytest tests/test_notice_focus_lock.py -v
"""

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agents.db import run_dml, run_select
from agents.kaguya import tools_focus
from notifications import prefs, schema, store
from scheduler import notify_channels as nc
from tests.agents.db_testing import banco_temporario
from tests.agents.komi_testing import SCHEMAS_COMPLETOS
from webapp.backend import push_actions as pa
from webapp.backend.deps import require_user
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

client = TestClient(app, raise_server_exceptions=True)
CELULAR, TABLET, PC = "cel", "tab", "pc"


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco temporário com tarefas, avisos e aparelhos"""
    with banco_temporario("avisos_pytest", [*SCHEMAS_COMPLETOS, "notifications/schema_pg.sql", "webapp/backend/schema_pg.sql"]):
        schema._READY = False
        yield
    schema._READY = False


@pytest.fixture(autouse=True)
def limpo():
    """Três aparelhos da mesma conta e nenhum aviso"""
    for tabela in ("notifications", "notification_device_prefs", "focus_sessions", "tasks", "push_devices", "mobile_devices"):
        run_dml(f"DELETE FROM {tabela}")
    for ident, plataforma in ((CELULAR, "android"), (TABLET, "android"), (PC, "windows")):
        run_dml("INSERT INTO mobile_devices (id, email, name, platform, refresh_hash) VALUES (%s, 'eu@exemplo.com', %s, %s, 'x')", (ident, ident, plataforma))
    yield
    app.dependency_overrides.clear()


def como(aparelho: str) -> None:
    """Fazer os próximos pedidos na sessão deste aparelho"""
    app.dependency_overrides[require_user] = lambda: {"email": "eu@exemplo.com", "name": "Eu", "did": aparelho}


def tarefa(titulo: str = "Revisar a proposta") -> int:
    """Criar uma tarefa e devolver o id"""
    from agents.kaguya.tools_tasks import create_task

    feita = create_task(title=titulo)
    return feita.get("id") or feita["task"]["id"]


def aviso(assunto: str | None = None, **mudancas) -> int:
    """Gravar um aviso na Central"""
    return store.record(**{"kind": "reminder", "title": "Aviso", "body": "Oi", "agent": "kaguya", "subject": assunto, **mudancas})


def tocar(kind: str, ident, acao: str):
    """Tocar num botão do aviso"""
    return client.post("/api/push/action", json={"token": pa.sign_action_token(ident, kind), "action": acao})


def test_concluir_pelo_aviso_resolve_retira_e_o_desfazer_reabre():
    t = tarefa()
    acao = {"kind": "task", "id": t, "actions": ["complete"]}
    aviso(f"task:{t}", action=acao)
    with patch("notifications.withdraw.withdraw") as retirou:
        feito = tocar("task", t, "complete").json()
        # Aviso antigo: diz que já foi e não grava de novo
        assert tocar("task", t, "complete").json()["status"] == "done_before"
        assert tocar("task", t, "tomorrow").json()["status"] == "done_before"
    retirou.assert_called_once_with(f"task:{t}")
    assert store.list_("all")["items"][0]["resolved"]
    desfeito = client.post("/api/push/action", json={"token": feito["undo_token"], "action": feito["undo_action"]})
    assert desfeito.status_code == 200, desfeito.text
    assert store.list_("all", state="decision")["items"][0]["subject"] == f"task:{t}"


def test_depois_repete_uma_vez_e_pode_ser_desfeito():
    n = aviso(kind="akane_em_cartaz", agent="komi")
    feito = tocar("notice", n, "snooze_notice").json()
    assert client.post("/api/push/action", json={"token": feito["undo_token"], "action": "notice_undo"}).status_code == 200
    assert tocar("notice", n, "snooze_notice").json()["status"] == "ok"
    run_dml("UPDATE notifications SET remind_at = NOW() - interval '1 minute' WHERE id = %s", (n,))
    with patch.object(nc, "_send_push", return_value=True) as push:
        assert (nc.send_postponed(), nc.send_postponed()) == (1, 0)
    assert "snooze_notice" not in push.call_args.args[4]["actions"]
    assert tocar("notice", n, "snooze_notice").json()["status"] == "done_before"


def test_central_junta_por_assunto_e_mostra_as_decisoes():
    acao = {"kind": "task", "id": 1, "actions": ["complete"]}
    aviso("task:1", action=acao), aviso("task:1", action=acao), aviso()
    como(CELULAR)
    juntos = client.get("/api/notifications?group=subject").json()["items"]
    assert [i["more"] for i in juntos] == [0, 1]
    assert [i["decision"] for i in juntos] == [False, True]
    assert len(client.get("/api/notifications?state=decision&group=subject").json()["items"]) == 1


def test_silencio_e_tipo_desligado_valem_so_neste_aparelho(monkeypatch):
    for ident in (CELULAR, TABLET):
        run_dml("INSERT INTO push_devices (id, fcm_token, mobile_device_id) VALUES (%s, %s, %s)", (f"p-{ident}", f"fcm-{ident}", ident))
    como(CELULAR)
    assert client.put("/api/notifications/device-prefs", json={"kinds": {"inventado": False}}).status_code == 400
    client.put("/api/notifications/device-prefs", json={"kinds": {"lucy_digest": False}, "quiet_minutes": 60})
    assert prefs.muted_devices("lucy_digest") == {CELULAR} == prefs.muted_devices("akane_em_cartaz")
    assert prefs.muted_devices("reminder", timed=True) == set()          # lembrete com hora passa pelo silêncio
    monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", "{}")
    with patch.object(nc, "_firebase_app", return_value=object()), patch.object(nc, "_fcm_multicast", return_value=[(True, False)]) as fcm:
        nc._send_push("Oi", "Oi", None, "lucy", kind="lucy_digest")
    assert fcm.call_args.args[0] == [f"fcm-{TABLET}"]
    client.put("/api/notifications/device-prefs", json={"kinds": {"quiet_all": True}})
    assert prefs.muted_devices("reminder", timed=True) == {CELULAR}
    client.put("/api/notifications/device-prefs", json={"quiet_minutes": 0})
    assert client.get("/api/notifications/device-prefs").json()["quiet_until"] is None


def test_agente_trancado_nao_aparece_nem_em_quantidade():
    tarefa("Assunto secreto")
    como(CELULAR)
    assert "Assunto secreto" in client.get("/api/hub/search?q=secreto").text
    trancado = client.get("/api/hub/search?q=secreto&hide=kaguya").json()
    assert "Assunto secreto" not in str(trancado) and not any(g.get("agent") == "kaguya" for g in trancado.get("results", []))
    hoje = client.get("/api/hub/today?hide=kaguya,nami").json()
    assert not {"kaguya_hoje", "nami_livre"} & {k for k, v in hoje["numbers"].items() if v}
    assert hoje["first_steps"] == [] and "Assunto secreto" not in str(hoje)


def test_liberar_o_codigo_so_por_outro_aparelho_e_uma_vez():
    como(CELULAR)
    assert client.post(f"/api/devices/{CELULAR}/unlock").status_code == 403
    assert client.post("/api/devices/me/unlock/use").status_code == 404
    como(PC)
    assert client.post("/api/devices/outro/unlock").status_code == 404
    assert client.post(f"/api/devices/{CELULAR}/unlock").status_code == 200
    como(CELULAR)
    assert [client.post("/api/devices/me/unlock/use").status_code for _ in range(2)] == [200, 404]


def test_foco_pelo_aviso_mais_cinco_minutos_e_nome_da_atividade():
    t = tarefa()
    feito = tocar("task", t, "focus").json()
    assert feito["focus"]["ends_at"] and tocar("task", t, "focus").json()["status"] == "done_before"
    assert client.post("/api/push/action", json={"token": feito["undo_token"], "action": "focus_undo"}).status_code == 200
    assert tools_focus.get_active_session() is None

    livro = run_select("INSERT INTO books (id, title, status) VALUES ('livro-1', 'Frieren', 'lendo') RETURNING id")[0]["id"]
    s = tools_focus.start_session(None, None, 1, 5, activity={"kind": "book", "ref": str(livro)})
    assert s["activity"]["name"] == "Frieren"
    assert tools_focus.extend_session(s["id"])["duration_planned_min"] >= 5
    assert tools_focus.finish_session(s["id"])["suggest"] == {"label": "Registrar leitura", "href": f"/frieren/livro/{livro}"}
