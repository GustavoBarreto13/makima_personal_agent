"""RAG local (spec 085) — motores PUROS: parser, chunker, classificação de notas, fichas, decisões do indexador. Sem banco."""

from __future__ import annotations

import datetime

import pytest

from agents.kurisu.rag_local import chunker, config, indexer, parser, querylog, search
from agents.kurisu.rag_local import exporters as ex
from tests.agents.rag_fakes import vetor_falso

NOTA = """﻿---
titulo: Algoritmo da caixa d'água
tipo: artigo
tema: habitos
tags: [habitos, "#energia"]
autor: Fulano
url: https://youtu.be/abc
ordem: 3
---
# Algoritmo da caixa d'água

> [!resumo]
> Mantenha a caixa cheia: pequenas ações diárias.

## Ideia central
A caixa d'água enche aos poucos e esvazia rápido, por isso o hábito precisa de constância.

## Aplicação
Faça uma coisa pequena todos os dias, sem exceção, mesmo nos dias ruins.

## Minhas notas

"""


def test_parser_tira_bom_crlf_e_le_o_frontmatter_em_portugues():
    meta, corpo, avisos = parser.ler_nota(NOTA.replace("\n", "\r\n"))
    assert meta["tema"] == "habitos" and meta["autor"] == "Fulano" and meta["ordem"] == 3
    assert meta["tags"] == ["habitos", "energia"]          # "#" some, sem repetição
    assert "titulo:" not in corpo and "\r" not in corpo     # YAML cru nunca entra no vetor
    assert "BOM UTF-8 removido" in avisos


def test_hash_nao_muda_com_bom_ou_crlf():
    assert parser.hash_conteudo("a\r\nb") == parser.hash_conteudo("﻿a\nb")


def test_yaml_sem_fechamento_vira_aviso_e_corpo_inteiro():
    meta, corpo, avisos = parser.ler_nota("---\ntitulo: X\ntexto sem fechar")
    assert meta["titulo"] is None and "texto sem fechar" in corpo
    assert any("sem fechamento" in a for a in avisos)


def test_chunker_corta_por_secao_resumo_primeiro_e_descarta_minhas_notas_vazia():
    meta, corpo, _ = parser.ler_nota(NOTA)
    pedacos = chunker.cortar_nota(corpo, meta["titulo"], "40 Biblioteca/Artigos/Caixa.md", meta["tema"])
    assert [p.section for p in pedacos] == ["Resumo", "Ideia central", "Aplicação"]
    assert [p.idx for p in pedacos] == [0, 1, 2]
    assert pedacos[1].header == "Algoritmo da caixa d'água › Ideia central | habitos | 40 Biblioteca/Artigos/Caixa.md"
    assert not any("Minhas notas" in p.section for p in pedacos)


def test_minhas_notas_com_conteudo_e_mantida():
    corpo = "## Ideia\n" + "texto util " * 5 + "\n\n## Minhas notas\nEu acho que isso vale muito para mim.\n"
    assert "Minhas notas" in [p.section for p in chunker.cortar_nota(corpo, "T", "a.md")]


def test_secao_source_e_sempre_ignorada():
    corpo = "## Source\nhttps://youtu.be/abc — Aula gravada em 2025 com link completo.\n\n## Key Takeaways\n" + "ponto importante " * 5
    secoes = [p.section for p in chunker.cortar_nota(corpo, "T", "a.md")]
    assert secoes == ["Key Takeaways"]


def test_cabecalho_dentro_de_bloco_de_codigo_nao_corta():
    corpo = "## Código\nveja:\n```\n## isto nao e secao\nprint(1)\n```\ndepois do código segue o texto.\n"
    pedacos = chunker.cortar_nota(corpo, "T", "a.md")
    assert len(pedacos) == 1 and "## isto nao e secao" in pedacos[0].texto


def test_secao_gigante_e_subdividida_por_h3_e_depois_por_paragrafo():
    h3 = "## Grande\n" + "".join(f"### Parte {i}\n" + ("palavra " * 200) + "\n\n" for i in range(3))
    pedacos = chunker.cortar_nota(h3, "T", "a.md")
    assert [p.section for p in pedacos] == ["Grande › Parte 0", "Grande › Parte 1", "Grande › Parte 2"]
    solta = "## Solta\n" + "\n\n".join("palavra " * 150 for _ in range(4))
    pedacos = chunker.cortar_nota(solta, "T", "a.md")
    assert len(pedacos) >= 2 and all(chunker.contar_palavras(p.texto) <= config.MAX_PALAVRAS for p in pedacos)


def test_paragrafo_unico_gigante_e_cortado_por_palavras():
    pedacos = chunker.cortar_nota("## G\n" + "palavra " * 800, "T", "a.md")
    assert len(pedacos) == 3 and all(chunker.contar_palavras(p.texto) <= config.MAX_PALAVRAS for p in pedacos)


