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
    assert novo.index("## Resenha") < novo.index("> [!marcacoes] Marcações") < novo.index("## Sessões")   # marcações nascem como cartão


def test_secao_ausente_com_texto_vazio_continua_ausente():
    md = "# x\n"
    assert S.replace_section(md, "resenha", "") == md
    assert S.set_session(md, "2026-12-02", "") == md


def test_set_session_atualiza_mantendo_o_titulo_do_usuario():
    novo = S.set_session(NOTA, "2026-12-02", "Reescrito.")
    assert "> ### 2 de dez. · casa\n>\n> Reescrito." in novo     # a seção antiga virou cartão, no mesmo lugar
    assert "## Sessões" not in novo and "> [!sessoes] Sessões" in novo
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


# ── cartões (fatia 7) ────────────────────────────────────────────────────────────────────────────────────────

CARTOES = """---
agente: frieren
tipo: book
id: b1
---
# Dune

Antes de tudo.

> [!sessoes] Sessões
> ### 2 de dez. · casa
>
> Li no sofá.
>
> ### 5/11/2026
> Começo.

## Resenha

Primeiro trecho.

> [!marcacoes] Marcações
> > [!QUOTE|rosa] Pág. 27
> > Linha 1
> > Linha 2
>
> > [!QUOTE|azul]
> > Sem página

Segundo trecho.

## Outra coisa

não é seção.
"""


def test_cartoes_sao_lidos_em_qualquer_posicao():
    p = S.parse_item_note(CARTOES, ANO)
    assert p.quotes == [S.Quote("rosa", 27, "Linha 1\nLinha 2"), S.Quote("azul", None, "Sem página")]
    assert [(s.date, s.place, s.text) for s in p.sessions] == [("2026-12-02", "casa", "Li no sofá."), ("2026-11-05", "", "Começo.")]
    assert p.has_sessions_section


def test_texto_livre_da_resenha_nao_inclui_o_cartao_arrastado_para_dentro():
    assert S.get_section_text(CARTOES, "resenha") == "Primeiro trecho.\n\nSegundo trecho."
    assert S.parse_item_note(CARTOES, ANO).review == "Primeiro trecho.\n\nSegundo trecho."


def test_escrever_a_resenha_mantem_o_cartao_no_lugar():
    novo = S.replace_section(CARTOES, "resenha", "Novo texto.\n\nMais um.")
    assert S.get_section_text(novo, "resenha") == "Novo texto.\n\nMais um."
    assert S.parse_item_note(novo, ANO).quotes == S.parse_item_note(CARTOES, ANO).quotes
    assert novo.index("## Resenha") < novo.index("Novo texto.") < novo.index("> [!marcacoes]")   # o texto ficou antes do cartão
    assert "Segundo trecho." not in novo and "Primeiro trecho." not in novo
    assert S.replace_section(novo, "resenha", "Novo texto.\n\nMais um.") == novo                    # idempotente


def test_resenha_vazia_com_cartao_dentro_nao_apaga_o_cartao():
    novo = S.replace_section(CARTOES, "resenha", "")
    assert S.get_section_text(novo, "resenha") == ""
    assert S.parse_item_note(novo, ANO).quotes is not None


def test_resenha_so_com_cartao_ganha_texto_antes_dele():
    md = "# x\n\n## Resenha\n\n> [!marcacoes] Marcações\n> > [!QUOTE|rosa]\n> > q\n"
    novo = S.replace_section(md, "resenha", "Oi.")
    assert novo.index("Oi.") < novo.index("[!marcacoes]") and S.parse_item_note(novo, ANO).quotes == [S.Quote("rosa", None, "q")]


def test_atualizar_marcacoes_troca_o_cartao_onde_ele_esta():
    novo = S.replace_section(CARTOES, "marcacoes", S.render_quotes([S.Quote("verde", 3, "Só esta")]))
    assert S.parse_item_note(novo, ANO).quotes == [S.Quote("verde", 3, "Só esta")]
    assert novo.index("Primeiro trecho.") < novo.index("> [!marcacoes]") < novo.index("Segundo trecho.")   # não mudou de lugar


