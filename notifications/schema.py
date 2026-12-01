"""Criação sob demanda das tabelas da Central de Avisos (idempotente, uma vez por processo).

A definição vive em `schema_pg.sql` (fonte única, também aplicada por `scripts/setup_schemas.py`);
aqui só a lemos e rodamos, no padrão de `webapp/backend/chat_store.py`.
"""

from pathlib import Path

from agents.db import get_conn

_READY = False
_SQL = Path(__file__).with_name("schema_pg.sql")


def ensure_schema() -> None:
    """Cria as tabelas se ainda não existirem. Custa uma ida ao banco por processo."""
    global _READY
    if _READY:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_SQL.read_text(encoding="utf-8"))
    _READY = True
