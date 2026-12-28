"""Spec 106: desfazer, sessões e estatísticas da Mai, com PostgreSQL de verdade e sem rede.

Rodar com um banco descartável em ``DATABASE_URL`` (sem ele, o arquivo é pulado).
"""

import os
from datetime import date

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
