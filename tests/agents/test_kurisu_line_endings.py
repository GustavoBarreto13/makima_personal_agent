"""Spec 090 — quebras de linha das notas (motor puro, sem banco).

    pytest tests/agents/test_kurisu_line_endings.py -v
"""

import random

import pytest

from agents.kurisu.notes import sections as S
from agents.kurisu.notes.line_endings import keep, to_lf

NOTA = "# Livro\n\n## Resenha\n\nboa\n\n> [!marcacoes] Marcações\n> > [!QUOTE|azul] Pág. 3 <!--q:a1-->\n> > frase\n\n## Sessões\n\n### 02/12/2026\n\ntexto\n\n## Outra\n\nfica\n"


@pytest.mark.parametrize("text,like,esperado", [
    ("a\nB\n", "a\r\nb\r\n", "a\r\nB\r\n"),
    ("a\r\nb\r\n", "a\nb\n", "a\nb\n"),
    ("a\nb\nc", "a\r\nb", "a\r\nb\r\nc"),            # `like` sem quebra no fim
    ("a\nb", "a\r\nb\r\n", "a\r\nb"),                # tirar a quebra do fim é edição: fica
    ("a\r\nb\n", "uma linha", "a\r\nb\n"),           # sem quebra para copiar
    ("a\r\nb\n", "", "a\r\nb\n"),
    ("", "a\r\n", ""),
    ("a\rb\nc\n", "a\rb\r\nc\r\n", "a\rb\r\nc\r\n"),   # CR solto é conteúdo
    ("a\nb\n", "a\r\r\nb\n", "a\r\r\nb\n"),           # quebra estranha numa linha não editada não muda
    ("x\na\nb\n", "a\r\nb\n", "x\r\na\r\nb\n"),
    ("b\n", "a\r\nb\n", "b\n"),
])
def test_keep(text, like, esperado):
    assert keep(text, like) == esperado


def test_keep_nunca_muda_o_conteudo_nem_as_linhas_do_mesmo_texto():
    sorteio = random.Random(90)
    for _ in range(3000):
        def linhas():
            return [sorteio.choice(["", "", "a", "b", "c"]) for _ in range(sorteio.randint(0, 9))]
        like = "".join(ln + sorteio.choice(["\n", "\r\n"]) for ln in linhas()) + sorteio.choice(["", "fim"])
        text = "".join(ln + sorteio.choice(["\n", "\r\n"]) for ln in linhas()) + sorteio.choice(["", "fim"])
        assert to_lf(keep(text, like)) == to_lf(text)
        assert keep(to_lf(like), like) == like
        assert (keep(text, like) == like) == (to_lf(text) == to_lf(like))


@pytest.mark.parametrize("mudar", [
    lambda md: S.replace_section(md, "resenha", "nova\n\nem duas partes"),
    lambda md: S.replace_section(md, "anotacoes", "criada agora"),
    lambda md: S.set_session(md, "2026-12-05", "outra", place="Cine"),
    lambda md: S.set_session(md, "2026-12-02", "trocada", place="Cine"),     # o lugar entra no título que já existe
    lambda md: S.remove_session(md, "2026-12-02"),
    lambda md: S.remove_quote(md, "frase", quote_id="a1"),
    lambda md: S.remove_card(md, "marcacoes"),
    lambda md: S.to_cards(md),
    lambda md: S.set_entity_frontmatter(md, "frieren", "livro", "7"),
])
def test_secoes_em_nota_do_windows_nao_misturam_quebras(mudar):
    novo = mudar(NOTA)
    assert novo != NOTA
    assert mudar(NOTA.replace("\n", "\r\n")) == novo.replace("\n", "\r\n")


def test_secao_trocada_em_nota_mista_nao_mexe_nas_outras_linhas():
    mista = "# Livro\r\n\n## Resenha\r\n\nboa\n\r\n## Outra\n\r\nfica\r\n"
    assert S.replace_section(mista, "resenha", "nova") == mista.replace("boa", "nova")
