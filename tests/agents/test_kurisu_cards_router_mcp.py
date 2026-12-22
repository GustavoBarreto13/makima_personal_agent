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
    assert len(rotas) >= 30
    for metodo, caminho in rotas:
        resposta = anon.request(metodo, caminho.replace("{deck_id}", "1").replace("{preset_id}", "1").replace("{card_id}", "1").replace("{note_id}", "1").replace("{notetype_id}", "1").replace("{filename}", "a.png"))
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
    assert len(names) == 10 and all(f in registry.DOMAINS["kurisu"] for f in m.CARDS_READ_TOOLS)
    assert all(registry.tool_annotations(n).readOnlyHint is True for n in names)


def test_rotas_de_revisao_cards_notas_e_backlog(client):
    """Notetypes, card, enterrar/suspender/bandeira (card e nota) e plano de backlog pelo HTTP; erros viram 4xx."""
    from agents.kurisu.cards import tools

    nts = client.get(f"{BASE}/notetypes").json()["notetypes"]
    assert any(n["name"] == "Básico" for n in nts)
    deck = client.post(f"{BASE}/decks", json={"name": "Rev"}).json()["deck"]
    nt = next(n["id"] for n in nts if n["name"] == "Básico")
    nota = tools.create_note(nt, {"Frente": "a", "Verso": "b"}, deck["id"])["note"]
    card = nota["cards"][0]["id"]
    assert client.get(f"{BASE}/cards/{card}").json()["card"]["note_fields"]["Frente"] == "a"
    assert client.get(f"{BASE}/cards/999999").status_code == 404
    assert client.post(f"{BASE}/cards/{card}/suspend", json={}).json()["card"]["queue"] == "suspended"
    assert client.post(f"{BASE}/cards/{card}/suspend", json={"suspended": False}).json()["card"]["queue"] == "new"
    assert client.post(f"{BASE}/cards/{card}/bury", json={}).json()["card"]["queue"] == "user_buried"
    assert client.post(f"{BASE}/cards/{card}/bury", json={"buried": False}).json()["card"]["queue"] == "new"
    assert client.post(f"{BASE}/cards/{card}/flag", json={"flag": 3}).json()["card"]["flag"] == 3
    assert client.post(f"{BASE}/cards/{card}/flag", json={"flag": 8}).status_code == 422
    assert client.post(f"{BASE}/cards/{card}/flag", json={"flag": 0}).json()["card"]["flag"] == 0
    assert client.post(f"{BASE}/cards/{card}/bury", json={"buried": "\u0000"}).status_code == 422
    r = client.post(f"{BASE}/notes/{nota['id']}/suspend", json={}).json()
    assert r == {"status": "ok", "note_id": nota["id"], "affected_card_ids": [card]}
    assert client.post(f"{BASE}/notes/{nota['id']}/suspend", json={"suspended": False}).json()["affected_card_ids"] == [card]
    assert client.post(f"{BASE}/notes/{nota['id']}/bury", json={}).json()["affected_card_ids"] == [card]
    assert client.post(f"{BASE}/notes/{nota['id']}/bury", json={"buried": False}).json()["affected_card_ids"] == [card]
    assert client.post(f"{BASE}/notes/999999/bury", json={}).status_code == 404
    plano = client.post(f"{BASE}/backlog/smooth", json={"deck_id": deck["id"], "horizon_days": 90, "daily_cap": 5000})
    assert plano.status_code == 200 and plano.json()["applied"] is False
    assert client.post(f"{BASE}/backlog/smooth", json={"horizon_days": 91}).status_code == 422
    assert client.post(f"{BASE}/backlog/smooth", json={"daily_cap": 5001}).status_code == 422
    assert client.post(f"{BASE}/backlog/smooth", json={"horizon_days": 0}).status_code == 422
    assert client.post(f"{BASE}/backlog/smooth", json={"deck_id": 999999}).status_code == 404
    fila = client.get(f"{BASE}/queue", params={"deck_id": deck["id"]}).json()
    assert {"sound_fx_enabled", "low_energy_batch_size"} <= set(fila)
    assert {"buttons_4", "buttons_2", "deck_name", "autoplay_audio", "notetype", "card"} <= set(fila["items"][0])


def test_review_com_expected_reps_antigo_responde_409(client):
    """O router repassa ``expected_reps``: valor antigo vira 409 e valor negativo vira 422."""
    deck = client.post(f"{BASE}/decks", json={"name": "Abas"}).json()["deck"]
    basico = next(n["id"] for n in client.get(f"{BASE}/notetypes").json()["notetypes"] if n["name"] == "Básico")
    from agents.kurisu.cards import tools

    card = tools.create_note(basico, {"Frente": "a", "Verso": "b"}, deck["id"])["note"]["cards"][0]
    corpo = {"card_id": card["id"], "rating": 3, "expected_reps": 0}
    assert client.post(f"{BASE}/review", json=corpo).status_code == 200
    repetida = client.post(f"{BASE}/review", json=corpo)
    assert repetida.status_code == 409
    assert repetida.json()["detail"] == "Este card já foi respondido em outro lugar. Atualize a fila."
    assert client.post(f"{BASE}/review", json={**corpo, "expected_reps": -1}).status_code == 422


