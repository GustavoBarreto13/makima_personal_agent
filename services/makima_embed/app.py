"""Serviço interno de embeddings da Makima (``makima-embed``) — spec 085.

Recebe textos e devolve vetores de 768 dimensões, calculados na CPU da própria VPS (FastEmbed + ONNX), sem
nenhuma chamada externa. É interno: o container não publica porta em ``0.0.0.0``, só fala na ``dokploy-network``.

O modelo padrão é o ``intfloat/multilingual-e5-base``. Ele **não** está na lista nativa do FastEmbed, então é
registrado com ``TextEmbedding.add_custom_model``. Os prefixos que o e5 exige (``query: `` para perguntas e
``passage: `` para trechos) são aplicados AQUI, numa fonte única: quem chama só diz o ``kind``.

Rotas:
    POST /embed    {"texts": [...], "kind": "query" | "passage"} -> {"model", "dim", "vectors"}
    GET  /healthz  -> {"status": "ok", "model", "dim"}  (503 enquanto o modelo ainda carrega)

Usage:
    uvicorn services.makima_embed.app:app --host 0.0.0.0 --port 8095
"""

from __future__ import annotations

import logging
import os
import threading

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger("makima_embed")

# Quantos textos aceitar por chamada (protege a memória do container).
MAX_TEXTOS = int(os.environ.get("EMBED_MAX_TEXTS", "128"))
# Prefixos exigidos pelo e5 — sem eles a qualidade da busca cai bastante.
PREFIXOS = {"query": "query: ", "passage": "passage: "}


class EmbedPedido(BaseModel):
    """Corpo de ``POST /embed``.

    Attributes:
        texts: Textos a vetorizar.
        kind: ``"query"`` (pergunta do usuário) ou ``"passage"`` (trecho a indexar).
    """

    texts: list[str] = Field(min_length=1)
    kind: str = "passage"


def prefixar(texts: list[str], kind: str) -> list[str]:
    """Colocar o prefixo do e5 em cada texto.

    Args:
        texts: Textos puros.
        kind: ``"query"`` ou ``"passage"``.

    Returns:
        Os textos com o prefixo certo.

    Raises:
        ValueError: Quando ``kind`` não é um dos dois valores válidos.

    Example:
        >>> prefixar(["oi"], "query")
        ['query: oi']
        >>> prefixar(["oi"], "passage")
        ['passage: oi']
    """
    # Valida tipo antes de aplicar o prefixo obrigatório do e5
    if kind not in PREFIXOS:
        raise ValueError(f"kind inválido: {kind!r} (use 'query' ou 'passage')")
    prefixo = PREFIXOS[kind]
    return [prefixo + t for t in texts]


class Motor:
    """Dono do modelo carregado (carrega uma vez, em segundo plano, e é seguro entre threads).

    Attributes:
        nome: Nome do modelo (repositório no Hugging Face).
        dim: Dimensão do vetor.
        pronto: ``True`` quando o modelo terminou de carregar.
        erro: Mensagem do erro de carga, se houve.
    """

    def __init__(self) -> None:
        self.nome = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-base")
        self.dim = int(os.environ.get("EMBED_DIM", "768"))
        self.pronto = False
        self.erro: str | None = None
        self._modelo = None
        # Trava serializa chamadas ao ONNX Runtime para limitar pico de memória
        self._trava = threading.Lock()

    def carregar(self) -> None:
        """Baixar (na 1ª vez) e abrir o modelo. Chamado numa thread, para o ``/healthz`` já responder 503."""
        try:
            from fastembed import TextEmbedding  # noqa: PLC0415 — import pesado, só aqui
            from fastembed.common.model_description import ModelSource, PoolingType  # noqa: PLC0415

            nativos = {m["model"] for m in TextEmbedding.list_supported_models()}
            if self.nome not in nativos:
                # Modelo fora da lista nativa (caso do e5-base): registra com pooling por média + normalização.
                TextEmbedding.add_custom_model(
                    model=self.nome,
                    pooling=PoolingType.MEAN,
                    normalization=True,
                    sources=ModelSource(hf=os.environ.get("EMBED_MODEL_REPO", self.nome)),
                    dim=self.dim,
                    model_file=os.environ.get("EMBED_MODEL_FILE", "onnx/model.onnx"),
                )
            self._modelo = TextEmbedding(
                model_name=self.nome,
                cache_dir=os.environ.get("EMBED_CACHE_DIR", "/models"),
                threads=int(os.environ.get("EMBED_THREADS", "2")),
            )
            self.pronto = True
            logger.info("modelo %s pronto (dim=%s)", self.nome, self.dim)
        except Exception as exc:  # noqa: BLE001 — o healthz mostra o erro, o container não morre
            self.erro = f"{type(exc).__name__}: {exc}"
            logger.error("falha ao carregar o modelo: %s", self.erro)

    def vetorizar(self, textos: list[str]) -> list[list[float]]:
        """Calcular os vetores de textos já prefixados.

        Args:
            textos: Textos com o prefixo do e5.

        Returns:
            Um vetor (lista de floats) por texto, na mesma ordem.
        """
        with self._trava:   # o ONNX Runtime já usa todos os núcleos; uma chamada por vez evita estouro de RAM
            return [[float(x) for x in v] for v in self._modelo.embed(textos, batch_size=16)]


# Desabilita Swagger/OpenAPI pois o serviço é estritamente interno na rede Docker
motor = Motor()
app = FastAPI(title="makima-embed", docs_url=None, redoc_url=None, openapi_url=None)


@app.on_event("startup")
def _iniciar() -> None:
    """Começar a carregar o modelo sem travar a subida do servidor."""
    threading.Thread(target=motor.carregar, daemon=True).start()


@app.get("/healthz")
def healthz() -> dict:
    """Saúde do serviço (para o healthcheck do Docker e o monitor do Uptime Kuma).

    Returns:
        ``{"status": "ok", "model", "dim"}`` quando o modelo está pronto.

    Raises:
        HTTPException: 503 enquanto o modelo carrega ou se a carga falhou.
    """
    if not motor.pronto:
        raise HTTPException(status_code=503, detail=motor.erro or "carregando o modelo")
    return {"status": "ok", "model": motor.nome, "dim": motor.dim}


@app.post("/embed")
def embed(pedido: EmbedPedido) -> dict:
    """Vetorizar textos.

    Args:
        pedido: Os textos e o ``kind`` (``query``/``passage``).

    Returns:
        ``{"model", "dim", "vectors"}``.

    Raises:
        HTTPException: 400 para ``kind`` inválido ou textos demais; 503 se o modelo não está pronto.
    """
    # Rejeita requisições enquanto o modelo carrega ou se o lote exceder o limite de memória
    if not motor.pronto:
        raise HTTPException(status_code=503, detail=motor.erro or "carregando o modelo")
    if len(pedido.texts) > MAX_TEXTOS:
        raise HTTPException(status_code=400, detail=f"no máximo {MAX_TEXTOS} textos por chamada")
    try:
        textos = prefixar(pedido.texts, pedido.kind)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"model": motor.nome, "dim": motor.dim, "vectors": motor.vetorizar(textos)}
