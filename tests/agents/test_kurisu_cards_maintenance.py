"""Check Database e Check Media (spec 089, T046): relatório, correção só com aprovação e Desfazer."""

import uuid

import pytest

from agents.db import run_dml
from tests.agents.test_kurisu_cards_browser import (  # noqa: F401 (fixtures compartilhadas)
    _banco, _cid, _deck, _note, _rows, pytestmark, t,
)
from tests.agents.test_kurisu_cards_exporter import BASE, PNG, _store, env  # noqa: F401


@pytest.fixture
def m(t, env):
    from agents.kurisu.cards import maintenance

    return maintenance


def _card(card_id):
    return _rows("SELECT * FROM anki_cards WHERE id = %s", card_id)[0]


def _codes(report):
    return {i["code"]: i["count"] for i in report["issues"]}


def _age_media(*filenames):
    """Envelhece mídias além da carência para que possam contar como órfãs nos testes."""
    run_dml("UPDATE anki_media SET created_at = NOW() - INTERVAL '48 hours' WHERE filename = ANY(%s)", (list(filenames),))


def test_healthy_database_has_no_issues(t, m):
    _note(t)
    assert m.check_database()["issues"] == []
    assert m.fix_database(approved=True)["revision_id"] is None


def test_database_problems_fix_needs_approval_and_undo(t, m):
    a, b, c, d = (_note(t, x) for x in ("a", "b", "c", "d"))
    dead = _deck(t, "Morto")
    run_dml("UPDATE anki_cards SET deck_id = %s WHERE id = %s", (dead, _cid(a)))
    run_dml("UPDATE anki_decks SET deleted_at = NOW() WHERE id = %s", (dead,))
    run_dml("UPDATE anki_notes SET deleted_at = NOW() WHERE id = %s", (b["id"],))
    run_dml("UPDATE anki_cards SET queue = 'review', due_at = NULL WHERE id = %s", (_cid(c),))
    run_dml("UPDATE anki_cards SET deleted_at = NOW() WHERE id = %s", (_cid(d),))
    before = [_card(_cid(n)) for n in (a, b, c)]
    report = m.check_database()
    assert _codes(report) == {"card_in_deleted_deck": 1, "card_of_deleted_note": 1, "card_without_due": 1,
                              "note_without_cards": 1}, report
    assert m.fix_database()["approval_required"] is True
    assert [_card(_cid(n)) for n in (a, b, c)] == before
    fixed = m.fix_database(approved=True)
    assert fixed["status"] == "ok" and fixed["fixed"] == 4, fixed
    assert m.check_database()["issues"] == []
    home = _rows("SELECT name, deleted_at FROM anki_decks WHERE id = %s", _card(_cid(a))["deck_id"])[0]
    assert home == {"name": "Recuperados", "deleted_at": None}
    assert _card(_cid(b))["deleted_at"] and _card(_cid(c))["due_at"]
    assert m.undo_maintenance(fixed["revision_id"])["status"] == "ok"
    assert _codes(m.check_database()) == _codes(report)
    assert m.undo_maintenance(fixed["revision_id"])["duplicate"] is True
    m.fix_database(approved=True)  # deixa o banco são para a invariante do fim do teste


def test_undo_keeps_what_changed_later(t, m):
    a = _note(t)
    run_dml("UPDATE anki_cards SET queue = 'review', due_at = NULL WHERE id = %s", (_cid(a),))
    fixed = m.fix_database(approved=True)
    run_dml("UPDATE anki_cards SET due_at = '2030-01-01' WHERE id = %s", (_cid(a),))
    undone = m.undo_maintenance(fixed["revision_id"])
    assert undone["kept"] == 1 and _card(_cid(a))["due_at"].year == 2030


def test_media_check_and_cleanup(t, m):
    used, orphan, font = _store("usado.png"), _store("orfao.png", PNG + b"1"), _store("_fonte.png", PNG + b"2")
    trashed = _store("lixeira.png", PNG + b"3")
    _age_media(used, orphan, font, trashed)
    _note(t, f'<img src="{used}"><img src="falta.png">')
    gone = _note(t, f'<img src="{trashed}">')
    assert t.delete_note(gone["id"])["status"] == "ok"
    report = m.check_media()
    assert [x["filename"] for x in report["orphans"]] == [orphan], report
    assert [x["filename"] for x in report["missing"]] == ["falta.png"]
    assert m.cleanup_media()["approval_required"] is True
    assert m.cleanup_media([used, font], approved=True)["status"] == "error"  # em uso / fonte: recusa
    done = m.cleanup_media(approved=True)
    assert done["removed"] == 1 and not _rows("SELECT 1 FROM anki_media WHERE filename = %s", orphan)
    assert m.undo_maintenance(done["revision_id"])["status"] == "ok"
    from agents.kurisu.cards import media

    assert media.read_media(orphan)["status"] == "ok"
    assert m.undo_maintenance(done["revision_id"])["duplicate"] is True


def test_media_undo_conflicts_when_name_was_reused(t, m):
    orphan = _store("orfao.png")
    _age_media(orphan)
    done = m.cleanup_media(approved=True)
    _store("orfao.png", PNG + b"outro")
    assert m.undo_maintenance(done["revision_id"])["status"] == "conflict"
    assert orphan


