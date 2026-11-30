"""Testes da memória unificada da Kurisu (spec 028), da recência e da leitura emocional da Violet.

Tudo roda sem banco, sem Google Cloud e sem internet: o cursor do PostgreSQL, o bucket do GCS e o
Vertex AI RAG são trocados por dublês. O foco é a lógica que decide o que entra, o que sai e a
trava anti-apagão do sync.

Como rodar:
    pytest tests/agents/test_kurisu_memoria.py -v
"""

from datetime import date, datetime
from unittest.mock import MagicMock, patch

import pytest

from agents.kurisu import emotion_analysis as EA
from agents.kurisu import recency
from agents.kurisu.memory import exporters, sync
from agents.kurisu.memory.render import PREFIXO_OPERACIONAL, MemoryDoc

HOJE = date(2026, 11, 30)


# ─── recência ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("valor, esperado", [
    ("2026-05-04", date(2026, 5, 4)),
    ("2026-05-04T13:00:00-03:00", date(2026, 5, 4)),     # timestamp: só os 10 primeiros caracteres
    (date(2026, 5, 4), date(2026, 5, 4)),
    (None, None), ("", None), ("lixo", None), (123, None),
])
def test_to_date(valor, esperado):
    assert recency.to_date(valor) == esperado


def test_score_de_decaimento_vale_1_hoje_e_meio_na_meia_vida():
    assert recency.score_decaimento(HOJE, HOJE) == 1.0
    assert round(recency.score_decaimento(date(2026, 6, 3), HOJE, meia_vida_dias=180), 2) == 0.5
    assert recency.score_decaimento(None, HOJE) == 0.0
    # Data futura conta como "hoje" (idade nunca é negativa).
    assert recency.score_decaimento(date(2027, 1, 1), HOJE) == 1.0


def test_recencia_desempata_so_quando_a_relevancia_e_igual():
    empate = [
        {"fonte": "antigo", "score": 0.30, "doc_date": "2026-01-01"},
        {"fonte": "novo", "score": 0.30, "doc_date": "2026-05-01"},
    ]
    assert [t["fonte"] for t in recency.aplicar_recencia(empate)] == ["novo", "antigo"]
    # Relevância claramente maior NÃO é ultrapassada por um trecho mais novo.
    desigual = [
        {"fonte": "relevante_antigo", "score": 0.50, "doc_date": "2020-01-01"},
        {"fonte": "fraco_novo", "score": 0.20, "doc_date": "2026-05-01"},
    ]
    assert [t["fonte"] for t in recency.aplicar_recencia(desigual)] == ["relevante_antigo", "fraco_novo"]


def test_recencia_nao_altera_a_lista_original():
    entrada = [{"score": 0.1, "doc_date": "2026-01-01"}, {"score": 0.9, "doc_date": "2026-01-01"}]
    copia = list(entrada)
    recency.aplicar_recencia(entrada)
    assert entrada == copia


def test_slot_da_wiki_troca_o_ultimo_quando_a_wiki_ficou_de_fora():
    trechos = [
        {"fonte": "d1", "domain": "diario"}, {"fonte": "d2", "domain": "diario"}, {"fonte": "w", "domain": None},
    ]
    assert [t["fonte"] for t in recency.garantir_slot_wiki(trechos, 2)] == ["d1", "w"]


def test_slot_da_wiki_nao_mexe_se_ela_ja_esta_no_corte_ou_nao_existe():
    com_wiki = [{"fonte": "w", "domain": None}, {"fonte": "d", "domain": "diario"}]
    assert [t["fonte"] for t in recency.garantir_slot_wiki(com_wiki, 2)] == ["w", "d"]
    sem_wiki = [{"fonte": "a", "domain": "diario"}, {"fonte": "b", "domain": "diario"}]
    assert [t["fonte"] for t in recency.garantir_slot_wiki(sem_wiki, 1)] == ["a"]
    assert recency.garantir_slot_wiki([], 3) == []


# ─── documento de memória ─────────────────────────────────────────────────────

def _doc(texto="oi", ref="bullet:123") -> MemoryDoc:
    return MemoryDoc(texto, "diario", date(2026, 5, 4), ref, "individual")


