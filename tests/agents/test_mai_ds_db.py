"""Spec 106: desfazer, sessões e estatísticas da Mai, com PostgreSQL de verdade e sem rede.

Rodar com um banco descartável em ``DATABASE_URL`` (sem ele, o arquivo é pulado).
"""

import os
from datetime import date, timedelta
from unittest.mock import patch

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida", allow_module_level=True)

from agents.mai import tools as mai  # noqa: E402
from agents.mai.tools_stats import get_stats_payload  # noqa: E402
from agents.mai.undo import _photo, undo_change, with_undo  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario("mai_ds_pytest", ["agents/mai/schema_pg.sql"]):
        yield


@pytest.fixture
def serie() -> str:
    """Série de 2 temporadas com 3 episódios cada, ainda não começada."""
    for t in ("series_favorites", "series_watch_logs", "series_episode_watches", "series_episodes", "seasons", "series"):
        mai.run_dml(f"DELETE FROM {t}")
    sid = mai.add_series(title="Série de teste")["series_id"]
    mai.run_dml("UPDATE series SET episodes_count = 6, network = 'Canal', genres = '{Drama}' WHERE id = %s", (sid,))
    for s in (1, 2):
        for e in (1, 2, 3):
            mai.run_dml("INSERT INTO series_episodes (id, series_id, season_number, episode_number, airing_status) VALUES (%s, %s, %s, %s, 'lancado')",
                        (f"{s}-{e}", sid, s, e))
    return sid


def _estado(sid: str) -> dict:
    """A foto da série, sem o carimbo de hora."""
    return {k: v for k, v in _photo(sid).items() if k != "updated_at"}


def _vai_e_volta(sid: str, acao) -> None:
    """A ação muda alguma coisa, e o Desfazer devolve tudo exatamente como estava."""
    antes = _estado(sid)
    feito = with_undo(sid, acao)
    assert feito["status"] == "ok" and _estado(sid) != antes
    assert undo_change(sid, feito["previous"], feito["updated_at"])["status"] == "ok"
    assert _estado(sid) == antes


def test_toda_gravacao_volta_atras(serie):
    _vai_e_volta(serie, lambda: mai.log_watch(serie, "2026-03-01", 1, 1, 2, rating=4))
    mai.log_watch(serie, "2026-03-01", 1, 1, 2)
    for acao in (
        lambda: mai.set_episode_watched(serie, 1, 3, True),
        lambda: mai.set_episode_watched(serie, 1, 1, False),
        lambda: mai.set_season_watched(serie, 2, True),
        lambda: mai.update_status(serie, "abandonada"),
        lambda: mai.rate_series(serie, 4.5),
        lambda: mai.set_notes(serie, "Uma nota"),
    ):
        _vai_e_volta(serie, acao)
    # Reassistir: a primeira vez fica como estava.
    mai.update_status(serie, "concluida")
    _vai_e_volta(serie, lambda: mai.start_rewatch(serie))
    mai.start_rewatch(serie)
    _vai_e_volta(serie, lambda: mai.log_watch(serie, "2026-04-01", 1, 1, 1))
    mai.set_season_watched(serie, 1, True)
    _vai_e_volta(serie, lambda: mai.set_season_watched(serie, 2, True))  # completa a rodada, e a rodada reabre
    _vai_e_volta(serie, lambda: mai.cancel_rewatch(serie))


def test_desfazer_recusa_se_a_serie_mudou_depois(serie):
    feito = with_undo(serie, lambda: mai.rate_series(serie, 3))
    mai.set_notes(serie, "Mudança mais nova")
    recusa = undo_change(serie, feito["previous"], feito["updated_at"])
    assert recusa["conflict"] and _estado(serie)["fields"]["rating"] == 3


