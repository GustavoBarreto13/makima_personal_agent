"""Spec 080 · espelho Git — merge em 3 vias por linha (motor puro)."""

import pytest

from agents.kurisu.notes.merge3 import merge

BASE = "# Título\n\nlinha 1\nlinha 2\nlinha 3\nlinha 4\n"


def test_so_um_lado_mudou_vale_esse_lado():
    ours = BASE.replace("linha 2", "LINHA 2")
    assert merge(BASE, ours, BASE) == (ours, False)
    assert merge(BASE, BASE, ours) == (ours, False)


def test_mudancas_iguais_nos_dois_lados_nao_sao_conflito():
    novo = BASE.replace("linha 2", "outra")
    assert merge(BASE, novo, novo) == (novo, False)


def test_trechos_diferentes_se_combinam():
    ours = BASE.replace("linha 1", "A")
    theirs = BASE.replace("linha 4", "D")
    r = merge(BASE, ours, theirs)
    assert not r.conflict and r.text == "# Título\n\nA\nlinha 2\nlinha 3\nD\n"


def test_linhas_vizinhas_nao_disputam():
    ours = BASE.replace("linha 2", "dois")
    theirs = BASE.replace("linha 3", "três")
    r = merge(BASE, ours, theirs)
    assert not r.conflict and "dois" in r.text and "três" in r.text


def test_mesma_linha_mexida_de_jeitos_diferentes_e_conflito():
    r = merge(BASE, BASE.replace("linha 2", "meu"), BASE.replace("linha 2", "dele"))
    assert r.conflict and r.text == BASE.replace("linha 2", "meu")   # em conflito, fica o texto de "ours"


def test_insercoes_em_pontos_diferentes_se_combinam():
    r = merge(BASE, BASE.replace("linha 1\n", "linha 1\nnova minha\n"), BASE + "no fim\n")
    assert not r.conflict and "nova minha" in r.text and r.text.endswith("no fim\n")


def test_duas_insercoes_no_mesmo_ponto_com_texto_diferente_e_conflito():
    r = merge(BASE, BASE.replace("linha 3\n", "A\nlinha 3\n"), BASE.replace("linha 3\n", "B\nlinha 3\n"))
    assert r.conflict


def test_apagar_de_um_lado_e_editar_o_mesmo_trecho_do_outro_e_conflito():
    r = merge(BASE, BASE.replace("linha 2\n", ""), BASE.replace("linha 2", "editada"))
    assert r.conflict


def test_apagar_de_um_lado_e_editar_outro_trecho_combina():
    r = merge(BASE, BASE.replace("linha 2\n", ""), BASE.replace("linha 4", "quatro"))
    assert not r.conflict and r.text == "# Título\n\nlinha 1\nlinha 3\nquatro\n"


def test_texto_vazio_como_base():
    assert merge("", "meu\n", "") == ("meu\n", False)
    assert merge("", "meu\n", "dele\n").conflict


@pytest.mark.parametrize("quebra", ["\n", "\r\n"])
def test_funciona_com_qualquer_quebra_de_linha(quebra):
    base = quebra.join(["a", "b", "c"]) + quebra
    ours = base.replace("a", "A")
    theirs = base.replace("c", "C")
    assert merge(base, ours, theirs) == (quebra.join(["A", "b", "C"]) + quebra, False)
