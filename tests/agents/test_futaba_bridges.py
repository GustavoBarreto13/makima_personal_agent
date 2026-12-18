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
    assert set(LINK_TYPES) == {"game", "game_play_log"}


def test_kaguya_calendar_hub_e_gcal_mirror():
    assert "futaba" in _SOURCES
    assert _SOURCES["futaba"]["name"] == "Futaba · Games"
    assert MIRRORED_SOURCES.get("futaba") == "Futaba — Games"
