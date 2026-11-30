"""Testes de integração da Mai (séries de TV) contra um PostgreSQL real.

O TMDB é sempre simulado (nenhuma chamada de rede). O banco é um temporário criado só para este
arquivo, com o schema real de ``agents/mai/schema_pg.sql``.

Como rodar (banco descartável, nunca o de produção):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    pytest tests/agents/test_mai_db.py -v

Sem ``DATABASE_URL`` o módulo inteiro é pulado.
"""

import os
from unittest.mock import patch

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Mai pulados.", allow_module_level=True)

from agents.mai import tools as mai  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402

# Metadados que o TMDB "devolveria" para uma série com 2 temporadas.
META_DARK = {
    "title": "Dark", "title_original": "Dark", "imdb_id": "tt5753856", "first_air_date": "2017-12-01",
    "series_status": "finalizada", "network": "Netflix", "seasons_count": 0, "episodes_count": 26,
    "genres": ["Drama", "Mistério"], "overview": "Viagem no tempo.",
}


@pytest.fixture(scope="module", autouse=True)
def _banco():
    """Criar o banco temporário uma vez para o arquivo todo."""
    with banco_temporario("mai_pytest", ["agents/mai/schema_pg.sql"]):
        yield


@pytest.fixture
def serie():
    """Criar uma série manual e devolver o id, limpando o catálogo antes de cada teste."""
    mai.run_dml("DELETE FROM series_watch_logs")
    mai.run_dml("DELETE FROM series_episodes")
    mai.run_dml("DELETE FROM seasons")
    mai.run_dml("DELETE FROM series")
    return mai.add_series(title="Breaking Bad")["series_id"]


def _linha(series_id: str) -> dict:
    """Ler a linha atual da série direto do banco."""
    return mai.run_select("SELECT * FROM series WHERE id = %s", (series_id,))[0]


def test_add_series_manual_grava_titulo_normalizado_e_status_padrao():
    mai.run_dml("DELETE FROM series")
    resposta = mai.add_series(title="Pokémon")
    assert resposta["status"] == "ok"
    linha = _linha(resposta["series_id"])
    assert linha["normalizado"] == "pokemon"
    assert linha["status"] == "quero_assistir" and linha["source"] == "manual"


def test_add_series_com_tmdb_grava_metadados_e_nao_duplica():
    mai.run_dml("DELETE FROM series")
    with patch.object(mai.tmdb, "get_show", return_value=META_DARK):
        primeira = mai.add_series(tmdb_id=70523)
        segunda = mai.add_series(tmdb_id=70523)
    assert primeira["title"] == "Dark"
    # Segunda tentativa reaproveita a série em vez de criar outra.
    assert segunda["already_exists"] is True and segunda["series_id"] == primeira["series_id"]
    linha = _linha(primeira["series_id"])
    assert linha["network"] == "Netflix" and linha["genres"] == ["Drama", "Mistério"]
    assert mai.run_select("SELECT COUNT(*) AS n FROM series")[0]["n"] == 1


def test_add_series_continua_mesmo_se_o_tmdb_cair():
    mai.run_dml("DELETE FROM series")
    with patch.object(mai.tmdb, "get_show", side_effect=RuntimeError("TMDB fora")):
        resposta = mai.add_series(tmdb_id=999, title="Plano B")
    assert resposta["status"] == "ok" and resposta["title"] == "Plano B"


def test_log_watch_incrementa_episodios_e_passa_para_assistindo(serie):
    resposta = mai.log_watch(serie, watched_date="2026-11-01", season_number=1, ep_start=1, ep_end=3, rating=4.5)
    assert resposta["status"] == "ok" and resposta["episodes_count"] == 3
    linha = _linha(serie)
    assert linha["episodes_watched"] == 3 and linha["status"] == "assistindo"
    assert str(linha["date_started"]) == "2026-11-01"


def test_log_watch_recusa_nota_invalida_sem_gravar(serie):
    assert mai.log_watch(serie, rating=7)["status"] == "error"
    assert mai.run_select("SELECT COUNT(*) AS n FROM series_watch_logs")[0]["n"] == 0


def test_update_status_concluida_registra_data_de_termino(serie):
    assert mai.update_status(serie, "concluida")["status"] == "ok"
    linha = _linha(serie)
    assert linha["status"] == "concluida" and linha["date_finished"] is not None


def test_update_status_serie_inexistente():
    assert mai.update_status("nao-existe", "assistindo")["status"] == "error"


def test_rate_series_grava_e_remove_a_nota(serie):
    assert mai.rate_series(serie, 4.5)["status"] == "ok"
    assert float(_linha(serie)["rating"]) == 4.5 and _linha(serie)["rating_source"] == "own"
    mai.rate_series(serie, None)
    assert _linha(serie)["rating"] is None


def test_set_notes_grava_e_texto_vazio_apaga(serie):
    mai.set_notes(serie, "Obra-prima")
    assert _linha(serie)["notes"] == "Obra-prima"
    mai.set_notes(serie, "")
    assert _linha(serie)["notes"] is None


def test_list_series_filtra_por_status(serie):
    mai.add_series(title="The Wire", status="assistindo")
    assistindo = mai.list_series(status="assistindo")
    assert assistindo["total"] == 1 and assistindo["series"][0]["title"] == "The Wire"
    assert mai.list_series()["total"] == 2


def test_listas_de_apoio_watchlist_assistindo_e_diario(serie):
    mai.add_series(title="Dark", status="assistindo")
    assert mai.get_watchlist()["status"] == "ok"
    assert mai.get_currently_watching()["status"] == "ok"
    mai.log_watch(serie, watched_date="2026-11-02", episodes_count=2)
    diario = mai.get_diary(limit=10)
    assert diario["status"] == "ok"


def test_get_series_detail_traz_a_serie_e_erro_para_id_ruim(serie):
    assert mai.get_series_detail(serie)["status"] == "ok"
    assert mai.get_series_detail("nao-existe")["status"] == "error"


def test_get_stats_e_get_upcoming_respondem_com_catalogo_pequeno(serie):
    mai.log_watch(serie, watched_date="2026-11-03", episodes_count=1)
    assert mai.get_stats()["status"] == "ok"
    assert mai.get_upcoming()["status"] == "ok"


def test_delete_series_some_do_catalogo(serie):
    assert mai.delete_series(serie)["status"] == "ok"
    assert mai.get_series_detail(serie)["status"] == "error"
    assert mai.list_series()["total"] == 0


def test_search_local_acha_sem_acento(serie):
    mai.add_series(title="Pokémon")
    achados = mai.search_local("pokemon")
    assert any(a["label"] == "Pokémon" for a in achados)
