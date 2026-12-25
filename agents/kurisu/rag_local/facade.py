"""Fachada do RAG da Kurisu (spec 085): responde toda busca pelo índice local no PostgreSQL.

``agents/kurisu/tools.py::buscar_na_base`` e ``buscar_na_wiki`` chamam ``buscar`` daqui. O contrato de resposta
(``{status, trechos, mensagem}``) é o mesmo de sempre, então o resto do código (Hermes, Conselho, Digest,
Perguntar) não precisa saber de onde vem a busca. Nada aqui chama a nuvem.
"""

from __future__ import annotations

import logging
import os
import re
import time

from agents.kurisu.rag_local import config, querylog, search
from agents.kurisu.recency import aplicar_recencia, garantir_slot_wiki

logger = logging.getLogger("kurisu.rag_local.facade")


def _top_n() -> int:
    """Quantos trechos devolver no fim (``KURISU_TOP_N_NARROW``, padrão 5)."""
    return int(os.environ.get("KURISU_TOP_N_NARROW", "5"))


#: Quanto a documentação da própria Makima perde de ``score`` quando a pergunta não é sobre a Makima.
DESCONTO_DOCUMENTACAO = 0.05
PASTA_DOCUMENTACAO = "kurisu://70 Documentação/"
_SOBRE_A_MAKIMA = re.compile(r"\b(makima|nami|kaguya|kurisu|frieren|akane|marin|mai|komi|violet|maomao|yato|lucy|futaba|hermes|caderno|app|"
                             r"aplicativo|tela|atalho|manual|documenta\w+)\b", re.IGNORECASE)


def rebaixar_documentacao(query: str, trechos: list[dict]) -> list[dict]:
    """Deixar as aulas e notas na frente do manual da Makima quando a pergunta é sobre outro assunto

    O manual fala de dinheiro, livros e filmes com as mesmas palavras das notas e ganhava delas por pouco. O trecho
    continua na lista: se só ele responde, ainda aparece.

    Args:
        query: Pergunta do usuário.
        trechos: Trechos no contrato de ``search.montar_trecho`` (usa ``score`` e ``uri``).

    Returns:
        Os trechos em ordem de ``score`` já com o desconto; a mesma lista se a pergunta cita a Makima.

    Example:
        >>> t = [{"uri": "kurisu://70 Documentação/Nami.md#0", "score": 0.84}, {"uri": "kurisu://40 Biblioteca/Aula.md#0", "score": 0.82}]
        >>> [x["uri"][9:11] for x in rebaixar_documentacao("como sair das dívidas", t)]
        ['40', '70']
        >>> [x["uri"][9:11] for x in rebaixar_documentacao("como uso a Nami", t)]
        ['70', '40']
    """
    if _SOBRE_A_MAKIMA.search(query):
        return trechos
    ajustados = [{**t, "score": (t.get("score") or 0.0) - DESCONTO_DOCUMENTACAO}
                 if (t.get("uri") or "").startswith(PASTA_DOCUMENTACAO) else t for t in trechos]
    return sorted(ajustados, key=lambda t: t.get("score") or 0.0, reverse=True)


def _resultado_local(query: str, fn: str, top_n: int) -> tuple[dict, dict]:
    """Rodar a busca local e aplicar recência (+ slot da wiki na busca combinada).

    Returns:
        ``(resposta_no_contrato, bruto_da_busca)`` — o bruto traz ``motor`` e os tempos para o log.
    """
    # `wiki` só olha a biblioteca; `base` mistura biblioteca + memória operacional (diário, tarefas…).
    corpora = ("biblioteca",) if fn == "wiki" else config.CORPORA
    # Busca larga (mín. 15) e corta depois: a recência reordena, então precisa de candidatos além do top_n final.
    bruto = search.buscar(query, corpora=corpora, limite=max(15, top_n * 3))
    if bruto["status"] != "ok":
        return {"status": bruto["status"], "trechos": [], "mensagem": bruto["mensagem"]}, bruto
    ordenados = aplicar_recencia(rebaixar_documentacao(query, bruto["trechos"]))
    # Na busca combinada reserva um lugar para a wiki: a memória operacional é sempre recente e expulsaria a wiki do corte.
    trechos = garantir_slot_wiki(ordenados, top_n) if fn == "base" else ordenados[:top_n]
    return {"status": "ok", "trechos": trechos, "mensagem": None}, bruto


def _log(query: str, fn: str, resposta: dict, motor: str, ms: int, bruto: dict | None = None) -> None:
    """Registrar a busca em ``rag_query_log`` (sem bloquear)."""
    # `or []` porque respostas de erro podem vir sem a chave de trechos.
    trechos = resposta.get("trechos") or []
    querylog.registrar(
        fn=fn, motor=motor, query=query, status=resposta.get("status", "erro"), latency_ms=ms,
        embed_ms=(bruto or {}).get("embed_ms"), db_ms=(bruto or {}).get("db_ms"), n_trechos=len(trechos),
        top_score=max((t.get("score") or 0.0 for t in trechos), default=None),
    )


def buscar(query: str, fn: str, top_n: int | None = None) -> dict:
    """Responder uma busca pelo índice local.

    Args:
        query: Pergunta do usuário.
        fn: ``"base"`` (wiki + memória operacional) ou ``"wiki"`` (só a wiki/biblioteca).
        top_n: Quantos trechos devolver (padrão ``KURISU_TOP_N_NARROW``).

    Returns:
        ``{status, trechos, mensagem}``.
    """
    n = top_n or _top_n()
    # Cronometra a busca inteira para gravar a latência no log.
    t0 = time.monotonic()
    resposta, bruto = _resultado_local(query, fn, n)
    _log(query, fn, resposta, bruto.get("motor") or "hibrido", int((time.monotonic() - t0) * 1000), bruto)
    return resposta
