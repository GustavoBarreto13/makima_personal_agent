"""Trava que impede a suíte de testes de encostar no banco de produção.

Os testes apagam e recriam tabelas. Por isso o ``conftest.py`` raiz chama :func:`ativar` antes de
qualquer import: ela desliga a leitura do ``.env`` (onde mora a ``DATABASE_URL`` de produção) e
interrompe o pytest se alguma variável de banco apontar para fora desta máquina.

Usage:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"  # banco descartável
    pytest tests/

    Sem ``DATABASE_URL`` os testes de integração são pulados.
"""

import os
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlsplit

import pytest

# Variáveis pelas quais a suíte recebe o endereço de um banco.
VARIAVEIS = ("DATABASE_URL", "TEST_DATABASE_URL", "FUTABA_TEST_DATABASE_URL", "KURISU_CARDS_TEST_DATABASE_URL")
# Endereços que significam "esta própria máquina".
HOSTS_LOCAIS = ("localhost", "127.0.0.1", "::1")
_ENV = Path(__file__).resolve().parent.parent / ".env"


def motivo_de_recusa(url: str, producao: Optional[str]) -> Optional[str]:
    """Explicar por que uma URL de banco não pode ser usada em teste

    Args:
        url: Endereço do banco recebido pelo ambiente.
        producao: ``DATABASE_URL`` escrita no ``.env``, se houver.

    Returns:
        O motivo (sem usuário nem senha) ou ``None`` quando o banco pode ser usado.

    Example:
        >>> motivo_de_recusa("postgresql://u:s@127.0.0.1:5432/t", None) is None
        True
    """
    if producao and url == producao:
        return "é a mesma DATABASE_URL do arquivo .env (produção)"
    partes = urlsplit(url)
    # "?host=" sobrepõe o host escrito antes: sem olhar isso, um "localhost" enganaria a trava.
    extras = parse_qs(partes.query)
    if "host" in extras or "hostaddr" in extras:
        return "usa host/hostaddr nos parâmetros da URL"
    if partes.hostname not in HOSTS_LOCAIS:
        return f"o host '{partes.hostname}' não é local ({', '.join(HOSTS_LOCAIS)})"
    return None


def ativar() -> None:
    """Desligar o ``.env`` e abortar o pytest se houver um banco não descartável no ambiente

    Raises:
        pytest.exit.Exception: Quando alguma variável de :data:`VARIAVEIS` é recusada.
    """
    # Módulos como mcp_servers/makima/legacy.py chamam load_dotenv() ao serem importados.
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    from dotenv import dotenv_values  # só lê o arquivo, sem colocar nada no ambiente

    producao = dotenv_values(_ENV).get("DATABASE_URL")
    for nome in VARIAVEIS:
        url = os.environ.get(nome)
        motivo = motivo_de_recusa(url, producao) if url else None
        if motivo:
            pytest.exit(
                f"TESTES BLOQUEADOS ({nome}): {motivo}. Os testes apagam tabelas; use um PostgreSQL "
                "descartável em 127.0.0.1 ou rode sem essa variável (a integração é pulada).",
                returncode=4,
            )
