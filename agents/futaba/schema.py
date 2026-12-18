"""Garantia do schema da Futaba: aplica ``schema_pg.sql`` no primeiro acesso do processo.

Segue o mesmo padrão idempotente com advisory lock de ``agents/komi/schema.py``.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from agents.db import get_conn

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).with_name("schema_pg.sql")
_ADVISORY_KEY = 830_001
_RETRY_SECONDS = 30.0

_trava = threading.Lock()
_aplicado = False
_ultima_falha = 0.0


def ensure_schema(force: bool = False) -> bool:
    """Aplicar o schema da Futaba se ainda não foi aplicado neste processo."""
    global _aplicado, _ultima_falha

    if _aplicado and not force:
        return True

    with _trava:
        if _aplicado and not force:
            return True
        if not force and _ultima_falha and (time.monotonic() - _ultima_falha) < _RETRY_SECONDS:
            return False
        try:
            sql = _SCHEMA_PATH.read_text(encoding="utf-8")
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL lock_timeout = '5s'")
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (_ADVISORY_KEY,))
                    cur.execute(sql)
            _aplicado = True
            return True
        except Exception:  # noqa: BLE001
            _ultima_falha = time.monotonic()
            logger.warning("Futaba: não foi possível aplicar o schema agora.", exc_info=True)
            return False


def reset_for_tests() -> None:
    """Esquecer que o schema foi aplicado (para testes com banco temporário)."""
    global _aplicado, _ultima_falha
    _aplicado = False
    _ultima_falha = 0.0