def test_hash_muda_quando_o_texto_muda_e_e_estavel():
    assert _doc("a").content_hash == _doc("a").content_hash
    assert _doc("a").content_hash != _doc("b").content_hash
    assert len(_doc().content_hash) == 16


def test_caminho_no_gcs_troca_caracteres_invalidos_do_source_ref():
    assert _doc().gcs_relpath() == "diario/2026-05-04__bullet-123.md"
    assert _doc().gcs_uri("meu-bucket") == f"gs://meu-bucket/{PREFIXO_OPERACIONAL}/diario/2026-05-04__bullet-123.md"


# ─── exporters ────────────────────────────────────────────────────────────────

def test_export_diario_gera_um_documento_por_bullet_com_data_no_texto():
    cur = MagicMock()
    cur.fetchall.return_value = [(1, "fui ao mercado", date(2026, 5, 4)), (2, "li um livro", date(2026, 5, 5))]
    docs = exporters.export_diario(cur, None)
    assert [d.source_ref for d in docs] == ["bullet:1", "bullet:2"]
    assert docs[0].texto == "Diário (2026-05-04): fui ao mercado" and docs[0].domain == "diario"
    # O filtro incremental é passado ao SQL (None = tudo).
    assert cur.execute.call_args.args[1] == {"since": None}


def test_export_diario_sem_dados_devolve_lista_vazia():
    cur = MagicMock()
    cur.fetchall.return_value = []
    assert exporters.export_diario(cur, datetime(2026, 1, 1)) == []


def test_registro_de_exporters_tem_diario_e_tarefas():
    assert {"diario", "tarefas"} <= set(sync.EXPORTERS)


# ─── sync_domain (GCS + Vertex simulados) ─────────────────────────────────────

def _bucket() -> MagicMock:
    b = MagicMock()
    b.name = "bkt"
    return b


def _exportador(docs):
    return lambda cur, since: docs


@pytest.fixture
def nuvem():
    """Trocar tudo o que fala com GCS/Vertex por dublês e devolver os que os testes inspecionam."""
    with patch.object(sync, "_files_por_uri") as arquivos, \
         patch.object(sync, "_ler_manifesto") as manifesto, \
         patch.object(sync, "_gravar_manifesto") as grava_manifesto, \
         patch.object(sync, "_gravar_watermark"), \
         patch.object(sync, "_import_em_lotes", side_effect=lambda corpus, uris: len(uris)) as importa, \
         patch.object(sync, "rag") as rag:
        arquivos.return_value = {}
        manifesto.return_value = {}
        yield MagicMock(arquivos=arquivos, manifesto=manifesto, grava_manifesto=grava_manifesto,
                        importa=importa, rag=rag)


def test_sync_dry_run_so_conta_e_nao_escreve_nada(nuvem):
    resumo = sync.sync_domain(MagicMock(), _bucket(), "corpus", "diario", _exportador([_doc()]), dry_run=True)
    assert resumo == {"domain": "diario", "origem": 1, "dry_run": True}
    nuvem.importa.assert_not_called()
    nuvem.grava_manifesto.assert_not_called()


def test_sync_importa_documento_novo(nuvem):
    resumo = sync.sync_domain(MagicMock(), _bucket(), "corpus", "diario", _exportador([_doc()]))
    assert resumo["importados"] == 1 and resumo["editados"] == 0 and resumo["removidos"] == 0


def test_sync_reimporta_documento_editado_apagando_a_versao_antiga(nuvem):
    doc = _doc("texto novo")
    uri = doc.gcs_uri("bkt")
    nuvem.arquivos.return_value = {uri: "ragfiles/1"}
    nuvem.manifesto.return_value = {uri: "hash-antigo"}
    resumo = sync.sync_domain(MagicMock(), _bucket(), "corpus", "diario", _exportador([doc]))
    assert resumo["editados"] == 1
    nuvem.rag.delete_file.assert_called_once_with(name="ragfiles/1")


