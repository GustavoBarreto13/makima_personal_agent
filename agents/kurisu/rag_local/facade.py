"""Fachada que escolhe o motor do RAG por ``RAG_BACKEND`` (spec 085): ``vertex`` | ``shadow`` | ``local``.

``agents/kurisu/tools.py::buscar_na_base`` e ``buscar_na_wiki`` chamam as funções daqui, passando a função do
Vertex como ``via_vertex``. Assim o contrato de resposta (``{status, trechos, mensagem}``) e o resto do código
(Hermes, Conselho, Digest, Perguntar) não mudam — só o motor por trás.

- ``vertex``: responde pelo Vertex (comportamento antigo), e registra a busca em ``rag_query_log`` (linha de base).
- ``shadow``: responde pelo Vertex; logo depois, em segundo plano, roda a busca local e grava a sobreposição do top-5
  (Jaccard) e as latências na MESMA linha do log. Nunca atrasa nem derruba a resposta.
- ``local``: responde pelo índice local (sem nenhuma chamada à GCP).
"""

from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from agents.kurisu.rag_local import config, querylog, search
from agents.kurisu.recency import aplicar_recencia, garantir_slot_wiki

logger = logging.getLogger("kurisu.rag_local.facade")

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rag-shadow")
_pendentes = 0
_trava = threading.Lock()
#: Acima disto o shadow é pulado (não deixa fila crescer se o motor local estiver lento).
MAX_PENDENTES_SHADOW = 50


def _top_n() -> int:
    """Quantos trechos devolver no fim (``KURISU_TOP_N_NARROW``, padrão 5)."""
    return int(os.environ.get("KURISU_TOP_N_NARROW", "5"))


def _resultado_local(query: str, fn: str, top_n: int) -> tuple[dict, dict]:
    """Rodar a busca local e aplicar recência (+ slot da wiki na busca combinada).

    Returns:
        ``(resposta_no_contrato, bruto_da_busca)`` — o bruto traz ``motor`` e os tempos para o log.
    """
    corpora = ("biblioteca",) if fn == "wiki" else config.CORPORA
    bruto = search.buscar(query, corpora=corpora, limite=max(15, top_n * 3))
    if bruto["status"] != "ok":
        return {"status": bruto["status"], "trechos": [], "mensagem": bruto["mensagem"]}, bruto
    ordenados = aplicar_recencia(bruto["trechos"])
    trechos = garantir_slot_wiki(ordenados, top_n) if fn == "base" else ordenados[:top_n]
    return {"status": "ok", "trechos": trechos, "mensagem": None}, bruto


def _log(query: str, fn: str, resposta: dict, motor: str, ms: int, bruto: dict | None = None, shadow: dict | None = None) -> None:
    """Registrar a busca em ``rag_query_log`` (sem bloquear)."""
    trechos = resposta.get("trechos") or []
    querylog.registrar(
        fn=fn, motor=motor, query=query, status=resposta.get("status", "erro"), latency_ms=ms,
        embed_ms=(bruto or {}).get("embed_ms"), db_ms=(bruto or {}).get("db_ms"), n_trechos=len(trechos),
        top_score=max((t.get("score") or 0.0 for t in trechos), default=None), shadow=shadow,
    )


def _comparar(query: str, fn: str, top_n: int, resposta_vertex: dict, vertex_ms: int) -> None:
    """Tarefa em segundo plano do modo shadow: busca local + Jaccard + uma linha de log. Nunca levanta exceção."""
    global _pendentes
    sombra: dict = {"vertex_ms": vertex_ms}
    try:
        t0 = time.monotonic()
        local, bruto = _resultado_local(query, fn, top_n)
        sombra.update({
            "local_ms": int((time.monotonic() - t0) * 1000), "local_status": local["status"], "motor_local": bruto.get("motor"),
            "jaccard_top5": search.jaccard_top(resposta_vertex.get("trechos") or [], local.get("trechos") or []),
        })
    except Exception as exc:  # noqa: BLE001 — o shadow é só observação
        sombra["erro"] = f"{type(exc).__name__}: {exc}"[:200]
        logger.warning("rag_shadow falhou: %s", exc)
    finally:
        _log(query, fn, resposta_vertex, "vertex", vertex_ms, shadow=sombra)
        with _trava:
            _pendentes -= 1
        logger.info("rag_shadow fn=%s %s", fn, sombra)


def buscar(query: str, fn: str, via_vertex: Callable[[], dict], top_n: int | None = None) -> dict:
    """Responder uma busca pelo motor escolhido em ``RAG_BACKEND``.

    Args:
        query: Pergunta do usuário.
        fn: ``"base"`` (wiki + memória operacional) ou ``"wiki"`` (só a wiki/biblioteca).
        via_vertex: Função sem argumentos que roda a busca antiga no Vertex e devolve a resposta no contrato.
        top_n: Quantos trechos devolver (padrão ``KURISU_TOP_N_NARROW``).

    Returns:
        ``{status, trechos, mensagem}`` — igual ao que o Vertex devolvia.
    """
    global _pendentes
    modo = config.backend()
    n = top_n or _top_n()

    if modo == "local":
        t0 = time.monotonic()
        resposta, bruto = _resultado_local(query, fn, n)
        _log(query, fn, resposta, bruto.get("motor") or "hibrido", int((time.monotonic() - t0) * 1000), bruto)
        return resposta

    t0 = time.monotonic()
    resposta = via_vertex()
    ms = int((time.monotonic() - t0) * 1000)
    if modo == "shadow":
        with _trava:
            pular = _pendentes >= MAX_PENDENTES_SHADOW
            if not pular:
                _pendentes += 1
        if not pular:
            _pool.submit(_comparar, query, fn, n, resposta, ms)
            return resposta
    _log(query, fn, resposta, "vertex", ms)
    return resposta
