"""Registro de cada busca do RAG (spec 085, FR-011): ``rag_query_log``, sem NUNCA guardar o texto da pergunta.

Só o hash (SHA-256 com sal local ``RAG_QUERY_SALT``) vai para o banco: dá para contar perguntas repetidas sem
manter conteúdo pessoal. A gravação é feita FORA do caminho da resposta: ``registrar`` só põe numa fila em memória
(``queue.Queue`` de até 1.000) e uma thread grava em lote a cada 5 s ou 50 linhas. Fila cheia ou banco fora do ar →
a linha é descartada e contada; a busca nunca atrasa nem falha por causa do log.

Quem chamou a busca (``consumer``) vem de um contexto: ``with consumidor("conselho"): ...``. Sem contexto vale
``RAG_DEFAULT_CONSUMER`` (o ``makima-mcp`` define ``hermes``) ou ``outro``.

Usage:
    from agents.kurisu.rag_local import querylog
    with querylog.consumidor("digest"):
        buscar_na_base("rotina de segunda")   # a busca se registra sozinha
"""

from __future__ import annotations

import contextlib
import atexit
import contextvars
import hashlib
import json
import logging
import os
import queue
import threading

from agents.kurisu.rag_local import config

logger = logging.getLogger("kurisu.rag_local.querylog")

# Quem pode aparecer no log (valor fora da lista vira "outro", para o painel não ganhar categorias soltas).
CONSUMIDORES = ("hermes", "conselho", "digest", "perguntar", "mcp_rag", "api_rag", "qmd", "raio_x", "outro")
_CONSUMER: contextvars.ContextVar[str | None] = contextvars.ContextVar("rag_consumer", default=None)
# Fila em memória (até 1.000): a busca só deposita a linha e segue; outra thread grava no banco.
_FILA: queue.Queue = queue.Queue(maxsize=1000)
# Grava em lote: a cada 50 linhas ou a cada 5 s, o que vier primeiro (poucas idas ao banco).
_LOTE = 50
_INTERVALO_S = 5.0
_thread: threading.Thread | None = None
_trava = threading.Lock()
descartadas = 0   # linhas perdidas (fila cheia ou banco fora do ar), para o diagnóstico


@contextlib.contextmanager
def consumidor(nome: str):
    """Marcar quem está chamando a busca dentro do bloco ``with``.

    Args:
        nome: Um de ``CONSUMIDORES`` (desconhecido vira ``outro``).
    """
    token = _CONSUMER.set(nome if nome in CONSUMIDORES else "outro")
    try:
        yield
    finally:
        _CONSUMER.reset(token)


def consumidor_atual() -> str:
    """Consumidor do contexto atual (ou o padrão do processo)."""
    atual = _CONSUMER.get() or os.environ.get("RAG_DEFAULT_CONSUMER", "outro")
    return atual if atual in CONSUMIDORES else "outro"


def hash_pergunta(pergunta: str) -> str:
    """Hash estável (com sal) de uma pergunta — a ÚNICA forma dela ir para o banco.

    Example:
        >>> hash_pergunta("Oi  Mundo") == hash_pergunta("oi mundo")
        True
        >>> len(hash_pergunta("x"))
        64
    """
    # Minúsculas e espaços normalizados: "Oi  Mundo" e "oi mundo" contam como a mesma pergunta; o sal impede reverter o hash.
    normal = " ".join((pergunta or "").lower().split())
    sal = os.environ.get("RAG_QUERY_SALT", "makima-rag")
    return hashlib.sha256(f"{sal}\x1f{normal}".encode("utf-8")).hexdigest()