def test_sync_nao_faz_nada_com_documento_inalterado(nuvem):
    doc = _doc()
    uri = doc.gcs_uri("bkt")
    nuvem.arquivos.return_value = {uri: "ragfiles/1"}
    nuvem.manifesto.return_value = {uri: doc.content_hash}
    resumo = sync.sync_domain(MagicMock(), _bucket(), "corpus", "diario", _exportador([doc]))
    assert resumo["importados"] == 0 and resumo["editados"] == 0
    nuvem.rag.delete_file.assert_not_called()


def test_sync_remove_o_que_sumiu_da_origem(nuvem):
    a, b = _doc("a", "bullet:1"), _doc("b", "bullet:2")
    sumiu = "gs://bkt/kurisu-memoria/diario/2026-01-01__bullet-9.md"
    # 3 arquivos no corpus, 1 sumiu da origem (33% < 50%): a trava anti-apagão NÃO dispara.
    nuvem.arquivos.return_value = {a.gcs_uri("bkt"): "r/1", b.gcs_uri("bkt"): "r/2", sumiu: "r/3"}
    nuvem.manifesto.return_value = {a.gcs_uri("bkt"): a.content_hash, b.gcs_uri("bkt"): b.content_hash}
    resumo = sync.sync_domain(MagicMock(), _bucket(), "corpus", "diario", _exportador([a, b]))
    assert resumo["removidos"] == 1 and resumo["trava_acionada"] is False
    nuvem.rag.delete_file.assert_called_once_with(name="r/3")


def test_sync_trava_quando_o_prune_apagaria_mais_da_metade(nuvem):
    # Origem vazia por defeito de leitura: apagaria 100% do corpus. A trava impede.
    nuvem.arquivos.return_value = {"gs://bkt/a": "r/1", "gs://bkt/b": "r/2"}
    resumo = sync.sync_domain(MagicMock(), _bucket(), "corpus", "diario", _exportador([]))
    assert resumo["trava_acionada"] is True and resumo["removidos"] == 0
    nuvem.rag.delete_file.assert_not_called()


def test_run_sync_isola_a_falha_de_um_dominio_e_pula_dominio_desconhecido():
    with patch.object(sync.store, "ensure_corpus_operacional", return_value="corpus"), \
         patch.object(sync.store, "gcs_bucket", return_value=_bucket()), \
         patch.object(sync.store, "pg_connect_readonly", return_value=MagicMock()), \
         patch.object(sync, "sync_domain", side_effect=[RuntimeError("banco fora"), {"domain": "tarefas", "origem": 0}]):
        resumos = sync.run_sync(["diario", "tarefas", "inexistente"])
    # O 1º domínio falhou mas o 2º rodou; o desconhecido foi pulado.
    assert resumos[0] == {"domain": "diario", "erro": "banco fora"}
    assert resumos[1]["domain"] == "tarefas"
    assert len(resumos) == 2


# ─── leitura emocional (partes puras) ─────────────────────────────────────────

def test_normalizar_distorcoes_aceita_so_rotulos_conhecidos_sem_repetir_e_limita_a_3():
    conhecidos = sorted(EA.DISTORTIONS)[:5]
    entrada = [conhecidos[0].upper(), conhecidos[0], "categoria-inventada", *conhecidos[1:]]
    saida = EA.normalizar_distorcoes(entrada)
    assert saida[0] == conhecidos[0] and len(saida) == 3 and len(set(saida)) == 3
    assert "categoria_inventada" not in saida
    assert EA.normalizar_distorcoes([]) == [] and EA.normalizar_distorcoes(None) == []


def test_normalizar_distorcoes_aceita_hifen_e_espaco_como_underline():
    rotulo = next(r for r in EA.DISTORTIONS if "_" in r)
    assert EA.normalizar_distorcoes([rotulo.replace("_", " "), rotulo.replace("_", "-")]) == [rotulo]


def test_janela_da_analise_padrao_e_de_30_dias_terminando_hoje():
    inicio, fim = EA._bounds(None, "2026-11-30")
    assert fim == date(2026, 11, 30) and (fim - inicio).days == 29
    assert EA._bounds("2026-11-01", "2026-11-15") == (date(2026, 11, 1), date(2026, 11, 15))