def test_set_session_atualiza_o_cartao_sem_mexer_no_resto():
    novo = S.set_session(CARTOES, "2026-12-02", "Reescrito.")
    assert [s.text for s in S.parse_item_note(novo, ANO).sessions] == ["Reescrito.", "Começo."]
    assert S.get_section_text(novo, "resenha") == "Primeiro trecho.\n\nSegundo trecho."
    assert S.set_session(novo, "2026-12-02", "Reescrito.") == novo
    nova_data = S.set_session(CARTOES, "2026-12-20", "Outra.")
    assert [s.date for s in S.parse_item_note(nova_data, ANO).sessions] == ["2026-12-02", "2026-11-05", "2026-12-20"]


def test_remove_session_no_cartao():
    novo = S.remove_session(CARTOES, "2026-12-02", ANO)
    assert [s.date for s in S.parse_item_note(novo, ANO).sessions] == ["2026-11-05"]
    assert S.find_card(novo, "sessoes") is not None


def test_remove_quote_no_cartao_e_ultima_some_com_o_cartao():
    um = S.remove_quote(CARTOES, "sem página")
    assert S.parse_item_note(um, ANO).quotes == [S.Quote("rosa", 27, "Linha 1\nLinha 2")]
    nenhum = S.remove_quote(um, "linha 1 linha 2")
    assert S.parse_item_note(nenhum, ANO).quotes is None and "[!marcacoes]" not in nenhum
    assert S.get_section_text(nenhum, "resenha") == "Primeiro trecho.\n\nSegundo trecho."


def test_cartao_em_codigo_ou_repetido_nao_vale():
    md = "# x\n\n```\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > fantasma\n```\n"
    assert S.parse_item_note(md, ANO).quotes is None
    dois = "# x\n\n> [!marcacoes] A\n> > [!QUOTE|rosa]\n> > um\n\n> [!marcacoes] B\n> > [!QUOTE|rosa]\n> > dois\n"
    assert [q.text for q in S.parse_item_note(dois, ANO).quotes] == ["um"]


def test_cartao_de_anotacoes_so_quando_a_ponte_pede():
    # Komi: a lista de anotações é cartão; Akane: "Anotações" continua texto livre numa seção.
    komi = S.render_new_note("Bia", "komi", "person", "1", notes="- gosta de café", with_notes_section=True, card_keys=("anotacoes",))
    assert "> [!anotacoes] Anotações\n> - gosta de café" in komi and "## Anotações" not in komi
    assert S.parse_item_note(komi, ANO).notes == "- gosta de café"
    vazio = S.render_new_note("Bia", "komi", "person", "1", with_notes_section=True, card_keys=("anotacoes",))
    assert "> [!anotacoes] Anotações" in vazio and S.parse_item_note(vazio, ANO).notes == ""
    akane = S.render_new_note("Filme", "akane", "movie", "1", notes="bom", with_notes_section=True, with_review=False)
    assert "## Anotações\n\nbom" in akane and "[!anotacoes]" not in akane
    novo = S.replace_section(komi, "anotacoes", "- gosta de café\n- odeia fila", card=True)
    assert S.parse_item_note(novo, ANO).notes == "- gosta de café\n- odeia fila"


def test_secao_antiga_de_anotacoes_converte_no_lugar_quando_a_ponte_pede():
    md = "# Bia\n\n## Anotações\n\n- a\n\n## Outra\n\nx\n"
    novo = S.replace_section(md, "anotacoes", "- a\n- b", card=True)
    assert novo.index("[!anotacoes]") < novo.index("## Outra") and "## Anotações" not in novo
    assert S.replace_section(md, "anotacoes", "- a\n- b").count("## Anotações") == 1       # sem o pedido, segue seção


