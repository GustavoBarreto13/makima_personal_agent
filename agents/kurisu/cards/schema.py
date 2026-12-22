"""Garantia idempotente do schema de Flashcards da Kurisu (spec 089).

Segue exatamente o padrão de ``agents/kurisu/notes/schema.py``: aplica ``schema_pg.sql``
no primeiro acesso do processo usando advisory lock para serializar web/mcp/scheduler.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from pathlib import Path

import psycopg2.errors

from agents.db import get_conn

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).with_name("schema_pg.sql")
_ADVISORY_KEY = 789_001
_RETRY_SECONDS = 30.0
#: Limite de espera por trava ao aplicar o schema (constante para facilitar testes determinísticos).
LOCK_TIMEOUT = "5s"

_lock = threading.Lock()
_applied = False
_last_failure = 0.0
_last_failure_lock_timeout = False


class SchemaLockTimeout(RuntimeError):
    """Falha transitória: ``ensure_schema`` estourou o ``lock_timeout`` aguardando trava no banco."""

    def __init__(self, retry_after: int) -> None:
        """Guarda o tempo sugerido (segundos) para ``Retry-After`` e a mensagem amigável."""
        self.retry_after = max(1, int(retry_after))
        super().__init__("Estrutura de flashcards temporariamente ocupada. Tente novamente em instantes.")


def _is_lock_timeout(exc: BaseException) -> bool:
    """Identifica erro de ``lock_timeout`` do PostgreSQL (SQLSTATE ``55P03``)."""
    return isinstance(exc, psycopg2.errors.LockNotAvailable) or getattr(exc, "pgcode", None) == "55P03"


def last_failure_was_lock_timeout() -> bool:
    """Indica se a última falha de :func:`ensure_schema` ocorreu por ``lock_timeout``."""
    return _last_failure_lock_timeout


def retry_after_seconds() -> int:
    """Segundos restantes da janela de espera após falha de :func:`ensure_schema` (mínimo 1)."""
    if not _last_failure:
        return max(1, int(math.ceil(_RETRY_SECONDS)))
    remaining = _RETRY_SECONDS - (time.monotonic() - _last_failure)
    return max(1, int(math.ceil(remaining)))


def ensure_schema(force: bool = False) -> bool:
    """Aplica o schema de flashcards se ainda não foi aplicado neste processo."""
    global _applied, _last_failure, _last_failure_lock_timeout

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
                    cur.execute("SELECT set_config('lock_timeout', %s, true)", (LOCK_TIMEOUT,))
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (_ADVISORY_KEY,))
                    cur.execute(sql)
            _applied = True
            _last_failure = 0.0
            _last_failure_lock_timeout = False
            return True
        except Exception as exc:  # noqa: BLE001 — falha não pode derrubar o host MCP/web
            _last_failure = time.monotonic()
            _last_failure_lock_timeout = _is_lock_timeout(exc)
            logger.warning("Kurisu Cards: não foi possível aplicar o schema agora.", exc_info=True)
            return False
