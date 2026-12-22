"""Escrita de flashcards no host MCP só com ``KURISU_CARDS_MCP_WRITE=1`` (spec 089).

O push publica o ``makima-mcp`` sozinho, mas a restrição de canais mora no config do Hermes. Por isso a
escrita nasce desligada e só é ligada depois de o Hermes estar atualizado.

Usage:
    pytest tests/test_mcp_cards_write_flag.py
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
_SCRIPT = """
from agents.kurisu.cards import mcp_tools as m
from mcp_servers.makima.registry import DOMAINS
nomes = {f.__name__ for f in DOMAINS["kurisu"]}
print(sum(f.__name__ in nomes for f in m.CARDS_READ_TOOLS), len(m.CARDS_READ_TOOLS))
print(sum(f.__name__ in nomes for f in m.CARDS_WRITE_TOOLS), len(m.CARDS_WRITE_TOOLS))
"""


@pytest.mark.parametrize("valor, ligada", [(None, False), ("", False), ("0", False), ("true", False), ("1", True)])
def test_escrita_de_cards_so_com_a_variavel_ligada(valor, ligada):
    """Processo novo: o registro é montado na importação, como no container."""
    ambiente = {k: v for k, v in os.environ.items() if k != "KURISU_CARDS_MCP_WRITE"}
    if valor is not None:
        ambiente["KURISU_CARDS_MCP_WRITE"] = valor
    saida = subprocess.run([sys.executable, "-c", _SCRIPT], cwd=RAIZ, env=ambiente, capture_output=True, text=True,
                           check=True).stdout.split()
    leitura, total_leitura, escrita, total_escrita = map(int, saida[-4:])
    assert leitura == total_leitura
    assert escrita == (total_escrita if ligada else 0)