def registrar(*, fn: str, motor: str | None, query: str, status: str, latency_ms: int | None = None,
              embed_ms: int | None = None, db_ms: int | None = None, n_trechos: int = 0, top_score: float | None = None,
              filtros: dict | None = None, shadow: dict | None = None, consumer: str | None = None) -> None:
    """Enfileirar uma linha de ``rag_query_log`` (nunca levanta exceção, nunca bloqueia).

    Args:
        fn: ``base`` | ``wiki`` | ``biblioteca``.
        motor: ``hibrido`` | ``fts`` (linhas antigas podem ter ``vertex``).
        query: Texto da pergunta — vira só hash e tamanho.
        status: ``ok`` | ``vazio`` | ``indisponivel`` | ``erro``.
        latency_ms/embed_ms/db_ms: Tempos (total, embedding, banco).
        n_trechos/top_score: Quantos trechos voltaram e o melhor score.
        filtros: Filtros usados (``tema``, ``tag``, ``domain``…), sem texto livre.
        shadow: Dados da comparação do modo shadow.
        consumer: Força o consumidor (senão, o do contexto).
    """
    global descartadas
    # Permite desligar o log em testes ou manutenção sem alterar os chamadores.
    if os.environ.get("RAG_QUERYLOG", "on").lower() == "off":
        return
    linha = {
        "consumer": consumer if consumer in CONSUMIDORES else consumidor_atual(), "backend": config.backend(),
        "motor": motor, "fn": fn, "query_hash": hash_pergunta(query), "query_len": len(query or ""),
        "filters": json.dumps(filtros) if filtros else None, "latency_ms": latency_ms, "embed_ms": embed_ms,
        "db_ms": db_ms, "n_trechos": n_trechos, "top_score": top_score, "status": status,
        "shadow": json.dumps(shadow) if shadow else None,
    }
    try:
        # put_nowait: com a fila cheia descarta (e conta) em vez de travar a resposta da busca.
        _FILA.put_nowait(linha)
        _garantir_thread()
    except queue.Full:
        descartadas += 1


_SQL = """INSERT INTO rag_query_log (consumer, backend, motor, fn, query_hash, query_len, filters, latency_ms, embed_ms,
          db_ms, n_trechos, top_score, status, shadow)
          VALUES (%(consumer)s, %(backend)s, %(motor)s, %(fn)s, %(query_hash)s, %(query_len)s, %(filters)s::jsonb,
          %(latency_ms)s, %(embed_ms)s, %(db_ms)s, %(n_trechos)s, %(top_score)s, %(status)s, %(shadow)s::jsonb)"""


def gravar_lote(linhas: list[dict]) -> bool:
    """Gravar um lote no banco. Devolve ``False`` (e conta as perdidas) se o banco não aceitou."""
    global descartadas
    if not linhas:
        return True
    try:
        from agents.db import get_conn  # noqa: PLC0415 — evita ciclo e custo de import no módulo
        with get_conn() as conn, conn.cursor() as cur:
            for linha in linhas:
                cur.execute(_SQL, linha)
        return True
    except Exception as exc:  # noqa: BLE001 — o log nunca pode derrubar a busca
        descartadas += len(linhas)
        logger.debug("rag_query_log: lote descartado (%s)", exc)
        return False


def drenar() -> int:
    """Gravar AGORA tudo o que está na fila (usado no desligamento e nos testes). Devolve quantas linhas saíram."""
    linhas: list[dict] = []
    while True:
        try:
            linhas.append(_FILA.get_nowait())
        except queue.Empty:
            break
    gravar_lote(linhas)
    return len(linhas)


def _laco() -> None:
    """Thread de gravação: acorda a cada ``_INTERVALO_S`` ou quando chegam ``_LOTE`` linhas."""
    # Espera até `_INTERVALO_S` pelo primeiro item e agrupa rajadas curtas (0,2 s) até completar `_LOTE`.
    while True:
        linhas: list[dict] = []
        try:
            linhas.append(_FILA.get(timeout=_INTERVALO_S))
            while len(linhas) < _LOTE:
                linhas.append(_FILA.get(timeout=0.2))
        except queue.Empty:
            pass
        gravar_lote(linhas)


def _garantir_thread() -> None:
    """Subir a thread de gravação na primeira linha registrada."""
    global _thread
    # Double-checked locking: evita adquirir `_trava` em toda busca depois que a thread já está ativa.
    if _thread is not None and _thread.is_alive():
        return
    with _trava:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_laco, name="rag-querylog", daemon=True)
            _thread.start()
            atexit.register(drenar)   # no desligamento limpo, grava o que ainda está na fila
