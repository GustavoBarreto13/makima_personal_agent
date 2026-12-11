"""Módulo de conexão PostgreSQL compartilhado entre os agentes.

Fornece helpers run_select() e run_dml() que substituem o padrão BigQuery
_run_select/_run_dml usado por Nami e Frieren.
"""

import os
import threading
from contextlib import contextmanager
from decimal import Decimal
from typing import Generator

import psycopg2
import psycopg2.extras
from psycopg2.pool import PoolError, ThreadedConnectionPool


def _get_dsn() -> str:
    """Retorna a connection string PostgreSQL limpa (sem variantes asyncpg).

    O ADK adiciona '+asyncpg' na URL internamente. Aqui usamos psycopg2
    síncrono nas tools, então removemos o prefixo extra se existir.
    """
    url = os.environ["DATABASE_URL"]
    # Remove sufixo de driver async que o ADK pode ter adicionado
    for variant in ("+asyncpg", "+pg8000", "+aiopg"):
        url = url.replace(variant, "")
    return url


def _connect_kwargs() -> dict:
    """Montar os limites de tempo de toda conexão nova (pool ou avulsa).

    Sem limite, um banco travado ou uma consulta presa seguravam a tool (e a thread do
    makima-mcp) para sempre.

    - ``DB_CONNECT_TIMEOUT`` (padrão 5): segundos para conseguir conectar.
    - ``DB_STATEMENT_TIMEOUT_MS`` (padrão 0 = sem limite): tempo máximo de cada comando
      SQL. Ligado só onde faz sentido (o makima-mcp usa 15000 no docker-compose.yml);
      scripts de migração e jobs pesados continuam sem limite.

    Returns:
        Dicionário de argumentos extras para ``psycopg2.connect``.

    Example:
        >>> sorted(_connect_kwargs())  # doctest: +SKIP
        ['connect_timeout']
    """
    kwargs: dict = {"connect_timeout": int(os.environ.get("DB_CONNECT_TIMEOUT", "5"))}
    limite_ms = int(os.environ.get("DB_STATEMENT_TIMEOUT_MS", "0"))
    if limite_ms > 0:
        # "options" manda um SET para o servidor logo ao conectar: vale para a conexão inteira.
        kwargs["options"] = f"-c statement_timeout={limite_ms}"
    return kwargs


def _connect() -> psycopg2.extensions.connection:
    """Abrir uma conexão avulsa já com os limites de tempo (ver `_connect_kwargs`)."""
    return psycopg2.connect(_get_dsn(), **_connect_kwargs())


# ─────────────────────────────────────────────────────────────────────────────
# POOL DE CONEXÕES
# ─────────────────────────────────────────────────────────────────────────────
# Abrir uma conexão nova no PostgreSQL a CADA consulta é lento (autenticação + rede) e
# gasta "vagas" do servidor. O pool mantém conexões abertas e as EMPRESTA: quem precisa
# pega uma, usa e devolve. Há um pool por processo (web, mcp, scheduler...).
#
#   DB_POOL_ENABLED  "false" desliga o pool (volta ao comportamento antigo: 1 conexão por uso)
#   DB_POOL_MAX      máximo de conexões abertas POR PROCESSO (padrão 10)
_pool: ThreadedConnectionPool | None = None
_pool_pid: int | None = None          # pid do processo que criou o pool (fork-safety)
_pool_lock = threading.Lock()         # evita criar dois pools ao mesmo tempo


