"""Testes de Releitura da Frieren (tools.py, mal_sync.py, tools_stats.py).

Valida sem banco real nem rede:
- start_reread / cancel_reread (recusas e transições válidas);
- log_reading em releitura (sem erro de delta negativo, páginas/capítulos/volumes, conclusão automática);
- log_reading implícito em livro já lido (inicia rodada 2 automaticamente);
- finish_book_by_id em releitura (preserva date_finished original e incrementa reread_count);
- delete_reading_log revertendo conclusão de releitura;
- push/pull MAL de mangá com is_rereading e num_times_reread;
- estatísticas incluindo "Releituras concluídas".
"""

from contextlib import contextmanager
from datetime import date, datetime, timezone
from unittest.mock import MagicMock, patch

from agents.frieren import mal_sync, tools, tools_stats


class _FakeCursor:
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


def _book(**over) -> dict:
    base = {
        "id": "b1",
        "title": "Duna",
        "author": "Frank Herbert",
        "status": "lido",
        "total_pages": 680,
        "progress_unit": "pages",
        "first_unit": 1,
        "date_started": date(2024, 1, 1),
        "date_finished": date(2024, 2, 10),
        "rating": 5.0,
        "mal_manga_id": None,
        "is_rereading": False,
        "reread_count": 0,
        "current_cycle": 1,
        "reread_dates": [],
    }
    base.update(over)
    return base


# ─── start_reread / cancel_reread ─────────────────────────────────────────────

def test_start_reread_recusa_livro_nao_lido():
    with patch.object(tools, "get_book_by_id", return_value=_book(status="lendo")):
        res = tools.start_reread_by_id("b1")
    assert res["status"] == "error"
    assert "já lidos" in res["message"]


