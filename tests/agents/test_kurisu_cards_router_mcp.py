"""Router HTTP dos flashcards (auth, fluxos, mídia) e tools MCP de leitura + registry, com PostgreSQL descartável."""

import io
import os

import pytest
from fastapi.testclient import TestClient

from agents.kurisu.cards import media
from tests.agents import _apkg_builder as B

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards"


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_router_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def env(_banco, tmp_path, monkeypatch):
    """Banco limpo, mídia em memória, staging temporário."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_media, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid = 555")
    monkeypatch.setenv("KURISU_CARDS_IMPORT_DIR", str(tmp_path / "staging"))
    media.set_storage(media.MemoryStorage())
    yield tmp_path
    media.set_storage(None)


@pytest.fixture
def client(env):
    """Cliente logado (login falso)."""
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def test_todas_as_rotas_exigem_sessao(env):
    """Sem login, cada rota do router responde 401 (nenhuma exceção)."""
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    app.dependency_overrides.pop(require_user, None)
    anon = TestClient(app, raise_server_exceptions=False)
    rotas = [(m, r.path) for r in app.routes if getattr(r, "path", "").startswith(BASE) for m in r.methods - {"HEAD", "OPTIONS"}]
    assert len(rotas) >= 22
    for metodo, caminho in rotas:
        resposta = anon.request(metodo, caminho.replace("{deck_id}", "1").replace("{preset_id}", "1").replace("{filename}", "a.png"))
        assert resposta.status_code == 401, (metodo, caminho)


def test_fluxo_decks_presets_config_fila_e_revisao(client):
    """CRUD de baralho/preset, config, fila e revisão com Undo pelo HTTP; erros viram 400/404/409."""
    deck = client.post(f"{BASE}/decks", json={"name": "Teste"}).json()["deck"]
    assert client.post(f"{BASE}/decks", json={"name": "Teste"}).status_code == 400
    assert client.get(f"{BASE}/decks/999999").status_code == 404
    assert client.patch(f"{BASE}/decks/{deck['id']}", json={"description_md": "oi"}).json()["deck"]["description_md"] == "oi"
    assert client.patch(f"{BASE}/decks/{deck['id']}", json={"inexistente": 1}).status_code == 422
    assert client.post(f"{BASE}/decks/{deck['id']}/override", json={"new_today": 3}).status_code == 200
    preset = client.post(f"{BASE}/presets", json={"name": "Meu", "new_per_day": 5}).json()["preset"]
    assert client.patch(f"{BASE}/presets/{preset['id']}", json={"desired_retention": 0.5}).status_code == 400
    assert client.get(f"{BASE}/presets").status_code == 200 and client.get(f"{BASE}/config").status_code == 200
    assert client.patch(f"{BASE}/config", json={"rollover_hour": 3}).json()["config"]["rollover_hour"] == 3
    client.patch(f"{BASE}/config", json={"rollover_hour": 4})
    from agents.kurisu.cards import tools
    nt = next(n["id"] for n in tools.list_notetypes()["notetypes"] if n["name"] == "Básico")
    card = tools.create_note(nt, {"Frente": "a", "Verso": "b"}, deck["id"])["note"]["cards"][0]
    queue = client.get(f"{BASE}/queue", params={"deck_id": deck["id"], "mode": "low_energy"}).json()
    assert queue["items"][0]["card_id"] == card["id"] and client.get(f"{BASE}/queue", params={"mode": "x"}).status_code == 422
    assert client.get(f"{BASE}/recovery-options").status_code == 200
    r = client.post(f"{BASE}/review", json={"card_id": card["id"], "rating": 3, "client_rev_id": "11111111-1111-4111-8111-111111111111"})
    assert r.status_code == 200 and r.json()["duplicate"] is False
    assert client.post(f"{BASE}/review", json={"card_id": card["id"], "rating": 3, "client_rev_id": "11111111-1111-4111-8111-111111111111"}).json()["idempotent_replay"] is True
    assert client.post(f"{BASE}/review", json={"card_id": card["id"], "rating": 1, "client_rev_id": "11111111-1111-4111-8111-111111111111"}).status_code == 409
    assert client.post(f"{BASE}/review", json={"card_id": card["id"], "rating": 9}).status_code == 422
    assert client.post(f"{BASE}/review/undo", json={"card_id": card["id"]}).status_code == 200
    assert client.delete(f"{BASE}/presets/{preset['id']}").status_code == 200
    assert client.delete(f"{BASE}/decks/{deck['id']}").status_code == 200


def test_importacao_preview_commit_e_reuso_de_token(client, env):
    """Upload multipart → preview (token) → commit; token reaproveitado = 404; lixo = 400."""
    pkg = B.build_v18(env / "k.apkg").read_bytes()
    prev = client.post(f"{BASE}/import/preview", files={"file": ("k.apkg", io.BytesIO(pkg), "application/octet-stream")}).json()
    assert prev["counts"]["notes"] == 3 and prev["counts"]["media"] == 4
    commit = client.post(f"{BASE}/import/commit", json={"import_token": prev["import_token"], "reset_scheduling": True})
    assert commit.status_code == 200 and commit.json()["notes_created"] == 3
    assert client.post(f"{BASE}/import/commit", json={"import_token": prev["import_token"]}).status_code == 404
    assert client.post(f"{BASE}/import/preview", files={"file": ("x.apkg", io.BytesIO(b"lixo"), "x/y")}).status_code == 400
    assert "Traceback" not in client.post(f"{BASE}/import/commit", json={"import_token": "../x"}).text


def test_midia_autenticada_headers_traversal_e_svg(client):
    """Servir mídia: nosniff, cache privado imutável; SVG vira download; traversal e inexistente falham."""
    png = media.store_media(B.PNG, "a.png")
    assert png["status"] == "ok"
    r = client.get(f"{BASE}/media/a.png")
    assert r.status_code == 200 and r.content == B.PNG and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "private, max-age=31536000, immutable"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>x()</script><rect width="1" height="1"/></svg>'
    up = client.post(f"{BASE}/media/upload", files={"file": ("io.svg", io.BytesIO(svg), "image/svg+xml")})
    assert up.status_code == 200
    s = client.get(f"{BASE}/media/io.svg")
    assert s.headers["content-disposition"].startswith("attachment") and b"script" not in s.content
    assert client.get(f"{BASE}/media/nao-existe.png").status_code == 404
    assert client.get(f"{BASE}/media/..evil.png").status_code == 400
    assert client.get(f"{BASE}/media/a%5Cb.png").status_code == 400
    assert client.post(f"{BASE}/media/upload", files={"file": ("x.png", io.BytesIO(b"<html>"), "image/png")}).status_code == 400


def test_tts_endpoint_usa_provedor_substituivel(client, monkeypatch):
    """POST /media/tts devolve a tag [sound:...] (provedor trocado por dublê, sem rede)."""
    class Fake(media.TtsProvider):
        def __init__(self, voices=None):
            self.voices = voices

        def voice_for(self, lang, voice=None):
            return "v"

        def synthesize(self, text, lang, voice=None):
            return B.MP3 + text.encode()

    monkeypatch.setattr(media, "EdgeTtsProvider", Fake)
    r = client.post(f"{BASE}/media/tts", json={"text": "食べる", "lang": "ja"})
    assert r.status_code == 200 and r.json()["tag"].startswith("[sound:tts_ja_")
    assert client.post(f"{BASE}/media/tts", json={"text": "x", "lang": "xx"}).status_code == 422


def test_tools_mcp_de_leitura_e_registry(client, env):
    """As 7 tools leem deck importado (furigana legível, mídias, FSRS em SP) e estão registradas como somente leitura."""
    from agents.kurisu.cards import importer, mcp_tools as m
    from mcp_servers.makima import registry

    importer.commit_apkg(importer.preview_apkg(B.build_v11(env / "k.apkg"), "k.apkg")["import_token"])
    decks = m.listar_decks_cards()["decks"]
    deck = next(d for d in decks if d["name"] == "Japonês::Kaishi 1.5k")
    assert deck["card_count"] == 3
    nt_id = m.ler_deck_cards(deck["id"], limite=2)
    assert nt_id["total"] == 3 and len(nt_id["cards"]) == 2 and "食(た)べる" in nt_id["cards"][0]["texto"]["Sentence"]
    card = m.ler_card(nt_id["cards"][0]["card_id"])["card"]
    assert card["midias"]["Audio"]["audio"] == ["word_a.mp3"] and card["midias"]["Pitch"]["images"] == ["pic.png"]
    assert m.inspecionar_notetype_cards(client.get(f"{BASE}/decks").json()["decks"][0]["id"] and 1)["status"] in ("ok", "error")
    assert m.buscar_cards("食べる1")["cards"] and m.buscar_cards("")["status"] == "error"
    assert m.buscar_cards("%")["cards"] == []  # curinga do LIKE é escapado
    assert m.listar_leeches_cards()["cards"] == []
    stats = m.estatisticas_cards()
    assert stats["total_cards"] == 3 and "streak" not in str(stats).lower()
    names = [f.__name__ for f in m.CARDS_READ_TOOLS]
    assert len(names) == 7 and all(f in registry.DOMAINS["kurisu"] for f in m.CARDS_READ_TOOLS)
    assert all(registry.tool_annotations(n).readOnlyHint is True for n in names)
