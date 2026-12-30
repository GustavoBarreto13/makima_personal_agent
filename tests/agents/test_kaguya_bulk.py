"""Spec 075 — edição em massa: validações puras + integração (pulada sem banco)."""

import os

import pytest

from agents.kaguya import tools_bulk as B


def test_sem_ids_ou_acao_invalida_nao_toca_o_banco(monkeypatch):
    monkeypatch.setattr(B, "get_conn", lambda: pytest.fail("não deveria abrir conexão"))
    assert B.bulk_update_tasks([], "complete")["status"] == "error"
    assert B.bulk_update_tasks([1], "explodir")["status"] == "error"


def test_acoes_documentadas_e_snapshot_so_com_campos_permitidos():
    assert "complete" in B.ACTIONS and "add_tag" in B.ACTIONS and len(B.ACTIONS) == len(set(B.ACTIONS))
    with pytest.raises(AssertionError):
        B._snapshot(None, [1], ("title; DROP TABLE tasks",))   # allowlist: nada de nome livre


# ── integração ────────────────────────────────────────────────────────────────
pytestmark_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


@pytestmark_db
def test_int_bulk_priority_e_undo():
    from agents.kaguya import tools_projects as P, tools_tasks as T
    from agents.db import run_select
    inbox = run_select("SELECT id FROM task_projects WHERE is_inbox")[0]["id"]
    a = T.create_task("a", project_id=inbox, priority=1)["id"]
    b = T.create_task("b", project_id=inbox, priority=2)["id"]
    r = B.bulk_update_tasks([a, b], "set_priority", 3)
    assert r["status"] == "ok" and r["affected"] == 2
    assert {x["priority"] for x in run_select("SELECT priority FROM tasks WHERE id IN (%(a)s, %(b)s)", {"a": a, "b": b})} == {3}
    assert B.undo_bulk_update(r["undo"])["status"] == "ok"
    got = {x["id"]: x["priority"] for x in run_select("SELECT id, priority FROM tasks WHERE id IN (%(a)s, %(b)s)", {"a": a, "b": b})}
    assert got == {a: 1, b: 2}


@pytestmark_db
def test_int_bulk_complete_recorrente_e_undo_nao_duplica():
    from agents.kaguya import recurrence as R, tools_tasks as T
    from agents.db import run_select
    inbox = run_select("SELECT id FROM task_projects WHERE is_inbox")[0]["id"]
    rec = T.create_task("rec", project_id=inbox, due_date="2026-06-05",
                        recurrence={"rrule": R.build_rrule("DAILY"), "mode": "fixed"})["id"]
    simple = T.create_task("simples", project_id=inbox)["id"]
    r = B.bulk_update_tasks([rec, simple], "complete")
    assert r["status"] == "ok" and len(r["undo"]["pairs"]) == 1
    assert B.undo_bulk_update(r["undo"])["status"] == "ok"
    open_rec = run_select("SELECT COUNT(*) AS n FROM tasks WHERE title = 'rec' AND completed_at IS NULL AND deleted_at IS NULL")[0]["n"]
    assert open_rec == 1
    owner = run_select("SELECT task_id FROM task_recurrences")[0]["task_id"]
    assert owner == rec


@pytestmark_db
def test_int_move_to_day_leva_o_bloco_e_desfazer_devolve_tudo():
    from agents.kaguya import tools_tasks as T
    from agents.db import get_conn, run_select
    # 22h em São Paulo já é o dia seguinte em UTC: é a borda em que a conta do dia erraria.
    tid = T.create_task("mover com bloco", due_date="2026-12-29")["id"]
    T.set_time_block(tid, "2026-12-29T22:00:00-03:00", "2026-12-29T23:30:00-03:00")
    # Aviso já enviado e "algum dia": o Desfazer precisa devolver os dois.
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE tasks SET due_reminder_sent_at = now(), gtd_status = 'someday' WHERE id = %s", (tid,))
    query = ("SELECT due_date, start_at, end_at, gtd_status, due_reminder_sent_at, "
             "to_char(start_at AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD HH24:MI') AS ini, "
             "to_char(end_at AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD HH24:MI') AS fim FROM tasks WHERE id = %(id)s")
    before = run_select(query, {"id": tid})[0]

    r = B.bulk_update_tasks([tid], "move_to_day", {"day": "2027-01-04", "from": "2026-12-29"})
    assert r["status"] == "ok"
    after = run_select(query, {"id": tid})[0]
    assert (str(after["due_date"]), after["ini"], after["fim"]) == ("2027-01-04", "2027-01-04 22:00", "2027-01-04 23:30")
    assert after["gtd_status"] is None and after["due_reminder_sent_at"] is None

    assert B.undo_bulk_update(r["undo"])["status"] == "ok"
    assert run_select(query, {"id": tid})[0] == before


