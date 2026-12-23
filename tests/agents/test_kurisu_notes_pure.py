"""Spec 080 · fatia 1 — motores puros do Caderno (sem banco): paths, mdparse e rules.

Roda sem DATABASE_URL:
    pytest tests/agents/test_kurisu_notes_pure.py -v
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agents.kurisu.notes import mdparse, paths, rules, templates

_CASOS = json.loads((Path(__file__).resolve().parents[2] / "specs/080-kurisu-caderno/fixtures/mdparse_cases.json").read_text(encoding="utf-8"))


# ── paridade com o TS: os mesmos casos de design/core/notes.test.ts ──────────────────────────────────────────

@pytest.mark.parametrize("caso", _CASOS["tags"])
def test_extract_tags(caso):
    assert mdparse.extract_tags(caso["input"]) == caso["expected"]


@pytest.mark.parametrize("caso", _CASOS["title"])
def test_extract_title(caso):
    assert mdparse.extract_title(caso["input"]) == caso["expected"]


@pytest.mark.parametrize("caso", _CASOS["preview"])
def test_preview(caso):
    assert mdparse.preview(caso["input"]) == caso["expected"]


def test_titulo_padrao_nao_conta_como_citacao():
    """Uma nota "Sem título" não pede link das outras notas que usam essas palavras."""
    from agents.kurisu.notes import tools_links

    assert tools_links._name_phrases({"title": "Sem título", "path": "Sem título.md"}) == []
    assert tools_links._name_phrases({"title": "Limites", "path": "Cálculo/Limites.md"}) == ["Limites"]


def test_preview_sem_sintaxe_de_markdown():
    """A prévia da lista nunca mostra `- [x]`, separador de tabela nem o rótulo do callout."""
    md = (
        "# T\n\n- [ ] Resolver lista 1\n- [x] Ler capítulo 2\n\n| Função | Derivada |\n| --- | :-: |\n| x² | 2x |\n\n"
        "---\n\n> [!QUOTE|rosa] Pág. 27 O medo\n"
    )
    assert mdparse.preview(md, max_len=200) == "Resolver lista 1 Ler capítulo 2 Função Derivada x² 2x Pág. 27 O medo"


@pytest.mark.parametrize("caso", _CASOS["word_count"])
def test_word_count(caso):
    assert mdparse.word_count(caso["input"]) == caso["expected"]


@pytest.mark.parametrize("caso", _CASOS["links"])
def test_extract_links_paridade(caso):
    achados = mdparse.extract_links(caso["input"])
    assert [[l["target"], l["heading"], l["alias"], l["embed"], l["start"]] for l in achados] == caso["expected"]


@pytest.mark.parametrize("caso", _CASOS["link_key"])
def test_link_key_paridade(caso):
    assert mdparse.link_key(caso["input"]) == caso["expected"]


@pytest.mark.parametrize("caso", _CASOS["outline"])
def test_outline(caso):
    out = mdparse.outline(caso["input"])
    assert [[o["level"], o["text"]] for o in out] == caso["expected"]
    # o offset aponta para o início da linha do título
    for o in out:
        assert caso["input"][o["from"]:].startswith("#" * o["level"] + " ")


def test_outline_com_frontmatter_mantem_offset_do_texto_inteiro():
    md = "---\na: 1\n---\n# Título\n\n## Parte"
    out = mdparse.outline(md)
    assert md[out[1]["from"]:].startswith("## Parte")


# ── frontmatter ──────────────────────────────────────────────────────────────────────────────────────────────

def test_frontmatter_chaves_simples_listas_e_comentario():
    md = "---\nagente: frieren\ntags: [a, b]\nnota: 4.5 # ótimo\nlista:\n  - um\n  - dois\n---\n# T"
    assert mdparse.parse_frontmatter(md) == {"agente": "frieren", "tags": ["a", "b"], "nota": "4.5", "lista": ["um", "dois"]}


def test_sem_frontmatter_ou_aberto_demais_nao_quebra():
    assert mdparse.parse_frontmatter("# T\n\ntexto") == {}
    assert mdparse.split_frontmatter("---\nsem fechar\n# T") == (None, "---\nsem fechar\n# T")


def test_split_preserva_o_corpo_byte_a_byte():
    raw, body = mdparse.split_frontmatter("---\nx: 1\n---\n# T\n\nfim\n")
    assert raw == "x: 1" and body == "# T\n\nfim\n"


# ── paths ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_normalize_e_fold_preservam_o_que_importa():
    assert paths.normalize("  Cálculo Ação ") == "calculo acao"
    texto = "Cálculo é ÓTIMO"
    assert len(paths.fold_preserving(texto)) == len(texto)
    assert paths.fold_preserving(texto) == "calculo e otimo"


@pytest.mark.parametrize("titulo,esperado", [
    ("Cálculo: limites / 1", "Cálculo- limites - 1"),
    ("", "Sem título"),
    ("  ...  ", "Sem título"),
    ("CON", "CON_"),

])
def test_safe_filename(titulo, esperado):
    assert paths.safe_filename(titulo) == esperado


def test_safe_filename_nao_deixa_caractere_proibido():
    nome = paths.safe_filename('a<b>"c"|d?*:\\/\x01')
    assert not any(c in nome for c in '<>"|?*:\\/\x01')


@pytest.mark.parametrize("caminho", ["../x.md", "A/../B.md", "A\\B.md", "/A/B.md", "A//B.md", "A/.oculta.md", "", "A/B.txt", "A/ .md", "A/.md"])
def test_validate_path_recusa_o_perigoso(caminho):
    assert paths.validate_path(caminho) is not None


@pytest.mark.parametrize("caminho", ["Nota.md", "Faculdade/Cálculo/Limites.md", "Inbox/Ideias (2).md"])
def test_validate_path_aceita_o_normal(caminho):
    assert paths.validate_path(caminho) is None


def test_validate_path_muito_longo():
    assert paths.validate_path("A/" + "x" * 300 + ".md") is not None


def test_folder_helpers():
    assert paths.folder_of("A/B/c.md") == "A/B" and paths.folder_of("c.md") == ""
    assert paths.title_from_path("A/B/Limites.md") == "Limites"
    assert paths.join_path("A/B/", "c.md") == "A/B/c.md" and paths.join_path("", "c.md") == "c.md"
    assert paths.validate_folder("") is None and paths.validate_folder("A/B") is None
    assert paths.validate_folder("A/../B") is not None


def test_unique_path_ignora_caixa_e_conta_colisoes():
    taken = {"inbox/ideias.md", "inbox/ideias (2).md"}
    assert paths.unique_path(taken, "Inbox/Ideias.md") == "Inbox/Ideias (3).md"
    assert paths.unique_path(set(), "Inbox/Novo.md") == "Inbox/Novo.md"


# ── rules ────────────────────────────────────────────────────────────────────────────────────────────────────

_T0 = datetime(2026, 12, 3, 21, 5, tzinfo=timezone.utc)


def test_regra_de_snapshot():
    assert rules.should_snapshot(None, None, "web", _T0)
    assert not rules.should_snapshot(_T0 - timedelta(minutes=3), "web", "web", _T0)
    assert rules.should_snapshot(_T0 - timedelta(minutes=3), "web", "git", _T0)      # origem mudou
    assert rules.should_snapshot(_T0 - timedelta(minutes=10), "web", "web", _T0)     # 10 min completos


def test_titulo_de_conflito_usa_hora_de_sao_paulo():
    assert rules.conflict_title("Aulas", _T0) == "Aulas (conflito 2026-12-03 1805)"


def test_arvore_de_pastas_soma_subpastas_e_inclui_vazias():
    tree = rules.build_folder_tree(["Faculdade/Cálculo", "Faculdade/Cálculo", "Faculdade", "Inbox", ""], ["Vazia/Sub"])
    assert [(n["name"], n["count"]) for n in tree] == [("Faculdade", 3), ("Inbox", 1), ("Vazia", 0)]
    assert [(c["path"], c["count"]) for c in tree[0]["children"]] == [("Faculdade/Cálculo", 2)]
    assert tree[2]["children"][0]["path"] == "Vazia/Sub"
    # `direct` = só as notas que estão diretamente na pasta (é o que a lista mostra ao abrir)
    assert [(n["name"], n["direct"]) for n in tree] == [("Faculdade", 1), ("Inbox", 1), ("Vazia", 0)]
    assert tree[0]["children"][0]["direct"] == 2


def test_arvore_de_tags_conta_cada_nota_uma_vez_por_no():
    tree = rules.build_tag_tree([["projetos/editor", "ideias"], ["projetos/caderno"], ["projetos"]])
    assert [(n["name"], n["count"]) for n in tree] == [("ideias", 1), ("projetos", 3)]
    assert [(c["path"], c["count"]) for c in tree[1]["children"]] == [("projetos/caderno", 1), ("projetos/editor", 1)]


def test_ordem_manual_vem_antes_do_alfabetico_e_so_vale_entre_irmas():
    pastas = ["Zeta", "Alfa", "Beta", "Alfa/b", "Alfa/a"]
    sem = rules.build_folder_tree(pastas)
    assert [n["name"] for n in sem] == ["Alfa", "Beta", "Zeta"]
    com = rules.build_folder_tree(pastas, rank={"Zeta": 0, "Beta": 1, "Alfa/b": 0})
    assert [n["name"] for n in com] == ["Zeta", "Beta", "Alfa"]                 # com posição primeiro, sem posição depois (alfabético)
    assert [c["name"] for c in com[2]["children"]] == ["b", "a"]               # a posição vale entre as irmãs do mesmo nível


def test_ordem_manual_ignora_caminho_que_nao_existe_mais():
    tree = rules.build_folder_tree(["Beta", "Alfa"], rank={"Fantasma": 0, "Beta": 5})
    assert [n["name"] for n in tree] == ["Beta", "Alfa"] and all(n["path"] != "Fantasma" for n in tree)


def test_ordem_manual_das_tags():
    tree = rules.build_tag_tree([["a", "b/y", "b/x"], ["c"]], rank={"c": 0, "b/y": 0})
    assert [n["name"] for n in tree] == ["c", "a", "b"]
    assert [c["name"] for c in tree[2]["children"]] == ["y", "x"]


def test_espaco_herda_da_pasta_mae_e_a_raiz_e_pessoal():
    explicit = {"Trabalho": "work", "Trabalho/Pessoal-la": "personal", "Vida": "personal"}
    assert rules.effective_space("", explicit) == "personal"
    assert rules.effective_space("Sem pref", explicit) == "personal"
    assert rules.effective_space("Trabalho", explicit) == "work"
    assert rules.effective_space("Trabalho/Reuniões/2026", explicit) == "work"          # herda da mãe mais próxima
    assert rules.effective_space("Trabalho/Pessoal-la/x", explicit) == "personal"       # o da filha vale mais que o da avó
    assert rules.effective_space("Qualquer", None) == "personal"


def test_pastas_do_espaco_e_filtro_limpo():
    explicit = {"Trabalho": "work"}
    pastas = ["", "Vida", "Trabalho", "Trabalho/Reuniões", "Trabalho", "Vida/Casa"]
    assert rules.folders_in_space("work", pastas, explicit) == ["Trabalho", "Trabalho/Reuniões"]
    assert rules.folders_in_space("personal", pastas, explicit) == ["", "Vida", "Vida/Casa"]
    assert [rules.clean_space(x) for x in ("work", "personal", "all", "", None, "lixo")] == ["work", "personal", None, None, None, None]


def test_no_da_arvore_traz_espaco_escolhido_e_efetivo():
    tree = rules.build_folder_tree(["Trabalho/Reuniões", "Vida"], spaces={"Trabalho": "work"})
    trabalho = next(n for n in tree if n["name"] == "Trabalho")
    assert (trabalho["space"], trabalho["effective_space"]) == ("work", "work")
    assert (trabalho["children"][0]["space"], trabalho["children"][0]["effective_space"]) == (None, "work")
    vida = next(n for n in tree if n["name"] == "Vida")
    assert (vida["space"], vida["effective_space"]) == (None, "personal")


def test_snippet_acha_sem_diferenciar_acento():
    s = rules.snippet("Aula de Cálculo sobre limites e derivadas e muito mais texto no meio da nota", "calculo", 5)
    assert "Cálculo" in s and s.startswith("…")


def test_tsquery_prefix_so_deixa_letras_e_digitos():
    assert rules.tsquery_prefix("Cálculo; DROP & x") == "calculo:* & drop:* & x:*"
    assert rules.tsquery_prefix("  &|!  ") is None


# ── fatia 2: links, pessoas, referências, reescrita e menções ────────────────────────────────────────────────

def test_link_com_contexto_e_offsets_no_texto_inteiro():
    md = "---\nx: 1\n---\n# T\n\nAntes de [[Nota B#Parte|a B]] depois\nOutra linha"
    [l] = mdparse.extract_links(md)
    assert md[l["start"]:l["end"]] == "[[Nota B#Parte|a B]]"
    assert (l["target"], l["heading"], l["alias"]) == ("Nota B", "Parte", "a B")
    assert l["context"] == "Antes de [[Nota B#Parte|a B]] depois"


def test_link_em_codigo_ou_frontmatter_nao_conta():
    md = "---\nrel: [[Fm]]\n---\n`[[a]]`\n```\n[[b]]\n```\n~~~\n[[c]]\n~~~\n[[ok]]"
    assert [l["target"] for l in mdparse.extract_links(md)] == ["ok"]


def test_pessoas_refs_e_tarefas():
    md = ("Com @[Bia](komi:42) e @[Bia](komi:42), vi [Matrix](akane:movie:3) e `@[Zé](komi:9)`\n"
          "- [ ] ligar\n- [x] pagar\n```\n- [ ] não\n```")
    assert mdparse.extract_people(md) == [{"id": "42", "name": "Bia"}]
    assert mdparse.extract_refs(md) == [{"agent": "akane", "entity_type": "movie", "entity_id": "3", "label": "Matrix"}]
    assert mdparse.extract_tasks(md) == [{"text": "ligar", "done": False}, {"text": "pagar", "done": True}]


def test_reescrever_links_preserva_titulo_apelido_embed_e_ignora_codigo():
    md = "[[Velha]] [[Velha#Seção|apelido]] ![[Velha]] [[Outra]] `[[Velha]]`\n```\n[[Velha]]\n```"
    novo, n = mdparse.rewrite_links(md, lambda l: "Pasta/Nova" if l["target"] == "Velha" else None)
    assert n == 3
    assert novo == "[[Pasta/Nova]] [[Pasta/Nova#Seção|apelido]] ![[Pasta/Nova]] [[Outra]] `[[Velha]]`\n```\n[[Velha]]\n```"


def test_reescrever_sem_mudanca_nao_conta():
    assert mdparse.rewrite_links("[[A]]", lambda l: "A") == ("[[A]]", 0)
    assert mdparse.rewrite_links("[[A]]", lambda l: None) == ("[[A]]", 0)


def test_mencoes_sem_link_borda_de_palavra_acento_e_exclusoes():
    md = ("Estudei cálculo hoje. Calculo2 não conta. Veja [[Cálculo]] e [cálculo](https://x.com) e `cálculo`.\n"
          "```\ncálculo\n```\nO CALCULO volta amanhã.")
    achados = mdparse.find_mentions(md, ["Cálculo"])
    assert [a["text"] for a in achados] == ["cálculo", "CALCULO"]
    assert md[achados[0]["start"]:achados[0]["end"]] == "cálculo"


def test_mencoes_frases_curtas_sao_ignoradas_e_sem_sobreposicao():
    assert mdparse.find_mentions("ab ab", ["ab"]) == []
    achados = mdparse.find_mentions("Plano de estudos de hoje", ["Plano de estudos", "Plano"])
    assert [a["text"] for a in achados] == ["Plano de estudos"]


def test_wrap_mention_usa_apelido_quando_o_texto_difere():
    md = "falei de cálculo ontem"
    [m] = mdparse.find_mentions(md, ["Cálculo"])
    assert mdparse.wrap_mention(md, m["start"], m["end"], "Cálculo") == "falei de [[Cálculo|cálculo]] ontem"
    assert mdparse.wrap_mention("Cálculo", 0, 7, "Cálculo") == "[[Cálculo]]"


# ── modelos ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_modelo_troca_variaveis_com_formato():
    quando = datetime(2026, 12, 4, 9, 5)
    texto = "# {{title}}\n{{date}} · {{date:DD/MM/YYYY}} · {{time}} · {{ time:HH }}h · {{outra}}"
    assert templates.render(texto, "Reunião", quando) == "# Reunião\n2026-12-04 · 04/12/2026 · 09:05 · 09h · {{outra}}"


def test_modelos_de_exemplo_renderizam_sem_variavel_sobrando():
    for nome, corpo in templates.SEED.items():
        saida = templates.render(corpo, "Teste", datetime(2026, 12, 4, 9, 5))
        assert "{{" not in saida, nome
        assert mdparse.extract_title(saida) != "Sem título", nome


def test_caminho_da_nota_do_dia():
    assert templates.daily_path("2026-12-04") == "Notas do dia/2026-12-04.md"


# ── cores do texto/fundo (estilo Notion): as etiquetas HTML não viram tag, título, prévia nem palavra ───────────

_COR = '# Plano <span style="color:#D44C47">urgente</span>\n\nHoje <mark style="background:#FDEBEC"><span style="color:#D44C47">nada</span></mark> mais #real'


def test_strip_colors_tira_as_etiquetas_e_mantem_o_texto():
    assert mdparse.strip_colors('a <span style="color:#448361">b</span> c') == "a b c"
    # mark com span dentro (fundo + texto no mesmo trecho)
    assert mdparse.strip_colors('<mark style="background:#FDEBEC"><span style="color:#D44C47">x</span></mark>') == "x"
    # fora do formato (sem hex de 6 dígitos) fica como está
    assert mdparse.strip_colors('<span style="color:red">x</span>') == '<span style="color:red">x</span>'


def test_hex_da_cor_nao_vira_tag():
    assert mdparse.extract_tags(_COR) == ["real"]


def test_titulo_previa_palavras_e_sumario_sem_html_de_cor():
    assert mdparse.extract_title(_COR) == "Plano urgente"
    assert mdparse.preview(_COR) == "Hoje nada mais"
    assert mdparse.word_count(_COR) == 6  # Plano urgente Hoje nada mais real
    assert mdparse.outline(_COR)[0]["text"] == "Plano urgente"


def test_modelos_tecnicos_renderizam_e_nota_de_codigo_tem_frontmatter():
    """Os modelos técnicos existem, trocam as variáveis e a nota de código nasce com `tipo: codigo` e um bloco de código."""
    from datetime import datetime

    from agents.kurisu.notes import mdparse, templates

    assert {"Nota de código", "Decisão (ADR)", "Runbook", "Snippet", "Aprendi hoje (TIL)", "Doc de tabela SQL", "Post-mortem"} <= set(templates.TECH_SEED)
    body = templates.render(templates.TECH_SEED["Nota de código"], "soma", datetime(2026, 12, 10, 9, 0))
    fm = mdparse.parse_frontmatter(body)
    assert fm.get("tipo") == "codigo" and fm.get("linguagem") == "python"
    assert '```python title="soma.py"' in body
    assert "{{" not in body
    # nenhum modelo técnico deixa variável sem trocar
    for name, raw in templates.TECH_SEED.items():
        assert "{{" not in templates.render(raw, "x", datetime(2026, 12, 10, 9, 0)), name


# Estrutura copiada de um desenho salvo pelo plugin Excalidraw do Obsidian (o bloco compactado foi encurtado).
_DESENHO_PLUGIN = """---

