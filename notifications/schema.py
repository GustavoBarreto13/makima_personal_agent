"""Criação sob demanda das tabelas da Central de Avisos (idempotente, uma vez por processo).

A definição vive em `schema_pg.sql` (fonte única, também aplicada por `scripts/setup_schemas.py`);
aqui só a lemos e rodamos, no padrão de `webapp/backend/chat_store.py`.
"""

import os
from pathlib import Path
from typing import Any

from agents.db import get_conn

_SENTINEL = object()
_READY = False
_READY_URL: Any = _SENTINEL
_SQL = Path(__file__).with_name("schema_pg.sql")


def ensure_schema() -> None:
    """Cria as tabelas se ainda não existirem. Custa uma ida ao banco por processo."""
    global _READY, _READY_URL
    url = os.environ.get("DATABASE_URL")
    # Se o banco mudou no mesmo processo (ex.: banco_temporario ou DATABASE_URL ausente antes), reaplica.
    # _SENTINEL preserva testes que marcam `_READY = True` via monkeypatch sem chamar ensure_schema.
    if _READY and (_READY_URL is _SENTINEL or _READY_URL == url):
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_SQL.read_text(encoding="utf-8"))
    _READY = True
    _READY_URL = url