@pytest.mark.parametrize("path,space,tem_ent,esperado", [
    ("40 Biblioteca/Artigos/X.md", "personal", False, ("biblioteca", "biblioteca")),
    ("30 Temas/Neuro.md", "personal", False, ("biblioteca", "temas")),
    ("20 Notas/Ideia.md", "personal", False, ("biblioteca", "notas")),
    ("wiki/concepts/a.md", "personal", False, ("biblioteca", "wiki")),
    ("Ideias/solta.md", "personal", False, ("operacional", "caderno")),
    ("Filmes/Duna.md", "personal", True, None),             # vira parte do item, não do caderno
    ("00 Inbox/rascunho.md", "personal", False, None),
    ("90 Sistema/Tags.md", "personal", False, None),
    ("wiki_work/bq.md", "personal", False, None),
    ("Modelos/Modelo.md", "personal", False, None),
    ("40 Biblioteca/Segredo.md", "work", False, None),      # espaço Trabalho nunca entra
    ("index.md", "personal", False, None),
    ("CLAUDE.md", "personal", False, None),
])
def test_classificar_nota(path, space, tem_ent, esperado, monkeypatch):
    for nome in ("KURISU_RAG_FOLDERS", "KURISU_CADERNO_EXTRA_EXCLUDED"):
        monkeypatch.delenv(nome, raising=False)
    rag = ("40 Biblioteca", "20 Notas", "30 Temas", "wiki")
    excl = tuple(p + "/" for p in rag) + ("Modelos/",)
    assert ex.classificar_nota(path, space, tem_ent, rag, excl, "Modelos") == esperado


def test_ficha_de_pessoa_nunca_leva_contato():
    ficha = ex.ficha_pessoa({"name": "Ana", "relationship": "amiga", "phone": "+55 11 9", "email": "a@b.c", "instagram": "@ana"})
    assert "Ana" in ficha and "+55" not in ficha and "@" not in ficha


def test_fichas_so_com_o_que_tem_valor():
    f = ex.ficha_filme({"title": "Duna", "year": 2021, "rating": None, "liked": True, "tags": []})
    assert f == "Filme: Duna\nAno: 2021\nCurtiu: sim"


def test_texto_financas_resumo_mensal():
    t = ex.texto_financas(datetime.date(2026, 11, 1), [("despesa", "Mercado", 800.0, 12), ("receita", "Salário", 5000.0, 1)])
    assert t.startswith("Finanças de 2026-11:") and "R$ 800,00 (12 lançamentos)" in t and "Receitas no mês: R$ 5000,00" in t


def test_trava_de_remocao_bloqueia_mais_de_50_por_cento():
    existentes = {f"note:{i}": "caderno" for i in range(10)}
    ok, _ = indexer.decidir_remocoes(existentes, {f"note:{i}" for i in range(7)}, {"caderno"})
    assert ok == ["note:7", "note:8", "note:9"]
    bloq, avisos = indexer.decidir_remocoes(existentes, {"note:0"}, {"caderno"})
    assert bloq == [] and "TRAVA" in avisos[0]


def test_dominio_com_exportador_falho_nunca_perde_nada():
    assert indexer.decidir_remocoes({"movie:1": "filmes"}, set(), set())[0] == []


def test_dominio_pequeno_pode_apagar_tudo():
    assert indexer.decidir_remocoes({"movie:1": "filmes", "movie:2": "filmes"}, set(), {"filmes"})[0] == ["movie:1", "movie:2"]


def test_decidir_mudancas_considera_hash_e_modelo():
    class D:
        def __init__(self, ref, h): self.source_ref, self.content_hash = ref, h
    docs = [D("a", "h1"), D("b", "h2"), D("c", "h3")]
    existentes = {"a": ("h1", "m1"), "b": ("hOUTRO", "m1"), "c": ("h3", "m-antigo")}
    novos, alterados = indexer.decidir_mudancas(docs + [D("d", "h4")], existentes, "m1", full=False)
    assert [d.source_ref for d in novos] == ["d"] and [d.source_ref for d in alterados] == ["b", "c"]
    assert len(indexer.decidir_mudancas(docs, existentes, "m1", full=True)[1]) == 3


def test_tokens_da_pergunta_e_jaccard():
    assert search.tokens_da_pergunta("O que é a caixa d'água?") == ["que", "caixa", "água"]
    assert search.jaccard_top([{"fonte": "A"}, {"fonte": "B"}], [{"fonte": "B"}, {"note_id": "C"}]) == pytest.approx(1 / 3)
    # Vertex não retorna note_id; deve casar pela fonte com o trecho local que traz note_id.
    assert search.jaccard_top([{"fonte": "Caixa.md"}], [{"fonte": "caixa.md", "note_id": "n1"}]) == 1.0