def test_start_reread_avanca_cycle_e_mantem_status_lido():
    dmls: list[tuple[str, dict]] = []
    with patch.object(tools, "get_book_by_id", return_value=_book()), \
         patch.object(tools, "run_select", return_value=[{"mc": 1}]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_after_local_change") as after:
        res = tools.start_reread_by_id("b1")

    assert res["status"] == "ok"
    assert res["current_cycle"] == 2
    assert res["is_rereading"] is True
    assert "is_rereading = TRUE" in dmls[0][0]
    assert "status" not in dmls[0][0].lower()
    assert dmls[0][1]["cycle"] == 2
    after.assert_called_once_with("b1")


def test_cancel_reread_desliga_flag_sem_incrementar_reread_count():
    dmls: list[tuple[str, dict]] = []
    with patch.object(tools, "get_book_by_id", return_value=_book(is_rereading=True, current_cycle=2)), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_after_local_change") as after:
        res = tools.cancel_reread_by_id("b1")

    assert res["status"] == "ok"
    assert res["is_rereading"] is False
    assert "is_rereading = FALSE" in dmls[0][0]
    assert "reread_count" not in dmls[0][0]
    after.assert_called_once_with("b1")


# ─── log_reading em releitura ─────────────────────────────────────────────────

def test_log_reading_em_releitura_parte_do_zero_sem_erro_de_delta_negativo():
    dmls: list[tuple[str, dict]] = []
    book_rr = _book(is_rereading=True, current_cycle=2)
    with patch.object(tools, "_find_book_by_query", return_value=book_rr), \
         patch.object(tools, "run_select", return_value=[]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_after_local_change"):
        msg = tools.log_reading("Duna", current_page=50, log_date="2026-10-08")

    assert "menor que a última" not in msg
    assert "releitura (2ª vez)" in msg
    assert "50 páginas" in msg
    ins_sql, ins_params = dmls[0]
    assert "INSERT INTO reading_logs" in ins_sql
    assert ins_params["page_start"] == 0
    assert ins_params["page_end"] == 50
    assert ins_params["pages_read"] == 50
    assert ins_params["cycle"] == 2
    assert ins_params["is_reread"] is True


def test_log_reading_implicito_em_livro_lido_inicia_e_conclui_se_chegar_ao_fim():
    dmls: list[tuple[str, dict]] = []
    book_lido = _book(total_pages=200, is_rereading=False, current_cycle=1)
    with patch.object(tools, "_find_book_by_query", return_value=book_lido), \
         patch.object(tools, "run_select", side_effect=[[{"page_end": 200}], [{"mc": 1}]]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_after_local_change"):
        msg = tools.log_reading("Duna", current_page=200, log_date="2026-10-08")

    assert "releitura concluída!" in msg
    # 1º DML liga is_rereading=TRUE; 2º insere log cycle=2; 3º conclui releitura
    assert "is_rereading = TRUE" in dmls[0][0]
    assert dmls[1][1]["cycle"] == 2 and dmls[1][1]["is_reread"] is True
    assert "reread_count = reread_count + 1" in dmls[2][0]


def test_finish_book_by_id_em_releitura_preserva_date_finished_original():
    dmls: list[tuple[str, dict]] = []
    book_rr = _book(is_rereading=True, current_cycle=2, date_finished=date(2024, 2, 10))
    with patch.object(tools, "get_book_by_id", return_value=book_rr), \
         patch.object(tools, "run_select", return_value=[{"total_pages_read": 680}]), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_after_local_change"):
        msg = tools.finish_book_by_id("b1", rating=5.0, date_finished="2026-10-08")

    assert "Releitura de <b>Duna</b> concluída" in msg
    sql = dmls[0][0]
    assert "reread_count  = reread_count + 1" in sql
    assert "reread_dates  = array_append" in sql
    # Não sobrescreve date_finished da 1ª leitura
    assert "date_finished =" not in sql


def test_delete_reading_log_reverte_conclusao_de_releitura():
    dmls: list[tuple[str, dict]] = []
    selects = [
        [{"book_id": "b1", "book_title": "Duna", "date": date(2026, 10, 8), "pages_read": 80,
          "cycle": 2, "current_cycle": 2, "is_rereading": False, "total_pages": 680, "reread_count": 1}],
        [{"pos": 600}],
    ]
    with patch.object(tools, "run_select", side_effect=selects), \
         patch.object(tools, "run_dml", side_effect=lambda s, p=None: dmls.append((s, p))), \
         patch.object(tools, "_after_local_change"):
        msg = tools.delete_reading_log("log-2")

    assert "Log removido" in msg
    assert any("reread_count - 1" in s for s, _ in dmls)


# ─── MAL Manga sync (push & pull) ─────────────────────────────────────────────

def test_mal_manga_push_envia_is_rereading_e_num_times_reread():
    resp = MagicMock(status_code=200)
    auth = MagicMock()
    auth.auth_header.return_value = {"Authorization": "Bearer x"}
    with patch.object(mal_sync, "MALAuth", return_value=auth), \
         patch("requests.patch", return_value=resp) as patch_http:
        ok = mal_sync.push_manga_status(
            2, status="lido", chapters_read=15, is_rereading=True, num_times_reread=1
        )
    assert ok is True
    data = patch_http.call_args.kwargs["data"]
    assert data["status"] == "completed"
    assert data["num_chapters_read"] == "15"
    assert data["is_rereading"] == "true"
    assert data["num_times_reread"] == "1"


def test_mal_manga_pull_inicia_releitura_quando_mal_entra_em_rereading():
    cur = _FakeCursor(fetch_queue=[{"mc": 1}, {"pos": 0}])
    livro_local = _book(
        mal_manga_id=2, progress_unit="chapters", total_pages=370,
        local_updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        mal_updated_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    entrada = {
        "node": {"id": 2, "title": "Berserk"},
        "list_status": {
            "status": "completed",
            "score": 10,
            "num_chapters_read": 25,
            "num_volumes_read": 0,
            "is_rereading": True,
            "num_times_reread": 0,
            "updated_at": "2026-10-08T12:00:00Z",
        },
    }
    with patch.object(mal_sync, "run_select", return_value=[livro_local]), \
         patch.object(mal_sync, "get_conn", _fake_conn_factory(cur)):
        res = mal_sync._upsert_manga_entry(entrada)

    assert res == "updated"
    assert any("is_rereading = TRUE" in sql for sql, _ in cur.executed)
    inserts = [(sql, p) for sql, p in cur.executed if "INSERT INTO reading_logs" in sql]
    assert len(inserts) == 1
    assert inserts[0][1]["cycle"] == 2
    assert inserts[0][1]["is_reread"] is True
    assert inserts[0][1]["ate"] == 25


# ─── stats: recorde de releituras ─────────────────────────────────────────────

def test_stats_frieren_inclui_recorde_de_releituras():
    p = tools_stats.build_stats_payload(
        year=2026, month=None, today=date(2026, 10, 8),
        totals={"started": 1, "finished": 2, "rereads": 1, "abandoned": 0, "pages": 680,
                "chapters": 0, "volumes": 0, "sessions": 10, "days_reading": 10,
                "days_per_book": 10.0, "longest_pages": 680, "avg_rating": 5.0},
        prev_totals={"started": 0, "finished": 0, "rereads": 0, "abandoned": 0, "pages": 0,
                     "chapters": 0, "volumes": 0, "sessions": 0, "days_reading": 0,
                     "days_per_book": None, "longest_pages": 0, "avg_rating": None},
        daily=[], ratings=[5.0], rankings={}, longest=None, fastest=None, genre_count=1, moments=[],
    )
    rr_rec = next(r for r in p["records"] if r["label"] == "Releituras concluídas")
    assert rr_rec["value"] == "1 livro"
