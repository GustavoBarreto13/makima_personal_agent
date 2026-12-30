"""RAG local (spec 085) — com PostgreSQL + pgvector de verdade (banco descartável) e embeddings falsos.

Rodar (sempre com limite de recursos — regra da VPS):
    docker run -d --rm --name pgvec-test --memory=1g --cpus=1 -e POSTGRES_PASSWORD=postgres \
        -p 127.0.0.1:55432:5432 pgvector/pgvector:pg15
    DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/postgres pytest tests/agents/test_kurisu_rag_db.py
"""

from __future__ import annotations

import os
import time
import uuid

import psycopg2
import pytest

from agents.kurisu.rag_local import config, indexer, querylog, search
from tests.agents import rag_fakes
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")

SCHEMAS = ["agents/kurisu/notes/schema_pg.sql", "agents/kurisu/rag_local/schema_pg.sql",
           "agents/akane/schema_pg.sql", "agents/nami/schema_pg.sql", "notifications/schema_pg.sql"]


@pytest.fixture()
def banco(monkeypatch):
    for nome in ("KURISU_CADERNO_EXTRA_EXCLUDED", "KURISU_RELEVANCE_THRESHOLD", "RAG_EXTERNAL_CORPORA"):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("KURISU_RAG_FOLDERS", "40 Biblioteca, 20 Notas, 30 Temas, wiki")   # como no Dokploy
    monkeypatch.setenv("RAG_QUERYLOG", "off")
    rag_fakes.instalar(monkeypatch)
    from notifications import schema as notif_schema  # noqa: PLC0415
    monkeypatch.setattr(notif_schema, "_READY", True)   # o schema dos avisos já vem em SCHEMAS (o cache é por processo)
    monkeypatch.setenv("DB_POOL_ENABLED", "false")   # o pool é global e ficaria preso ao banco anterior
    with banco_temporario("rag_local_pytest", SCHEMAS) as dsn:
        yield dsn


def _sql(dsn: str, sql: str, params=None):
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute(sql, params)
        saida = cur.fetchall() if cur.description else None
    conn.close()
    return saida


def _nota(dsn: str, path: str, corpo: str, titulo: str = "T", deleted: bool = False) -> str:
    nid = str(uuid.uuid4())
    pasta = path.rsplit("/", 1)[0] if "/" in path else ""
    _sql(dsn, "INSERT INTO kurisu_notes (id, path, folder, title, title_norm, body_md, content_hash, link_key, deleted_at) "
              "VALUES (%s,%s,%s,%s,%s,%s,'h',%s, CASE WHEN %s THEN NOW() END)",
         (nid, path, pasta, titulo, titulo.lower(), corpo, path.lower(), deleted))
    return nid


BIB = """---
titulo: Algoritmo da caixa d'água
tema: habitos
tags: [habitos, energia]
autor: Fulano
url: https://youtu.be/abc
---
# Algoritmo da caixa d'água

> [!resumo]
> Hábitos pequenos e constantes enchem a caixa d'água da energia.

## Ideia central
A caixa d'água enche aos poucos e esvazia rápido, por isso o hábito precisa de constância diária.

## Minhas notas

"""
FIN = "---\ntitulo: Orçamento\ntema: financas\n---\n# Orçamento\n\n## Regra\nSepare o dinheiro do mês em categorias antes de gastar qualquer centavo.\n"


def _tudo(dsn):
    return _sql(dsn, "SELECT domain, corpus, source_ref, chunk_idx, section, header FROM rag_chunks ORDER BY source_ref, chunk_idx")


