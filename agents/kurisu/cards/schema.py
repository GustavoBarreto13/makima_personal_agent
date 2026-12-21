"""Garantia idempotente do schema de Flashcards da Kurisu (spec 089).

Segue exatamente o padrão de ``agents/kurisu/notes/schema.py``: aplica ``schema_pg.sql``
no primeiro acesso do processo usando advisory lock para serializar web/mcp/scheduler.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from agents.db import get_conn

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).with_name("schema_pg.sql")
_ADVISORY_KEY = 789_001
_RETRY_SECONDS = 30.0

_lock = threading.Lock()
_applied = False
_last_failure = 0.0


def ensure_schema(force: bool = False) -> bool:
    """Aplica o schema de flashcards se ainda não foi aplicado neste processo."""
    global _applied, _last_failure

    if _applied and not force:
        return True

    with _lock:
        if _applied and not force:
            return True
        if not force and _last_failure and (time.monotonic() - _last_failure) < _RETRY_SECONDS:
            return False
        try:
            sql = _SCHEMA_PATH.read_text(encoding="utf-8")
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL lock_timeout = '5s'")
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (_ADVISORY_KEY,))
                    cur.execute(sql)
            _applied = True
            return True
        except Exception:  # noqa: BLE001 — falha não pode derrubar o host MCP/web
            _last_failure = time.monotonic()
            logger.warning("Kurisu Cards: não foi possível aplicar o schema agora.", exc_info=True)
            return False