@pytestmark_db
def test_int_move_to_day_recusa_sem_gravar():
    from agents.kaguya import tools_tasks as T
    from agents.db import run_select
    tid = T.create_task("com prazo", due_date="2026-12-29")["id"]
    T.update_task(tid, deadline="2026-12-31")
    # A tela achava que a tarefa estava no dia 28, mas ela já tinha mudado.
    assert "outro lugar" in B.bulk_update_tasks([tid], "move_to_day", {"day": "2026-12-30", "from": "2026-12-28"})["message"]
    # Passar do prazo também é recusado.
    assert "prazo" in B.bulk_update_tasks([tid], "move_to_day", {"day": "2027-01-02", "from": "2026-12-29"})["message"]
    assert str(run_select("SELECT due_date FROM tasks WHERE id = %(id)s", {"id": tid})[0]["due_date"]) == "2026-12-29"


def _onde(tid):
    """Data da tarefa e o horário reservado (em São Paulo), do jeito que o calendário mostra"""
    from agents.db import run_select
    row = run_select(
        "SELECT due_date::text AS dia, to_char(start_at AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD HH24:MI') AS ini, "
        "to_char(end_at AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM-DD HH24:MI') AS fim FROM tasks WHERE id = %(id)s", {"id": tid})[0]
    return row["dia"], row["ini"], row["fim"]


@pytestmark_db
def test_int_mudar_a_data_leva_o_horario_reservado_em_todo_caminho():
    from datetime import timedelta
    from agents.kaguya import tools_tasks as T
    # Bloco das 22h às 23h30: em UTC já é o dia seguinte, a borda em que a conta do dia erraria.
    tid = T.create_task("com horário", due_date="2030-01-10")["id"]
    T.set_time_block(tid, "2030-01-10T22:00:00-03:00", "2030-01-10T23:30:00-03:00")
    antes = _onde(tid)

    # Listas ("Vence amanhã", "Sem data") e "Adiar" do Hoje: o Desfazer devolve tudo igual.
    for acao, valor, depois in (
        ("set_due_date", "2030-01-11", ("2030-01-11", "2030-01-11 22:00", "2030-01-11 23:30")),
        ("set_due_date", None, (None, None, None)),
        ("postpone", "2030-01-12", ("2030-01-12", "2030-01-12 22:00", "2030-01-12 23:30")),
    ):
        r = B.bulk_update_tasks([tid], acao, valor)
        assert r["status"] == "ok" and _onde(tid) == depois, (acao, valor)
        assert B.undo_bulk_update(r["undo"])["status"] == "ok" and _onde(tid) == antes

    # Eisenhower, bots e registro rápido passam por update_task; com hora nova junto, vale a hora nova.
    assert T.update_task(tid, due_date="2030-01-15")["status"] == "ok"
    assert _onde(tid) == ("2030-01-15", "2030-01-15 22:00", "2030-01-15 23:30")
    assert T.update_task(tid, due_date="2030-01-16", due_time="08:00")["status"] == "ok"
    assert _onde(tid) == ("2030-01-16", "2030-01-16 08:00", "2030-01-16 09:30")

    # Botão "Amanhã" do lembrete move o horário: a data acompanha.
    amanha = (T._today_sp() + timedelta(days=1)).isoformat()
    assert T.postpone_to_tomorrow(tid)["status"] == "ok"
    assert _onde(tid) == (amanha, f"{amanha} 08:00", f"{amanha} 09:30")


@pytestmark_db
def test_int_horario_reservado_fica_quando_a_data_nao_muda():
    from agents.kaguya import tools_tasks as T
    # Vence dia 20, mas reservei um horário no dia 10 (é o que o Meu Dia faz).
    tid = T.create_task("faço antes", due_date="2030-01-20")["id"]
    T.set_time_block(tid, "2030-01-10T14:00:00-03:00", "2030-01-10T15:00:00-03:00")
    # Salvar de novo com a mesma data não mexe no horário; e adiar o lembrete não muda o dia 20.
    assert T.update_task(tid, due_date="2030-01-20", title="outro nome")["status"] == "ok"
    assert _onde(tid) == ("2030-01-20", "2030-01-10 14:00", "2030-01-10 15:00")
    T.postpone_to_tomorrow(tid)
    assert _onde(tid)[0] == "2030-01-20"
    # Tarefa sem horário reservado continua sem.
    livre = T.create_task("sem horário", due_date="2030-01-10")["id"]
    T.update_task(livre, due_date="2030-01-11", due_time="09:00")
    B.bulk_update_tasks([livre], "set_due_date", "2030-01-12")
    assert _onde(livre) == ("2030-01-12", None, None)
