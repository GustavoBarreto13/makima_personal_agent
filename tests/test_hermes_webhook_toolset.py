"""Segurança do webhook e do cron do Hermes: conteúdo de fora nunca alcança escrita de flashcards (spec 089).

O webhook processa texto que não vem do dono (alerta de banco, newsletter, monitor). O teste lê o
``hermes/config.yaml``, refaz a escolha de servidores MCP e o filtro de tools como o Hermes faz e cruza
o resultado com o que o host MCP publica.

Usage:
    pytest tests/test_hermes_webhook_toolset.py
"""

from fnmatch import fnmatchcase
from pathlib import Path

import pytest
import yaml

from agents.kurisu.cards.mcp_tools import CARDS_WRITE_TOOLS
from mcp_servers.makima import registry

CONFIG = Path(__file__).resolve().parents[1] / "hermes" / "config.yaml"
CARD_WRITES = {f.__name__ for f in CARDS_WRITE_TOOLS}
CADERNO = {"buscar_na_base", "anotar_no_item", "buscar_notas", "ler_nota", "criar_nota", "anexar_na_nota",
           "anexar_na_nota_do_dia"}
# Canais que processam texto que não vem do dono (e-mail, alerta, newsletter).
CANAIS_SEM_ESCRITA = ("webhook", "cron")


def _alcance(canal_nome: str) -> dict[str, set[str]]:
    """Tools que um canal enxerga, por servidor MCP, supondo a escrita de cards LIGADA no host."""
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    servidores = config["mcp_servers"]
    canal = config["platform_toolsets"][canal_nome]
    # Regra do Hermes: sem nenhum nome de servidor na lista (e sem ``no_mcp``), entram TODOS.
    escolhidos = [n for n in canal if n in servidores]
    if not escolhidos and "no_mcp" not in canal:
        escolhidos = list(servidores)
    alcance = {}
    for nome in escolhidos:
        dominio = servidores[nome]["url"].rstrip("/").rsplit("/", 1)[1]
        if dominio == "calendar":  # servidor MCP à parte (mcp_servers/calendar), sem tools de flashcards
            alcance[nome] = set()
            continue
        # Domínio fora do registro (ex.: o agregado ``makima``) precisa ser avaliado antes de entrar aqui.
        assert dominio in registry.DOMAINS, f"O canal {canal_nome} usa um servidor não conferido por este teste: {nome}"
        publicadas = {f.__name__ for f in registry.DOMAINS[dominio]}
        if dominio == "kurisu":  # o teste vale para o estado depois de ligar ``KURISU_CARDS_MCP_WRITE``
            publicadas |= CARD_WRITES
        filtro = servidores[nome].get("tools") or {}
        incluir, excluir = filtro.get("include") or [], filtro.get("exclude") or []
        if incluir:
            desconhecidas = set(incluir) - publicadas
            assert not desconhecidas, f"Filtro cita tool que o host não publica: {desconhecidas}"
            publicadas = {t for t in publicadas if any(fnmatchcase(t, p) for p in incluir)}
        else:
            publicadas = {t for t in publicadas if not any(fnmatchcase(t, p) for p in excluir)}
        alcance[nome] = publicadas
    return alcance


@pytest.mark.parametrize("canal", CANAIS_SEM_ESCRITA)
def test_canal_com_conteudo_de_fora_nao_alcanca_escrita_de_cards(canal):
    vazou = {nome: sorted(tools & CARD_WRITES) for nome, tools in _alcance(canal).items() if tools & CARD_WRITES}
    assert vazou == {}


@pytest.mark.parametrize("canal", CANAIS_SEM_ESCRITA)
def test_canal_restrito_mantem_o_caderno_e_o_aviso(canal):
    assert CADERNO | {"enviar_aviso"} <= set().union(*_alcance(canal).values())


def test_cron_nao_perde_nenhum_outro_dominio():
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    # `kurisu` e `nami` completos ficam fora: o cron usa as entradas reduzidas dos dois.
    assert set(_alcance("cron")) == set(config["mcp_servers"]) - {"kurisu", "nami"}


def test_demais_canais_continuam_com_o_kurisu_completo():
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert "include" not in (config["mcp_servers"]["kurisu"].get("tools") or {})
    assert "kurisu" in config["platform_toolsets"]["whatsapp"]


# ─── Nami (spec 092, FR-080): texto de fora não muda gasto, plano nem instrução ──────────────────────────────────

@pytest.mark.parametrize("canal", CANAIS_SEM_ESCRITA)
def test_canal_que_le_texto_de_fora_nao_grava_na_nami(canal):
    """Só leitura da Nami, mais o par das dicas, chega a quem processa e-mail, nota ou aviso"""
    da_nami = {f.__name__ for f in registry.DOMAINS["nami"]}
    leituras = {n for n in da_nami if registry.tool_annotations(n).readOnlyHint} | {"preparar_dicas", "salvar_dicas"}
    alcance = _alcance(canal)
    assert "nami" not in alcance
    assert alcance.get("nami_rotina", set()) <= leituras


def test_conversa_com_o_dono_tem_as_tools_de_divida_e_de_instrucao():
    """US 14: as tools do plano chegam ao Hermes pelo MCP nos canais de conversa"""
    esperadas = {"get_debts_overview", "simulate_debt_plan", "save_debt_plan", "set_debt_plan_month_mode", "what_to_pay_first",
                 "compare_renegotiation_offer", "pay_debt_plan_part", "undo_debt_action", "save_instruction", "undo_instruction"}
    for canal in ("whatsapp", "telegram"):
        assert esperadas <= _alcance(canal)["nami"], canal
