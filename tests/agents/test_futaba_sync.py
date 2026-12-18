"""Testes de sync Steam e Xbox da Futaba (mockados, sem rede real)."""

from __future__ import annotations

from unittest.mock import patch

from agents.futaba.steam_sync import get_steam_sync_status, sync_steam
from agents.futaba.xbox_sync import _detect_xbox_platform, get_xbox_sync_status


def test_steam_sync_sem_credenciais_retorna_erro(monkeypatch):
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    monkeypatch.delenv("STEAM_ID64", raising=False)
    with patch("agents.futaba.steam_sync.ensure_schema"):
        res = sync_steam(full=False)
    assert res["status"] == "error"
    assert "STEAM_API_KEY" in res["message"]


def test_detect_xbox_platform_console_e_pc_gamepass():
    assert _detect_xbox_platform({"devices": ["PC"], "detail": {"isGamePass": True}}) == ("pc_gamepass", True)
    assert _detect_xbox_platform({"devices": ["XboxSeries"], "detail": {"isGamePass": True}}) == ("xbox", True)
    assert _detect_xbox_platform({"devices": ["PC"], "detail": {"isGamePass": False}}) == ("pc", False)


def test_status_helpers_com_banco_mockado(monkeypatch):
    monkeypatch.delenv("STEAM_API_KEY", raising=False)
    monkeypatch.delenv("STEAM_ID64", raising=False)
    with patch("agents.futaba.steam_sync.ensure_schema"), patch(
        "agents.futaba.steam_sync._load_steam_state",
        return_value={"last_sync_at": None, "last_error": None},
    ):
        st = get_steam_sync_status()
        assert st["configured"] is False

    with patch("agents.futaba.xbox_sync.ensure_schema"), patch(
        "agents.futaba.xbox_sync.run_select",
        return_value=[{"refresh_token": None, "gamertag": None, "last_sync_at": None, "last_error": None}],
    ):
        xb = get_xbox_sync_status()
        assert xb["authorized"] is False
