"""Apoio aos testes do RAG local (spec 085): embeddings falsos e determinísticos, sem o serviço ``makima-embed``.

O vetor falso é um "saco de palavras" em 768 dimensões (cada palavra acende algumas posições, depois normaliza):
textos com palavras em comum ficam parecidos, o que basta para testar ordenação, filtros e o contrato.
"""

from __future__ import annotations

import hashlib
import math
import re

from agents.kurisu.rag_local import config


def vetor_falso(texto: str) -> list[float]:
    """Vetor normalizado de 768 floats a partir das palavras do texto (determinístico).

    Example:
        >>> v = vetor_falso("caixa d'água")
        >>> len(v), round(sum(x * x for x in v), 6)
        (768, 1.0)
    """
    v = [0.0] * config.DIM
    for palavra in re.findall(r"[^\W_]+", texto.lower()):
        if len(palavra) < 3:
            continue
        h = hashlib.sha256(palavra.encode()).digest()
        for i in range(3):   # 3 posições por palavra
            v[int.from_bytes(h[i * 2:i * 2 + 2], "big") % config.DIM] += 1.0
    norma = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / norma for x in v]


def instalar(monkeypatch) -> None:
    """Trocar ``embeddings.embed``/``embed_query`` pelos falsos (e apontar ``EMBED_MODEL`` para um nome de teste)."""
    from agents.kurisu.rag_local import embeddings

    monkeypatch.setattr(embeddings, "embed", lambda textos, kind="passage": [vetor_falso(t) for t in textos])
    monkeypatch.setattr(embeddings, "embed_query", lambda pergunta: vetor_falso(pergunta))
