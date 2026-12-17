"""Apoio compartilhado para testes que precisam de um PostgreSQL de verdade.

Cria um banco temporário (a partir do servidor apontado por ``DATABASE_URL``), aplica os arquivos de
schema pedidos e apaga tudo no fim. Assim o teste nunca encosta nos dados do banco principal.

Usage:
    from tests.agents.db_testing import banco_temporario

    with banco_temporario("mai_pytest", ["agents/mai/schema_pg.sql"]):
        ...  # DATABASE_URL já aponta para o banco novo
"""

import contextlib
import os
from pathlib import Path
from typing import Iterator

# Raiz do repositório (dois níveis acima de tests/agents/).
_RAIZ = Path(__file__).resolve().parents[2]


@contextlib.contextmanager
def banco_temporario(nome: str, schemas: list[str]) -> Iterator[str]:
    """Criar um banco descartável com os schemas pedidos e apontar ``DATABASE_URL`` para ele.

    Args:
        nome: Nome do banco temporário (minúsculas, sem espaços).
        schemas: Caminhos relativos à raiz do repositório dos arquivos ``.sql`` a aplicar, em ordem.

    Yields:
        O DSN (endereço de conexão) do banco temporário.

    Raises:
        KeyError: Quando ``DATABASE_URL`` não está definida (os testes devem pular antes disso).
    """
    import psycopg2

    original = os.environ["DATABASE_URL"]
    # Conexão "administrativa" no servidor original, só para criar/apagar o banco temporário.
    admin = psycopg2.connect(original)
    admin.autocommit = True
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS {nome}")
        cur.execute(f"CREATE DATABASE {nome}")
    novo = original.rsplit("/", 1)[0] + "/" + nome
    os.environ["DATABASE_URL"] = novo
    try:
        conn = psycopg2.connect(novo)
        try:
            conn.autocommit = True
            with conn.cursor() as cur:
                for arquivo in schemas:
                    cur.execute((_RAIZ / arquivo).read_text(encoding="utf-8"))
        finally:
            conn.close()
        yield novo
    finally:
        # Restaura o ambiente e apaga o banco, mesmo se o teste falhar.
        os.environ["DATABASE_URL"] = original
        with admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {nome}")
        admin.close()