def test_novo_cartao_entra_na_ordem_canonica():
    md = "# x\n\n## Resenha\n\nR\n\n## Anotações\n\nA\n"
    novo = S.replace_section(md, "marcacoes", S.render_quotes([S.Quote("rosa", 1, "q")]))
    assert novo.index("## Resenha") < novo.index("[!marcacoes]") < novo.index("## Anotações")
    sem_nada = S.replace_section("# x\n", "marcacoes", S.render_quotes([S.Quote("rosa", 1, "q")]))
    assert sem_nada.rstrip().endswith("> > q")


def test_to_cards_converte_secoes_antigas_no_lugar_e_e_idempotente():
    novo = S.to_cards(NOTA)
    assert "## Marcações" not in novo and "## Sessões" not in novo
    assert S.parse_item_note(novo, ANO) == S.parse_item_note(NOTA, ANO)          # mesmo conteúdo, nova moldura
    assert novo.index("## Resenha") < novo.index("[!marcacoes]") < novo.index("[!sessoes]") < novo.index("## Outra coisa")
    assert S.to_cards(novo) == novo
    assert "## Anotações" in S.to_cards("# x\n\n## Anotações\n\ntexto\n")             # texto livre só vira cartão se a ponte pede
    assert "[!anotacoes]" in S.to_cards("# x\n\n## Anotações\n\n- a\n", ("anotacoes",))


def test_remove_session():
    novo = S.remove_session(NOTA, "2026-12-02", ANO)
    assert [s.date for s in S.parse_item_note(novo, ANO).sessions] == ["2026-11-05"]
    assert S.parse_item_note(novo, ANO).quotes == S.parse_item_note(NOTA, ANO).quotes   # o resto não muda
    assert S.remove_session(NOTA, "2026-01-01", ANO) == NOTA                              # data inexistente: nada muda
    assert S.remove_session("# Sem seção\n", "2026-12-02", ANO) == "# Sem seção\n"


# ── fatia 7c (T075): id nas marcações, subtítulo da sessão, frontmatter, Cofre e Estantes ────────────────────

def test_quote_id_ida_e_volta_e_nao_confunde_uuid_com_pagina():
    q1 = S.Quote("rosa", 27, "Com página", id="5c2f1234-abcd")
    q2 = S.Quote("azul", None, "Sem página", id="987654-uuid")
    rendered = S.render_quotes([q1, q2])
    assert "<!--q:5c2f1234-abcd-->" in rendered and "<!--q:987654-uuid-->" in rendered
    parsed = S.parse_quotes(rendered)
    assert parsed == [q1, q2]
    assert parsed[1].page is None           # os dígitos do uuid NÃO viram página


def test_remove_quote_por_id():
    md = S.render_new_note("L", "frieren", "book", "b1", quotes=[
        S.Quote("rosa", 10, "Texto editado", id="q-1"),
        S.Quote("azul", None, "Outra", id="q-2"),
    ])
    novo = S.remove_quote(md, "texto antigo que não bate mais", quote_id="q-1")
    assert S.parse_item_note(novo, ANO).quotes == [S.Quote("azul", None, "Outra", id="q-2")]