def test_vetor_falso_parecido_para_textos_parecidos():
    def cos(a, b): return sum(x * y for x, y in zip(vetor_falso(a), vetor_falso(b)))
    assert cos("caixa dagua habitos", "habitos da caixa dagua") > cos("caixa dagua habitos", "financas orcamento mensal")


def test_hash_da_pergunta_nao_expoe_o_texto():
    h = querylog.hash_pergunta("Estou com ansiedade")
    assert "ansiedade" not in h and len(h) == 64


def test_backend_e_sempre_local_e_corpora_externos_padrao(monkeypatch):
    # O Vertex foi removido: mesmo com a env antiga, o motor é o local.
    monkeypatch.setenv("RAG_BACKEND", "vertex")
    assert config.backend() == "local"
    monkeypatch.delenv("RAG_EXTERNAL_CORPORA", raising=False)
    assert config.external_corpora() == ("biblioteca",)
    monkeypatch.setenv("RAG_EXTERNAL_CORPORA", "biblioteca, operacional, lixo")
    assert config.external_corpora() == ("biblioteca", "operacional")


# ─── Manual da Makima atrás das aulas e fila do serviço de vetores (spec 092, US 13) ───

def _trecho_real(path: str, cos: float) -> dict:
    """Trecho no contrato de verdade, para o teste quebrar se o contrato mudar"""
    from agents.kurisu.rag_local.search import montar_trecho
    linha = {"corpus": "biblioteca", "domain": "biblioteca", "path": path, "title": path, "source_ref": "note:x", "chunk_idx": 0, "texto": "t"}
    return montar_trecho(linha, cos, None, 0.1, "hibrido")


def test_busca_poe_a_aula_na_frente_do_manual_so_quando_a_pergunta_nao_e_da_makima(monkeypatch):
    from agents.kurisu.rag_local import facade
    trechos = [_trecho_real("70 Documentação/Makima/Nami.md", 0.86), _trecho_real("40 Biblioteca/Aula.md", 0.84)]
    monkeypatch.setattr(facade.search, "buscar", lambda *a, **k: {"status": "ok", "trechos": trechos, "motor": "hibrido"})
    monkeypatch.setattr(facade, "_log", lambda *a, **k: None)
    primeiro = lambda pergunta: facade.buscar(pergunta, "wiki")["trechos"][0]["uri"]  # noqa: E731
    assert "40 Biblioteca" in primeiro("como sair das dívidas")
    assert "70 Documentação" in primeiro("como a Nami cuida das dívidas")
    assert len(facade.buscar("como sair das dívidas", "wiki")["trechos"]) == 2  # o manual continua na lista


def test_indexacao_manda_lotes_pequenos_para_a_pergunta_nao_esperar(monkeypatch):
    from agents.kurisu.rag_local import config, embeddings
    tamanhos = []

    class Resposta:
        def __init__(self, n):
            self.n = n

        def raise_for_status(self):
            pass

        def json(self):
            return {"vectors": [[0.0] * config.DIM] * self.n}
    monkeypatch.setattr(embeddings.requests, "post", lambda url, json, timeout: (tamanhos.append(len(json["texts"])), Resposta(len(json["texts"])))[1])
    assert len(embeddings.embed(["t"] * 20)) == 20
    assert max(tamanhos) <= 8


def test_sem_trecho_do_manual_a_ordem_da_busca_e_identica_a_de_antes(monkeypatch):
    """A busca é de todos (chat, Violet, Caderno): só o manual pode mudar de lugar"""
    import random
    from agents.kurisu.rag_local import facade
    from agents.kurisu.recency import aplicar_recencia

    monkeypatch.setattr(facade, "_log", lambda *a, **k: None)
    r = random.Random(7)
    for _ in range(200):
        trechos = [_trecho_real(f"40 Biblioteca/{i}.md", r.choice([0.725, 0.73, r.uniform(0.6, 0.9)])) for i in range(12)]
        monkeypatch.setattr(facade.search, "buscar", lambda *a, _t=trechos, **k: {"status": "ok", "trechos": _t, "motor": "hibrido"})
        assert facade.buscar("como sair das dívidas", "wiki", 12)["trechos"] == aplicar_recencia(trechos)


def test_desconto_do_manual_nao_fica_negativo_e_vale_sem_acento():
    from agents.kurisu.rag_local import facade
    for pasta in ("70 Documentação", "70 Documentacao"):
        so_palavras = _trecho_real(f"{pasta}/Nami.md", 0.03)
        assert [t["score"] for t in facade.rebaixar_documentacao("como sair das dívidas", [so_palavras])] == [0.0]
