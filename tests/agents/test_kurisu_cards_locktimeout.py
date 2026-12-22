"""Sob ``lock_timeout`` do schema, TODA rota de cards responde 503 e toda tool MCP devolve ``unavailable``.

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` (banco descartável).
"""

import inspect
import io
import os
import uuid

import pytest

from tests.agents.test_kurisu_cards_tools import NOW, _banco, _basico, _nota, t  # noqa: F401 (fixtures reaproveitadas)

pytestmark = pytest.mark.skipif(
    not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado"
)

BASE = "/api/kurisu/cards"
UID = str(uuid.UUID(int=1))
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
CSV = b"a,b\nc,d\n"


def _fingir_caderno(monkeypatch):
    """Caderno e Tutor ficam fora do teste (o alvo é o banco de cards): respondem como se tudo existisse."""
    from agents.kurisu import tutor
    from agents.kurisu.cards import bridges

    nota = {"status": "ok", "note": {"id": "1", "title": "n", "body_md": "texto"}}
    monkeypatch.setattr(bridges.notes_tools, "get_note", lambda *a, **k: nota)
    monkeypatch.setattr(bridges.ai, "_json", lambda *a, **k: {"cards": []})
    analise = {"id": 1, "language": "en", "natural_rewrite": "hi", "errors": []}
    monkeypatch.setattr(tutor, "get_bullet_analysis", lambda *a, **k: analise)


def _travar(monkeypatch):
    """Faz ``ensure_schema`` se comportar como quando o Postgres estoura o ``lock_timeout``."""
    from agents.kurisu.cards import schema

    monkeypatch.setattr(schema, "ensure_schema", lambda force=False: False)
    monkeypatch.setattr(schema, "last_failure_was_lock_timeout", lambda: True)


@pytest.fixture
def client(t):  # noqa: F811
    """Cliente HTTP autenticado, com o armazenamento de mídia em memória."""
    from fastapi.testclient import TestClient

    from agents.kurisu.cards import media
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    media.set_storage(media.MemoryStorage())
    app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        app.dependency_overrides.pop(require_user, None)
        media.set_storage(None)


def _pedidos(token):
    """Um pedido válido para cada rota: ``(método, rota do router) → (url, argumentos do httpx)``."""
    from agents.kurisu.cards import fsrs

    review = {"client_rev_id": UID, "card_id": 1, "rating": 3, "reviewed_at": NOW.isoformat()}
    nada = {}
    corpo = {
        ("POST", "/decks"): {"name": "x"},
        ("POST", "/decks/undo"): {"revision_id": 1},
        ("POST", "/decks/filtered"): {"name": "x", "query": "tag:x"},
        ("POST", "/decks/{deck_id}/rebuild"): {},
        ("PATCH", "/decks/{deck_id}"): {"name": "y"},
        ("POST", "/decks/{deck_id}/override"): {"new_today": 1},
        ("POST", "/presets"): {"name": "x"},
        ("POST", "/presets/undo"): {"revision_id": 1},
        ("PATCH", "/presets/{preset_id}"): {"name": "y"},
        ("POST", "/presets/{preset_id}/optimize/apply"): {"weights": list(fsrs.DEFAULT_FSRS6_WEIGHTS), "aprovado": True},
        ("POST", "/presets/{preset_id}/simulate"): {},
        ("PATCH", "/config"): {"rollover_hour": 4},
        ("POST", "/review"): {"card_id": 1, "rating": 3},
        ("POST", "/review/undo"): {},
        ("POST", "/sync/push"): {"reviews": [review]},
        ("POST", "/sync/pull"): {},
        ("POST", "/notetypes"): {"name": "x", "fields": ["a"], "templates": [{"qfmt": "{{a}}", "afmt": "{{a}}"}]},
        ("POST", "/notetypes/undo"): {"revision_id": 1},
        ("PATCH", "/notetypes/{notetype_id}"): {"name": "y"},
        ("PATCH", "/notetypes/{notetype_id}/sticky"): {"field": "a", "sticky": True},
        ("POST", "/notes"): {"notetype_id": 1, "deck_id": 1, "fields": {"Frente": "a"}},
        ("POST", "/notes/duplicates"): {"notetype_id": 1, "fields": {"Frente": "a"}},
        ("POST", "/notes/undo"): {"revision_id": 1},
        ("PATCH", "/notes/{note_id}"): {"tags": ["a"]},
        ("POST", "/backlog/smooth"): {},
        ("POST", "/browser/bulk"): {"action": "suspend", "card_ids": [1], "suspended": True},
        ("POST", "/browser/bulk/undo"): {"revision_id": 1},
        ("POST", "/cards/{card_id}/bury"): {},
        ("POST", "/cards/{card_id}/suspend"): {},
        ("POST", "/cards/{card_id}/flag"): {"flag": 1},
        ("POST", "/notes/{note_id}/bury"): {},
        ("POST", "/notes/{note_id}/suspend"): {},
        ("POST", "/maintenance/database/fix"): {},
        ("POST", "/maintenance/media/cleanup"): {},
        ("POST", "/maintenance/undo"): {"revision_id": 1},
        ("POST", "/import/commit"): {"import_token": token, "notetype_id": 1, "deck_id": 1, "field_map": {"Frente": 0}},
        ("POST", "/media/tts"): {"text": "oi", "lang": "pt"},
        ("POST", "/bridges/note/{note_id}/suggest"): {},
        ("POST", "/bridges/note/{note_id}/cards"): {"deck_id": 1, "cards": [{"frente": "a", "verso": "b"}]},
        ("POST", "/bridges/tutor"): {"bullet_id": 1},
        ("POST", "/bridges/undo"): {"lote_id": UID},
    }
    especiais = {
        ("POST", "/media/upload"): {"files": {"file": ("a.png", PNG, "image/png")}},
        ("POST", "/import/preview"): {"files": {"file": ("a.apkg", _apkg(), "application/octet-stream")}},
    }

    def pedido(metodo, rota):
        url = rota
        for nome, valor in (("{deck_id}", "1"), ("{preset_id}", "1"), ("{notetype_id}", "1"), ("{note_id}", "1"),
                            ("{card_id}", "1"), ("{batch_id}", UID), ("{filename}", "a.png")):
            url = url.replace(nome, valor)
        if (metodo, rota) in especiais:
            return BASE + url, especiais[(metodo, rota)]
        return BASE + url, {"json": corpo[(metodo, rota)]} if (metodo, rota) in corpo else nada

    return pedido


