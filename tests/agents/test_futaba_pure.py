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


def _stats_fixture():
    games = [
        {"id": "g1", "title": "Hades", "status": "zerado", "completed_100": True, "date_finished": date(2026, 3, 10),
         "date_completed_100": date(2026, 3, 20), "platform_played": "steam", "genres": ["Roguelike"],
         "developers": ["Supergiant"], "franchise": "Hades", "rating": 4.5, "price_paid": 50.0, "via_gamepass": False,
         "steam_minutes": 600, "xbox_minutes": 0, "manual_minutes": 0, "cover_url": "http://c/h.jpg"},
        {"id": "g2", "title": "Antigo", "status": "zerado", "completed_100": False, "date_finished": date(2025, 3, 10),
         "platform_played": "pc", "genres": ["RPG"], "developers": ["Estúdio X"], "rating": 3.0,
         "steam_minutes": 0, "xbox_minutes": 0, "manual_minutes": 120},
        {"id": "g3", "title": "Apagado", "deleted": True, "platform_played": "pc", "genres": ["RPG"]},
    ]
    logs = [
        {"id": "l1", "game_id": "g1", "played_date": date(2026, 3, 5), "duration_minutes": 180, "people": [{"id": "p1", "name": "Ana"}]},
        {"id": "l2", "game_id": "g1", "played_date": date(2026, 3, 10), "duration_minutes": 120, "people": [{"id": "p1", "name": "Ana"}]},
        {"id": "l3", "game_id": "g1", "played_date": date(2026, 3, 10), "duration_minutes": 60},
        {"id": "l4", "game_id": "g2", "played_date": date(2025, 3, 2), "duration_minutes": 60},
        {"id": "l5", "game_id": "g3", "played_date": date(2026, 3, 2), "duration_minutes": 999, "deleted": True},
    ]
    return games, logs


def test_build_stats_payload_segue_o_contrato_do_design_system():
    games, logs = _stats_fixture()
    p = build_stats_payload(games, logs, year=2026, today=date(2026, 12, 18))
    assert set(p) >= {"period", "previous", "kpis", "daily", "monthly", "monthlyUnit", "distribution", "rankings", "records", "moments"}
    assert p["period"] == {"year": 2026, "month": None, "label": "2026"} and p["previous"] == {"label": "2025"}
    kpis = {k["key"]: k for k in p["kpis"]}
    assert (kpis["games"]["value"], kpis["games"]["prev"]) == (1, 1)
    assert (kpis["hours"]["value"], kpis["hours"]["prev"]) == (6.0, 1.0)          # 360 min vs 60 min
    assert kpis["beaten"]["value"] == 1 and kpis["completed_100"]["value"] == 1 and kpis["avg_rating"]["value"] == 4.5
    assert kpis["cost_per_hour"]["value"] == 5.0 and kpis["cost_per_hour"]["prefix"] == "R$ "
    assert len(p["monthly"]) == 12 and p["monthly"][2] == {"month": 3, "value": 6.0}
    assert [d for d in p["daily"] if d["date"] == "2026-03-10"][0]["value"] == 180
    assert len(p["distribution"]) == 10 and {d["bucket"]: d["count"] for d in p["distribution"]}["4.5"] == 1
    assert p["rankings"]["genres"]["items"] == [{"label": "Roguelike", "count": 1}]
    assert p["rankings"]["developers"]["items"][0]["label"] == "Supergiant"
    assert p["rankings"]["franchises"]["items"][0]["label"] == "Hades"
    assert p["rankings"]["partners"]["items"] == [{"label": "Ana", "count": 2}]
    records = {r["label"]: r for r in p["records"]}
    assert records["Maior maratona"]["value"] == "3h 00min" and records["Maior maratona"]["detail"] == "10/03/2026"
    assert records["Jogo mais jogado"]["detail"] == "Hades" and records["Melhor custo-benefício"]["value"] == "R$ 5,00/h"
    assert p["moments"][0]["title"] == "Hades" and p["moments"][0]["image"] == "http://c/h.jpg"
    assert p["first_year"] == 2025
    assert not any("sequência" in r["label"].lower() for r in p["records"])         # sem streaks (acessibilidade cognitiva)


def test_stats_comparacao_mesmo_trecho_do_ano_anterior_e_mes():
    games, logs = _stats_fixture()
    # Em 1º de março de 2026 o ano anterior é cortado em 1º de março de 2025: a sessão de 02/03/2025 fica de fora.
    p = build_stats_payload(games, logs, year=2026, today=date(2026, 3, 1))
    assert p["previous"] is None                       # nada no trecho anterior → sem delta
    assert all(k["prev"] is None for k in p["kpis"])
    mes = build_stats_payload(games, logs, year=2026, month=3, today=date(2026, 12, 18))
    assert mes["period"]["label"] == "Março de 2026" and mes["previous"] == {"label": "Março de 2025"}
    assert {k["key"]: k["value"] for k in mes["kpis"]}["hours"] == 6.0
    vazio = build_stats_payload(games, logs, year=2026, month=7, today=date(2026, 12, 18))
    assert all(k["value"] == 0 for k in vazio["kpis"]) and vazio["records"] == [] and vazio["rankings"] == {}
    tudo = build_stats_payload(games, logs, year=0, today=date(2026, 12, 18))
    assert tudo["period"]["label"] == "Todo o período" and tudo["previous"] is None


def test_stats_29_de_fevereiro_nao_quebra():
    games, logs = _stats_fixture()
    p = build_stats_payload(games, logs, year=2028, today=date(2028, 2, 29))
    assert p["period"]["year"] == 2028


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


def test_status_inicial_so_jogando_se_jogou_nos_ultimos_14_dias():
    """Importação das lojas: só o recente vira 'jogando'; o resto vai para a biblioteca."""
    from agents.futaba.models_pure import initial_import_status, last_played_date

    hoje = date(2026, 12, 18)
    # sem horas nem conquistas: sempre biblioteca
    assert initial_import_status(False, date(2026, 12, 17), hoje) == "biblioteca"
    # limite da janela: 14 dias entra, 15 não
    assert initial_import_status(True, date(2026, 12, 4), hoje) == "jogando"
    assert initial_import_status(True, date(2026, 12, 3), hoje) == "biblioteca"
    # data desconhecida: biblioteca, a não ser que a consulta já seja "jogados recentemente"
    assert initial_import_status(True, None, hoje) == "biblioteca"
    assert initial_import_status(True, None, hoje, assume_recent=True) == "jogando"
    # Steam (epoch) e Xbox (ISO); 0/vazio/lixo = desconhecido; usa o dia LOCAL (UTC-3)
    assert last_played_date(0) is None and last_played_date("") is None and last_played_date("lixo") is None
    assert last_played_date("2026-11-16T01:30:00Z") == date(2026, 11, 15)
    assert last_played_date(1763168400) == date(2025, 11, 14)  # 01:00 UTC ainda é dia 14 em UTC-3
