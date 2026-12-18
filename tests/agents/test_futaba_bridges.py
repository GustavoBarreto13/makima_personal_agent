"""Testes das pontes cross-agent da Futaba (Kurisu, Komi, Kaguya Calendar Hub e GCal)."""

from __future__ import annotations

from agents.futaba.komi_provider import LINK_TYPES
from agents.kaguya.calendar_hub import _SOURCES
from agents.kaguya.gcal import MIRRORED_SOURCES
from agents.kurisu.item_note_tools import _SECTIONS
from agents.kurisu.notes.entities import BRIDGES


def test_kurisu_bridge_e_item_note_tools():
    assert ("futaba", "game") in BRIDGES
    assert BRIDGES[("futaba", "game")] == "agents.futaba.notes_bridge"
    assert ("futaba", "game") in _SECTIONS
    assert set(_SECTIONS[("futaba", "game")]) == {"resenha", "anotacoes", "sessao"}


def test_komi_provider_link_types():
    assert {entry["entity_type"] for entry in LINK_TYPES} == {"game", "game_play_log"}
    from agents.komi.integration import _validar_spec
    for entry in LINK_TYPES:
        _validar_spec(entry, "futaba")


def test_kaguya_calendar_hub_e_gcal_mirror():
    assert "futaba" in _SOURCES
    assert _SOURCES["futaba"]["name"] == "Futaba · Games"
    assert MIRRORED_SOURCES.get("futaba") == "Futaba — Games"


def test_gravacao_com_pessoas_usa_mesmo_cursor(monkeypatch):
    from contextlib import contextmanager
    from agents.futaba import tools
    from agents.komi import integration

    calls = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def execute(self, sql, params): calls.append((self, sql, params))
    cursor = Cursor()
    class Connection:
        def cursor(self): return cursor
    @contextmanager
    def connection():
        yield Connection()
    monkeypatch.setattr(tools, "get_conn", connection)
    monkeypatch.setattr(integration, "sync_people", lambda cur, typ, eid, ids: calls.append((cur, typ, eid, ids)))
    tools._write_with_people("INSERT", ("x",), "game", "x", ["p"])
    assert calls == [(cursor, "INSERT", ("x",)), (cursor, "game", "x", ["p"])]


def test_nome_ambiguo_nao_e_vinculado(monkeypatch):
    from agents.futaba.tools import _resolve_komi_ids
    from agents.komi import integration
    monkeypatch.setattr(integration, "resolve_person", lambda name: {"status": "ok", "match": "many", "people": [{"id": "1"}, {"id": "2"}]})
    ids, error = _resolve_komi_ids([], ["Ana"])
    assert ids == []
    assert error["status"] == "error"
    assert error["resolution"]["match"] == "many"