def _apkg():
    """Pacote mínimo exportado pelo próprio módulo (gerado antes de travar o schema)."""
    return _apkg.bytes  # type: ignore[attr-defined]


def test_toda_rota_de_cards_responde_503_sob_lock_timeout(t, client, monkeypatch):  # noqa: F811
    """Varre as rotas do router: nenhuma pode virar 400/500 quando o schema está travado."""
    from agents.kurisu.cards import exporter, media
    from webapp.backend.routers import kurisu_cards

    deck = t.create_deck("Lock")["deck"]["id"]
    _nota(t, deck)
    pacote = exporter.export_package(deck)
    with open(pacote["path"], "rb") as arquivo:
        _apkg.bytes = arquivo.read()  # type: ignore[attr-defined]
    exporter.discard(pacote["path"])
    token = client.post(f"{BASE}/import/preview", files={"file": ("a.csv", CSV, "text/csv")}).json()["import_token"]
    pedido = _pedidos(token)

    # Serviços externos (voz, Caderno, Tutor) ficam fora do teste: o alvo é só o banco de cards.
    monkeypatch.setattr(media.EdgeTtsProvider, "synthesize", lambda *a, **k: b"ID3" + b"\x00" * 64)
    _fingir_caderno(monkeypatch)
    _travar(monkeypatch)

    # Só propõe texto a partir do Caderno: não consulta o banco de cards, então responde normalmente.
    sem_banco = {("POST", "/bridges/note/{note_id}/suggest")}
    falhas = []
    for rota in kurisu_cards.router.routes:
        for metodo in sorted(rota.methods):
            if (metodo, rota.path) in sem_banco:
                continue
            url, args = pedido(metodo, rota.path)
            resposta = client.request(metodo, url, **args)
            if resposta.status_code != 503 or int(resposta.headers.get("retry-after", 0)) < 1:
                falhas.append(f"{metodo} {rota.path} -> {resposta.status_code} {resposta.text[:120]}")
    assert not falhas, "\n".join(falhas)


