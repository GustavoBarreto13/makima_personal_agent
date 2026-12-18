"""Testes do importador CSV da Futaba (dry-run e parse multi-formato)."""

from __future__ import annotations

from scripts.import_games_csv import import_games_csv, parse_csv_row


def test_parse_multi_formato_csv():
    backloggd = parse_csv_row({"Name": "Persona 5 Royal", "Status": "Playing", "Platform": "Steam", "Rating": "5", "Hours": "80"})
    assert backloggd["title"] == "Persona 5 Royal"
    assert backloggd["status"] == "jogando"
    assert backloggd["platform_played"] == "steam"
    assert backloggd["rating"] == 5.0
    assert backloggd["manual_minutes"] == 4800

    playnite = parse_csv_row({"Title": "Hi-Fi Rush", "CompletionStatus": "Beaten", "Source": "Game Pass", "Score": "9", "Playtime": "12.5"})
    assert playnite["status"] == "zerado"
    assert playnite["platform_played"] == "pc_gamepass"
    assert playnite["rating"] == 4.5
    assert playnite["manual_minutes"] == 750


def test_import_csv_dry_run(tmp_path):
    csv_file = tmp_path / "games.csv"
    csv_file.write_text(
        "Title,Status,Platform,Rating,Hours\n"
        "Hades,Completed,Steam,5,45\n"
        ",Backlog,PC,,0\n"
        "Celeste,Backlog,PC,4.5,10\n",
        encoding="utf-8",
    )
    res = import_games_csv(csv_file, apply=False, enrich_metadata=False)
    assert res["status"] == "ok"
    assert res["dry_run"] is True
    assert res["criados"] == 2
    assert res["pulados"] == 1
    assert res["erros"] == []
