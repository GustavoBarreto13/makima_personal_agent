"""Garantia do schema da Maomao: aplica ``schema_pg.sql`` no primeiro acesso do processo.

Segue o mesmo padrão idempotente (com trava de banco) da Futaba, para que duas instâncias
subindo ao mesmo tempo não criem as tabelas em duplicidade.

Usage:
    >>> from agents.maomao.schema import ensure_schema
    >>> ensure_schema()  # doctest: +SKIP
    True
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from agents.db import get_conn

logger = logging.getLogger(__name__)

# Arquivo com os CREATE TABLE, ao lado deste módulo.
_SCHEMA_PATH = Path(__file__).with_name("schema_pg.sql")
# Chave da "trava de conversa" do Postgres (única por agente) para serializar a criação.
_ADVISORY_KEY = 840_001
# Depois de uma falha, espera um pouco antes de tentar de novo (evita martelar o banco).
_RETRY_SECONDS = 30.0

_trava = threading.Lock()
_aplicado = False
_ultima_falha = 0.0


def ensure_schema(force: bool = False) -> bool:
    """Aplicar o schema da Maomao se ainda não foi aplicado neste processo.

    Args:
        force: Reaplica mesmo que já tenha sido aplicado (usado em testes).

    Returns:
        ``True`` se o schema está aplicado; ``False`` se falhou (tenta de novo depois).
    """
    global _aplicado, _ultima_falha

    # Caminho rápido: já aplicado neste processo.
    if _aplicado and not force:
        return True

    with _trava:
        # Reconfere dentro da trava: outra thread pode ter aplicado enquanto esperávamos.
        if _aplicado and not force:
            return True
        # Respeita a janela de espera depois de uma falha recente.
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
        except Exception:  # noqa: BLE001 — qualquer falha de banco só adia a tentativa
            _ultima_falha = time.monotonic()
            logger.warning("Maomao: não foi possível aplicar o schema agora.", exc_info=True)
            return False


def reset_for_tests() -> None:
    """Esquecer que o schema foi aplicado (para testes com banco temporário)."""
    global _aplicado, _ultima_falha
    _aplicado = False
    _ultima_falha = 0.0
