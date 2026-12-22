"""Pontes da spec 089: Caderno → flashcards (T057) e Tutor de inglês → flashcard (T058).

A IA, o Tutor e a voz são sempre simulados. Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` (banco descartável).
"""

import os

import pytest

from tests.agents.test_kurisu_cards_improvements import BASE, _banco, client, env  # noqa: F401 (fixtures)

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")

NOTA = {"id": "n1", "title": "Fotossíntese", "body_md": "A clorofila absorve luz.", "content_hash": "h1"}
ANALISE = {"id": 7, "bullet_id": 3, "language": "en", "original_text": "I has <a> cat",
           "natural_rewrite": "I have a cat.", "corrected_text": "I have <a> cat", "summary": "Concordância.",
           "errors": [{"wrong": "has", "right": "have", "explanation": "Com I usa-se have."}]}


@pytest.fixture
def b(env, monkeypatch):  # noqa: F811
    """Módulo ``bridges`` com Caderno, IA e Tutor falsos."""
    from agents.kurisu import tutor
    from agents.kurisu.cards import bridges
    from agents.kurisu.notes import ai, tools as notas

    monkeypatch.setattr(notas, "get_note", lambda i: {"status": "ok", "note": NOTA} if i == "n1"
                        else {"status": "error", "message": "Nota não encontrada."})
    monkeypatch.setattr(ai, "_json", lambda *a, **k: {"cards": [
        {"frente": " O que absorve luz? ", "verso": "A clorofila"}, {"frente": "", "verso": "x"}]})
    monkeypatch.setattr(tutor, "get_bullet_analysis", lambda i: dict(ANALISE) if i == 3 else None)
    return bridges


def _sql(query, *params):
    from agents.db import run_select

    return run_select(query, params)


def _vivas():
    return _sql("SELECT * FROM anki_notes WHERE deleted_at IS NULL ORDER BY id")


def _deck():
    from agents.kurisu.cards import tools

    return tools.create_deck("Biologia")["deck"]["id"]


def test_sugerir_nao_grava_nada(b):
    r = b.sugerir_cards_da_nota("n1")
    assert r["status"] == "ok" and r["sugestoes"] == [{"frente": "O que absorve luz?", "verso": "A clorofila"}]
    assert _vivas() == []


def test_sugerir_falha_da_ia_vira_erro(b, monkeypatch):
    from agents.kurisu.notes import ai

    def quebra(*a, **k):
        raise RuntimeError("fora do ar")

    monkeypatch.setattr(ai, "_json", quebra)
    assert b.sugerir_cards_da_nota("n1")["status"] == "error"
    assert b.sugerir_cards_da_nota("sumiu")["status"] == "error"


def test_criar_da_nota_grava_source_ref_escapa_html_e_desfaz(b):
    deck = _deck()
    cards = [{"frente": "a < b?", "verso": "sim\nsempre"}]
    op = "6b0f0a52-1c56-4a4e-9a57-0e5c6f0a1111"
    r = b.criar_cards_da_nota("n1", deck, cards, client_op_id=op)
    assert r["status"] == "ok" and b.criar_cards_da_nota("n1", deck, cards, client_op_id=op)["duplicate"]
    [nota] = _vivas()
    assert nota["source_ref"] == {"domain": "kurisu_note", "id": "n1"}
    assert nota["fields"] == {"Frente": "a &lt; b?", "Verso": "sim<br>sempre"}
    assert b.desfazer_ponte(r["lote_id"])["status"] == "ok"
    assert _vivas() == []


def test_criar_da_nota_recusa_vazio_e_nota_inexistente(b):
    deck = _deck()
    assert b.criar_cards_da_nota("n1", deck, [{"frente": " ", "verso": "x"}])["status"] == "error"
    assert b.criar_cards_da_nota("sumiu", deck, [{"frente": "a", "verso": "b"}])["status"] == "error"
    assert _vivas() == []


def test_tutor_cria_com_audio_uma_vez_so_e_desfaz_com_o_baralho(b, env):  # noqa: F811
    r = b.criar_card_do_tutor(3)
    assert r["status"] == "ok" and not r["duplicate"] and r["deck_revision_id"]
    [nota] = _vivas()
    assert nota["source_ref"] == {"domain": "violet_bullet", "id": 3, "analysis_id": 7}
    assert nota["fields"]["Frente"].startswith("I have a cat.") and "[sound:" in nota["fields"]["Frente"]
    assert "Com I usa-se have." in nota["fields"]["Verso"] and "&lt;a&gt;" in nota["fields"]["Verso"]
    assert env["textos"] == [("I have a cat.", "en")]
    again = b.criar_card_do_tutor(3)
    assert again["duplicate"] and again["lote_id"] == r["lote_id"] and len(_vivas()) == 1
    undo = b.desfazer_ponte(r["lote_id"], r["deck_revision_id"])
    assert undo["status"] == "ok" and undo["baralho_removido"]
    assert _vivas() == [] and _sql("SELECT 1 FROM anki_decks WHERE deleted_at IS NULL") == []
    assert not b.criar_card_do_tutor(3)["duplicate"]


