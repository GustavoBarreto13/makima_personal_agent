"""Spec 080 · fatia 1 — motores puros do Caderno (sem banco): paths, mdparse e rules.

Roda sem DATABASE_URL:
    pytest tests/agents/test_kurisu_notes_pure.py -v
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agents.kurisu.notes import mdparse, paths, rules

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


@pytest.mark.parametrize("caso", _CASOS["word_count"])
def test_word_count(caso):
    assert mdparse.word_count(caso["input"]) == caso["expected"]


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


def test_arvore_de_tags_conta_cada_nota_uma_vez_por_no():
    tree = rules.build_tag_tree([["projetos/editor", "ideias"], ["projetos/caderno"], ["projetos"]])
    assert [(n["name"], n["count"]) for n in tree] == [("ideias", 1), ("projetos", 3)]
    assert [(c["path"], c["count"]) for c in tree[1]["children"]] == [("projetos/caderno", 1), ("projetos/editor", 1)]


def test_snippet_acha_sem_diferenciar_acento():
    s = rules.snippet("Aula de Cálculo sobre limites e derivadas e muito mais texto no meio da nota", "calculo", 5)
    assert "Cálculo" in s and s.startswith("…")


def test_tsquery_prefix_so_deixa_letras_e_digitos():
    assert rules.tsquery_prefix("Cálculo; DROP & x") == "calculo:* & drop:* & x:*"
    assert rules.tsquery_prefix("  &|!  ") is None