def test_review_undo_identificado_pelo_http(client):
    """O router repassa o identificador: antiga = 409, repetição = 200, campo desconhecido = 422."""
    deck = client.post(f"{BASE}/decks", json={"name": "Undo"}).json()["deck"]
    nt = next(n["id"] for n in client.get(f"{BASE}/notetypes").json()["notetypes"] if n["name"] == "Básico")
    from agents.kurisu.cards import tools

    card = tools.create_note(nt, {"Frente": "a", "Verso": "b"}, deck["id"])["note"]["cards"][0]
    r1 = client.post(f"{BASE}/review", json={"card_id": card["id"], "rating": 3}).json()
    r2 = client.post(f"{BASE}/review", json={"card_id": card["id"], "rating": 3}).json()

    def desfaz(**corpo):
        return client.post(f"{BASE}/review/undo", json={"card_id": card["id"], **corpo})

    assert desfaz(revlog_id=r1["revlog_id"]).status_code == 409
    # Nome errado não pode virar, em silêncio, "desfaça a última".
    assert desfaz(revlogId=r1["revlog_id"]).status_code == 422
    assert desfaz(revlog_id=0).status_code == 422
    primeiro = desfaz(client_rev_id=r2["client_rev_id"])
    assert primeiro.status_code == 200 and primeiro.json()["duplicate"] is False
    repetido = desfaz(revlog_id=r2["revlog_id"])
    assert repetido.status_code == 200 and repetido.json()["duplicate"] is True
    assert client.get(f"{BASE}/cards/{card['id']}").json()["card"]["reps"] == 1


def test_backlog_smooth_exige_approved_booleano_estrito(client):
    """Omitido, ``false`` e ``"yes"``/1 não alteram nada (``"yes"``/1 viram 422); só ``approved: true`` aplica."""
    from datetime import datetime, timedelta, timezone
    from agents.db import run_dml, run_select
    from agents.kurisu.cards import tools

    deck = client.post(f"{BASE}/decks", json={"name": "Atraso"}).json()["deck"]
    nt = next(n["id"] for n in tools.list_notetypes()["notetypes"] if n["name"] == "Básico")
    for i in range(4):
        card = tools.create_note(nt, {"Frente": f"f{i}", "Verso": "v"}, deck["id"])["note"]["cards"][0]
        tools.record_review(card["id"], rating=4, now=datetime.now(timezone.utc) - timedelta(days=60))
    run_dml("UPDATE anki_cards SET due_at = NOW() - INTERVAL '10 days' WHERE queue = 'review'")
    snap = lambda: {r["id"]: r["due_at"] for r in run_select("SELECT id, due_at FROM anki_cards WHERE queue = 'review'")}  # noqa: E731
    antes = snap()
    corpo = {"deck_id": deck["id"], "horizon_days": 3, "daily_cap": 2}
    assert client.post(f"{BASE}/backlog/smooth", json=corpo).json()["applied"] is False
    assert client.post(f"{BASE}/backlog/smooth", json={**corpo, "approved": False}).json()["applied"] is False
    assert client.post(f"{BASE}/backlog/smooth", json={**corpo, "approved": "yes"}).status_code == 422
    assert client.post(f"{BASE}/backlog/smooth", json={**corpo, "approved": 1}).status_code == 422
    assert client.post(f"{BASE}/backlog/smooth", json={**corpo, "approved": "true"}).status_code == 422
    assert snap() == antes
    assert client.post(f"{BASE}/backlog/smooth", json={**corpo, "approved": True}).json()["applied"] is True
    assert snap() != antes


def test_rotas_de_sync_e_estatisticas(client):
    """Contrato HTTP do sync (pull/push) e das estatísticas, com validação dos corpos."""
    deck = client.post(f"{BASE}/decks", json={"name": "SyncHTTP"}).json()["deck"]["id"]
    basico = next(n["id"] for n in client.get(f"{BASE}/notetypes").json()["notetypes"] if n["name"] == "Básico")
    nota = client.post(f"{BASE}/notes", json={"notetype_id": basico, "deck_id": deck,
                                              "fields": {"Frente": "a", "Verso": "b"}}).json()["note"]
    pull = client.post(f"{BASE}/sync/pull", json={}).json()
    assert len(pull["cards"]) == 1 and pull["next_page"] is None
    revisao = {"client_rev_id": "11111111-1111-4111-8111-111111111111", "card_id": nota["cards"][0]["id"],
               "rating": 3, "reviewed_at": "2026-12-21T10:00:00-03:00"}
    assert client.post(f"{BASE}/sync/push", json={"reviews": [revisao]}).json()["results"][0]["status"] == "applied"
    for ruim in ({**revisao, "rating": 5}, {**revisao, "reviewed_at": "2026-12-21T10:00:00"}, {**revisao, "x": 1}):
        assert client.post(f"{BASE}/sync/push", json={"reviews": [ruim]}).status_code == 422
    assert client.post(f"{BASE}/sync/pull", json={"since": "ontem"}).status_code == 422
    dados = client.get(f"{BASE}/stats", params={"deck_id": deck}).json()
    assert dados["maturity"]["learning"] + dados["maturity"]["young"] == 1 and dados["calendar"]
    assert client.get(f"{BASE}/stats", params={"deck_id": 999999}).status_code == 404