def test_commit_recusado_por_lock_timeout_mantem_o_token_para_tentar_de_novo(t, client, monkeypatch):  # noqa: F811
    """O 503 do commit não pode queimar o ``import_token``."""
    deck = t.create_deck("Token")["deck"]["id"]
    token = client.post(f"{BASE}/import/preview", files={"file": ("a.csv", CSV, "text/csv")}).json()["import_token"]
    body = {"import_token": token, "notetype_id": _basico(t), "deck_id": deck, "field_map": {"Frente": 0, "Verso": 1}}
    with monkeypatch.context() as travado:
        _travar(travado)
        assert client.post(f"{BASE}/import/commit", json=body).status_code == 503
    resposta = client.post(f"{BASE}/import/commit", json=body)
    assert resposta.status_code == 200, resposta.text


# Argumentos mínimos (válidos quanto ao tipo) para cada tool MCP de cards.
_ARGS = {
    "sugerir_cards_da_nota": {"note_id": "1"},
    "inspecionar_notetype_cards": {"notetype_id": 1},
    "ler_deck_cards": {"deck_id": 1},
    "buscar_cards": {"consulta": "a"},
    "ler_card": {"card_id": 1},
    "ler_melhoria_cards": {"batch_id": UID},
    "criar_cards_da_nota": {"note_id": "1", "deck_id": 1, "cards": [{"frente": "a", "verso": "b"}], "aprovado": True},
    "criar_deck_cards": {"nome": "x"},
    "criar_card": {"notetype_id": 1, "deck_id": 1, "campos": {"Frente": "a"}},
    "criar_cards_em_lote": {"notetype_id": 1, "deck_id": 1, "cards": [{"campos": {"Frente": "a"}}]},
    "editar_card": {"card_id": 1, "campos": {"Frente": "a"}},
    "suspender_card": {"card_id": 1},
    "desfazer_acao_cards": {"revision_id": 1},
    "melhorar_card": {"card_id": 1, "campos": {"Frente": "a"}},
    "propor_melhoria_deck": {"deck_id": 1, "melhorias": [{"note_id": 1, "campos": {"Frente": "a"}}]},
    "propor_edicao_template": {"notetype_id": 1, "css": "a{}"},
    "aplicar_melhoria_deck": {"batch_id": UID, "aprovado": True},
    "desfazer_melhoria_deck": {"batch_id": UID},
    "rejeitar_melhoria_deck": {"batch_id": UID},
    "reabrir_melhoria_deck": {"batch_id": UID},
}


def test_toda_tool_mcp_de_cards_devolve_unavailable_sob_lock_timeout(t, monkeypatch):  # noqa: F811
    """Nenhuma tool MCP de cards pode levantar exceção quando o schema está travado."""
    from agents.kurisu.cards import mcp_tools

    _fingir_caderno(monkeypatch)
    _travar(monkeypatch)
    falhas = []
    for tool in [*mcp_tools.CARDS_READ_TOOLS, *mcp_tools.CARDS_WRITE_TOOLS]:
        args = _ARGS.get(tool.__name__, {})
        inspect.signature(tool).bind(**args)  # o teste falha aqui se a assinatura mudar
        try:
            result = tool(**args)
        except Exception as exc:  # noqa: BLE001 — o teste quer listar todas as que levantam
            falhas.append(f"{tool.__name__} levantou {type(exc).__name__}")
            continue
        if tool.__name__ == "sugerir_cards_da_nota":  # não consulta o banco de cards
            continue
        if result.get("status") != "unavailable" or result.get("retry_after", 0) < 1:
            falhas.append(f"{tool.__name__} -> {result}")
    assert not falhas, "\n".join(falhas)


def test_reenvio_de_midia_orfa_antiga_renova_a_carencia(t, client):  # noqa: F811
    """Reenviar um arquivo que já era órfão antigo o protege de novo da limpeza."""
    from agents.db import run_dml, run_select
    from agents.kurisu.cards import maintenance, media

    primeiro = media.store_media(PNG, "orfa.png")
    assert primeiro["status"] == "ok", primeiro
    run_dml("UPDATE anki_media SET created_at = NOW() - INTERVAL '400 days' WHERE filename = 'orfa.png'")
    de_novo = media.store_media(PNG, "orfa.png")
    assert de_novo["status"] == "ok" and de_novo["reused"], de_novo
    idade = run_select("SELECT created_at > NOW() - INTERVAL '1 minute' AS nova FROM anki_media WHERE filename = 'orfa.png'")
    assert "True" in str(idade), idade
    limpeza = maintenance.cleanup_media(None, approved=False)
    assert "orfa.png" not in str(limpeza.get("removable", limpeza.get("filenames", ""))), limpeza