def test_indexa_biblioteca_e_exclui_o_que_nao_deve(banco):
    _nota(banco, "40 Biblioteca/Artigos/Caixa.md", BIB, "Caixa")
    _nota(banco, "00 Inbox/rascunho.md", "Rascunho qualquer que ninguém tratou ainda, nada aqui.", "R")
    _nota(banco, "90 Sistema/Tags.md", "Vocabulário de tags do sistema, não é conhecimento nenhum.", "Tags")
    _nota(banco, "Trabalho/BQ.md", "Notas confidenciais sobre o trabalho que não entram no índice pessoal.", "BQ")
    _sql(banco, "INSERT INTO kurisu_folder_prefs (path, space) VALUES ('Trabalho', 'work')")
    _nota(banco, "Ideias/solta.md", "Uma ideia solta bem pessoal sobre alguma coisa interessante do dia.", "Solta")
    _nota(banco, "40 Biblioteca/Lixeira.md", BIB, "Lixo", deleted=True)

    r = indexer.sync(trigger="cli", grupos=["notas"])
    assert r["status"] == "ok" and r["docs_inserted"] == 2, r
    linhas = _tudo(banco)
    caminhos = {l[2] for l in linhas}
    assert len(caminhos) == 2
    bib = [l for l in linhas if l[1] == "biblioteca"]
    assert [l[4] for l in bib] == ["Resumo", "Ideia central"]            # "Minhas notas" vazia ficou de fora
    assert bib[1][5] == "Algoritmo da caixa d'água › Ideia central | habitos | 40 Biblioteca/Artigos/Caixa.md"
    assert {l[0] for l in linhas} == {"biblioteca", "caderno"}


def test_incremental_so_reprocessa_o_que_mudou_e_remove_o_que_sumiu(banco):
    a = _nota(banco, "40 Biblioteca/A.md", BIB, "A")
    b = _nota(banco, "40 Biblioteca/B.md", FIN, "B")
    assert indexer.sync(grupos=["notas"])["docs_inserted"] == 2
    r = indexer.sync(grupos=["notas"])
    assert (r["docs_inserted"], r["docs_updated"], r["docs_deleted"]) == (0, 0, 0)

    _sql(banco, "UPDATE kurisu_notes SET body_md = body_md || E'\\n## Extra\\nMais um trecho novo com conteúdo suficiente.' WHERE id = %s", (a,))
    r = indexer.sync(grupos=["notas"])
    assert (r["docs_inserted"], r["docs_updated"]) == (0, 1)
    assert _sql(banco, "SELECT count(*) FROM rag_chunks WHERE source_ref = %s", (f"note:{a}",))[0][0] == 3

    _sql(banco, "UPDATE kurisu_notes SET deleted_at = NOW() WHERE id = %s", (b,))
    r = indexer.sync(grupos=["notas"])
    # Domínio pequeno (< 4 documentos): a trava dos 50% não se aplica, então a nota na lixeira sai do índice.
    assert r["docs_deleted"] == 1 and r["status"] == "ok"
    assert _sql(banco, "SELECT count(*) FROM rag_chunks WHERE source_ref = %s", (f"note:{b}",))[0][0] == 0


def test_nota_ligada_a_item_nao_vira_caderno_e_se_une_ao_filme(banco):
    nota = _nota(banco, "Filmes/Duna.md", "---\ntitulo: Duna\n---\n# Duna\n\n## Resenha\nUm épico lindo sobre areia, especiarias e destino, vi no cinema.\n", "Duna")
    mid = str(uuid.uuid4())
    _sql(banco, "INSERT INTO movies (id, title, normalizado, year, director, status, rating, liked) VALUES (%s,'Duna','duna',2021,ARRAY['Denis Villeneuve'],'watched',4.5,TRUE)", (mid,))
    _sql(banco, "INSERT INTO kurisu_note_entities (note_id, agent, entity_type, entity_id) VALUES (%s,'akane','movie',%s)", (nota, mid))

    r = indexer.sync(grupos=["notas", "filmes"])
    assert r["status"] == "ok", r
    linhas = _tudo(banco)
    assert {l[2] for l in linhas} == {f"movie:{mid}"}                    # UM registro por item, sem duplicar como caderno
    texto = _sql(banco, "SELECT string_agg(texto, ' ') FROM rag_chunks WHERE source_ref = %s", (f"movie:{mid}",))[0][0]
    assert "Denis Villeneuve" in texto and "épico lindo" in texto        # ficha do banco + resenha da nota
    assert _sql(banco, "SELECT DISTINCT note_id FROM rag_chunks")[0][0] == nota