def test_sessao_corrigida_ou_apagada_recalcula_o_progresso(serie):
    mai.set_episode_watched(serie, 1, 1, True, "2026-02-01")
    a = mai.log_watch(serie, "2026-03-01", 1, 2, 3)["log_id"]
    b = mai.log_watch(serie, "2026-03-01", 1, 3, 3)["log_id"]
    mai.log_watch(serie, "2026-03-02", 0, 1, 1)  # especial: conta no diário, mas não tem caixinha
    vistos = lambda: sorted(_estado(serie)["seen"])  # noqa: E731
    _vai_e_volta(serie, lambda: mai.delete_log(a))
    mai.delete_log(a)
    assert vistos() == [(1, 1), (1, 3)]  # o ep. 3 continua: a outra sessão também o cobre
    assert _estado(serie)["fields"]["episodes_watched"] == 2
    _vai_e_volta(serie, lambda: mai.update_log(b, {"season_number": 2, "ep_start": 1, "ep_end": 2}))
    mai.update_log(b, {"season_number": 2, "ep_start": 1, "ep_end": 2})
    assert vistos() == [(1, 1), (2, 1), (2, 2)] and mai._log_row(b)["episodes_count"] == 2
    assert mai.update_log(b, {"ep_end": 0})["status"] == "error"


def test_excluir_volta_e_favoritos_guardam_a_ordem(serie):
    outra = mai.add_series(title="Outra")["series_id"]
    assert mai.set_favorites([outra, serie])["previous"] == []
    mai.delete_series(serie)
    assert [f["id"] for f in mai.get_favorites()["favorites"]] == [outra]
    mai.restore_series(serie)
    assert [f["id"] for f in mai.get_favorites()["favorites"]] == [outra, serie]
    assert mai.set_favorites([serie, serie])["status"] == "error"


def test_estatisticas_batem_com_o_diario(serie):
    mai.log_watch(serie, "2025-05-01", 1, 1, 3)
    mai.log_watch(serie, "2025-05-01", 2, 1, 2)
    mai.log_watch(serie, "2024-05-01", episodes_count=4)
    mai.run_dml("UPDATE series SET status = 'concluida', date_finished = '2025-05-02', rating = 4.5 WHERE id = %s", (serie,))
    largada = mai.add_series(title="Largada")["series_id"]
    mai.run_dml("UPDATE series SET status = 'abandonada', date_abandoned = '2025-06-01' WHERE id = %s", (largada,))
    apagada = mai.add_series(title="Apagada")["series_id"]
    mai.log_watch(apagada, "2025-05-01", episodes_count=50)
    mai.delete_series(apagada)
    p = get_stats_payload(2025)
    k = {i["key"]: i for i in p["kpis"]}
    direto = mai.run_select("SELECT SUM(episodes_count) AS n FROM series_watch_logs WHERE series_id = %s AND watched_date BETWEEN %s AND %s",
                            (serie, date(2025, 1, 1), date(2025, 12, 31)))[0]["n"]
    assert k["episodes"]["value"] == direto == 5 and k["episodes"]["prev"] == 4
    assert (k["finished"]["value"], k["dropped"]["value"]) == (1, 1)
    assert p["records"][0]["value"] == "5 episódios" and p["rankings"]["networks"]["items"] == [{"label": "Canal", "count": 5}]
    assert next(d["count"] for d in p["distribution"] if d["bucket"] == "4.5") == 1 and p["first_year"] == 2024
    assert get_stats_payload(2025, 6)["kpis"][3]["value"] == 1 and get_stats_payload(2025, 13)["status"] == "error"


def test_migracao_ensaia_antes_de_gravar(serie):
    from scripts.migrate_mai_ds import main
    mai.run_dml("UPDATE series SET status = 'abandonada' WHERE id = %s", (serie,))
    mai.run_dml("DROP TABLE series_favorites")
    mai.run_dml("ALTER TABLE series DROP COLUMN date_abandoned")
    assert main() == {"column_missing": True, "table_missing": True, "to_fill": 1, "applied": False}
    assert main()["column_missing"]  # o ensaio não criou nada
    main(apply=True)
    assert main() == {"column_missing": False, "table_missing": False, "to_fill": 0, "applied": False}
    assert mai.run_select("SELECT date_abandoned AS d FROM series")[0]["d"] == mai._today_sp()


