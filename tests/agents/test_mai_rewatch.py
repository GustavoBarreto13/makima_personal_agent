"""Testes de Rewatching da Mai (séries de TV — tools.py).

Valida sem banco real nem rede:
- start_rewatch / cancel_rewatch (recusas, avanço de cycle, restauração de episodes_watched);
- set_episode_watched e set_season_watched em modo rewatch (grava em series_episode_watches
  sem mexer em series_episodes.watched e conclui automaticamente ao atingir episodes_count);
- log_watch em rewatch e rewatch implícito em série concluída;
- get_episodes_for_season projetando watched da rodada ativa.
"""

from datetime import date
from unittest.mock import patch

from agents.mai import tools


def _series(**over) -> dict:
    base = {
        "id": "s1",
        "tmdb_id": 1396,
        "title": "Breaking Bad",
        "status": "concluida",
        "seasons_count": 5,
        "episodes_count": 62,
        "episodes_watched": 62,
        "is_rewatching": False,
        "rewatch_count": 0,
        "current_cycle": 1,
        "rewatch_dates": [],
    }
    base.update(over)
    return base


def test_start_rewatch_recusa_serie_nao_concluida():
    with patch.object(tools, "run_select", return_value=[_series(status="assistindo")]):
        res = tools.start_rewatch("s1")
    assert res["status"] == "error"
    assert "concluídas" in res["message"]


def test_start_rewatch_avanca_cycle_e_zera_progresso():
    dmls: list[tuple[str, tuple]] = []
    with patch.object(tools, "run_select", side_effect=[[_series()], [{"mc": 1}]]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_touch_calendar"):
        res = tools.start_rewatch("s1")

    assert res["status"] == "ok"
    assert res["current_cycle"] == 2
    assert res["is_rewatching"] is True
    assert "is_rewatching = TRUE" in dmls[0][0]
    assert "episodes_watched = 0" in dmls[0][0]
    assert dmls[0][1] == (2, "s1")


def test_cancel_rewatch_restaura_progresso_da_primeira_assistida():
    dmls: list[tuple[str, tuple]] = []
    with patch.object(tools, "run_select", side_effect=[[_series(is_rewatching=True, current_cycle=2, episodes_watched=5)], [{"episodes_watched": 62}]]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_touch_calendar"):
        res = tools.cancel_rewatch("s1")

    assert res["status"] == "ok"
    assert res["is_rewatching"] is False
    assert res["episodes_watched"] == 62
    assert "is_rewatching = FALSE" in dmls[0][0]
    assert "rewatch_count" not in dmls[0][0]


def test_set_episode_watched_em_rewatch_grava_em_series_episode_watches_e_conclui():
    dmls: list[tuple[str, tuple]] = []
    s_rw = _series(is_rewatching=True, current_cycle=2, episodes_watched=61)
    with patch.object(tools, "run_select", side_effect=[[s_rw], [{"watched": True}], [{"episodes_watched": 62}]]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_today_sp", return_value=date(2026, 10, 8)), \
         patch.object(tools, "_touch_calendar"):
        res = tools.set_episode_watched("s1", season_number=5, episode_number=16, watched=True)

    assert res["status"] == "ok"
    assert res["episodes_watched"] == 62
    assert res["rewatch_completed"] is True
    # Gravou em series_episode_watches (não tocou em series_episodes)
    assert "INSERT INTO series_episode_watches" in dmls[0][0]
    assert not any("UPDATE series_episodes" in s for s, _ in dmls)
    assert any("rewatch_count = rewatch_count + 1" in s for s, _ in dmls)


def test_set_season_watched_em_rewatch_desmarca_apenas_rodada_atual():
    dmls: list[tuple[str, tuple]] = []
    s_rw = _series(is_rewatching=True, current_cycle=2, episodes_watched=7)
    with patch.object(tools, "run_select", side_effect=[[s_rw], [{"episodes_watched": 0}]]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_today_sp", return_value=date(2026, 10, 8)), \
         patch.object(tools, "_touch_calendar"):
        res = tools.set_season_watched("s1", season_number=1, watched=False)

    assert res["status"] == "ok"
    assert res["episodes_watched"] == 0
    assert "DELETE FROM series_episode_watches" in dmls[0][0]
    assert dmls[0][1] == ("s1", 2, 1)


def test_log_watch_implicito_em_serie_concluida_inicia_rewatch():
    dmls: list[tuple[str, tuple]] = []
    with patch.object(tools, "run_select", side_effect=[[_series()], [{"mc": 1}], [{"episodes_watched": 2}]]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_today_sp", return_value=date(2026, 10, 8)), \
         patch.object(tools, "_push_note"), \
         patch.object(tools, "_touch_calendar"):
        res = tools.log_watch("s1", season_number=1, ep_start=1, ep_end=2, watched_date="2026-10-08")

    assert res["status"] == "ok"
    assert res["cycle"] == 2
    assert res["is_rewatch"] is True
    assert res["rewatch_completed"] is False
    assert "is_rewatching = TRUE" in dmls[0][0]
    assert "INSERT INTO series_watch_logs" in dmls[1][0]
    assert "INSERT INTO series_episode_watches" in dmls[2][0]


def test_get_episodes_for_season_projeta_watched_da_rodada_em_rewatch():
    s_rw = _series(is_rewatching=True, current_cycle=2)
    eps = [
        {"id": "e1", "season_number": 1, "episode_number": 1, "watched": True, "watched_date": date(2022, 1, 1), "air_date": date(2008, 1, 20)},
        {"id": "e2", "season_number": 1, "episode_number": 2, "watched": True, "watched_date": date(2022, 1, 2), "air_date": date(2008, 1, 27)},
    ]
    rw_marks = [{"episode_number": 1, "watched_date": date(2026, 10, 8)}]
    with patch.object(tools, "run_select", side_effect=[[s_rw], eps, rw_marks]):
        res = tools.get_episodes_for_season("s1", 1)

    assert res["status"] == "ok"
    assert [e["watched"] for e in res["episodes"]] == [True, False]
    assert res["episodes"][0]["watched_date"] == "2026-10-08"
    assert res["episodes"][1]["watched_date"] is None