def test_financas_resumo_mensal_sem_descricao(banco):
    for nome, valor, tipo, cat in (("Padaria do Zé", 30, "despesa", "Mercado"), ("Cinema", 50, "despesa", "Lazer"), ("Salário", 5000, "receita", "Salário")):
        _sql(banco, "INSERT INTO transactions (id, name, valor, tipo, categoria, conta, data) VALUES (%s,%s,%s,%s,%s,'Itaú','2026-11-05')", (str(uuid.uuid4()), nome, valor, tipo, cat))
    indexer.sync(grupos=["financas"])
    texto = _sql(banco, "SELECT texto FROM rag_chunks WHERE domain = 'financas'")[0][0]
    assert "Mercado: R$ 30,00" in texto and "Padaria" not in texto and "Itaú" not in texto


def test_exportador_quebrado_nao_apaga_nada_e_marca_partial(banco):
    mid = str(uuid.uuid4())
    _sql(banco, "INSERT INTO movies (id, title, normalizado, status) VALUES (%s,'Duna','duna','watched')", (mid,))
    assert indexer.sync(grupos=["filmes"])["docs_inserted"] == 1
    _sql(banco, "ALTER TABLE movies RENAME COLUMN overview TO overview_x")   # quebra o SELECT do exportador
    r = indexer.sync(grupos=["filmes"])
    assert r["status"] == "partial" and r["docs_deleted"] == 0
    assert _sql(banco, "SELECT count(*) FROM rag_chunks WHERE domain = 'filmes'")[0][0] == 1


def test_trava_anticatastrofe_em_dominio_grande(banco):
    ids = [_nota(banco, f"20 Notas/n{i}.md", f"## Ideia\nTexto numero {i} com conteúdo suficiente para ser indexado aqui.", f"n{i}") for i in range(6)]
    assert indexer.sync(grupos=["notas"])["docs_inserted"] == 6
    for i in ids[:4]:
        _sql(banco, "UPDATE kurisu_notes SET deleted_at = NOW() WHERE id = %s", (i,))
    r = indexer.sync(grupos=["notas"])
    assert r["docs_deleted"] == 0 and r["status"] == "partial" and any("TRAVA" in a for a in r["avisos"])
    assert _sql(banco, "SELECT count(DISTINCT source_ref) FROM rag_chunks")[0][0] == 6


def test_historico_do_ciclo_e_dry_run(banco):
    _nota(banco, "40 Biblioteca/A.md", BIB, "A")
    assert indexer.sync(dry_run=True, grupos=["notas"])["docs_inserted"] == 1
    assert _sql(banco, "SELECT count(*) FROM rag_chunks")[0][0] == 0 and _sql(banco, "SELECT count(*) FROM rag_sync_runs")[0][0] == 0
    indexer.sync(trigger="manual", grupos=["notas"])
    run = _sql(banco, "SELECT trigger_source, status, docs_inserted, chunks_total FROM rag_sync_runs")[0]
    assert run == ("manual", "ok", 1, 2)


def test_trocar_de_modelo_reindexa_tudo(banco, monkeypatch):
    _nota(banco, "40 Biblioteca/A.md", BIB, "A")
    indexer.sync(grupos=["notas"])
    monkeypatch.setattr(config, "EMBED_MODEL_ID", "outro/modelo")
    assert indexer.sync(grupos=["notas"])["docs_updated"] == 1
    assert _sql(banco, "SELECT DISTINCT embed_model FROM rag_chunks")[0][0] == "outro/modelo"


# ─── busca ──────────────────────────────────────────────────────────────────────────────────────────────────

def _indexar_exemplo(banco):
    _nota(banco, "40 Biblioteca/Artigos/Caixa.md", BIB, "Caixa")
    _nota(banco, "40 Biblioteca/Orcamento.md", FIN, "Orcamento")
    _nota(banco, "Ideias/diario.md", "Hoje decidi retomar o hábito da caixa d'água e anotar a energia que sinto todas as manhãs.", "Diario")
    indexer.sync(grupos=["notas"])


