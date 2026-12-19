"""Testes de contrato dos ``toolset.py`` de todos os agentes e do registro MCP.

Cada agente expõe suas funções ao Hermes/MCP por uma lista ``TOOLS``. Um erro bobo nessa lista (função
sem docstring, nome repetido, domínio esquecido no registro) só apareceria em produção, quando o modelo
de IA tentasse usar a tool. Estes testes pegam isso antes.

Como rodar:
    pytest tests/test_toolsets.py -v
"""

import importlib
import inspect

import pytest

from mcp_servers.makima.registry import DOMAINS

# Todos os agentes que têm um toolset.py próprio.
AGENTES = ["nami", "kaguya", "frieren", "akane", "komi", "marin", "mai", "lucy", "kurisu", "journal", "yato", "futaba", "maomao"]


def _tools(agente: str) -> list:
    """Importar ``agents.<agente>.toolset`` e devolver a lista ``TOOLS``."""
    return importlib.import_module(f"agents.{agente}.toolset").TOOLS


@pytest.mark.parametrize("agente", AGENTES)
def test_toolset_tem_tools_chamaveis(agente):
    tools = _tools(agente)
    assert tools, f"{agente}: TOOLS está vazia"
    assert all(callable(t) for t in tools)


@pytest.mark.parametrize("agente", AGENTES)
def test_nomes_das_tools_nao_se_repetem(agente):
    nomes = [t.__name__ for t in _tools(agente)]
    repetidos = sorted({n for n in nomes if nomes.count(n) > 1})
    assert not repetidos, f"{agente}: tools repetidas {repetidos}"


@pytest.mark.parametrize("agente", AGENTES)
def test_toda_tool_tem_docstring(agente):
    # O modelo de IA decide quando usar a tool lendo a docstring; sem ela a tool fica "muda".
    sem_doc = [t.__name__ for t in _tools(agente) if not inspect.getdoc(t)]
    assert not sem_doc, f"{agente}: tools sem docstring {sem_doc}"


@pytest.mark.parametrize("agente", AGENTES)
def test_toda_tool_tem_assinatura_inspecionavel(agente):
    # O host MCP monta o esquema de argumentos a partir da assinatura; ela precisa ser legível.
    for tool in _tools(agente):
        inspect.signature(tool)


def test_registro_mcp_cobre_todos_os_dominios():
    # `avisos` (spec 082) é um domínio de infraestrutura do Hermes (enviar_aviso), não um agente com personalidade.
    # `rag` (spec 085) é a porta externa do RAG local (rag_search/rag_read_note/rag_status), também sem personalidade.
    assert set(DOMAINS) - {"avisos", "rag"} == set(AGENTES)


@pytest.mark.parametrize("agente", AGENTES)
def test_registro_mcp_inclui_todas_as_tools_do_agente(agente):
    registradas = {t.__name__ for t in DOMAINS[agente]}
    esperadas = {t.__name__ for t in _tools(agente)}
    assert esperadas <= registradas, f"{agente}: faltam no registro {sorted(esperadas - registradas)}"
