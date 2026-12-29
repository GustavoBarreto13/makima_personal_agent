"""Busca híbrida do RAG local (spec 085): vetor (HNSW/cosseno) + texto (Full-Text Search) fundidos por RRF.

O que sai daqui tem EXATAMENTE o formato que ``buscar_na_base``/``buscar_na_wiki`` devolviam antes (no motor antigo) — é o
contrato de que dependem Hermes, Conselho da Violet, Digest da Kaguya e o "Perguntar à Kurisu" (plan.md §5.1):

- ``score``: cosseno do pedaço em [0,1] (o RRF só ORDENA; ``aplicar_recencia`` agrupa scores em faixas de 0,005 e
  um score RRF cru, ~0,016, deixaria todos na mesma faixa). Os brutos vão em ``scores``;
- piso de relevância: ``KURISU_RELEVANCE_THRESHOLD`` sobre o cosseno; nada acima dele → ``status="vazio"``;
- ``domain``: ``None`` no corpus ``biblioteca`` (a pasta vai em ``subdomain``) — é o que ``garantir_slot_wiki`` reconhece;
- ``fonte``: ``"<Título>.md"`` (uma por nota); no operacional com nota, ``AAAA-MM-DD__note-<id>.md`` (``rag_note_id``);
- ``uri``: ``kurisu://<caminho>#<pedaço>`` (uma por pedaço).

Se o ``makima-embed`` estiver fora do ar a busca cai para só texto (``motor="fts"``) com ``status="ok"`` e um aviso no log.
"""

from __future__ import annotations

import logging
import re
import time

from agents.db import get_conn
from agents.kurisu.rag_local import config, embeddings
from agents.kurisu.rag_local.embeddings import EmbedIndisponivel, vetor_para_sql

# Logger próprio do módulo: facilita filtrar só as mensagens da busca local nos logs.
logger = logging.getLogger("kurisu.rag_local.search")

# Colunas lidas de `rag_chunks` (sem o vetor, que é pesado e inútil para o consumidor).
_COLUNAS = ("id, corpus, domain, source_ref, chunk_idx, note_id, path, title, section, header, tema, tipo, autor, url, "
            "serie, ordem, cobertura, tags, doc_date, texto")


def tokens_da_pergunta(pergunta: str, maximo: int = 12) -> list[str]:
    """Palavras úteis da pergunta para o ramo de texto (sem pontuação, 3+ letras, sem repetir).

    Example:
        >>> tokens_da_pergunta("Como o algoritmo da caixa d'água ajuda nos hábitos?")
        ['como', 'algoritmo', 'caixa', 'água', 'ajuda', 'nos', 'hábitos']
    """
    vistos: list[str] = []
    # `[^\W_]+` = letras/números (com acento) sem sublinhado: separa palavras ignorando pontuação.
    for t in re.findall(r"[^\W_]+", (pergunta or "").lower()):
        if len(t) >= 3 and t not in vistos:
            vistos.append(t)
    # Limita para a consulta de texto não ficar enorme com perguntas longas.
    return vistos[:maximo]


def montar_fonte(r: dict) -> str:
    """Nome de fonte de um pedaço, no formato que os consumidores esperam (ver docstring do módulo).

    Example:
        >>> montar_fonte({"corpus": "biblioteca", "title": "Caixa d'água", "note_id": "n1", "doc_date": None, "source_ref": "note:n1"})
        "Caixa d'água.md"
        >>> import datetime
        >>> montar_fonte({"corpus": "operacional", "title": "x", "note_id": "n1", "doc_date": datetime.date(2026, 5, 4), "source_ref": "note:n1"})
        '2026-05-04__note-n1.md'
        >>> montar_fonte({"corpus": "operacional", "title": "x", "note_id": None, "doc_date": datetime.date(2026, 5, 4), "source_ref": "bullet:9"})
        '2026-05-04__bullet-9.md'
    """
    # Biblioteca: o nome da nota; "/" vira espaço para não parecer um caminho de pasta.
    if r["corpus"] == "biblioteca":
        return f"{(r.get('title') or r['source_ref']).replace('/', ' ')}.md"
    # Operacional: data + referência, que é o formato que a recência e as citações sabem ler.
    dia = r["doc_date"].isoformat() if r.get("doc_date") else "0000-00-00"
    ref = f"note-{r['note_id']}" if r.get("note_id") else re.sub(r"[^A-Za-z0-9._-]", "-", r["source_ref"])
    return f"{dia}__{ref}.md"


