"""Testes da trava que impede o pytest de usar o banco de produção (``tests/trava_banco.py``).

Usage:
    pytest tests/test_trava_banco.py
"""

import os

import pytest

from tests import trava_banco as T


@pytest.mark.parametrize("url", [
    "postgresql://postgres:test@127.0.0.1:55432/t",
    "postgresql+asyncpg://postgres:test@localhost:5432/makima_test",
    "postgresql://postgres:test@[::1]:5432/t",
])
def test_banco_local_e_aceito(url):
    """Banco na própria máquina é tratado como descartável."""
    assert T.motivo_de_recusa(url, producao=None) is None


@pytest.mark.parametrize("url", [
    "postgresql://u:s@personal-agent-makimadb-k3bxg9:5432/makima",
    "postgresql://u:s@localhost/makima?host=personal-agent-makimadb-k3bxg9",
    "postgresql:///makima",
    "host=personal-agent-makimadb-k3bxg9 dbname=makima",
])
def test_banco_que_nao_e_local_e_recusado(url):
    """Qualquer endereço que não seja claramente local é recusado."""
    assert T.motivo_de_recusa(url, producao=None)


def test_url_igual_a_do_env_e_recusada_mesmo_local():
    """Um túnel local para produção, com a mesma URL do ``.env``, também é recusado."""
    url = "postgresql://u:s@127.0.0.1:5432/makima"
    assert T.motivo_de_recusa(url, producao=url)


def test_mensagem_nao_vaza_senha():
    """A mensagem de erro pode ir para log de CI: nunca traz a senha."""
    assert "segredo" not in T.motivo_de_recusa("postgresql://u:segredo@banco.externo/x", producao=None)


def test_dotenv_fica_desligado_durante_o_pytest():
    """``load_dotenv()`` chamado por um módulo importado não injeta o ``.env`` no processo."""
    import dotenv

    assert os.environ.get("PYTHON_DOTENV_DISABLED") == "1"
    assert dotenv.load_dotenv() is False
