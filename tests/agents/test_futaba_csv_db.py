"""Importação CSV da Futaba contra PostgreSQL descartável: idempotência, fusão, excluídos e relatório."""
import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("FUTABA_TEST_DATABASE_URL"), reason="Banco descartável não configurado")

BACKLOGGD = "Name,Status,Platform,Rating,Hours\nHades,Completed,Steam,5,45\nCeleste,Playing,PC,4.5,10\n"
PLAYNITE = "Title,CompletionStatus,Source,Score,Playtime\nHi-Fi Rush,Beaten,Game Pass,9,12.5\nDoom,Plan to Play,PC,,0\n"
TABULAR = "title,status,platform,rating,hours,steam_appid,via_gamepass\nInside,zerado,xbox,4,3,,sim\nPortal,backlog,steam,,0,400,\n"


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["FUTABA_TEST_DATABASE_URL"])
    monkeypatch.setenv("DB_POOL_ENABLED", "false")
    from agents.db import run_dml
    from agents.futaba import schema, tools
    from unittest.mock import patch

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE play_logs, games CASCADE")
    with patch.object(tools, "_touch_calendar"), patch.object(tools, "_push_note"):
        yield


def _csv(tmp_path, texto):
    f = tmp_path / "jogos.csv"
    f.write_text(texto, encoding="utf-8")
    return f


def _estado():
    from agents.db import run_select

    return run_select("SELECT title, status, platform_played, rating, manual_minutes, via_gamepass, source, deleted FROM games ORDER BY title")


@pytest.mark.parametrize("conteudo,esperados", [(BACKLOGGD, 2), (PLAYNITE, 2), (TABULAR, 2)])
def test_import_e_idempotente_nos_tres_formatos(db, tmp_path, conteudo, esperados):
    from scripts.import_games_csv import import_games_csv

    arq = _csv(tmp_path, conteudo)
    primeira = import_games_csv(arq, apply=True, enrich_metadata=False)
    assert primeira["criados"] == esperados and primeira["erros"] == []
    antes = _estado()
    segunda = import_games_csv(arq, apply=True, enrich_metadata=False)
    assert segunda["criados"] == 0 and segunda["fundidos"] == esperados
    assert _estado() == antes
    assert len(antes) == esperados


def test_valores_importados_backloggd_playnite_e_tabular(db, tmp_path):
    from scripts.import_games_csv import import_games_csv

    for texto in (BACKLOGGD, PLAYNITE, TABULAR):
        import_games_csv(_csv(tmp_path, texto), apply=True, enrich_metadata=False)
    por_titulo = {g["title"]: g for g in _estado()}
    assert (por_titulo["Hades"]["status"], por_titulo["Hades"]["rating"], por_titulo["Hades"]["manual_minutes"]) == ("zerado", 5.0, 2700)
    assert por_titulo["Hi-Fi Rush"]["platform_played"] == "pc_gamepass" and por_titulo["Hi-Fi Rush"]["via_gamepass"] is True
    assert por_titulo["Hi-Fi Rush"]["rating"] == 4.5 and por_titulo["Hi-Fi Rush"]["manual_minutes"] == 750
    assert por_titulo["Inside"]["via_gamepass"] is True and por_titulo["Portal"]["source"] == "csv"


def test_dry_run_compara_com_o_catalogo_existente_e_nao_grava(db, tmp_path):
    from agents.db import run_dml
    from agents.futaba import tools
    from scripts.import_games_csv import import_games_csv

    tools.add_game(title="Hades", enrich_metadata=False)                          # já existe
    excluido = tools.add_game(title="Celeste", enrich_metadata=False)["game"]       # existe mas foi excluído
    run_dml("UPDATE games SET deleted = TRUE WHERE id = %s", (excluido["id"],))
    arq = _csv(tmp_path, "Title,Status\nHades,Completed\nCeleste,Playing\nInside,Backlog\ninside,Backlog\n")
    antes = _estado()
    seco = import_games_csv(arq, apply=False, enrich_metadata=False)
    assert seco["dry_run"] is True and seco["comparou_catalogo"] is True
    assert (seco["criados"], seco["fundidos"], seco["pulados"]) == (1, 2, 1)       # Inside; Hades + inside repetido; Celeste excluído
    assert _estado() == antes                                                        # nada gravado
    real = import_games_csv(arq, apply=True, enrich_metadata=False)
    assert (real["criados"], real["fundidos"], real["pulados"]) == (seco["criados"], seco["fundidos"], seco["pulados"])


def test_jogo_excluido_nunca_volta_e_horas_so_aumentam(db, tmp_path):
    from agents.db import run_dml, run_select
    from agents.futaba import tools
    from scripts.import_games_csv import import_games_csv

    g = tools.add_game(title="Hades", enrich_metadata=False)["game"]
    run_dml("UPDATE games SET manual_minutes = 600 WHERE id = %s", (g["id"],))
    import_games_csv(_csv(tmp_path, "Title,Hours\nHades,5\n"), apply=True, enrich_metadata=False)
    assert run_select("SELECT manual_minutes FROM games")[0]["manual_minutes"] == 600      # menor não sobrescreve
    import_games_csv(_csv(tmp_path, "Title,Hours\nHades,20\n"), apply=True, enrich_metadata=False)
    assert run_select("SELECT manual_minutes FROM games")[0]["manual_minutes"] == 1200
    run_dml("UPDATE games SET deleted = TRUE")
    res = import_games_csv(_csv(tmp_path, "Title\nHades\n"), apply=True, enrich_metadata=False)
    assert res["pulados"] == 1 and run_select("SELECT deleted FROM games")[0]["deleted"] is True


def test_relatorio_de_avisos_e_erros_por_linha(db, tmp_path):
    from scripts.import_games_csv import import_games_csv

    arq = _csv(tmp_path, "Title,Status,Platform,Rating,Hours\nA,quase,Atari,11,x\n,,,,\nB,Playing,PC,3.3,1,\n")
    res = import_games_csv(arq, apply=True, enrich_metadata=False)
    assert res["criados"] == 2 and res["pulados"] == 1 and res["erros"] == []
    texto = " ".join(res["avisos"])
    assert "Linha 2 (A)" in texto and "status 'quase'" in texto and "plataforma 'Atari'" in texto and "horas 'x'" in texto
    notas = {g["title"]: g["rating"] for g in _estado()}
    assert "nota '11' inválida" in texto
    assert notas["A"] is None and notas["B"] == 3.5            # 11 sai do intervalo; 3.3 vai para o meio ponto mais próximo