def test_recent_unreferenced_media_is_protected_by_grace_period(t, m):
    """Mídia recém-enviada sem nota salva ainda está na carência e não pode contar como órfã."""
    recent = _store("rascunho.png", PNG + b"novo")
    old = _store("antigo.png", PNG + b"velho")
    _age_media(old)
    report = m.check_media()
    assert [x["filename"] for x in report["orphans"]] == [old], report
    assert report["missing"] == []
    # Tentar limpar diretamente o arquivo recente também falha (ainda protegido pela carência).
    assert m.cleanup_media([recent], approved=True)["status"] == "error"
    done = m.cleanup_media(approved=True)
    assert done["removed"] == 1
    assert _rows("SELECT filename FROM anki_media") == [{"filename": recent}]
    # Passada a carência, o arquivo sem nota passa a aparecer como órfão e pode ser limpo.
    _age_media(recent)
    assert [x["filename"] for x in m.check_media()["orphans"]] == [recent]
    assert m.cleanup_media(approved=True)["removed"] == 1


def test_maintenance_routes(t, m):
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    assert TestClient(app).get(f"{BASE}/maintenance/database").status_code == 401
    app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
    try:
        client = TestClient(app)
        for kind in ("database", "media"):
            assert client.get(f"{BASE}/maintenance/{kind}").status_code == 200
        for url in ("database/fix", "media/cleanup"):
            body = client.post(f"{BASE}/maintenance/{url}", json={}).json()
            assert body["approval_required"] is True, body
        assert client.post(f"{BASE}/maintenance/undo", json={"revision_id": 999999}).status_code == 404
    finally:
        app.dependency_overrides.pop(require_user, None)


def test_repeating_maintenance_returns_same_revision(t, m):
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    note = _note(t)
    run_dml("UPDATE anki_cards SET queue = 'review', due_at = NULL WHERE id = %s", (_cid(note),))
    orphan = _store("orfao.png")
    _age_media(orphan)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
    try:
        client = TestClient(app)
        for url, extra in (("database/fix", {}), ("media/cleanup", {"filenames": [orphan]})):
            body = {"approved": True, "client_op_id": str(uuid.uuid4()), **extra}
            first = client.post(f"{BASE}/maintenance/{url}", json=body).json()
            again = client.post(f"{BASE}/maintenance/{url}", json=body).json()
            assert first["revision_id"] and first["duplicate"] is False, first
            assert again == {**first, "duplicate": True}, again
            # Depois do Desfazer, o pedido repetido não reaplica a ação.
            assert m.undo_maintenance(first["revision_id"])["status"] == "ok"
            assert client.post(f"{BASE}/maintenance/{url}", json=body).json() == {**first, "duplicate": True}
        reused = client.post(f"{BASE}/maintenance/media/cleanup", json=body | {"filenames": None})
        assert reused.status_code == 409, reused.text
        bad = client.post(f"{BASE}/maintenance/database/fix", json={"approved": True, "client_op_id": "x"})
        assert bad.status_code == 400, bad.text
    finally:
        app.dependency_overrides.pop(require_user, None)
    m.fix_database(approved=True)  # deixa o banco são


def test_cors_exposes_download_headers_only_to_known_origins(t, m):
    from fastapi.testclient import TestClient

    from webapp.backend.main import app

    client = TestClient(app)
    ok = client.get("/api/healthz", headers={"Origin": "https://localhost"})
    exposed = ok.headers["access-control-expose-headers"]
    assert "X-Export-Warnings" in exposed and "Content-Disposition" in exposed
    other = client.get("/api/healthz", headers={"Origin": "https://malicioso.example"})
    assert "access-control-allow-origin" not in other.headers


def test_noop_maintenance_registers_client_op_id(t, m):
    """Mesmo quando fix/cleanup não mudam nada, o client_op_id fica registrado para replay e conflito."""
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    note = _note(t)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
    try:
        client = TestClient(app)
        op_db = str(uuid.uuid4())
        first_db = client.post(f"{BASE}/maintenance/database/fix",
                               json={"approved": True, "client_op_id": op_db}).json()
        assert first_db == {"status": "ok", "duplicate": False, "fixed": 0, "issues": [], "revision_id": None}
        # Mesmo que surja um problema depois, repetir o mesmo client_op_id devolve o no-op original sem corrigir.
        run_dml("UPDATE anki_cards SET queue = 'review', due_at = NULL WHERE id = %s", (_cid(note),))
        again_db = client.post(f"{BASE}/maintenance/database/fix",
                               json={"approved": True, "client_op_id": op_db}).json()
        assert again_db == {**first_db, "duplicate": True}, again_db
        assert _card(_cid(note))["due_at"] is None
        assert client.post(f"{BASE}/maintenance/media/cleanup",
                           json={"approved": True, "client_op_id": op_db}).status_code == 409

        op_media = str(uuid.uuid4())
        first_media = client.post(f"{BASE}/maintenance/media/cleanup",
                                  json={"approved": True, "client_op_id": op_media}).json()
        assert first_media == {"status": "ok", "duplicate": False, "removed": 0, "orphans": [], "revision_id": None}
        # Mesmo que surja uma mídia órfã depois, repetir o mesmo client_op_id não a remove.
        orphan = _store("tardio.png", PNG + b"tardio")
        _age_media(orphan)
        again_media = client.post(f"{BASE}/maintenance/media/cleanup",
                                  json={"approved": True, "client_op_id": op_media}).json()
        assert again_media == {**first_media, "duplicate": True}, again_media
        assert _rows("SELECT filename FROM anki_media WHERE filename = %s", orphan) == [{"filename": orphan}]
        assert client.post(f"{BASE}/maintenance/media/cleanup",
                           json={"approved": True, "client_op_id": op_media, "filenames": [orphan]}).status_code == 409
        assert client.post(f"{BASE}/maintenance/database/fix",
                           json={"approved": True, "client_op_id": op_media}).status_code == 409
    finally:
        app.dependency_overrides.pop(require_user, None)
    m.fix_database(approved=True)  # deixa o banco são para a invariante do fim do teste
