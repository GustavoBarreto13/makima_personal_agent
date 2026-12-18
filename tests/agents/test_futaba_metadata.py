"""Testes do cliente IGDB + HowLongToBeat com respostas mockadas."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from agents.futaba import metadata


def test_igdb_search_ok(monkeypatch):
    metadata.reset_token_cache()
    monkeypatch.setenv("TWITCH_CLIENT_ID", "cid")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "csec")

    token_resp = MagicMock()
    token_resp.status_code = 200
    token_resp.json.return_value = {"access_token": "tok123", "expires_in": 3600}

    igdb_resp = MagicMock()
    igdb_resp.status_code = 200
    igdb_resp.json.return_value = [
        {
            "id": 119171,
            "name": "Baldur's Gate 3",
            "first_release_date": 1691020800,
            "cover": {"image_id": "co670h"},
            "genres": [{"name": "RPG"}],
            "involved_companies": [
                {"developer": True, "publisher": True, "company": {"name": "Larian Studios"}}
            ],
        }
    ]

    with patch("agents.futaba.metadata.requests.post", side_effect=[token_resp, igdb_resp]):
        res = metadata.search_igdb("Baldur's Gate 3", limit=3)

    assert len(res) == 1
    assert res[0]["igdb_id"] == 119171
    assert res[0]["developers"] == ["Larian Studios"]
    assert "t_cover_big/co670h.jpg" in res[0]["cover_url"]


def test_igdb_offline_returns_empty(monkeypatch):
    metadata.reset_token_cache()
    monkeypatch.setenv("TWITCH_CLIENT_ID", "cid")
    monkeypatch.setenv("TWITCH_CLIENT_SECRET", "csec")

    with patch("agents.futaba.metadata.requests.post", side_effect=ConnectionError("offline")):
        assert metadata.search_igdb("Hades") == []


def test_hltb_timeout_returns_none():
    with patch("agents.futaba.metadata.requests.post", side_effect=TimeoutError("5s timeout")):
        assert metadata.fetch_hltb_hours("Hades") is None
