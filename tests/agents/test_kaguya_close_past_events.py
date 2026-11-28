"""Job que fecha sozinho os eventos da Kaguya de dias passados (sem banco: SQL capturado, complete_task mockado)."""

from datetime import date

from scripts import close_past_events as C


def _roda(monkeypatch, eventos, resultados=None, **kw):
    """Roda ``run()`` com ``run_select`` e ``complete_task`` falsos; devolve (resultado, sql, ids_fechados)."""
    capturado = {}
    fechados = []

    def fake_select(sql, params=None, *a, **k):
        capturado["sql"] = sql
        return eventos

    def fake_complete(task_id, cascade=False, end_series=False):
        fechados.append((task_id, cascade))
        r = (resultados or {}).get(task_id, {"status": "ok"})
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(C, "run_select", fake_select)
    monkeypatch.setattr(C, "complete_task", fake_complete)
    return C.run(**kw), capturado["sql"], fechados


def test_so_evento_aberto_de_dia_passado_em_lista_viva(monkeypatch):
    _, sql, _ = _roda(monkeypatch, [])
    assert "t.type = 'event'" in sql
    assert "t.completed_at IS NULL" in sql and "t.deleted_at IS NULL" in sql
    assert "p.archived_at IS NULL" in sql
    # "hoje" no fuso do usuário, nunca CURRENT_DATE; evento de hoje fica de fora (estritamente antes)
    assert "t.due_date < (NOW() AT TIME ZONE 'America/Sao_Paulo')::date" in sql
    assert "CURRENT_DATE" not in sql


def test_fecha_um_a_um_com_cascata(monkeypatch):
    eventos = [{"id": 1, "title": "A", "due_date": date(2026, 6, 1)}, {"id": 2, "title": "B", "due_date": date(2026, 6, 2)}]
    r, _, fechados = _roda(monkeypatch, eventos)
    assert fechados == [(1, True), (2, True)]
    assert r == {"found": 2, "closed": 2, "errors": []}


def test_falha_de_um_nao_derruba_os_outros(monkeypatch):
    eventos = [{"id": i, "title": f"E{i}", "due_date": date(2026, 6, 1)} for i in (1, 2, 3)]
    r, _, fechados = _roda(monkeypatch, eventos, {1: RuntimeError("boom"), 2: {"status": "error", "message": "x"}})
    assert [f[0] for f in fechados] == [1, 2, 3]       # tentou todos
    assert r["closed"] == 1 and r["errors"] == [1, 2]


def test_dry_run_nao_fecha_nada(monkeypatch):
    r, _, fechados = _roda(monkeypatch, [{"id": 1, "title": "A", "due_date": date(2026, 6, 1)}], dry_run=True)
    assert fechados == [] and r == {"found": 1, "closed": 0, "errors": []}


def test_wrapper_do_scheduler_levanta_quando_algum_falha(monkeypatch):
    import pytest
    from scheduler import jobs

    monkeypatch.setattr(C, "run", lambda dry_run=False: {"found": 1, "closed": 0, "errors": [7]})
    with pytest.raises(RuntimeError, match="close_past_events"):
        jobs.run_close_past_events()
    monkeypatch.setattr(C, "run", lambda dry_run=False: {"found": 1, "closed": 1, "errors": []})
    jobs.run_close_past_events()   # sem erro: não levanta


def test_stats_logbook_e_titulo_do_google_ignoram_evento(monkeypatch):
    from agents.kaguya import gcal_sync, tools_logbook, tools_stats

    sqls: list[str] = []
    monkeypatch.setattr(tools_stats, "run_select", lambda sql, params=None, *a, **k: (sqls.append(sql), [{"n": 0}])[1])
    monkeypatch.setattr(tools_logbook, "run_select", lambda sql, params=None, *a, **k: (sqls.append(sql), [])[1])
    for chamada in (
        lambda: tools_stats._count_completed(date(2026, 6, 1), date(2026, 6, 30), None),
        lambda: tools_stats._completions(date(2026, 6, 1), date(2026, 6, 30), None),
        lambda: tools_logbook.list_completed(),
    ):
        try:
            chamada()
        except Exception:  # noqa: BLE001 — só importa o SQL capturado
            pass
    assert sqls and all("t.type <> 'event'" in q for q in sqls[:3])

    # título do Google: evento fechado não ganha "✓", tarefa concluída ganha
    base = {"title": "Dentista", "due_date": date(2026, 6, 1), "due_time": None, "start_at": None, "end_at": None,
            "completed_at": "2026-06-02T00:10:00-03:00"}
    assert gcal_sync._build_event_payload({**base, "type": "event"})["summary"] == "Dentista"
    assert gcal_sync._build_event_payload({**base, "type": "task"})["summary"] == "✓ Dentista"
