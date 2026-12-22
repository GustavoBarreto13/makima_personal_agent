"""Exportador (.apkg/.colpkg/CSV/JSON), manutenção (check database/media) e treino sem contar respostas (spec 089).

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

import csv
import io
import json
import sqlite3
import zipfile
from pathlib import Path

import pytest

from tests.agents.test_kurisu_cards_browser import (  # noqa: F401 (fixtures compartilhadas)
    _banco, _cid, _cloze, _deck, _note, _rows, _set, pytestmark, t,
)

BASE = "/api/kurisu/cards"
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def env(t, tmp_path, monkeypatch):
    """Mídia em memória, catálogo vazio e staging temporário."""
    from agents.db import run_dml
    from agents.kurisu.cards import media

    run_dml("TRUNCATE anki_note_media, anki_media RESTART IDENTITY CASCADE")
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp_path / "staging"))
    storage = media.MemoryStorage()
    media.set_storage(storage)
    yield tmp_path, storage
    media.set_storage(None)


def _store(name, data=PNG):
    from agents.kurisu.cards import media

    result = media.store_media(data, name)
    assert result["status"] == "ok", result
    return result["media"]["filename"]


def _export(fn, *args, **kwargs):
    result = fn(*args, **kwargs)
    assert result["status"] == "ok", result
    return Path(result["path"])


def _wipe():
    from agents.db import run_dml

    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_note_revisions, anki_cards, anki_notes, anki_decks,"
            " anki_media RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid IS NULL OR anki_mid > 0")


def _reimport(path, **kwargs):
    from agents.kurisu.cards import importer

    preview = importer.preview_apkg(path, path.name)
    assert preview["status"] == "ok", preview
    done = importer.commit_apkg(preview["import_token"], **kwargs)
    assert done["status"] == "ok", done
    return done


def _snapshot():
    """O que precisa sobreviver a exportar e reimportar."""
    notes = _rows("SELECT n.guid, n.fields, n.kurisu_notes, n.tags, t.name AS type FROM anki_notes n"
                  " JOIN anki_notetypes t ON t.id = n.notetype_id WHERE n.deleted_at IS NULL ORDER BY n.guid")
    cards = _rows("SELECT n.guid, c.template_ord, d.name AS deck, c.queue, c.reps, c.lapses, c.flag FROM anki_cards c"
                  " JOIN anki_notes n ON n.id = c.note_id JOIN anki_decks d ON d.id = c.deck_id"
                  " WHERE c.deleted_at IS NULL ORDER BY n.guid, c.template_ord")
    return notes, cards


def _collection(path, tmp):
    with zipfile.ZipFile(path) as z:
        (tmp / "col.sqlite").write_bytes(z.read("collection.anki21"))
        return json.loads(z.read("media")), sqlite3.connect(tmp / "col.sqlite")


def _build(t):
    """Baralho Pai::Filho com mídia, cloze, anotações, um card revisado, um suspenso e um fora do baralho."""
    from agents.db import run_dml

    name = _store("gato.png")
    a = _note(t, f'gato <img src="{name}">', "neko", deck="Pai::Filho", tags=["animal", "n5"])
    b = _note(t, "{{c1::um}} {{c2::dois}}", "extra", deck="Pai", notetype=_cloze(t))
    _note(t, "fora", "x", deck="Outro")
    run_dml("UPDATE anki_notes SET kurisu_notes = 'mnemônico' WHERE id = %s", (a["id"],))
    assert t.record_review(_cid(a), rating=4)["status"] == "ok"
    t.set_card_flag(_cid(a), 2)
    t.suspend_card(_cid(b, 1))
    return a, b


@pytest.mark.parametrize("reset", [False, True])
def test_apkg_roundtrip(t, env, reset):
    from agents.kurisu.cards import exporter

    tmp, storage = env
    _build(t)
    deck = _deck(t, "Pai")
    path = _export(exporter.export_package, deck)
    notes, cards = _snapshot()
    keep = {c["guid"] for c in cards if c["deck"].startswith("Pai")}
    _wipe()
    done = _reimport(path, reset_scheduling=reset)
    assert done["notes_created"] == 2 and done["cards_created"] == 3 and done["media_imported"] == 1, done
    new_notes, new_cards = _snapshot()
    assert new_notes == [n for n in notes if n["guid"] in keep]
    expected = [c for c in cards if c["guid"] in keep]
    if reset:
        assert [(c["guid"], c["deck"]) for c in new_cards] == [(c["guid"], c["deck"]) for c in expected]
        assert {c["queue"] for c in new_cards} == {"new"}
    else:
        assert new_cards == expected
        assert _rows("SELECT COUNT(*) AS n FROM anki_revlog")[0]["n"] == 1


def test_apkg_without_scheduling_is_all_new(t, env):
    from agents.kurisu.cards import exporter

    tmp, _ = env
    _build(t)
    manifest, conn = _collection(_export(exporter.export_package, _deck(t, "Pai"), scheduling=False), tmp)
    assert list(manifest.values()) == ["gato.png"]
    assert {tuple(r) for r in conn.execute("SELECT type, queue, reps, ivl FROM cards")} == {(0, 0, 0, 0)}
    assert conn.execute("SELECT COUNT(*) FROM revlog").fetchone()[0] == 0


def test_lent_cards_export_to_home_deck_and_colpkg_takes_everything(t, env):
    from agents.kurisu.cards import exporter, filtered

    tmp, _ = env
    _build(t)
    assert filtered.create_filtered("Foco", query="")["status"] == "ok"
    path = _export(exporter.export_package, None)
    assert path.suffix == ".colpkg"
    _, conn = _collection(path, tmp)
    decks = [d["name"] for d in json.loads(conn.execute("SELECT decks FROM col").fetchone()[0]).values()]
    assert {"Pai", "Pai::Filho", "Outro"} <= set(decks) and "Foco" not in decks
    assert conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 4


def test_template_media_and_missing_media(t, env):
    from agents.db import run_dml
    from agents.kurisu.cards import exporter

    tmp, storage = env
    _store("_fonte.png", PNG + b" ")
    a = _note(t, 'x <img src="sumiu.png">')
    run_dml("UPDATE anki_notetypes SET css = css || ' @font-face{src:url(_fonte.png)}' WHERE anki_mid = -1")
    try:
        result = exporter.export_package(_deck(t, "D"))
        assert any("sumiu.png" in w for w in result["warnings"]), result
        manifest, _ = _collection(Path(result["path"]), tmp)
        assert list(manifest.values()) == ["_fonte.png"]
    finally:
        run_dml("UPDATE anki_notetypes SET css = split_part(css, ' @font-face', 1) WHERE anki_mid = -1")
    assert a


def test_user_notetype_is_reused_on_reimport(t, env):
    from agents.kurisu.cards import exporter

    made = t.create_notetype("Meu", [{"name": "A"}, {"name": "B"}],
                             [{"name": "c", "qfmt": "{{A}}", "afmt": "{{B}}"}])["notetype"]
    assert t.create_note(made["id"], {"A": "1", "B": "2"}, _deck(t, "D"))["status"] == "ok"
    path = _export(exporter.export_package, _deck(t, "D"))
    before = _rows("SELECT COUNT(*) AS n FROM anki_notetypes")[0]["n"]
    done = _reimport(path)
    assert done["notes_kept"] == 1 and done["notetypes_created"] == 0, done
    assert _rows("SELECT COUNT(*) AS n FROM anki_notetypes")[0]["n"] == before


def test_csv_and_json(t, env):
    from agents.kurisu.cards import exporter

    _build(t)
    _note(t, "=1+1", "b", deck="Pai")
    text = _export(exporter.export_csv, _deck(t, "Pai")).read_text("utf-8")
    lines = [x for x in text.splitlines() if not x.startswith("#")]
    rows = list(csv.DictReader(io.StringIO("\n".join(lines))))
    assert len(rows) == 3 and {"guid", "tipo", "baralho", "Frente", "Texto", "Kurisu Notes", "etiquetas"} <= set(rows[0])
    assert " =1+1" in [r["Frente"] for r in rows]  # não vira fórmula na planilha
    data = json.loads(_export(exporter.export_json, _deck(t, "Pai")).read_text("utf-8"))
    assert len(data["notes"]) == 3 and len(data["revlog"]) == 1 and data["notetypes"] and data["decks"]


def test_export_routes(t, env):
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    _build(t)
    deck = _deck(t, "Pai")
    assert TestClient(app).get(f"{BASE}/export/{deck}.apkg").status_code == 401
    app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
    try:
        client = TestClient(app)
        for url in (f"export/{deck}.apkg", "export/collection.colpkg", f"export/{deck}.csv", f"export/{deck}.json"):
            response = client.get(f"{BASE}/{url}")
            assert response.status_code == 200 and "attachment" in response.headers["content-disposition"], url
        assert client.get(f"{BASE}/export/999999.apkg").status_code == 404
    finally:
        app.dependency_overrides.pop(require_user, None)


# ── treino ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_training_mode_does_not_count_reps(t, env):
    from agents.kurisu.cards import filtered

    card = _cid(_note(t))
    assert filtered.create_filtered("F", query="", reschedule=False)["status"] == "ok"
    for rating in (1, 3):
        assert t.record_review(card, rating=rating)["status"] == "ok"
    assert _rows("SELECT reps FROM anki_cards WHERE id = %s", card)[0]["reps"] == 0
    assert t.undo_last_review(card_id=card)["status"] == "ok"
