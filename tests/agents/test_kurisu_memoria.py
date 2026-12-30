"""Testes da memória unificada da Kurisu (spec 028), da recência e da leitura emocional da Violet.

Tudo roda sem banco, sem Google Cloud e sem internet: o cursor do PostgreSQL é trocado por dublê.
O foco é a lógica que monta os documentos da memória operacional e a recência da busca.

Como rodar:
    pytest tests/agents/test_kurisu_memoria.py -v
"""

from datetime import date, datetime
from unittest.mock import MagicMock, patch

import pytest

from agents.kurisu import emotion_analysis as EA
from agents.kurisu import recency
from agents.kurisu.memory import exporters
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
    # Os cossenos do e5 ficam quase todos entre 0,83 e 0,91: 0,008 de diferença já é relevância, não empate.
    perto = [
        {"fonte": "parecido_novo", "score": 0.861, "doc_date": "2026-05-01"},
        {"fonte": "certo_antigo", "score": 0.869, "doc_date": "2024-01-01"},
    ]
    assert [t["fonte"] for t in recency.aplicar_recencia(perto)] == ["certo_antigo", "parecido_novo"]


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


def test_exporters_do_diario_e_das_tarefas_existem():
    # O RAG local reaproveita estes dois exporters; se alguém renomear, o índice deixa de ver diário e tarefas.
    assert callable(exporters.export_diario) and callable(exporters.export_tarefas)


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
