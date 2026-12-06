"""Testes de Rewatching da Marin (tools.py, mal_sync.py, tools_stats.py).

Roda sem banco real nem internet: usa dublês de cursor/run_select/run_dml para validar
todas as transições de estado (iniciar rewatch, logar episódios na rodada, rewatch
implícito inclusive filme 1/1, concluir, cancelar, projetar episódios da rodada e
desfazer/restaurar sessão).
"""

from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from agents.marin import mal_sync, tools, tools_stats


class _FakeCursor:
    """Cursor mínimo que grava todas as queries executadas e devolve resultados pré-configurados."""

    def __init__(self, fetch_queue: list | None = None):
        self.executed: list[tuple[str, dict | tuple | None]] = []
        self._queue = list(fetch_queue or [])

    def execute(self, sql: str, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return self._queue.pop(0) if self._queue else None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _fake_conn_factory(cur: _FakeCursor):
    @contextmanager
    def _get_conn():
        conn = MagicMock()
        conn.cursor.return_value = cur
        yield conn
    return _get_conn


def _anime(**over) -> dict:
    base = {
        "id": "a1",
        "mal_id": 52991,
        "title": "Frieren",
        "status": "completo",
        "episodes_total": 28,
        "episodes_watched": 28,
        "date_started": date(2024, 1, 1),
        "date_finished": date(2024, 3, 22),
        "is_rewatching": False,
        "rewatch_count": 0,
        "current_cycle": 1,
        "rewatch_dates": [],
    }
    base.update(over)
    return base


# ─── start_rewatch ────────────────────────────────────────────────────────────

def test_start_rewatch_recusa_anime_nao_completo():
    with patch.object(tools, "_find_anime_by_query", return_value=_anime(status="assistindo", episodes_watched=5)):
        res = tools.start_rewatch("Frieren")
    assert res["status"] == "error"
    assert "completos" in res["message"]


def test_start_rewatch_recusa_se_ja_estiver_em_rewatch():
    with patch.object(tools, "_find_anime_by_query", return_value=_anime(is_rewatching=True, current_cycle=2)):
        res = tools.start_rewatch("Frieren")
    assert res["status"] == "error"
    assert "já está em rewatch" in res["message"]


def test_start_rewatch_avanca_cycle_zera_progresso_e_empurra_pro_mal():
    cur = _FakeCursor(fetch_queue=[{"coalesce": 1}])
    with patch.object(tools, "_find_anime_by_query", return_value=_anime()), \
         patch.object(tools, "get_conn", _fake_conn_factory(cur)), \
         patch.object(tools, "_push_best_effort") as push, \
         patch.object(tools, "_touch_calendar"):
        res = tools.start_rewatch("Frieren")

    assert res["status"] == "ok"
    assert res["current_cycle"] == 2
    assert res["is_rewatching"] is True

    update_sql, update_params = cur.executed[-1]
    assert "is_rewatching = TRUE" in update_sql
    assert "episodes_watched = 0" in update_sql
    assert update_params["cycle"] == 2

    push.assert_called_once_with(52991, status="completo", num_watched_episodes=0, is_rewatching=True)


# ─── cancel_rewatch ───────────────────────────────────────────────────────────

def test_cancel_rewatch_recusa_quando_nao_esta_em_rewatch():
    with patch.object(tools, "_find_anime_by_query", return_value=_anime(is_rewatching=False)):
        res = tools.cancel_rewatch("Frieren")
    assert res["status"] == "error"


def test_cancel_rewatch_restaura_progresso_sem_incrementar_rewatch_count():
    cur = _FakeCursor()
    with patch.object(tools, "_find_anime_by_query", return_value=_anime(is_rewatching=True, current_cycle=2, episodes_watched=4)), \
         patch.object(tools, "get_conn", _fake_conn_factory(cur)), \
         patch.object(tools, "_push_best_effort") as push, \
         patch.object(tools, "_touch_calendar"):
        res = tools.cancel_rewatch("Frieren")

    assert res["status"] == "ok"
    assert res["is_rewatching"] is False
    assert res["episodes_watched"] == 28
    update_sql, update_params = cur.executed[0]
    assert "is_rewatching = FALSE" in update_sql
    assert "rewatch_count" not in update_sql
    assert update_params["eps"] == 28
    push.assert_called_once_with(52991, status="completo", num_watched_episodes=28, is_rewatching=False)


# ─── log_watch em rewatch ─────────────────────────────────────────────────────

def test_log_watch_em_rewatch_grava_na_rodada_e_conclui_ao_atingir_total():
    cur = _FakeCursor(fetch_queue=[{"is_rewatching": False}])
    anime_rw = _anime(is_rewatching=True, current_cycle=2, episodes_watched=27)
    estado_final = [{"episodes_watched": 28, "episodes_total": 28, "status": "completo", "is_rewatching": False, "rewatch_count": 1}]

    with patch.object(tools, "_find_anime_by_query", return_value=anime_rw), \
         patch.object(tools, "get_conn", _fake_conn_factory(cur)), \
         patch.object(tools, "run_select", return_value=estado_final), \
         patch.object(tools, "_push_best_effort") as push, \
         patch.object(tools, "_push_note"), \
         patch.object(tools, "_touch_calendar"):
        res = tools.log_watch("Frieren", ep_start=28, ep_end=28, watched_date="2026-10-08")

    assert res["status"] == "ok"
    assert res["cycle"] == 2
    assert res["is_rewatch"] is True
    assert res["rewatch_completed"] is True

    # Verifica INSERT em watch_logs com cycle=2 e is_rewatch=True
    insert_sql, insert_params = cur.executed[0]
    assert "INSERT INTO watch_logs" in insert_sql
    assert insert_params["cycle"] == 2
    assert insert_params["is_rewatch"] is True

    # Verifica recálculo restrito à rodada ativa (cycle = %(cycle)s)
    recalc_sql, recalc_params = cur.executed[1]
    assert "AND cycle = %(cycle)s" in recalc_sql
    assert recalc_params["cycle"] == 2

    # Verifica push MAL com is_rewatching=False e num_times_rewatched=1
    push.assert_called_once_with(
        52991,
        status="completo",
        num_watched_episodes=28,
        is_rewatching=False,
        num_times_rewatched=1,
    )


def test_log_watch_implicito_em_filme_completo_inicia_e_conclui_rewatch():
    cur = _FakeCursor(fetch_queue=[{"coalesce": 1}, {"is_rewatching": False}])
    filme = _anime(title="Your Name", episodes_total=1, episodes_watched=1, is_rewatching=False, current_cycle=1)
    estado_final = [{"episodes_watched": 1, "episodes_total": 1, "status": "completo", "is_rewatching": False, "rewatch_count": 1}]

    with patch.object(tools, "_find_anime_by_query", return_value=filme), \
         patch.object(tools, "get_conn", _fake_conn_factory(cur)), \
         patch.object(tools, "run_select", return_value=estado_final), \
         patch.object(tools, "_push_best_effort") as push, \
         patch.object(tools, "_push_note"), \
         patch.object(tools, "_touch_calendar"):
        res = tools.log_watch("Your Name", ep_start=1, ep_end=1, watched_date="2026-10-08")

    assert res["status"] == "ok"
    assert res["cycle"] == 2
    assert res["is_rewatch"] is True
    assert res["rewatch_completed"] is True
    push.assert_called_once_with(
        52991, status="completo", num_watched_episodes=1, is_rewatching=False, num_times_rewatched=1
    )


# ─── projeção de episódios da rodada ──────────────────────────────────────────

def test_project_cycle_episodes_marca_apenas_episodios_da_rodada_atual():
    eps = [
        {"id": "e1", "number": 1, "watched": True, "watched_date": date(2024, 1, 1)},
        {"id": "e2", "number": 2, "watched": True, "watched_date": date(2024, 1, 2)},
        {"id": "e3", "number": 3, "watched": True, "watched_date": date(2024, 1, 3)},
    ]
    cycle_logs = [{"ep_start": 1, "ep_end": 1, "watched_date": date(2026, 10, 8)}]
    with patch.object(tools, "run_select", return_value=cycle_logs):
        out = tools.project_cycle_episodes("a1", 2, eps, episodes_watched=1)

    assert [e["watched"] for e in out] == [True, False, False]
    assert out[0]["watched_date"] == date(2026, 10, 8)
    assert out[1]["watched_date"] is None
    # Lista original não foi mutada
    assert eps[1]["watched"] is True


# ─── delete_watch_log reverte conclusão de rewatch ───────────────────────────

def test_delete_watch_log_em_rewatch_concluido_executa_reversao():
    cur = _FakeCursor()
    select_side = [
        [{"anime_id": "a1", "cycle": 2, "is_rewatch": True, "mal_id": 52991,
          "current_cycle": 2, "is_rewatching": False, "episodes_total": 12, "rewatch_count": 1}],
        [{"episodes_watched": 11, "episodes_total": 12, "status": "completo", "is_rewatching": True, "rewatch_count": 0}],
    ]
    with patch.object(tools, "run_select", side_effect=select_side), \
         patch.object(tools, "get_conn", _fake_conn_factory(cur)), \
         patch.object(tools, "_push_best_effort") as push, \
         patch.object(tools, "_touch_calendar"):
        res = tools.delete_watch_log("log-2")

    assert res["status"] == "ok"
    assert any("rewatch_count - 1" in sql for sql, _ in cur.executed)
    push.assert_called_once_with(
        52991, status="completo", num_watched_episodes=11, is_rewatching=True, num_times_rewatched=0
    )


# ─── mal_sync: push & pull com rewatch ───────────────────────────────────────

def test_mal_push_envia_is_rewatching_e_num_times_rewatched():
    resp = MagicMock(status_code=200)
    auth = MagicMock()
    auth.auth_header.return_value = {"Authorization": "Bearer x"}
    with patch.object(mal_sync, "MALAuth", return_value=auth), \
         patch("requests.patch", return_value=resp) as patch_http:
        ok = mal_sync.push_list_status(
            52991, status="completo", num_watched_episodes=3, is_rewatching=True, num_times_rewatched=2
        )
    assert ok is True
    data = patch_http.call_args.kwargs["data"]
    assert data["status"] == "completed"
    assert data["num_watched_episodes"] == "3"
    assert data["is_rewatching"] == "true"
    assert data["num_times_rewatched"] == "2"


def test_mal_pull_inicia_rewatch_local_quando_mal_entra_em_rewatch():
    cur = _FakeCursor(fetch_queue=[{"coalesce": 1}])
    anime_local = _anime(
        local_updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        mal_updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    with patch.object(mal_sync, "run_select", return_value=[anime_local]), \
         patch.object(mal_sync, "get_conn", _fake_conn_factory(cur)):
        res = mal_sync._upsert_mal_entry(
            mal_id=52991,
            title="Frieren",
            status_mal="completed",
            episodes_watched=3,
            score=9,
            updated_at_str="2026-10-08T12:00:00Z",
            is_rewatching=True,
            num_times_rewatched=0,
        )
    assert res == "updated"
    assert any("is_rewatching = TRUE" in sql for sql, _ in cur.executed)
    # Sessão de ajuste criada na rodada 2 com is_rewatch=True
    inserts = [(sql, p) for sql, p in cur.executed if "INSERT INTO watch_logs" in sql]
    assert len(inserts) == 1
    assert inserts[0][1]["cycle"] == 2
    assert inserts[0][1]["is_rewatch"] is True
    assert inserts[0][1]["ee"] == 3


# ─── stats: recorde de rewatches ─────────────────────────────────────────────

def test_stats_inclui_recorde_de_rewatches_concluidos():
    p = tools_stats.build_stats_payload(
        year=2026, month=None, today=date(2026, 10, 8),
        totals={"animes": 3, "sessions": 10, "episodes": 24, "completed": 2, "rewatches": 1, "dropped": 0, "avg_score": 9.0},
        prev_totals={"animes": 0, "sessions": 0, "episodes": 0, "completed": 0, "rewatches": 0, "dropped": 0, "avg_score": None},
        daily=[], scores=[9.0], rankings={}, top_anime=None, liked=[],
    )
    labels = [r["label"] for r in p["records"]]
    assert "Rewatches concluídos" in labels
    rw_rec = next(r for r in p["records"] if r["label"] == "Rewatches concluídos")
    assert rw_rec["value"] == "1 anime"