def montar_trecho(r: dict, cos: float | None, bm25: float | None, rrf: float, motor: str) -> dict:
    """Linha de ``rag_chunks`` → trecho no contrato de ``buscar_na_base`` (ver docstring do módulo)."""
    # Biblioteca não tem data nem `domain` próprio (ver docstring do módulo).
    biblioteca = r["corpus"] == "biblioteca"
    # O score vem do cosseno, travado em [0,1] contra ruído numérico.
    if cos is not None:
        score = max(0.0, min(1.0, float(cos)))
    else:   # só texto (sem vetor): normaliza o ts_rank para [0,1)
        b = float(bm25 or 0.0)
        score = b / (b + 1.0)
    return {
        # O cabeçalho vai junto do texto para o LLM saber de que nota/seção o trecho veio.
        "texto": f"{r['header']}\n{r['texto']}" if r.get("header") else r["texto"],
        "fonte": montar_fonte(r),
        "uri": f"kurisu://{r.get('path') or r['source_ref']}#{r['chunk_idx']}",
        "score": score,
        "domain": None if biblioteca else r["domain"],
        "subdomain": r["domain"],
        "doc_date": None if biblioteca or not r.get("doc_date") else r["doc_date"].isoformat(),
        "note_id": r.get("note_id"), "section": r.get("section"), "header": r.get("header"), "url": r.get("url"),
        "tema": r.get("tema"), "tags": list(r.get("tags") or []), "autor": r.get("autor"), "cobertura": r.get("cobertura"),
        "corpus": r["corpus"], "motor": motor,
        "scores": {"cosseno": None if cos is None else float(cos), "bm25": None if bm25 is None else float(bm25), "rrf": float(rrf)},
    }


def _filtros_sql(corpora, domain, tema, tag, tipo, modelo, alias: str = "") -> tuple[str, dict]:
    """Montar o ``WHERE`` comum aos dois ramos e seus parâmetros (``alias`` = prefixo da tabela, ex.: ``"c."``)."""
    a = alias
    # Sempre filtra pelo modelo de embedding (vetores de modelos diferentes não se comparam) e pelos corpora.
    partes = [f"{a}embed_model = %(modelo)s", f"{a}corpus = ANY(%(corpora)s)"]
    p: dict = {"modelo": modelo, "corpora": list(corpora)}
    # Filtros opcionais: só entram no WHERE quando informados. Os nomes das colunas são fixos
    # no código; os valores vão como parâmetros (seguro contra injeção de SQL).
    # `domain` aceita vários valores: a busca do Hub pede só os domínios de notas, nunca o diário.
    if isinstance(domain, tuple):
        partes.append(f"{a}domain = ANY(%(domains)s)")
        p["domains"], domain = list(domain), None
    for coluna, valor in (("domain", domain), ("tema", tema), ("tipo", tipo)):
        if valor:
            partes.append(f"{a}{coluna} = %({coluna})s")
            p[coluna] = valor
    # `tags` é um array: o valor precisa estar em algum elemento dele.
    if tag:
        partes.append(f"%(tag)s = ANY({a}tags)")
        p["tag"] = tag
    return " AND ".join(partes), p