def test_busca_respeita_o_contrato_dos_consumidores(banco):
    _indexar_exemplo(banco)
    r = search.buscar("algoritmo caixa d'água hábitos")
    assert r["status"] == "ok" and r["motor"] == "hibrido"
    top = r["trechos"][0]
    assert top["fonte"] == "Algoritmo da caixa d'água.md" and top["domain"] is None and top["doc_date"] is None   # wiki/biblioteca
    assert top["subdomain"] == "biblioteca" and top["note_id"] and top["url"] == "https://youtu.be/abc"
    assert 0.0 <= top["score"] <= 1.0 and top["scores"]["rrf"] > 0
    assert top["uri"].startswith("kurisu://40 Biblioteca/Artigos/Caixa.md#")
    op = [t for t in r["trechos"] if t["corpus"] == "operacional"]
    assert op and op[0]["domain"] == "caderno" and op[0]["fonte"].endswith(f"__note-{op[0]['note_id']}.md") and op[0]["doc_date"]


def test_filtros_de_corpus_tema_e_tag(banco):
    _indexar_exemplo(banco)
    assert {t["corpus"] for t in search.buscar("caixa d'água", corpora=("biblioteca",))["trechos"]} == {"biblioteca"}
    assert {t["tema"] for t in search.buscar("orçamento categorias", tema="financas")["trechos"]} == {"financas"}
    assert all("energia" in t["tags"] for t in search.buscar("hábito", tag="energia")["trechos"])


def test_piso_de_relevancia_devolve_vazio(banco, monkeypatch):
    _indexar_exemplo(banco)
    monkeypatch.setenv("KURISU_RELEVANCE_THRESHOLD", "0.99")
    r = search.buscar("assunto totalmente diferente xyz")
    assert r["status"] == "vazio" and r["trechos"] == []


def test_trecho_achado_so_pelas_palavras_usa_a_mesma_regua(banco, monkeypatch):
    """Bug de 29/12/2026: ele vinha sem cosseno e com nota de outra escala, e passava na frente do trecho certo"""
    _nota(banco, "Ideias/curta.md", "Comprei uma lanterna azul para levar no acampamento de domingo.", "Curta")
    _nota(banco, "Ideias/longa.md", "lanterna azul " * 3 + " ".join(f"assunto{i}" for i in range(120)), "Longa")
    indexer.sync(grupos=["notas"])
    # Um candidato por ramo: a nota curta ganha no vetor e a longa (que repete as palavras) ganha no texto.
    monkeypatch.setattr(config, "CANDIDATOS_POR_RAMO", 1)
    trechos = search.buscar("lanterna azul")["trechos"]
    assert len(trechos) == 2
    assert all(t["scores"]["cosseno"] is not None and t["score"] == pytest.approx(t["scores"]["cosseno"]) for t in trechos)
    # O piso continua sem cortar quem casou pelas palavras (nome próprio, título exato).
    monkeypatch.setenv("KURISU_RELEVANCE_THRESHOLD", "0.99")
    assert [t["uri"].split("#")[0] for t in search.buscar("lanterna azul")["trechos"]] == ["kurisu://Ideias/longa.md"]


def test_sem_embed_cai_para_so_texto_com_status_ok(banco, monkeypatch):
    _indexar_exemplo(banco)
    from agents.kurisu.rag_local import embeddings

    def fora(_): raise embeddings.EmbedIndisponivel("fora do ar")
    monkeypatch.setattr(embeddings, "embed_query", fora)
    r = search.buscar("caixa d'água hábitos")
    assert r["status"] == "ok" and r["motor"] == "fts" and r["trechos"]
    assert all(t["scores"]["cosseno"] is None and 0 <= t["score"] < 1 for t in r["trechos"])


def test_sync_aborta_sem_gravar_pedaco_sem_vetor_se_embed_cai(banco, monkeypatch):
    _nota(banco, "40 Biblioteca/A.md", BIB, "A")
    from agents.kurisu.rag_local import embeddings

    def fora(*_a, **_k): raise embeddings.EmbedIndisponivel("fora do ar")
    monkeypatch.setattr(embeddings, "embed", fora)
    r = indexer.sync(grupos=["notas"])
    assert r["status"] == "error" and _sql(banco, "SELECT count(*) FROM rag_chunks")[0][0] == 0
    assert _sql(banco, "SELECT status FROM rag_sync_runs")[0][0] == "error"