def test_tutor_sem_voz_cria_sem_audio_e_sem_analise_erra(b, env):  # noqa: F811
    env["falhar"] = True
    r = b.criar_card_do_tutor(3, deck_id=_deck())
    assert r["status"] == "ok" and r["avisos"] and r["deck_revision_id"] is None
    assert "[sound:" not in _vivas()[0]["fields"]["Frente"]
    assert b.criar_card_do_tutor(99)["status"] == "not_found"


def test_tutor_concorrente_sem_baralho_cria_um_so(b, monkeypatch):
    import threading
    import time

    from agents.kurisu import tutor
    from agents.kurisu.cards import tools

    original = tools._default_preset_id

    def lento(cur):
        time.sleep(0.5)  # alarga a janela entre "não existe" e o INSERT
        return original(cur)

    monkeypatch.setattr(tools, "_default_preset_id", lento)
    monkeypatch.setattr(tutor, "get_bullet_analysis", lambda i: {**ANALISE, "id": i, "bullet_id": i})
    respostas, erros = [], []

    def clica(bullet):
        try:
            respostas.append(b.criar_card_do_tutor(bullet))
        except Exception as exc:  # noqa: BLE001
            erros.append(exc)

    threads = [threading.Thread(target=clica, args=(i,)) for i in (3, 4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not erros and [r["status"] for r in respostas] == ["ok", "ok"]
    assert len(_vivas()) == 2 and sum(bool(r["deck_revision_id"]) for r in respostas) == 1
    assert len(_sql("SELECT 1 FROM anki_decks WHERE deleted_at IS NULL")) == 2  # Inglês e Inglês::Tutor


def test_desfazer_recusa_revisao_de_outro_baralho(b):
    from agents.kurisu.cards import mcp_tools

    alheio = mcp_tools.criar_deck_cards("Alheio")
    r = b.criar_cards_da_nota("n1", _deck(), [{"frente": "a", "verso": "b"}])
    assert b.desfazer_ponte(r["lote_id"], alheio["revision_id"])["status"] == "error"
    assert len(_vivas()) == 1  # pedido recusado por inteiro
    assert _sql("SELECT 1 FROM anki_decks WHERE name = %s AND deleted_at IS NULL", "Alheio")


def test_tutor_replay_devolve_a_mesma_revisao_do_baralho(b):
    primeiro = b.criar_card_do_tutor(3)
    de_novo = b.criar_card_do_tutor(3)
    assert de_novo["deck_revision_id"] == primeiro["deck_revision_id"]
    assert b.desfazer_ponte(de_novo["lote_id"], de_novo["deck_revision_id"])["baralho_removido"]


def test_tutor_falha_ao_criar_card_nao_deixa_baralho(b, monkeypatch):
    from agents.kurisu.cards import tools

    def falha(*a, **k):
        raise tools._Fail("não deu")

    monkeypatch.setattr(tools, "_create_note", falha)
    assert b.criar_card_do_tutor(3)["status"] == "error"
    assert _sql("SELECT 1 FROM anki_decks WHERE deleted_at IS NULL") == []


def test_rotas(b, client):  # noqa: F811
    deck = _deck()
    assert client.post(f"{BASE}/bridges/note/n1/suggest", json={}).json()["sugestoes"]
    assert client.post(f"{BASE}/bridges/note/sumiu/suggest", json={}).status_code == 404
    r = client.post(f"{BASE}/bridges/note/n1/cards", json={"deck_id": deck, "cards": [{"frente": "a", "verso": "b"}]})
    assert r.status_code == 200
    assert client.post(f"{BASE}/bridges/undo", json={"lote_id": r.json()["lote_id"]}).status_code == 200
    assert client.post(f"{BASE}/bridges/undo", json={"lote_id": "nao-e-uuid"}).status_code == 422
    assert client.post(f"{BASE}/bridges/tutor", json={"bullet_id": 3}).status_code == 200
    assert client.post(f"{BASE}/bridges/tutor", json={"bullet_id": 99}).status_code == 404


def test_mcp_sugerir_e_leitura_e_criar_exige_escrita_e_aprovacao(b):
    from agents.kurisu.cards import mcp_tools
    from mcp_servers.makima.registry import cards_tools

    nomes = lambda write: {f.__name__ for f in cards_tools(write)}  # noqa: E731
    assert "sugerir_cards_da_nota" in nomes(False) and "criar_cards_da_nota" not in nomes(False)
    assert "criar_cards_da_nota" in nomes(True)
    cards = [{"frente": "a", "verso": "b"}]
    assert mcp_tools.criar_cards_da_nota("n1", _deck(), cards)["status"] == "error" and _vivas() == []


def test_journal_nao_depende_da_kurisu_cards():
    from pathlib import Path

    fontes = Path(__file__).resolve().parents[2] / "agents" / "journal"
    assert not [p for p in fontes.rglob("*.py") if "kurisu.cards" in p.read_text(encoding="utf-8")]
