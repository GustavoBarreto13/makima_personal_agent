"""Regressão da limpeza quando o schema de um banco temporário falha."""

import os

import pytest

from tests.agents.db_testing import banco_temporario


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")
def test_falha_no_schema_fecha_conexao_e_permite_recriar_banco(tmp_path):
    import psycopg2

    schema = tmp_path / "invalido.sql"
    schema.write_text("SELECT * FROM tabela_inexistente", encoding="utf-8")
    original = os.environ["DATABASE_URL"]
    with pytest.raises(psycopg2.errors.UndefinedTable):
        with banco_temporario("cleanup_pytest", [str(schema)]):
            pass
    assert os.environ["DATABASE_URL"] == original
    with banco_temporario("cleanup_pytest", []):
        assert os.environ["DATABASE_URL"].endswith("/cleanup_pytest")