def _pool_enabled() -> bool:
    """Diz se o pool está ligado (env DB_POOL_ENABLED, padrão ligado)."""
    return os.environ.get("DB_POOL_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


def _get_pool() -> ThreadedConnectionPool:
    """Devolve o pool deste processo, criando-o na primeira vez.

    Conexões de um processo "pai" não podem ser usadas por um "filho" criado com fork,
    por isso guardamos o pid: se mudou, descartamos o pool herdado e criamos outro.

    Returns:
        O ThreadedConnectionPool (seguro para várias threads).
    """
    global _pool, _pool_pid
    with _pool_lock:
        if _pool is None or _pool_pid != os.getpid():
            maximo = max(1, int(os.environ.get("DB_POOL_MAX", "10")))
            _pool = ThreadedConnectionPool(1, maximo, _get_dsn(), **_connect_kwargs())
            _pool_pid = os.getpid()
        return _pool


def _checkout() -> tuple[psycopg2.extensions.connection, bool]:
    """Pega uma conexão saudável: do pool se possível, avulsa se o pool estiver cheio/desligado.

    Returns:
        (conexão, do_pool) — `do_pool` diz se a conexão deve ser DEVOLVIDA ao pool depois.
    """
    if not _pool_enabled():
        return _connect(), False
    pool = _get_pool()
    for _ in range(3):
        try:
            conn = pool.getconn()
        except PoolError:
            # Todas as conexões do pool estão em uso: abre uma avulsa em vez de travar quem chamou.
            return _connect(), False
        try:
            if conn.closed:
                raise psycopg2.InterfaceError("conexão fechada")
            # "Ping" barato: detecta conexão morta (ex.: banco reiniciou) ANTES de o código usá-la.
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            conn.rollback()  # encerra a transação aberta pelo ping
            return conn, True
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            pool.putconn(conn, close=True)  # joga fora a conexão morta e tenta outra
    return _connect(), False


@contextmanager
def get_conn() -> Generator[psycopg2.extensions.connection, None, None]:
    """Empresta uma conexão PostgreSQL com commit automático ao sair.

    Usa um pool de conexões (ver bloco acima). Em caso de exceção, faz rollback e
    propaga o erro. A conexão é sempre devolvida/fechada no final.

    Yields:
        Conexão psycopg2 pronta para uso.
    """
    conn, do_pool = _checkout()
    descartar = False
    try:
        yield conn
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — se nem o rollback funciona, a conexão está morta
            descartar = True
        # Erro de conexão (não de SQL): a conexão não serve mais, não volta ao pool.
        if isinstance(exc, (psycopg2.OperationalError, psycopg2.InterfaceError)):
            descartar = True
        raise
    finally:
        if do_pool:
            try:
                # Garante estado limpo para o próximo usuário.
                if not descartar and not conn.closed:
                    conn.autocommit = False
            except Exception:  # noqa: BLE001
                descartar = True
            _get_pool().putconn(conn, close=descartar or bool(conn.closed))
        else:
            conn.close()


def _normalize_row(row: dict) -> dict:
    """Converte tipos PostgreSQL não-nativos para equivalentes Python simples.

    psycopg2 retorna colunas NUMERIC como decimal.Decimal. O código dos agentes
    faz aritmética com float, então a mistura causa TypeError. Convertemos aqui
    de forma centralizada para não precisar de float() espalhado por todo o código.
    """
    return {
        k: float(v) if isinstance(v, Decimal) else v
        for k, v in row.items()
    }


def run_select(sql: str, params: dict | None = None) -> list[dict]:
    """Executa uma query SELECT e retorna lista de dicionários.

    Args:
        sql: Query SQL com placeholders %(nome)s.
        params: Dicionário de parâmetros para substituir nos placeholders.

    Returns:
        Lista de dicionários, um por linha retornada. Campos NUMERIC vêm como float.
    """
    with get_conn() as conn:
        # RealDictCursor retorna cada linha como dict {coluna: valor}
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params or {})
            return [_normalize_row(dict(row)) for row in cur.fetchall()]


def run_dml(sql: str, params: dict | None = None) -> int:
    """Executa uma operação INSERT, UPDATE ou DELETE.

    Args:
        sql: SQL com placeholders %(nome)s.
        params: Dicionário de parâmetros.

    Returns:
        Número de linhas afetadas (rowcount).
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or {})
            # psycopg2 retorna o número de linhas afetadas pelo comando DML
            return cur.rowcount
