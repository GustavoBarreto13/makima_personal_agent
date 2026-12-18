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


def test_time_to_beat_vem_do_igdb_em_horas(monkeypatch):
    """Segundos do IGDB viram horas; sem id ou sem dado devolve None, sem lançar."""
    linha = [{"hastily": 36000, "normally": 72000, "completely": 0}]
    with patch("agents.futaba.metadata._igdb_post", return_value=linha) as post:
        res = metadata.fetch_time_to_beat(1942)
    assert res == {"hltb_main_hours": 10.0, "hltb_extra_hours": 20.0, "hltb_completionist_hours": None}
    assert "game_id = 1942" in post.call_args.args[1]
    assert metadata.fetch_time_to_beat(None) is None
    with patch("agents.futaba.metadata._igdb_post", return_value=[]):
        assert metadata.fetch_time_to_beat(1942) is None


def test_enrich_junta_igdb_e_tempo_para_zerar():
    with patch("agents.futaba.metadata.fetch_igdb_by_id", return_value={"igdb_id": 7, "title": "Hades"}), patch(
        "agents.futaba.metadata.fetch_time_to_beat", return_value={"hltb_main_hours": 20.0}
    ) as ttb:
        meta = metadata.enrich_game_metadata(title="Hades", igdb_id=7)
    ttb.assert_called_once_with(7)
    assert meta["hltb_main_hours"] == 20.0 and meta["title"] == "Hades"
