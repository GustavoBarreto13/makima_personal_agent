"""Testes unitários puros do calendário da Kaguya (sem PostgreSQL).

Cobre o deslocamento de blocos de horário (``_shift_time_block``) e a montagem das
ocorrências virtuais em ``list_tasks_in_range`` para séries recorrentes (inclusive de
experimentos) com ``start_at``/``end_at``.
"""

from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from agents.kaguya import tools_calendar as C

SP_TZ = ZoneInfo("America/Sao_Paulo")


def test_shift_time_block_none():
    assert C._shift_time_block(None, None, date(2026, 12, 10)) == (None, None)


def test_shift_time_block_preserva_horario_sp_e_duracao():
    # 10:00–10:30 BRT no dia 09 → deslocado para dia 11.
    start = datetime(2026, 12, 9, 10, 0, tzinfo=SP_TZ)
    end = datetime(2026, 12, 9, 10, 30, tzinfo=SP_TZ)
    s_iso, e_iso = C._shift_time_block(start, end, date(2026, 12, 11))
    assert s_iso == "2026-12-11T10:00:00-03:00"
    assert e_iso == "2026-12-11T10:30:00-03:00"


def test_shift_time_block_apos_21h_brt_armazenado_em_utc():
    # 22:00 BRT de 09/12 é armazenado pelo Postgres como 01:00 UTC de 10/12.
    # O cálculo do delta precisa usar a data local em SP (09/12), não a data UTC (10/12).
    start_utc = datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc)
    end_utc = datetime(2026, 12, 10, 1, 30, tzinfo=timezone.utc)
    s_iso, e_iso = C._shift_time_block(start_utc, end_utc, date(2026, 12, 11))
    assert s_iso == "2026-12-11T22:00:00-03:00"
    assert e_iso == "2026-12-11T22:30:00-03:00"


def test_shift_time_block_cruza_meia_noite_e_sem_end():
    start = datetime(2026, 12, 9, 23, 30, tzinfo=SP_TZ)
    end = datetime(2026, 12, 10, 0, 30, tzinfo=SP_TZ)
    s_iso, e_iso = C._shift_time_block(start, end, date(2026, 12, 11))
    assert s_iso == "2026-12-11T23:30:00-03:00"
    assert e_iso == "2026-12-12T00:30:00-03:00"

    s_only, e_none = C._shift_time_block(start, None, date(2026, 12, 11))
    assert s_only == "2026-12-11T23:30:00-03:00"
    assert e_none is None


def test_list_tasks_in_range_desloca_bloco_das_ocorrencias_virtuais(monkeypatch):
    """Série diária de 5 dias (dia 3 vivo, dias 4 e 5 virtuais): cada virtual cai no seu dia."""
    live_row = {
        "id": 77,
        "project_id": 1,
        "column_id": None,
        "parent_id": None,
        "title": "Experimento 5 dias",
        "description": None,
        "type": "task",
        "priority": 0,
        "due_date": date(2026, 12, 9),
        "due_time": time(9, 0),
        "start_at": datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc),  # 09:00-03:00
        "end_at": datetime(2026, 12, 9, 12, 30, tzinfo=timezone.utc),   # 09:30-03:00
        "duration_min": 30,
        "my_day_date": None,
        "google_event_id": None,
        "gtd_status": None,
        "waiting_note": None,
        "waiting_since": None,
        "context_id": None,
        "start_date": None,
        "follow_up_date": None,
        "waiting_person_id": None,
        "series_id": "exp-series-1",
        "skipped": False,
        "deadline": None,
        "reminder_lead_min": None,
        "position": 1000,
        "completed_at": None,
        "deleted_at": None,
        "created_at": datetime(2026, 12, 7, 10, 0, tzinfo=SP_TZ),
        "updated_at": datetime(2026, 12, 9, 10, 0, tzinfo=SP_TZ),
        "project_name": "Inbox",
        "context": None,
        "parent_title": None,
        "_rrule": "FREQ=DAILY;UNTIL=20261211",
        "_mode": "fixed",
        "_anchor": date(2026, 12, 7),
    }

    calls = {"n": 0}

    def fake_run_select(sql, params=None):
        calls["n"] += 1
        return [dict(live_row)]

    monkeypatch.setattr(C, "run_select", fake_run_select)
    import agents.kaguya.tools_tags as TT
    monkeypatch.setattr(TT, "_attach_tags", lambda items: items)
    # Responsáveis (spec 109): sem banco, põe a mesma pessoa em todas as tarefas vivas.
    import agents.kaguya.tools_tasks as T
    monkeypatch.setattr(T, "_attach_assignees", lambda items: [{**t, "assignees": [{"id": "p-ana", "name": "Ana"}]} for t in items])

    itens = C.list_tasks_in_range("2026-12-06", "2026-12-12")
    assert calls["n"] == 2
    assert len(itens) == 3

    real = [t for t in itens if not t["is_virtual"]]
    virtuais = [t for t in itens if t["is_virtual"]]
    assert len(real) == 1
    assert len(virtuais) == 2

    assert [(v["due_date"], v["start_at"], v["end_at"]) for v in virtuais] == [
        ("2026-12-10", "2026-12-10T09:00:00-03:00", "2026-12-10T09:30:00-03:00"),
        ("2026-12-11", "2026-12-11T09:00:00-03:00", "2026-12-11T09:30:00-03:00"),
    ]
    assert all(v["id"] is None and v["series_task_id"] == 77 and v["context"] == "personal" and v["skipped"] is False for v in virtuais)
    # A ocorrência prevista herda os responsáveis da série.
    assert all(v["assignees"][0]["name"] == "Ana" for v in virtuais)
