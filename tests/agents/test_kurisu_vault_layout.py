"""Nomes de pasta do vault configuráveis (agents/kurisu/notes/vault_layout.py) — motor puro, sem banco."""

from __future__ import annotations

import importlib

import pytest

from agents.kurisu.notes import vault_layout as vl

ENVS = [
    *(f"KURISU_FOLDER_{k.upper()}" for k in vl.DEFAULTS),
    "KURISU_RAG_FOLDERS",
    "KURISU_CADERNO_EXTRA_EXCLUDED",
]


@pytest.fixture(autouse=True)
def _ambiente_limpo(monkeypatch):
    for nome in ENVS:
        monkeypatch.delenv(nome, raising=False)


def test_padroes_sao_os_nomes_atuais_do_vault():
    assert vl.DEFAULTS == {
        "filmes": "Filmes", "livros": "Livros", "series": "Séries", "animes": "Animes",
        "pessoas": "Pessoas", "modelos": "Modelos", "diario": "Notas do dia",
    }
    for chave, nome in vl.DEFAULTS.items():
        assert vl.folder(chave) == nome


def test_variavel_de_ambiente_troca_a_pasta_inclusive_aninhada(monkeypatch):
    monkeypatch.setenv("KURISU_FOLDER_FILMES", "50 Mídia/Filmes")
    assert vl.folder("filmes") == "50 Mídia/Filmes"
    assert vl.folder("livros") == "Livros"          # as outras não mexem


def test_variavel_vazia_ou_so_espacos_vale_o_padrao(monkeypatch):
    monkeypatch.setenv("KURISU_FOLDER_DIARIO", "   ")
    assert vl.folder("diario") == "Notas do dia"


def test_parse_list_limpa_vazios_barras_e_repeticao():
    assert vl.parse_list("20 Notas, 30 Temas/ ,,20 Notas") == ("20 Notas", "30 Temas")
    assert vl.parse_list("") == ()


def test_exclusoes_do_exporter_caderno_nao_mudam_por_padrao():
    assert vl.caderno_excluded() == ("wiki/", "Modelos/")


def test_exclusoes_seguem_o_novo_layout(monkeypatch):
    monkeypatch.setenv("KURISU_RAG_FOLDERS", "20 Notas,30 Temas,40 Biblioteca")
    monkeypatch.setenv("KURISU_FOLDER_MODELOS", "90 Sistema/Modelos")
    monkeypatch.setenv("KURISU_CADERNO_EXTRA_EXCLUDED", "90 Sistema")
    assert vl.caderno_excluded() == (
        "20 Notas/", "30 Temas/", "40 Biblioteca/", "90 Sistema/Modelos/", "90 Sistema/",
    )
    assert vl.rag_folders() == ("20 Notas", "30 Temas", "40 Biblioteca")


def test_constantes_dos_modulos_acompanham_o_ambiente(monkeypatch):
    """As constantes são lidas na importação; recarregar o módulo com a variável definida tem que refletir."""
    from agents.akane import notes_bridge
    from agents.kurisu.notes import templates

    assert notes_bridge.FOLDER == "Filmes"
    assert templates.TEMPLATES_FOLDER == "Modelos" and templates.DAILY_FOLDER == "Notas do dia"
    try:
        monkeypatch.setenv("KURISU_FOLDER_FILMES", "50 Mídia/Filmes")
        monkeypatch.setenv("KURISU_FOLDER_DIARIO", "10 Diário")
        assert importlib.reload(notes_bridge).FOLDER == "50 Mídia/Filmes"
        assert importlib.reload(templates).DAILY_FOLDER == "10 Diário"
        assert templates.daily_path("2026-12-11") == "10 Diário/2026-12-11.md"
    finally:                                       # devolve os módulos ao estado padrão para não vazar para outros testes
        monkeypatch.delenv("KURISU_FOLDER_FILMES")
        monkeypatch.delenv("KURISU_FOLDER_DIARIO")
        importlib.reload(notes_bridge)
        importlib.reload(templates)


@pytest.mark.parametrize("ruim", ["../fora", "a/../b", "a\\b", "C:/x", "a//b", "a/./b", "50:Mídia", "a|b", "a\x01b"])
def test_valor_invalido_levanta_em_vez_de_cair_no_padrao(monkeypatch, ruim):
    monkeypatch.setenv("KURISU_FOLDER_FILMES", ruim)
    with pytest.raises(ValueError, match="KURISU_FOLDER_FILMES"):
        vl.folder("filmes")


@pytest.mark.parametrize("bom, esperado", [("/50 Mídia/Filmes/", "50 Mídia/Filmes"), (" Filmes ", "Filmes"), ("50 Mídia/Séries", "50 Mídia/Séries")])
def test_valor_valido_e_normalizado(monkeypatch, bom, esperado):
    monkeypatch.setenv("KURISU_FOLDER_FILMES", bom)
    assert vl.folder("filmes") == esperado


def test_plano_de_renomeacao_so_inclui_pastas_com_destino_diferente(monkeypatch):
    from scripts import rename_kurisu_folders as rk

    assert rk.plano() == []                                    # sem variável, nada a mover
    monkeypatch.setenv("KURISU_FOLDER_FILMES", "50 Mídia/Filmes")
    monkeypatch.setenv("KURISU_FOLDER_DIARIO", "10 Diário")
    monkeypatch.setenv("KURISU_FOLDER_LIVROS", "Livros")      # igual ao atual: não entra
    assert rk.plano() == [("filmes", "Filmes", "50 Mídia/Filmes"), ("diario", "Notas do dia", "10 Diário")]
