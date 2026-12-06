"""Spec 080 · fatia 3 — seções das notas de item de agente (motor puro, sem banco).

    pytest tests/agents/test_kurisu_sections.py -v
"""

import pytest

from agents.kurisu.notes import sections as S

ANO = 2026


# ── datas ────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto,esperado", [
    ("02/12/2026", "2026-12-02"),
    ("2/12", "2026-12-02"),
    ("02/12/26", "2026-12-02"),
    ("2 de dez.", "2026-12-02"),
    ("2 de dezembro de 2025", "2025-12-02"),
    ("12 de nov. de 2024", "2024-11-12"),
    ("2026-12-02", "2026-12-02"),
    ("5 de março", "2026-03-05"),
    ("31/02/2026", None),          # data impossível
    ("2 de xyz", None),
    ("cinema", None),
    ("", None),
])
def test_parse_session_date(texto, esperado):
    assert S.parse_session_date(texto, ANO) == esperado


def test_format_e_parse_dao_a_mesma_data():
    for iso in ("2026-01-09", "2025-12-31", "2024-02-29"):
        assert S.parse_session_date(S.format_session_date(iso), 1999) == iso


# ── leitura ──────────────────────────────────────────────────────────────────────────────────────────────────

NOTA = """---
agente: frieren
tipo: book
id: b1
---
# Dune

Introdução fora das seções.

## Resenha

Ótimo livro.

Segundo parágrafo.

## Marcações

> [!QUOTE|rosa] Pág. 27
> Linha 1
> Linha 2

> [!QUOTE|azul]
> Sem página

## Sessões

### 2 de dez. · casa
Li no sofá.

### 5/11/2026
Começo.

### qualquer coisa
Texto livre.

## Outra coisa

não é seção.
"""


def test_parse_item_note():
    p = S.parse_item_note(NOTA, ANO)
    assert p.review == "Ótimo livro.\n\nSegundo parágrafo."
    assert p.quotes == [S.Quote("rosa", 27, "Linha 1\nLinha 2"), S.Quote("azul", None, "Sem página")]
    assert [(s.date, s.place, s.text) for s in p.sessions] == [("2026-12-02", "casa", "Li no sofá."), ("2026-11-05", "", "Começo.")]
    assert p.loose == [("qualquer coisa", "Texto livre.")]       # data inválida = trecho livre, nunca descartado
    assert p.notes is None and p.has_sessions_section


def test_secao_ausente_e_none_nao_vazia():
    p = S.parse_item_note("# Dune\n\ntexto solto\n", ANO)
    assert p.review is None and p.quotes is None and p.notes is None and not p.has_sessions_section


def test_titulo_da_secao_sem_acento_e_sem_caixa():
    p = S.parse_item_note("# x\n\n## RESENHA\nok\n\n## sessoes\n### 1/1/2026\nA\n", ANO)
    assert p.review == "ok" and p.sessions[0].text == "A"


def test_cabecalho_dentro_de_codigo_nao_conta():
    md = "# x\n\n## Resenha\n\n```\n## Sessões\n### 1/1/2026\n```\n"
    p = S.parse_item_note(md, ANO)
    assert p.review.startswith("```") and p.sessions == [] and not p.has_sessions_section


def test_cor_invalida_vira_padrao():
    assert S.parse_quotes("> [!QUOTE|roxo] Pág. 3\n> oi") == [S.Quote("amarelo", 3, "oi")]


# ── escrita ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_replace_section_preserva_o_resto():
    novo = S.replace_section(NOTA, "resenha", "Mudou.")
    p = S.parse_item_note(novo, ANO)
    assert p.review == "Mudou."
    assert p.quotes == S.parse_item_note(NOTA, ANO).quotes
    assert "Introdução fora das seções." in novo and "## Outra coisa\n\nnão é seção." in novo


def test_replace_section_idempotente():
    uma = S.replace_section(NOTA, "resenha", "Mudou.")
    assert S.replace_section(uma, "resenha", "Mudou.") == uma