def test_session_subtitle_enriquece_sem_sobrescrever_titulo_do_usuario():
    from agents.kurisu.notes.session_sync import format_range, group_sessions_by_day

    assert format_range(1, 3, 3, "ep.", "eps.") == "ep. 1–3"
    assert format_range(4, 4, 1, "ep.", "eps.") == "ep. 4"
    assert format_range(None, None, 2, "ep.", "eps.") == "2 eps."
    # rótulos diferentes no mesmo dia ficam em sessões separadas (um bloco cada); iguais continuam juntos
    assert group_sessions_by_day([("2026-12-02", "A", "Cinema"), ("2026-12-02", "B", "com Bia"), ("2026-12-02", "C", "cinema")]) == [
        ("2026-12-02", "A\n\nC", "Cinema"), ("2026-12-02", "B", "com Bia"),
    ]
    md = S.render_new_note("Filme", "akane", "movie", "m1", sessions=[("2026-12-02", "Ótimo.", "Cinema · com Bia")], with_review=False)
    assert "> ### 2 de dez. de 2026 · Cinema · com Bia" in md
    # Sessão existente sem subtítulo ganha o subtítulo no push; com subtítulo do usuário, mantém o do usuário.
    sem_sub = S.render_new_note("Filme", "akane", "movie", "m1", sessions=[("2026-12-02", "Ótimo.")], with_review=False)
    enriquecida = S.set_session(sem_sub, "2026-12-02", "Ótimo.", place="Cinema")
    assert "> ### 2 de dez. de 2026 · Cinema" in enriquecida
    mantida = S.set_session(enriquecida, "2026-12-02", "Ótimo.", place="Outro lugar", sole=True)   # único registro do dia: o título é do usuário
    assert "> ### 2 de dez. de 2026 · Cinema" in mantida and "Outro lugar" not in mantida


def test_set_entity_frontmatter_preserva_outras_chaves():
    assert S.set_entity_frontmatter("# Duna\n\ntexto\n", "frieren", "book", "b1").startswith(
        "---\nagente: frieren\ntipo: book\nid: b1\n---\n# Duna\n"
    )
    com_fm = "---\nstatus: lendo\nagente: velho\nnota: 5\n---\n# Duna\n"
    novo = S.set_entity_frontmatter(com_fm, "frieren", "book", "b1")
    assert "status: lendo" in novo and "nota: 5" in novo and "agente: frieren" in novo and "velho" not in novo


def test_cartoes_cofre_e_estantes():
    from agents.akane.notes_bridge import render_vault
    from agents.frieren.notes_bridge import render_shelves

    vault = render_vault([{"title": "Análise", "url": "https://youtu.be/x", "type": "video"}, {"title": "Nota", "url": "", "type": "essay"}])
    assert vault == "- [Análise](https://youtu.be/x) · vídeo\n- Nota · ensaio"
    md = S.replace_section("# Filme\n", "cofre", vault, card=True)
    assert "> [!cofre] Cofre\n> - [Análise](https://youtu.be/x) · vídeo" in md
    assert S.find_card(md, "cofre") is not None
    assert S.remove_card(md, "cofre") == "# Filme\n"

    shelves = render_shelves(["Favoritos", "Ficção Científica"])
    assert shelves == "- Favoritos\n- Ficção Científica"
    md2 = S.replace_section("# Duna\n", "estantes", shelves, card=True)
    assert "> [!estantes] Estantes\n> - Favoritos" in md2
    assert S.find_card(md2, "estantes") is not None


# ── rótulo da sessão: "### data · local/episódio" (fatia 7c) ────────────────────────────────────────────────

from agents.kurisu.notes import session_sync as SS  # noqa: E402


def test_group_sessions_by_day_separa_por_rotulo():
    rows = [("2026-12-02", "A", "cinema"), ("2026-12-02", "B", "casa"), ("2026-12-02", "C", "Cinema"), ("2026-12-03", "D", ""), ("2026-12-04", "  ", "x")]
    assert SS.group_sessions_by_day(rows) == [("2026-12-02", "A\n\nC", "cinema"), ("2026-12-02", "B", "casa"), ("2026-12-03", "D")]
    # sem rótulo, o formato antigo (data, texto) e o junta-por-dia continuam
    assert SS.group_sessions_by_day([("2026-12-02", "A"), ("2026-12-02", "B")]) == [("2026-12-02", "A\n\nB")]


