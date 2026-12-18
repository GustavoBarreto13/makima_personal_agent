"""Testes unitários puros da Futaba (sem banco nem rede)."""

from __future__ import annotations

import random
from datetime import date, datetime, timezone

import pytest

from agents.futaba.models_pure import (
    _norm,
    _norm_tag,
    compute_cost_per_hour,
    compute_status_transition,
    compute_total_minutes,
    parse_local_date,
    pick_random_backlog,
    validate_platform,
    validate_rating,
    validate_status,
)
from agents.futaba.notes_bridge import render_game_markdown
from agents.futaba.tools_stats import build_stats_payload
from scripts.import_games_csv import parse_csv_row


def test_normalizacao_titulo_e_tag():
    assert _norm("Persona 5 Royal: Phantom Edition!") == "persona 5 royal phantom edition"
    assert _norm("Pokémon: Legends Arceus") == "pokemon legends arceus"
    assert _norm_tag(" #Action RPG! ") == "action-rpg"


def test_total_minutes_hibrido():
    assert compute_total_minutes(steam_minutes=120, xbox_minutes=60, manual_minutes=90) == 180
    assert compute_total_minutes(steam_minutes=30, xbox_minutes=0, manual_minutes=200) == 200
    assert compute_total_minutes(None, None, None) == 0


def test_cost_per_hour():
    assert compute_cost_per_hour(120.0, 600, via_gamepass=False) == 12.0
    assert compute_cost_per_hour(120.0, 600, via_gamepass=True) is None
    assert compute_cost_per_hour(120.0, 0, via_gamepass=False) is None
    assert compute_cost_per_hour(None, 600, via_gamepass=False) is None


def test_validate_rating():
    assert validate_rating(4.5) == 4.5
    assert validate_rating(0) is None
    assert validate_rating(None) is None
    with pytest.raises(ValueError):
        validate_rating(4.3)
    with pytest.raises(ValueError):
        validate_rating(5.5)


def test_validate_status_and_platform():
    assert validate_status("Jogando") == "jogando"
    assert validate_platform("Game Pass") == "pc_gamepass"
    with pytest.raises(ValueError):
        validate_status("invalido")
    with pytest.raises(ValueError):
        validate_platform("atari")


def test_status_transitions_preserve_date_finished_and_clear_abandoned():
    hoje = date(2026, 12, 18)
    # Entra em abandonado
    up1 = compute_status_transition({"status": "jogando"}, "abandonado", today=hoje, abandon_reason="muito longo")
    assert up1["date_abandoned"] == hoje
    assert up1["abandon_reason"] == "muito longo"

    # Sai de abandonado -> limpa date_abandoned
    up2 = compute_status_transition({"status": "abandonado", "date_abandoned": hoje}, "jogando", today=hoje)
    assert up2["date_abandoned"] is None

    # NG+ zerado preserva date_finished original e incrementa replay_count
    orig_finish = date(2025, 5, 1)
    up3 = compute_status_transition(
        {"status": "jogando", "date_finished": orig_finish, "is_replaying": True, "replay_count": 0, "replay_dates": []},
        "zerado",
        today=hoje,
    )
    assert "date_finished" not in up3  # preservado
    assert up3["is_replaying"] is False
    assert up3["replay_count"] == 1
    assert up3["replay_dates"] == [hoje]


def test_parse_local_date_utc_to_brt():
    # 2026-12-19 01:00 UTC == 2026-12-18 22:00 America/Sao_Paulo
    dt = datetime(2026, 12, 19, 1, 0, tzinfo=timezone.utc)
    assert parse_local_date(dt) == date(2026, 12, 18)


def test_pick_random_backlog():
    games = [
        {"id": "1", "title": "Curto", "status": "backlog", "hltb_main_hours": 8.0, "platform_played": "steam", "via_gamepass": False},
        {"id": "2", "title": "Longo", "status": "backlog", "hltb_main_hours": 60.0, "platform_played": "xbox", "via_gamepass": True},
        {"id": "3", "title": "Zerado", "status": "zerado", "hltb_main_hours": 5.0, "platform_played": "steam", "via_gamepass": False},
    ]
    chosen, count = pick_random_backlog(games, max_hours=10.0, rng=random.Random(42))
    assert count == 1
    assert chosen["id"] == "1"


def test_build_stats_payload_pure():
    games = [
        {
            "id": "g1",
            "title": "Hades",
            "status": "zerado",
            "completed_100": True,
            "date_finished": date(2026, 3, 10),
            "date_completed_100": date(2026, 3, 20),
            "platform_played": "steam",
            "genres": ["Roguelike"],
            "price_paid": 50.0,
            "via_gamepass": False,
            "steam_minutes": 600,
            "xbox_minutes": 0,
            "manual_minutes": 0,
        },
        {
            "id": "g2",
            "title": "Relíquia",
            "status": "backlog",
            "completed_100": False,
            "backlog_added_at": datetime(2024, 1, 1, tzinfo=timezone.utc),
            "platform_played": "pc",
            "genres": ["RPG"],
            "steam_minutes": 0,
            "xbox_minutes": 0,
            "manual_minutes": 0,
        },
    ]
    logs = [
        {"id": "l1", "game_id": "g1", "played_date": date(2026, 3, 5), "duration_minutes": 180},
        {"id": "l2", "game_id": "g1", "played_date": date(2026, 3, 10), "duration_minutes": 120},
    ]
    stats = build_stats_payload(games, logs, year=2026, today=date(2026, 12, 18))
    assert stats["distinct_games_played"] == 1
    assert stats["highlights"]["best_value"]["title"] == "Hades"
    assert stats["highlights"]["best_value"]["cost_per_hour"] == 5.0
    assert stats["highlights"]["backlog_relic"]["title"] == "Relíquia"


def test_render_game_markdown_and_csv_row():
    md = render_game_markdown(
        {"id": "g1", "title": "Elden Ring", "status": "zerado", "rating": 5.0, "review": "Obra-prima."},
        [{"played_date": date(2026, 12, 10), "platform": "steam", "duration_minutes": 150, "cycle": 2, "notes": "Malenia derrotada"}],
    )
    assert "agente: futaba" in md
    assert "## Resenha" in md
    assert "### 2026-12-10 · steam · 2h30 · Run 2" in md

    parsed = parse_csv_row({"Name": "Hollow Knight", "Status": "Completed", "Platform": "Steam", "Rating": "9", "Hours": "42.5"})
    assert parsed["title"] == "Hollow Knight"
    assert parsed["status"] == "zerado"
    assert parsed["rating"] == 4.5
    assert parsed["manual_minutes"] == 2550
