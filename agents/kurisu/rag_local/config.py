"""Configuração do RAG local (spec 085): variáveis de ambiente e constantes, num lugar só.

Tudo aqui é leitura de ambiente (sem rede nem banco), então é seguro importar de qualquer lugar.

Usage:
    >>> backend()
    'local'
"""

from __future__ import annotations

import os

#: Dimensão dos vetores (multilingual-e5-base). Mudar exige recriar a coluna ``embedding``.
DIM = 768
#: Modelo ativo (gravado em ``rag_chunks.embed_model``; diferente do configurado → reindexa).
EMBED_MODEL_ID = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-base")
#: Palavras por pedaço (o e5 lê no máximo 512 tokens; ~350 palavras em português cabem).
MAX_PALAVRAS = 350
#: RRF: constante k e candidatos por ramo (vetor / texto).
RRF_K = 60
CANDIDATOS_POR_RAMO = 40
#: Tamanho do lote enviado ao makima-embed. O serviço atende um pedido por vez: com 64 trechos, a indexação segurava a
#: fila por mais que os 10 s que uma pergunta espera, e a busca caía para só palavras (``motor: fts``).
LOTE_EMBED = 8
#: Limite de remoções por domínio num único ciclo (trava anti-catástrofe).
PRUNE_LIMITE = 0.5
#: Corte do texto de cada trecho devolvido pelas portas externas.
MAX_CHARS_EXTERNO = 1500

CORPORA = ("biblioteca", "operacional")


def backend() -> str:
    """Nome do motor ativo, gravado nos logs e nas avaliações (sempre ``local``: o Vertex foi removido).

    Example:
        >>> backend()
        'local'
    """
    # Mantido como função (e não constante) porque o log e a avaliação já a chamam e a coluna `backend` existe no banco.
    return "local"


def embed_url() -> str:
    """Endereço do serviço de embeddings (``MAKIMA_EMBED_URL``)."""
    return os.environ.get("MAKIMA_EMBED_URL", "http://makima-embed:8095").rstrip("/")


def relevance_threshold() -> float:
    """Piso de relevância (cosseno) abaixo do qual um pedaço não conta (``KURISU_RELEVANCE_THRESHOLD``).

    Example:
        >>> import os; os.environ.pop("KURISU_RELEVANCE_THRESHOLD", None); relevance_threshold()
        0.0
    """
    try:
        return float(os.environ.get("KURISU_RELEVANCE_THRESHOLD", "0.0"))
    except ValueError:
        return 0.0


def external_corpora() -> tuple[str, ...]:
    """Corpora que as portas externas (``/mcp/rag/`` e ``/api/rag/search``) enxergam. Padrão: só ``biblioteca``.

    Example:
        >>> import os; os.environ.pop("RAG_EXTERNAL_CORPORA", None); external_corpora()
        ('biblioteca',)
    """
    bruto = os.environ.get("RAG_EXTERNAL_CORPORA", "biblioteca")
    valores = tuple(c for c in (p.strip().lower() for p in bruto.split(",")) if c in CORPORA)
    return valores or ("biblioteca",)