def test_lista_traz_o_proximo_episodio_da_rodada_atual(serie):
    def proximo():
        s = mai.list_series()["series"][0]
        return s["next_season"], s["next_episode"]

    assert proximo() == (1, 1)
    mai.log_watch(serie, "2026-03-01", 1, 1, 3)
    assert proximo() == (2, 1)
    mai.log_watch(serie, "2026-03-02", 2, 1, 3)
    assert proximo() == (None, None)
    mai.update_status(serie, "concluida")
    mai.start_rewatch(serie)
    assert proximo() == (1, 1)


def _vistos(sid: str) -> int:
    """Quantos episódios a série diz que foram vistos."""
    return _estado(sid)["fields"]["episodes_watched"]


def test_adicionar_uma_serie_removida_traz_o_historico_de_volta(serie):
    mai.run_dml("UPDATE series SET tmdb_id = 95396 WHERE id = %s", (serie,))
    mai.log_watch(serie, "2026-03-01", 1, 1, 2, rating=4)
    antes = _estado(serie)
    mai.delete_series(serie)
    volta = mai.add_series(tmdb_id=95396)
    assert (volta["status"], volta["restored"], volta["series_id"]) == ("ok", True, serie)
    assert _estado(serie) == antes and mai.add_series(tmdb_id=95396)["already_exists"]


def test_episodio_que_estreou_conta_como_lancado_pela_data(serie):
    from webapp.backend.hub_week import _next_episode_mai
    hoje = mai._today_sp()
    # Todos gravados como "agendado": o 1 estreou hoje, o 2 estreia amanhã e o 3 não tem data.
    for ep, dia in ((1, hoje), (2, hoje + timedelta(days=1)), (3, None)):
        mai.run_dml("UPDATE series_episodes SET airing_status = 'agendado', air_date = %s WHERE season_number = 1 AND episode_number = %s", (dia, ep))
    mai.update_status(serie, "assistindo")
    assert [e["airing_status"] for e in mai.get_episodes_for_season(serie, 1)["episodes"]] == ["lancado", "agendado", "agendado"]
    assert mai.list_series()["series"][0]["next_episode"] == 1 and _next_episode_mai(serie) == {"season": 1, "episode": 1}
    assert mai.get_currently_watching()["series"][0]["next_episode"]["airing_status"] == "lancado"
    assert [e["episode_number"] for e in mai.get_upcoming()["upcoming"]] == [1, 2]
    mai.set_season_watched(serie, 1, True)
    assert sorted(_estado(serie)["seen"]) == [(1, 1)]


def test_atualizacao_diaria_corrige_a_situacao_e_uma_falha_nao_para_as_outras(serie):
    from agents.mai.refresh import refresh_watching
    ontem = mai._today_sp() - timedelta(days=1)
    mai.run_dml("UPDATE series SET tmdb_id = 1, status = 'assistindo', title = 'B' WHERE id = %s", (serie,))
    mai.run_dml("UPDATE series_episodes SET airing_status = 'agendado', air_date = %s, still_url = 'x' WHERE season_number = 1", (ontem,))
    quebrada = mai.add_series(title="A", status="assistindo")["series_id"]  # vem antes na fila
    mai.run_dml("UPDATE series SET tmdb_id = 2 WHERE id = %s", (quebrada,))
    carimbo = _photo(serie)["updated_at"]

    def show(tmdb_id):
        if tmdb_id == 2:
            raise RuntimeError("TMDB fora")
        return {"title": "B", "seasons_count": 1, "episodes_count": 4}

    eps = [{"episode_number": n, "title": None, "air_date": ontem, "overview": None, "still_url": "x", "airing_status": "lancado"} for n in (1, 2, 3, 4)]
    temporada = {"name": "T1", "episode_count": 4, "air_date": None, "overview": None, "poster_url": None, "episodes": eps}
    with patch.object(mai.tmdb, "get_show", side_effect=show), patch.object(mai.tmdb, "get_season", return_value=temporada):
        feito = refresh_watching()
    assert (feito["checked"], feito["updated"], [e["title"] for e in feito["errors"]]) == (2, 1, ["A"])
    gravados = mai.run_select("SELECT airing_status AS a FROM series_episodes WHERE series_id = %s AND season_number = 1", (serie,))
    assert [r["a"] for r in gravados] == ["lancado"] * 4  # os três antigos e o episódio novo
    assert _photo(serie)["updated_at"] == carimbo  # o Desfazer de uma ação anterior continua valendo


