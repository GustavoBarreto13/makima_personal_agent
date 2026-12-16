"""Cliente HTTP do serviço interno ``makima-embed`` (spec 085).

O serviço roda o modelo na CPU da VPS e só é alcançável pela rede interna (``MAKIMA_EMBED_URL``). Aqui só
mandamos textos e recebemos vetores — o prefixo ``query:``/``passage:`` do e5 é aplicado DENTRO do serviço.

Usage:
    from agents.kurisu.rag_local import embeddings
    vetores = embeddings.embed(["trecho 1", "trecho 2"], kind="passage")
    vetor = embeddings.embed_query("minha pergunta")
"""

from __future__ import annotations

import logging

import requests

from agents.kurisu.rag_local import config

logger = logging.getLogger("kurisu.rag_local.embeddings")

#: Segundos de espera por chamada (o 1º lote do backfill pode demorar mais que uma pergunta).
TIMEOUT_PASSAGE = 120
TIMEOUT_QUERY = 10


class EmbedIndisponivel(RuntimeError):
    """O serviço de embeddings não respondeu (fora do ar, carregando o modelo ou erro)."""


def vetor_para_sql(vetor: list[float]) -> str:
    """Formatar um vetor como texto aceito pelo pgvector (``'[0.1,0.2]'``), para usar com ``%s::vector``.

    Args:
        vetor: Lista de floats.

    Returns:
        Texto no formato do pgvector.

    Example:
        >>> vetor_para_sql([0.5, -1.0])
        '[0.5,-1.0]'
    """
    # repr(float) mantém a precisão total do número (str poderia arredondar e mudar o vetor ao ser gravado).
    return "[" + ",".join(repr(float(x)) for x in vetor) + "]"


def embed(textos: list[str], kind: str = "passage") -> list[list[float]]:
    """Vetorizar textos (em lotes, para não estourar o limite do serviço).

    Args:
        textos: Textos puros (sem prefixo do e5).
        kind: ``"passage"`` (trecho a indexar) ou ``"query"`` (pergunta).

    Returns:
        Um vetor de ``config.DIM`` floats por texto, na mesma ordem.

    Raises:
        EmbedIndisponivel: Se o serviço não responde, responde erro ou devolve vetor de tamanho errado.
    """
    # Manda em lotes de config.LOTE_EMBED: um documento grande tem dezenas de pedaços e um POST único estouraria o serviço.
    saida: list[list[float]] = []
    for i in range(0, len(textos), config.LOTE_EMBED):
        lote = textos[i:i + config.LOTE_EMBED]
        try:
            r = requests.post(
                f"{config.embed_url()}/embed",
                json={"texts": lote, "kind": kind},
                # Pergunta tem timeout curto (o usuário está esperando); indexação aceita esperar o modelo na CPU.
                timeout=TIMEOUT_QUERY if kind == "query" else TIMEOUT_PASSAGE,
            )
            r.raise_for_status()
            vetores = r.json()["vectors"]
        # Rede, status de erro, JSON quebrado ou campo ausente: tudo vira a mesma exceção, para o chamador tratar num lugar só.
        except (requests.RequestException, KeyError, ValueError) as exc:
            raise EmbedIndisponivel(f"makima-embed indisponível: {exc}") from exc
        # Conferência de sanidade: vetor com dimensão errada corromperia o índice (o pgvector exige tamanho fixo).
        if len(vetores) != len(lote) or any(len(v) != config.DIM for v in vetores):
            raise EmbedIndisponivel(f"makima-embed devolveu vetores inesperados (esperava {config.DIM} dimensões)")
        saida.extend(vetores)
    return saida


def embed_query(pergunta: str) -> list[float]:
    """Vetorizar UMA pergunta do usuário.

    Args:
        pergunta: Texto da pergunta.

    Returns:
        O vetor da pergunta.

    Raises:
        EmbedIndisponivel: Se o serviço não responde.
    """
    return embed([pergunta], kind="query")[0]


def saude() -> dict:
    """Perguntar ao serviço se está de pé (usado no ``/api/rag/healthz``).

    Returns:
        ``{"ok": bool, "model": str | None, "erro": str | None}`` — nunca levanta exceção.
    """
    try:
        # Timeout de 3s: o monitor não pode ficar pendurado esperando um serviço travado.
        r = requests.get(f"{config.embed_url()}/healthz", timeout=3)
        r.raise_for_status()
        return {"ok": True, "model": r.json().get("model"), "erro": None}
    except Exception as exc:  # noqa: BLE001 — é só um diagnóstico
        return {"ok": False, "model": None, "erro": f"{type(exc).__name__}: {exc}"[:200]}
