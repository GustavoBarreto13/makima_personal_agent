"""Spec 080 · fatia 5c — travas e prompt da mescla por IA (sem banco, sem rede)."""

import pytest

from agents.kurisu import violet_ai
from agents.kurisu.notes import ai_merge as M

BASE = "---\ntitulo: x\n---\n# Ideia\n\nlinha 1\nlinha 2\nlinha 3\n"
OURS = BASE.replace("linha 2", "linha 2 da nota")
THEIRS = BASE.replace("linha 2", "linha 2 do Obsidian")
BOA = BASE.replace("linha 2", "linha 2 da nota e do Obsidian")


def test_resultado_bom_passa():
    assert M.validate(BASE, OURS, THEIRS, BOA) is None


@pytest.mark.parametrize("ruim, trecho", [
    ("", "vazio"),
    ("   \n", "vazio"),
    (BOA.replace("linha 3", "<<<<<<< HEAD\nlinha 3\n=======\nx\n>>>>>>> y"), "marcadores"),
    (BOA.replace("---\ntitulo: x\n---\n", ""), "frontmatter"),
    ("---\ntitulo: x\n---\n# Ideia\n", "curto"),
    (BOA + "x" * 5000, "maior"),
    (BOA.replace("linha 3\n", ""), "concordavam"),
])
def test_travas_recusam_resultado_ruim(ruim, trecho):
    motivo = M.validate(BASE, OURS, THEIRS, ruim)
    assert motivo and trecho in motivo


def test_marcador_que_ja_existe_nos_textos_nao_conta_como_erro():
    assert M.validate(BASE, BASE + "=======\n", THEIRS + "=======\n", BOA + "=======\n") is None


def test_prompt_traz_as_tres_versoes_e_diz_quando_nao_ha_original():
    p = M.build_prompt("Pasta/Ideia.md", BASE, OURS, THEIRS)
    assert "Pasta/Ideia.md" in p and "VERSÃO ORIGINAL" in p and "da nota" in p and "do Obsidian" in p
    assert "Não há versão original" in M.build_prompt("Ideia.md", None, OURS, THEIRS)


def test_desligada_por_variavel(monkeypatch):
    monkeypatch.setenv("NOTES_AI_MERGE", "off")
    assert not M.enabled()
    with pytest.raises(M.MergeUnavailable):
        M.resolve("a.md", BASE, OURS, THEIRS)
    monkeypatch.delenv("NOTES_AI_MERGE")
    assert M.enabled()


def test_nota_grande_nem_vai_a_ia(monkeypatch):
    monkeypatch.delenv("NOTES_AI_MERGE", raising=False)
    monkeypatch.setattr(violet_ai, "gemini_json", lambda *a, **k: pytest.fail("não devia chamar a IA"))
    with pytest.raises(M.MergeUnavailable, match="grande"):
        M.resolve("a.md", BASE, "x" * (M.MAX_CHARS + 1), THEIRS)


def test_resolve_devolve_o_texto_validado(monkeypatch):
    monkeypatch.delenv("NOTES_AI_MERGE", raising=False)
    monkeypatch.setattr(violet_ai, "gemini_json", lambda *a, **k: {"text": BOA.rstrip("\n")})
    assert M.resolve("a.md", BASE, OURS, THEIRS) == BOA        # a quebra de linha final é restaurada


def test_resolve_recusa_resposta_fora_das_travas_e_erro_da_ia(monkeypatch):
    monkeypatch.delenv("NOTES_AI_MERGE", raising=False)
    monkeypatch.setattr(violet_ai, "gemini_json", lambda *a, **k: {"text": "# Ideia\n"})
    with pytest.raises(M.MergeUnavailable):
        M.resolve("a.md", BASE, OURS, THEIRS)

    def cai(*a, **k):
        raise violet_ai.VioletAIError("sem rede")
    monkeypatch.setattr(violet_ai, "gemini_json", cai)
    with pytest.raises(M.MergeUnavailable, match="sem rede"):
        M.resolve("a.md", BASE, OURS, THEIRS)