def _consulta_hibrida(filtros_vec: str, filtros_fts: str, com_vetor: bool) -> str:
    """SQL da busca: ramo vetorial (opcional) + ramo de texto, fundidos por RRF.

    ``filtros_vec`` vale para ``rag_chunks`` sem alias; ``filtros_fts`` para ``rag_chunks c``.
    """
    # Ramo vetorial: ordena pela distância de cosseno (<=>), da menor (mais parecido) para a maior.
    # Sem vetor (serviço de embeddings fora), o ramo existe vazio para o resto da consulta não mudar.
    if com_vetor:
        ramo_vec = f"""vec AS (SELECT id, row_number() OVER (ORDER BY embedding <=> %(q)s::vector) AS r
                FROM rag_chunks WHERE {filtros_vec} ORDER BY embedding <=> %(q)s::vector LIMIT %(cand)s)"""
        # Similaridade (`1 - distância`) de TODO trecho do resultado, inclusive o que só casou pelas palavras. Sem ela, esse
        # trecho ganhava uma nota de outra escala (a do texto) e passava na frente de um trecho mais parecido.
        cos = "1 - (c.embedding <=> %(q)s::vector)"
    else:
        ramo_vec = "vec AS (SELECT NULL::bigint AS id, NULL::bigint AS r WHERE FALSE)"
        cos = "NULL::float8"
    # Prefixa as colunas com "c." para não haver ambiguidade nos JOINs.
    colunas = ", ".join("c." + col.strip() for col in _COLUNAS.split(","))
    return f"""
        WITH {ramo_vec},
        -- Pergunta vazia vira consulta nula (sem ramo de texto); senão une o dicionário português
        -- (radicais: "hábitos" acha "hábito") com o simples (termos exatos, nomes próprios).
        tsq AS (SELECT CASE WHEN %(tsq)s = '' THEN NULL
                            ELSE to_tsquery('portuguese', %(tsq)s) || to_tsquery('simple', %(tsq)s) END AS q),
        fts AS (SELECT c.id, ts_rank_cd(c.search_vec, tsq.q) AS bm,
                       row_number() OVER (ORDER BY ts_rank_cd(c.search_vec, tsq.q) DESC) AS r
                FROM rag_chunks c, tsq
                WHERE tsq.q IS NOT NULL AND c.search_vec @@ tsq.q AND {filtros_fts}
                ORDER BY bm DESC LIMIT %(cand)s)
        SELECT {colunas}, {cos} AS cos, v.id IS NOT NULL AS veio_do_vetor, f.bm,
               -- RRF: cada ramo contribui 1/(k+posição); quem aparece bem nos dois sobe. Ramo ausente soma 0.
               COALESCE(1.0 / (%(k)s + v.r), 0) + COALESCE(1.0 / (%(k)s + f.r), 0) AS rrf
        FROM rag_chunks c
        LEFT JOIN vec v ON v.id = c.id
        LEFT JOIN fts f ON f.id = c.id
        WHERE v.id IS NOT NULL OR f.id IS NOT NULL
        ORDER BY rrf DESC LIMIT %(lim)s"""