excalidraw-plugin: parsed
tags: [excalidraw]

---
==⚠  Switch to EXCALIDRAW VIEW in the MORE OPTIONS menu of this document. ⚠== You can decompress Drawing data with the command palette: 'Decompress current Excalidraw file'. For more info check in


# Excalidraw Data

## Text Elements
{textos}%%
## Drawing
```compressed-json
N4KAkARALgngDgUwgLgAQQQDwMYEMA2AlgCYBOuA7hADTgQBuCpAzoQPYB2KqATLZMzYBXUtiRo
```
%%
"""


def test_preview_de_desenho_do_plugin_sem_marcadores_nem_ids():
    md = _DESENHO_PLUGIN.format(textos="Notas ^txNotas\nCartões de revisão ^aB_3-xYz\n\n")
    assert mdparse.preview(md) == "Notas Cartões de revisão"


def test_preview_de_desenho_sem_texto_fica_vazia():
    assert mdparse.preview(_DESENHO_PLUGIN.format(textos="")) == ""


def test_preview_tira_comentario_e_id_de_bloco_sem_mexer_no_resto():
    md = "# T\n\nUm parágrafo ^abc-123\n^solto\n%% lembrete %%\n2^10 e x^2+1\n"
    assert mdparse.preview(md) == "Um parágrafo lembrete 2^10 e x^2+1"