def test_querylog_grava_hash_e_nunca_o_texto(banco, monkeypatch):
    monkeypatch.setenv("RAG_QUERYLOG", "on")
    pergunta = "estou com muita ansiedade ultimamente"
    with querylog.consumidor("conselho"):
        querylog.registrar(fn="base", motor="hibrido", query=pergunta, status="ok", latency_ms=42, n_trechos=3, top_score=0.8,
                           filtros={"tema": "neuro"})
    querylog.drenar()                       # a thread de gravação pode ter pegado a linha antes: o resultado é o mesmo
    for _ in range(50):
        if _sql(banco, "SELECT count(*) FROM rag_query_log")[0][0] == 1:
            break
        time.sleep(0.1)
    linha = _sql(banco, "SELECT consumer, backend, query_hash, query_len, latency_ms, filters::text FROM rag_query_log")[0]
    assert linha[0] == "conselho" and linha[2] == querylog.hash_pergunta(pergunta) and linha[3] == len(pergunta)
    tudo = _sql(banco, "SELECT row_to_json(t)::text FROM rag_query_log t")[0][0]
    assert "ansiedade" not in tudo


def test_migracao_e_idempotente_e_confere_o_pgvector(banco):
    from scripts import migrate_local_rag as mig
    assert mig.main(["--apply"]) == 0 and mig.main(["--apply"]) == 0
    assert mig.parse_versao("0.8.1") >= mig.PGVECTOR_MINIMO and mig.parse_versao("0.7.4") < mig.PGVECTOR_MINIMO


# ─── portas externas, contrato dos consumidores, shadow, métricas ──────────────────────────────────────────

def test_porta_externa_so_ve_a_biblioteca_e_le_so_dentro_das_pastas(banco):
    from agents.kurisu.rag_local import external_tools as ext
    _indexar_exemplo(banco)
    _nota(banco, "Ideias/segredo.md", "Texto particular do diário que jamais deve sair pela porta externa do índice.", "Segredo")
    r = ext.rag_search("caixa d'água hábitos", top_k=10)
    assert r["status"] == "ok" and all(t["uri"].startswith("kurisu://40 Biblioteca") for t in r["trechos"])
    assert all(len(t["texto"]) <= config.MAX_CHARS_EXTERNO for t in r["trechos"])
    assert ext.rag_read_note("40 Biblioteca/Artigos/Caixa.md")["status"] == "ok"
    assert ext.rag_read_note("kurisu://40 Biblioteca/Artigos/Caixa.md#2")["status"] == "ok"
    assert ext.rag_read_note("Ideias/segredo.md")["status"] == "negado"                  # fora das pastas de conhecimento
    assert ext.rag_read_note("40 Biblioteca/../Ideias/segredo.md")["status"] == "negado"  # tentativa de sair da pasta
    assert ext.rag_read_note("40 Biblioteca/Nao existe.md")["status"] == "nao_encontrada"
    st = ext.rag_status()
    assert st["chunks"] > 0 and "texto" not in st


def test_corpus_operacional_so_com_autorizacao_explicita(banco, monkeypatch):
    from agents.kurisu.rag_local import external_tools as ext
    _indexar_exemplo(banco)
    monkeypatch.setenv("RAG_EXTERNAL_CORPORA", "biblioteca,operacional")
    assert any(t["uri"].startswith("kurisu://Ideias") for t in ext.rag_search("caixa d'água energia manhãs", top_k=10)["trechos"])


def test_facade_devolve_o_contrato_com_recencia_e_slot_da_wiki(banco):
    from agents.kurisu.rag_local import facade
    _indexar_exemplo(banco)
    r = facade.buscar("caixa d'água hábitos", "base")
    assert r["status"] == "ok" and r["trechos"]
    assert any(t["domain"] is None for t in r["trechos"])       # o slot garantido da wiki funciona (domain None)
    w = facade.buscar("caixa d'água hábitos", "wiki")
    assert all(t["domain"] is None for t in w["trechos"])