def test_set_session_com_rotulo_cria_um_bloco_por_rotulo():
    md = S.set_session("# x\n", "2026-12-02", "No cinema.", "cinema")
    md = S.set_session(md, "2026-12-02", "Em casa.", "casa")
    p = S.parse_item_note(md, ANO)
    assert [(s.place, s.text) for s in p.sessions] == [("cinema", "No cinema."), ("casa", "Em casa.")]
    assert "### 2 de dez. de 2026 · cinema" in md
    # reescrever é idempotente e cada rótulo cai no seu bloco (acento e caixa não diferenciam)
    again = S.set_session(S.set_session(md, "2026-12-02", "No cinema.", "Cinema"), "2026-12-02", "Em casa.", "casa")
    assert again == md
    novo = S.set_session(md, "2026-12-02", "Outra.", "CASA")
    assert [(s.place, s.text) for s in S.parse_item_note(novo, ANO).sessions] == [("cinema", "No cinema."), ("casa", "Outra.")]


def test_set_session_bloco_sem_lugar_ganha_o_rotulo():
    md = S.set_session("# x\n", "2026-12-02", "Antes.")
    novo = S.set_session(md, "2026-12-02", "Depois.", "ep 11–12")
    p = S.parse_item_note(novo, ANO)
    assert [(s.place, s.text) for s in p.sessions] == [("ep 11–12", "Depois.")]      # um bloco só: o antigo foi adotado
    # com um segundo rótulo no mesmo dia, nasce outro bloco
    dois = S.set_session(novo, "2026-12-02", "Segunda.", "ep 13")
    assert [s.place for s in S.parse_item_note(dois, ANO).sessions] == ["ep 11–12", "ep 13"]


def test_set_session_titulo_do_usuario_e_respeitado_quando_o_dia_tem_um_registro_so():
    md = "# x\n\n## Sessões\n\n### 2 de dez. · casa da Ana\nTexto.\n"
    com_sole = S.set_session(md, "2026-12-02", "Novo.", "cinema", sole=True)
    p = S.parse_item_note(com_sole, ANO)
    assert [(s.place, s.text) for s in p.sessions] == [("casa da Ana", "Novo.")]          # mantém o título que ele escreveu
    sem_sole = S.set_session(md, "2026-12-02", "Novo.", "cinema", sole=False)
    assert [s.place for s in S.parse_item_note(sem_sole, ANO).sessions] == ["casa da Ana", "cinema"]


def test_set_session_sem_rotulo_segue_a_regra_antiga():
    md = S.set_session(S.set_session("# x\n", "2026-12-02", "A.", "cinema"), "2026-12-02", "B.", "casa")
    novo = S.set_session(md, "2026-12-02", "Reescrito.")          # sem rótulo: o primeiro bloco do dia
    assert [s.text for s in S.parse_item_note(novo, ANO).sessions] == ["Reescrito.", "B."]


def test_render_new_note_aceita_rotulo():
    md = S.render_new_note("Naruto", "marin", "anime", "a1", sessions=[("2026-12-02", "A", "ep 1–2"), ("2026-12-02", "B", "ep 3"), ("2026-11-01", "C")])
    p = S.parse_item_note(md, ANO)
    assert [(s.date, s.place, s.text) for s in p.sessions] == [("2026-11-01", "", "C"), ("2026-12-02", "ep 1–2", "A"), ("2026-12-02", "ep 3", "B")]


def test_set_session_registro_sem_rotulo_entre_rotulados_nao_rouba_bloco():
    md = S.set_session("# x\n", "2026-12-02", "Em casa.", None, sole=False)        # sem rótulo, mas o dia tem outro registro
    md = S.set_session(md, "2026-12-02", "No cinema.", "cinema", sole=False)          # não adota o bloco sem lugar
    assert sorted((s.place, s.text) for s in S.parse_item_note(md, ANO).sessions) == [("", "Em casa."), ("cinema", "No cinema.")]
    # e o contrário: o sem rótulo não cai no bloco do cinema
    md2 = S.set_session(S.set_session("# x\n", "2026-12-02", "No cinema.", "cinema", sole=False), "2026-12-02", "Em casa.", None, sole=False)
    assert sorted((s.place, s.text) for s in S.parse_item_note(md2, ANO).sessions) == [("", "Em casa."), ("cinema", "No cinema.")]
    assert S.set_session(md2, "2026-12-02", "Em casa.", None, sole=False) == md2