def buscar(query: str, *, corpora: tuple[str, ...] = config.CORPORA, domain: str | tuple[str, ...] | None = None, tema: str | None = None,
           tag: str | None = None, tipo: str | None = None, limite: int = 15, aplicar_piso: bool = True) -> dict:
    """Buscar trechos no índice local.

    Args:
        query: Pergunta em linguagem natural.
        corpora: Corpora consultados (``biblioteca`` e/ou ``operacional``).
        domain/tema/tag/tipo: Filtros opcionais (`domain` aceita uma tupla: qualquer um deles).
        limite: Quantos pedaços devolver (já fundidos por RRF).
        aplicar_piso: Aplica ``KURISU_RELEVANCE_THRESHOLD`` ao cosseno (o Raio-X desliga para inspecionar tudo).

    Returns:
        ``{"status": "ok"|"vazio"|"indisponivel", "trechos": [...], "mensagem": str|None, "motor": "hibrido"|"fts",
        "embed_ms": int, "db_ms": int}``. Os trechos seguem o contrato descrito no topo do módulo.
    """
    # Só compara com vetores gerados pelo MESMO modelo de embedding.
    modelo = config.EMBED_MODEL_ID
    embed_ms = 0
    vetor = None
    motor = "hibrido"
    t0 = time.monotonic()
    try:
        vetor = embeddings.embed_query(query)
    # Degradação graciosa: sem o serviço de embeddings, a busca continua só por texto.
    except EmbedIndisponivel as exc:
        motor = "fts"
        logger.warning("rag_local: busca só por texto (embeddings fora do ar): %s", exc)
    embed_ms = int((time.monotonic() - t0) * 1000)

    # Mesmos filtros em duas versões (sem alias para o ramo vetorial, com "c." para o de texto).
    filtros_vec, params = _filtros_sql(corpora, domain, tema, tag, tipo, modelo)
    filtros_fts, _ = _filtros_sql(corpora, domain, tema, tag, tipo, modelo, alias="c.")
    params.update({"q": vetor_para_sql(vetor) if vetor else None, "tsq": " | ".join(tokens_da_pergunta(query)),
                   "cand": config.CANDIDATOS_POR_RAMO, "k": config.RRF_K, "lim": limite})
    t1 = time.monotonic()
    try:
        with get_conn() as conn, conn.cursor() as cur:
            # Sem esta opção o índice HNSW, ao filtrar, pode devolver menos resultados que o pedido.
            if vetor:
                try:   # pgvector ≥ 0.8: filtros não "somem" resultados do HNSW
                    cur.execute("SAVEPOINT iter")
                    cur.execute("SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true), set_config('hnsw.ef_search', '100', true)")
                    cur.execute("RELEASE SAVEPOINT iter")
                except Exception:  # noqa: BLE001 — pgvector antigo: segue sem a opção
                    cur.execute("ROLLBACK TO SAVEPOINT iter")
            cur.execute(_consulta_hibrida(filtros_vec, filtros_fts, vetor is not None), params)
            # Transforma cada linha (tupla) em dicionário usando os nomes das colunas.
            nomes = [d[0] for d in cur.description]
            linhas = [dict(zip(nomes, r)) for r in cur.fetchall()]
    except Exception as exc:  # noqa: BLE001 — a busca nunca derruba o chamador
        logger.error("rag_local: erro na busca: %s", exc, exc_info=True)
        return {"status": "indisponivel", "trechos": [], "mensagem": "Falha temporária ao acessar a base de conhecimento.",
                "motor": motor, "embed_ms": embed_ms, "db_ms": int((time.monotonic() - t1) * 1000)}
    db_ms = int((time.monotonic() - t1) * 1000)

    piso = config.relevance_threshold()
    # O piso corta só o que veio pela semelhança. Quem casou apenas pelas palavras (um nome próprio, um título exato)
    # continua na lista, com o cosseno real dele: fica atrás dos mais parecidos, mas não some.
    if aplicar_piso and piso > 0:
        linhas = [l for l in linhas if not l["veio_do_vetor"] or l["cos"] >= piso]
    # Converte as linhas do banco no contrato de trecho que os consumidores esperam.
    trechos = [montar_trecho(l, l["cos"], l["bm"], l["rrf"], motor) for l in linhas]
    if not trechos:
        return {"status": "vazio", "trechos": [], "mensagem": "Nenhum trecho com relevância suficiente encontrado na base.",
                "motor": motor, "embed_ms": embed_ms, "db_ms": db_ms}
    return {"status": "ok", "trechos": trechos, "mensagem": None, "motor": motor, "embed_ms": embed_ms, "db_ms": db_ms}


def jaccard_top(a: list[dict], b: list[dict], n: int = 5) -> float:
    """Sobreposição (Jaccard) entre os ``n`` primeiros trechos de duas buscas, pela NOTA (``note_id`` ou ``fonte``).

    Args:
        a/b: Listas de trechos.
        n: Quantos olhar.

    Returns:
        Número em [0,1]; 1.0 quando as duas listas são vazias.

    Example:
        >>> jaccard_top([{"fonte": "A.md"}, {"fonte": "B.md"}], [{"fonte": "B.md"}, {"fonte": "C.md"}])
        0.3333333333333333
        >>> jaccard_top([], [])
        1.0
    """
    def chaves(ts: list[dict]) -> set[str]:
        """Identificadores (fonte, nota ou uri) dos ``n`` primeiros resultados, para comparar duas listas."""
        return {str(t.get("fonte") or t.get("note_id") or t.get("uri")).strip().lower() for t in ts[:n]}
    ca, cb = chaves(a), chaves(b)
    # Duas buscas vazias são "idênticas" (evita divisão por zero).
    if not ca and not cb:
        return 1.0
    # Jaccard = tamanho da interseção ÷ tamanho da união.
    return len(ca & cb) / len(ca | cb)
