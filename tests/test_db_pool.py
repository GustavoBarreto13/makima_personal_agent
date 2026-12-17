"""Testes do pool de conexões (agents/db.py) contra um PostgreSQL REAL e descartável.

Rode com:  TEST_DATABASE_URL=postgresql://user:senha@host:5432/db pytest tests/test_db_pool.py
Sem a variável, os testes são pulados. O CI fornece um banco descartável.
"""

import os
import threading

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL não definida")


@pytest.fixture(autouse=True)
def _db(monkeypatch):
    """Aponta o módulo para o banco de teste e zera o pool entre os testes."""
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("DB_POOL_MAX", "3")
    monkeypatch.delenv("DB_POOL_ENABLED", raising=False)
    from agents import db

    db._pool = None
    yield db
    if db._pool is not None:
        db._pool.closeall()
    db._pool = None


def test_commit_e_reuso_de_conexao(_db):
    with _db.get_conn() as c1:
        with c1.cursor() as cur:
            cur.execute("CREATE TEMP TABLE t(x int)")  # temp some ao fechar a SESSÃO
            cur.execute("SELECT pg_backend_pid()")
            pid1 = cur.fetchone()[0]
    with _db.get_conn() as c2:
        with c2.cursor() as cur:
            cur.execute("SELECT pg_backend_pid()")
            pid2 = cur.fetchone()[0]
    assert pid1 == pid2  # a MESMA conexão foi reaproveitada (é isso que o pool faz)


def test_rollback_em_erro_e_conexao_continua_boa(_db):
    with pytest.raises(RuntimeError):
        with _db.get_conn() as c:
            with c.cursor() as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS pool_t(x int)")
                cur.execute("INSERT INTO pool_t VALUES (1)")
            raise RuntimeError("falha no meio")
    with _db.get_conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT to_regclass('pool_t')")
            assert cur.fetchone()[0] is None  # tudo foi desfeito


def test_erro_de_sql_nao_envenena_a_conexao(_db):
    with pytest.raises(Exception):
        with _db.get_conn() as c:
            with c.cursor() as cur:
                cur.execute("SELECT 1/0")
    assert _db.run_select("SELECT 41 + 1 AS r")[0]["r"] == 42


def test_pool_cheio_usa_conexao_avulsa(_db):
    seguradas = []
    gens = [_db.get_conn() for _ in range(4)]  # maximo=3 => a 4ª tem de ser avulsa
    try:
        for g in gens:
            seguradas.append(g.__enter__())
        assert len(seguradas) == 4
        for c in seguradas:
            with c.cursor() as cur:
                cur.execute("SELECT 1")
    finally:
        for g in gens:
            g.__exit__(None, None, None)


def test_sobrevive_a_conexao_derrubada(_db):
    with _db.get_conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT pg_backend_pid()")
            pid = cur.fetchone()[0]
    # outro processo derruba a sessão do pool (simula reinício do banco)
    import psycopg2

    adm = psycopg2.connect(URL)
    adm.autocommit = True
    with adm.cursor() as cur:
        cur.execute("SELECT pg_terminate_backend(%s)", (pid,))
    adm.close()
    assert _db.run_select("SELECT 1 AS ok")[0]["ok"] == 1  # o ping descarta a morta e abre outra


def test_threads_em_paralelo(_db):
    erros = []

    def trabalho():
        try:
            for _ in range(20):
                assert _db.run_select("SELECT 1 AS a")[0]["a"] == 1
        except Exception as exc:  # noqa: BLE001
            erros.append(exc)

    ts = [threading.Thread(target=trabalho) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not erros


def test_pool_desligado_abre_e_fecha_cada_vez(_db, monkeypatch):
    monkeypatch.setenv("DB_POOL_ENABLED", "false")
    with _db.get_conn() as c:
        assert not c.closed
    assert c.closed
    assert _db._pool is None
