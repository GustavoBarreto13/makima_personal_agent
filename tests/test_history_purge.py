"""Testa o job de purge de históricos sem precisar de banco real."""

import sys
import types
from contextlib import contextmanager
from unittest.mock import MagicMock


def test_purge_apaga_so_o_antigo_e_retorna_contagens():
    # Cursor falso: guarda os SQLs executados e devolve rowcount fixo.
    cur = MagicMock()
    cur.rowcount = 3
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    @contextmanager
    def fake_get_conn():
        yield conn

    # Troca o módulo agents.db por um falso (evita exigir psycopg2/banco no teste).
    fake_db = types.ModuleType("agents.db")
    fake_db.get_conn = fake_get_conn
    antigo = sys.modules.get("agents.db")
    sys.modules["agents.db"] = fake_db
    try:
        from scheduler.jobs import run_history_purge

        resultado = run_history_purge()
    finally:
        # Restaura o estado original para não vazar para outros testes.
        if antigo is not None:
            sys.modules["agents.db"] = antigo
        else:
            sys.modules.pop("agents.db", None)

    assert resultado == {"scheduler_runs": 3, "lucy_emails": 3}
    sqls = [c.args[0] for c in cur.execute.call_args_list]
    assert any("scheduler_runs" in q and "status = 'success'" in q for q in sqls)
    assert any("lucy_emails" in q for q in sqls)
    # Nada de DELETE sem WHERE.
    assert all("WHERE" in q for q in sqls)