def test_secao_nova_entra_na_ordem_canonica():
    md = "# x\n\n## Sessões\n\n### 1/1/2026\nA\n"
    novo = S.replace_section(md, "resenha", "R")
    assert novo.index("## Resenha") < novo.index("## Sessões")
    novo = S.replace_section(novo, "marcacoes", S.render_quotes([S.Quote("rosa", 1, "q")]))
    assert novo.index("## Resenha") < novo.index("## Marcações") < novo.index("## Sessões")


def test_secao_ausente_com_texto_vazio_continua_ausente():
    md = "# x\n"
    assert S.replace_section(md, "resenha", "") == md
    assert S.set_session(md, "2026-12-02", "") == md


def test_set_session_atualiza_mantendo_o_titulo_do_usuario():
    novo = S.set_session(NOTA, "2026-12-02", "Reescrito.")
    assert "### 2 de dez. · casa\n\nReescrito." in novo
    p = S.parse_item_note(novo, ANO)
    assert [s.text for s in p.sessions] == ["Reescrito.", "Começo."]


def test_set_session_nova_data_entra_em_ordem():
    md = S.set_session(NOTA, "2026-11-20", "Meio.")                  # entra antes da primeira sessão mais nova (02/12)
    assert [s.date for s in S.parse_item_note(md, ANO).sessions] == ["2026-11-20", "2026-12-02", "2026-11-05"]
    md2 = S.set_session(S.render_new_note("L", "frieren", "book", "1"), "2026-12-02", "B")
    md2 = S.set_session(md2, "2026-11-05", "A")
    assert [s.date for s in S.parse_item_note(md2, ANO).sessions] == ["2026-11-05", "2026-12-02"]


def test_set_session_idempotente_e_nao_mexe_nas_outras():
    uma = S.set_session(NOTA, "2026-12-02", "X")
    assert S.set_session(uma, "2026-12-02", "X") == uma
    p = S.parse_item_note(uma, ANO)
    assert p.quotes == S.parse_item_note(NOTA, ANO).quotes and p.loose == [("qualquer coisa", "Texto livre.")]


def test_render_new_note_ida_e_volta():
    md = S.render_new_note("Dune", "frieren", "book", "b1", review="Ótimo.", quotes=[S.Quote("verde", 9, "trecho\nem duas linhas")],
                           sessions=[("2026-12-02", "B"), ("2026-11-05", "A")])
    p = S.parse_item_note(md, ANO)
    assert p.review == "Ótimo." and p.quotes == [S.Quote("verde", 9, "trecho\nem duas linhas")]
    assert [(s.date, s.text) for s in p.sessions] == [("2026-11-05", "A"), ("2026-12-02", "B")]
    assert md.startswith("---\nagente: frieren\ntipo: book\nid: b1\n---\n# Dune\n")


def test_render_new_note_sempre_tem_a_secao_resenha():
    assert S.parse_item_note(S.render_new_note("Dune", "frieren", "book", "b1"), ANO).review == ""


def test_remove_quote():
    novo = S.remove_quote(NOTA, "Sem  página")            # espaços e caixa não importam
    assert S.parse_item_note(novo, ANO).quotes == [S.Quote("rosa", 27, "Linha 1\nLinha 2")]
    vazio = S.remove_quote(novo, "linha 1 linha 2")
    assert S.parse_item_note(vazio, ANO).quotes is None   # última citação some junto com a seção
    assert S.remove_quote(NOTA, "inexistente") == NOTA


def test_remove_session():
    novo = S.remove_session(NOTA, "2026-12-02", ANO)
    assert [s.date for s in S.parse_item_note(novo, ANO).sessions] == ["2026-11-05"]
    assert S.parse_item_note(novo, ANO).quotes == S.parse_item_note(NOTA, ANO).quotes   # o resto não muda
    assert S.remove_session(NOTA, "2026-01-01", ANO) == NOTA                              # data inexistente: nada muda
    assert S.remove_session("# Sem seção\n", "2026-12-02", ANO) == "# Sem seção\n"