def test_temporada_nova_depois_de_reassistir_conta_como_primeira_vez(serie):
    mai.run_dml("DELETE FROM series_episodes WHERE season_number = 2")
    mai.run_dml("UPDATE series SET episodes_count = 3 WHERE id = %s", (serie,))
    mai.log_watch(serie, "2026-01-01", 1, 1, 3)
    mai.update_status(serie, "concluida")
    mai.start_rewatch(serie)
    mai.set_season_watched(serie, 1, True)  # completa a reassistida: a rodada guardada fica em 2
    for e in (1, 2):
        mai.run_dml("INSERT INTO series_episodes (id, series_id, season_number, episode_number) VALUES (%s, %s, 2, %s)", (f"nova-{e}", serie, e))
    mai.update_status(serie, "assistindo")
    _vai_e_volta(serie, lambda: mai.log_watch(serie, "2026-05-01", 2, 1, 1))
    novo = mai.log_watch(serie, "2026-05-01", 2, 1, 1)
    s = mai.list_series()["series"][0]
    assert (novo["cycle"], novo["is_rewatch"], s["next_season"], s["next_episode"], s["episodes_watched"]) == (1, False, 2, 2, 4)
    mai.update_log(novo["log_id"], {"ep_end": 2})
    assert _vistos(serie) == 5
    mai.delete_log(novo["log_id"])
    assert _vistos(serie) == 3
    mai.update_status(serie, "concluida")
    assert mai.start_rewatch(serie)["current_cycle"] == 3


def test_episodio_ja_contado_nao_conta_de_novo(serie):
    mai.set_season_watched(serie, 1, True)
    mai.log_watch(serie, "2026-03-01", 1, 1, 3)
    repetida = mai.log_watch(serie, "2026-03-02", 1, 1, 3)["log_id"]
    mai.update_log(repetida, {"review": "De novo"})
    assert _vistos(serie) == 3
    # Sessão sem número de episódio soma por cima, e a próxima numerada não a apaga.
    mai.log_watch(serie, "2026-03-03", episodes_count=2)
    mai.log_watch(serie, "2026-03-04", 2, 1, 1)
    assert _vistos(serie) == 6
    # Série sem lista de episódios: vale o que o diário cobre, sem repetir.
    avulsa = mai.add_series(title="Só o título")["series_id"]
    primeira = mai.log_watch(avulsa, "2026-03-01", 1, 1, 4)["log_id"]
    mai.log_watch(avulsa, "2026-03-02", 1, 3, 5)
    assert _vistos(avulsa) == 5
    mai.delete_log(primeira)
    assert _vistos(avulsa) == 3
    # Na reassistida, repetir uma sessão também não pode encerrar a rodada antes da hora.
    mai.update_status(serie, "concluida")
    mai.start_rewatch(serie)
    mai.log_watch(serie, "2026-04-01", 1, 1, 3)
    assert not mai.log_watch(serie, "2026-04-02", 1, 1, 3)["rewatch_completed"] and _vistos(serie) == 3