def test_ferramentas_publicas_do_kurisu_usam_o_indice_local(banco):
    import agents.kurisu.tools as tools
    _indexar_exemplo(banco)
    assert tools.buscar_na_base("algoritmo caixa d'água")["status"] == "ok"
    from agents.kurisu.notes import ai
    nid = _sql(banco, "SELECT id FROM kurisu_notes WHERE title = 'Caixa'")[0][0]
    assert str(nid) in ai._rag_ids("algoritmo caixa d'água hábitos")      # Perguntar à Kurisu acha a nota pelo note_id


def test_busca_grava_uma_linha_no_log_com_o_consumidor(banco, monkeypatch):
    from agents.kurisu.rag_local import facade
    _indexar_exemplo(banco)
    monkeypatch.setenv("RAG_QUERYLOG", "on")
    with querylog.consumidor("conselho"):
        assert facade.buscar("caixa d'água hábitos", "base")["status"] == "ok"
    querylog.drenar()
    for _ in range(50):
        linhas = _sql(banco, "SELECT motor, consumer FROM rag_query_log")
        if linhas:
            break
        time.sleep(0.1)
    assert linhas[0][0] in ("hibrido", "fts") and linhas[0][1] == "conselho"


def test_metricas_agregam_o_dia_e_avisam_desempenho(banco, monkeypatch):
    import datetime
    from agents.kurisu.rag_local import metrics
    for i in range(10):
        _sql(banco, "INSERT INTO rag_query_log (consumer, backend, motor, fn, query_hash, query_len, latency_ms, n_trechos, status, created_at) "
                    "VALUES ('hermes','local','fts','base',%s,10,%s,0,'ok', (NOW() AT TIME ZONE 'America/Sao_Paulo')::date - 1 + TIME '12:00')",
             (f"h{i}", 500))
    ontem = datetime.datetime.now(datetime.timezone.utc).astimezone().date() - datetime.timedelta(days=1)
    r = metrics.rotina_diaria()
    assert r["linhas"] == 1 and len(r["motivos"]) == 2          # p95 alto + 100% caiu para só texto
    assert _sql(banco, "SELECT n, p95_ms FROM rag_query_daily")[0] == (10, 500)
    assert _sql(banco, "SELECT count(*) FROM notifications WHERE kind = 'kurisu_rag_desempenho'")[0][0] == 1
    metrics.rotina_diaria()                                        # idempotente: o aviso do dia não duplica
    assert _sql(banco, "SELECT count(*) FROM notifications WHERE kind = 'kurisu_rag_desempenho'")[0][0] == 1


def test_desempenho_usa_os_resultados_locais_no_modo_shadow(banco, monkeypatch):
    from agents.kaguya.tz import today_sp
    from agents.kurisu.rag_local import metrics
    from notifications import store

    avisos = []
    monkeypatch.setattr(store, "record", lambda *args, **kwargs: avisos.append(args))
    dia = today_sp()
    _sql(banco, "INSERT INTO rag_query_log (consumer, backend, motor, fn, query_hash, query_len, latency_ms, n_trechos, status, shadow) "
                "VALUES ('hermes','shadow','vertex','base','h',10,10,1,'ok',%s::jsonb)",
         ('{"local_ms": 500, "motor_local": "fts", "local_status": "ok"}',))
    motivos = metrics.avisar_desempenho(dia)
    assert len(motivos) == 2  # latência local alta e busca apenas por texto
    assert len(avisos) == 1


def test_avaliacao_grava_recall_e_avisa_quando_baixo(banco, monkeypatch):
    from agents.kurisu.rag_local import metrics
    _indexar_exemplo(banco)
    perguntas = [{"pergunta": "algoritmo caixa d'água hábitos", "esperado": ["Caixa"]},
                 {"pergunta": "orçamento categorias gastar", "esperado": ["Orcamento"]},
                 {"pergunta": "assunto que não existe na base", "esperado": ["Nada.md"]}]
    r = metrics.executar_avaliacao(trigger="manual", perguntas=perguntas)
    assert r["n"] == 3 and r["recall"] == pytest.approx(2 / 3) and len(r["misses"]) == 1
    assert _sql(banco, "SELECT n_perguntas FROM rag_eval_runs")[0][0] == 3
    assert _sql(banco, "SELECT count(*) FROM notifications WHERE kind = 'kurisu_rag_qualidade'")[0][0] == 1   # 0,67 < 0,8
