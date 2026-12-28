"""Continuidade entre aparelhos (spec 103): ponto de leitura, conteúdo enviado, permissões e aviso segurado.

Execute com:
    export DATABASE_URL="postgresql://postgres:<senha>@127.0.0.1:<porta>/postgres"
    pytest tests/test_resume.py -v
"""

import os
import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from agents.db import run_dml, run_select
from notifications import desktop, prefs, store
from scheduler import notify_channels
from tests.agents.db_testing import banco_temporario
from webapp.backend import handoff, inbox_store, mobile_auth, resume
from webapp.backend.deps import require_user
from webapp.backend.main import app

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")
client = TestClient(app)
EMAIL = "dono@example.com"


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco temporário com as tabelas do site, do Caderno e dos avisos"""
    with banco_temporario("resume_pytest", ["webapp/backend/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql", "notifications/schema_pg.sql"]):
        inbox_store._ready = resume._ready = handoff._ready = False
        yield
        inbox_store._ready = resume._ready = handoff._ready = False


@pytest.fixture
def pair():
    """Um computador e um celular; `ask(aparelho, método, caminho)` pede em nome de um deles"""
    pc, _ = mobile_auth.create_device(EMAIL, "Dono", "PC", "windows")
    phone, _ = mobile_auth.create_device(EMAIL, "Dono", "Pixel")
    before = app.dependency_overrides.get(require_user)

    def ask(device, method, path, **kw):
        app.dependency_overrides[require_user] = lambda: {"email": EMAIL, "name": "Dono", "did": device}
        return client.request(method, f"/api/devices{path}", **kw)

    with patch.object(handoff, "warn_phone"):
        yield pc, phone, ask
    run_dml("DELETE FROM mobile_devices WHERE id = ANY(%(i)s)", {"i": [pc, phone]})
    app.dependency_overrides.pop(require_user, None)
    if before:
        app.dependency_overrides[require_user] = before


def _note(path: str) -> str:
    """Nota de teste, só com o que o ponto de leitura consulta"""
    ident = str(uuid.uuid4())
    run_dml("INSERT INTO kurisu_notes (id, path, title, title_norm, content_hash) VALUES (%(i)s, %(p)s, 'x', 'x', 'x')", {"i": ident, "p": path})
    return ident


def test_ponto_de_nota_vai_ao_outro_aparelho_e_o_privado_nao_e_gravado(pair):
    pc, phone, ask = pair
    note, secret = _note(f"a/{uuid.uuid4()}.md"), _note(f"Privado/{uuid.uuid4()}.md")
    here = {"pos": 900, "snippet": "Capítulo 3"}
    for ref in (note, secret):
        assert ask(pc, "PUT", "/resume", json={"kind": "note", "ref": ref, "position": here}).status_code == 204
    got = ask(phone, "GET", f"/resume?kind=note&ref={note}").json()
    assert (got["position"], got["device_name"]) == (here, "PC")
    assert ask(pc, "GET", f"/resume?kind=note&ref={note}").json() is None  # o próprio aparelho já lembra
    assert ask(phone, "GET", f"/resume?kind=note&ref={secret}").json() is None
    assert run_select("SELECT 1 FROM resume_points WHERE ref_id = %(r)s", {"r": secret}) == []
    assert ask(pc, "PUT", "/resume", json={"kind": "note", "ref": note, "position": {"message_id": 1}}).status_code == 422
    # Conversa sobre um aviso do diário também não deixa rastro.
    notice = store.record("reminder", "t", "m", agent="violet")
    assert ask(pc, "PUT", "/resume", json={"kind": "chat", "ref": f"aviso-{notice}", "position": {"message_id": 3}}).status_code == 204
    assert run_select("SELECT 1 FROM resume_points WHERE kind = 'chat'") == []


def _item(private: bool = False) -> str:
    """Item guardado na caixa de entrada"""
    ident = uuid.uuid4().hex
    inbox_store.add(EMAIL, ident, {"kind": "text", "title": "Artigo", "body": f"texto {ident}", "source": "", "private": private})
    return ident


def test_conteudo_enviado_se_abre_guarda_ou_vence_sem_se_perder(pair):
    pc, phone, ask = pair
    item, secret = _item(), _item(private=True)
    a = ask(pc, "POST", "/handoff", json={"to_device": phone, "inbox_id": item}).json()["id"]
    b = ask(pc, "POST", "/handoff", json={"to_device": phone, "inbox_id": secret}).json()["id"]
    first, second = ask(phone, "GET", "/handoff").json()["incoming"]
    assert (first["kind"], first["title"], first["inbox_id"], first["gone"]) == ("item", "Artigo", item, False)
    assert (second["title"], second["private"]) == ("", True)
    assert ask(phone, "POST", f"/handoff/{a}/save").status_code == 200
    run_dml("UPDATE device_handoffs SET expires_at = NOW() WHERE id = %(id)s", {"id": b})
    assert {s["id"]: s["status"] for s in ask(pc, "GET", "/handoff").json()["sent"]} == {a: "saved", b: "saved"}
    assert inbox_store.detail(EMAIL, secret)["status"] == "open"
    screen = ask(pc, "POST", "/handoff", json={"to_device": phone, "path": "/nami"}).json()["id"]
    assert ask(phone, "POST", f"/handoff/{screen}/save").status_code == 409  # tela não tem o que guardar


def test_permissao_tem_volta_e_quem_nao_recebe_conteudo_recusa(pair):
    pc, phone, ask = pair
    changed = ask(pc, "PATCH", f"/{phone}", json={"name": "Celular", "accepts_items": False}).json()
    assert changed["previous"] == {"name": "Pixel", "accepts_items": True}
    assert ask(pc, "POST", "/handoff", json={"to_device": phone, "inbox_id": _item()}).status_code == 409
    assert ask(pc, "POST", "/handoff", json={"to_device": phone, "path": "/nami"}).status_code == 201  # telas continuam
    assert ask(pc, "PATCH", "/de-outra-conta", json={"name": "x"}).status_code == 404
    ask(pc, "PATCH", f"/{phone}", json={"accepts_push": False})
    assert phone in prefs.muted_devices("reminder", timed=True)


def test_aviso_espera_no_computador_em_uso_e_vai_ao_celular_sem_resposta(pair):
    pc, phone, ask = pair
    ask(pc, "POST", "/active")
    assert run_select("SELECT active_at FROM mobile_devices WHERE id = %(i)s", {"i": pc})[0]["active_at"] is None  # opção desligada: nada gravado

    def notify(kind="komi_birthday"):
        with patch.object(desktop, "_focusing", return_value=False), patch.object(notify_channels, "_send_push", return_value=True) as push:
            notify_channels.send_notification("<b>Oi</b> 1 &lt; 2", ["push"], title="T", agent="komi", kind=kind)
        return push.call_count

    def later():
        with patch.object(notify_channels, "_send_push", return_value=True) as push:
            notify_channels.send_postponed()
        return push.call_args_list

    kind = next(k for k in prefs.KINDS if k not in ("reminder", "newsletter"))
    assert notify(kind) == 1
    ask(pc, "PUT", "/only-active", json={"on": True})
    assert notify(kind) == 1  # ligada, mas ninguém em uso
    ask(pc, "POST", "/active")
    assert (notify(kind), notify("reminder")) == (0, 1)
    assert later() == []
    run_dml("UPDATE notifications SET held_until = NOW() WHERE held_until IS NOT NULL")
    sent = later()
    assert len(sent) == 1 and sent[0].args[0] == "Oi 1 &lt; 2" and sent[0].args[4]["token"]
    # Lido no computador: não repete no celular.
    assert notify(kind) == 0
    run_dml("UPDATE notifications SET held_until = NOW(), read_at = NOW() WHERE held_until IS NOT NULL")
    assert later() == []
    # O computador saiu de cena para sempre: tudo volta a ir ao celular.
    client.delete(f"/api/devices/{pc}")
    assert notify(kind) == 1
