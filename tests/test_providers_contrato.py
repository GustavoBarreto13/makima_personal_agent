"""Testes de contrato dos provedores que cada agente oferece ao resto do sistema.

Há três tipos de provedor, todos descobertos por varredura de arquivos (por isso um erro de formato só
apareceria em produção, quando alguém abrisse a tela):

  * ``agents/<agente>/calendar_provider.py`` — eventos para o Calendar Hub da Kaguya;
  * ``agents/<agente>/komi_provider.py``     — itens que aparecem na Memória de cada pessoa (Komi);
  * ``agents/<agente>/habit_provider.py`` e ``goal_provider.py`` — fontes automáticas de hábitos/metas.

Aqui só checamos o FORMATO (campos, assinaturas). O conteúdo real depende do banco e é testado nos
arquivos de cada agente. Nenhum teste toca o banco: a consulta é trocada por um dublê.

Como rodar:
    pytest tests/test_providers_contrato.py -v
"""

import glob
import importlib
from unittest.mock import patch

import pytest

from agents.komi import integration


def _modulos(nome_do_arquivo: str) -> list[str]:
    """Listar os módulos ``agents.<agente>.<arquivo>`` que existem no repositório."""
    return sorted(
        caminho[:-3].replace("/", ".")
        for caminho in glob.glob(f"agents/*/{nome_do_arquivo}.py")
    )


CALENDARIOS = _modulos("calendar_provider")
KOMI = _modulos("komi_provider")
HABITOS = _modulos("habit_provider")
METAS = _modulos("goal_provider")


def test_a_varredura_encontrou_provedores():
    # Se o glob falhar (pasta errada), todos os testes parametrizados sumiriam sem avisar.
    assert CALENDARIOS and KOMI and HABITOS and METAS


# ─── Calendar Hub ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("modulo", CALENDARIOS)
def test_calendario_declara_a_fonte_completa(modulo):
    fonte = importlib.import_module(modulo).SOURCE
    # São os campos que a tela do calendário usa para listar e colorir a fonte.
    assert {"id", "name", "color", "kind", "account"} <= set(fonte)


@pytest.mark.parametrize("modulo", CALENDARIOS)
def test_calendario_sem_dados_devolve_lista_vazia(modulo):
    m = importlib.import_module(modulo)
    # Troca a consulta ao banco por "nenhuma linha": o provedor deve responder lista, sem quebrar.
    with patch.object(m, "run_select", return_value=[]):
        eventos = m.list_calendar_events("2026-11-01", "2026-11-30")
    assert isinstance(eventos, list)


# ─── Memória da Komi ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("modulo", KOMI)
def test_komi_provider_segue_o_contrato(modulo):
    tipos = importlib.import_module(modulo).LINK_TYPES
    assert tipos, f"{modulo}: LINK_TYPES vazio"
    for spec in tipos:
        # A própria Komi valida o formato quando carrega os provedores; usamos a mesma regra.
        integration._validar_spec(spec, modulo)


def test_komi_nao_tem_entity_type_repetido_entre_agentes():
    vistos: dict[str, str] = {}
    for modulo in KOMI:
        for spec in importlib.import_module(modulo).LINK_TYPES:
            tipo = spec["entity_type"]
            assert tipo not in vistos, f"{tipo} declarado em {vistos[tipo]} e em {modulo}"
            vistos[tipo] = modulo


# ─── Hábitos e metas automáticos ──────────────────────────────────────────────

@pytest.mark.parametrize("modulo", HABITOS + METAS)
def test_provider_de_habito_ou_meta_importa_sem_erro(modulo):
    # Importar já exercita o formato declarado no topo do módulo (listas e dicionários fixos).
    assert importlib.import_module(modulo) is not None
