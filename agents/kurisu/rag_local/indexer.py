"""Indexador incremental do RAG local (spec 085): ``kurisu_notes`` + tabelas dos agentes → ``rag_chunks``.

100% Postgres → Postgres (nada de GCS nem GitHub Action). Só reprocessa o que mudou:
- compara o ``content_hash`` (e o ``embed_model``) de cada documento com o que já está no índice;
- vetoriza só os documentos novos/alterados (pelo serviço ``makima-embed``);
- remove do índice o que sumiu da origem, com a **trava anti-catástrofe**: se um domínio perderia mais de 50% dos
  documentos de uma vez, a remoção daquele domínio é ignorada e vira aviso (provável bug, não faxina).

Um ciclo por vez: ``pg_try_advisory_lock`` impede que o job agendado e o botão "Sincronizar agora" se atropelem.
Cada exportador roda isolado (savepoint): se um falhar, o ciclo termina como ``partial`` e NADA daquele grupo é apagado.

Usage:
    from agents.kurisu.rag_local import indexer
    resumo = indexer.sync(trigger="cli")                 # ciclo normal
    resumo = indexer.sync(trigger="cli", dry_run=True)   # só conta, não grava nem vetoriza
    resumo = indexer.sync(trigger="manual", full=True)   # reindexa tudo
"""

from __future__ import annotations

import json
import logging
import time
from collections import defaultdict

from agents.db import get_conn
from agents.kurisu.rag_local import config, embeddings, exporters
from agents.kurisu.rag_local.embeddings import EmbedIndisponivel, vetor_para_sql

logger = logging.getLogger("kurisu.rag_local.indexer")

#: Chave do lock consultivo (um ciclo de cada vez).
LOCK_KEY = 85085
#: Quantos documentos gravar entre commits (um commit por lote limita o desperdício se algo falhar no meio).
DOCS_POR_COMMIT = 25
#: Só aplica a trava de 50% em domínios com pelo menos este tamanho (domínio minúsculo oscila naturalmente).
TRAVA_MIN_DOCS = 4

_INSERT = """
INSERT INTO rag_chunks
    (corpus, domain, space, source_ref, chunk_idx, note_id, path, title, section, header,
     tema, tipo, autor, url, serie, ordem, cobertura, tags, doc_date, content_hash, embed_model,
     texto, search_vec, embedding)
VALUES
    (%(corpus)s, %(domain)s, %(space)s, %(source_ref)s, %(chunk_idx)s, %(note_id)s, %(path)s, %(title)s, %(section)s, %(header)s,
     %(tema)s, %(tipo)s, %(autor)s, %(url)s, %(serie)s, %(ordem)s, %(cobertura)s, %(tags)s, %(doc_date)s, %(content_hash)s, %(embed_model)s,
     %(texto)s,
     setweight(to_tsvector('simple', coalesce(%(header)s, '') || ' ' || %(tags_txt)s || ' ' || coalesce(%(autor)s, '')), 'A')
       || setweight(to_tsvector('portuguese', %(texto)s), 'B'),
     %(embedding)s::vector)
"""


def decidir_remocoes(existentes: dict[str, str], vivos: set[str], dominios_ok: set[str],
                     sem_trava: frozenset[str] = frozenset()) -> tuple[list[str], list[str]]:
    """Decidir o que apagar do índice, com a trava anti-catástrofe (função PURA).

    Args:
        existentes: ``{source_ref: domain}`` do que está em ``rag_chunks``.
        vivos: ``source_ref`` que ainda existem na origem.
        dominios_ok: Domínios cujo exportador rodou com sucesso (os outros nunca perdem nada).
        sem_trava: Domínios em que a retirada em massa é uma escolha do usuário e sempre vale.

    Returns:
        ``(refs_a_remover, avisos)``. Um domínio que perderia > 50% (com pelo menos ``TRAVA_MIN_DOCS`` documentos)
        não tem nada removido e gera um aviso.

    Example:
        >>> ex = {f"note:{i}": "caderno" for i in range(10)}
        >>> decidir_remocoes(ex, {f"note:{i}" for i in range(8)}, {"caderno"})[0]
        ['note:8', 'note:9']
        >>> remover, avisos = decidir_remocoes(ex, {"note:0"}, {"caderno"})
        >>> remover, len(avisos)
        ([], 1)
        >>> decidir_remocoes(ex, set(), set())[0]   # exportador falhou: não apaga nada
        []
    """
    por_dominio: dict[str, list[str]] = defaultdict(list)
    totais: dict[str, int] = defaultdict(int)
    for ref, dom in existentes.items():
        totais[dom] += 1
        # Só marca para remoção se o exportador daquele domínio concluiu com sucesso
        if dom in dominios_ok and ref not in vivos:
            por_dominio[dom].append(ref)
    remover: list[str] = []
    avisos: list[str] = []
    for dom, refs in por_dominio.items():
        # Trava anti-catástrofe: evita apagar em massa quando um bug faz o exportador devolver vazio
        if dom not in sem_trava and totais[dom] >= TRAVA_MIN_DOCS and len(refs) / totais[dom] > config.PRUNE_LIMITE:
            avisos.append(f"TRAVA: remover {len(refs)}/{totais[dom]} de '{dom}' (> {int(config.PRUNE_LIMITE * 100)}%) — ignorado")
            continue
        remover.extend(sorted(refs))
    return sorted(remover), avisos


def decidir_mudancas(docs: list, existentes: dict[str, tuple[str, str]], modelo: str, full: bool) -> tuple[list, list]:
    """Separar documentos novos e alterados dos que ficam como estão (função PURA).

    Args:
        docs: ``Documento`` lidos da origem.
        existentes: ``{source_ref: (content_hash, embed_model)}`` do índice.
        modelo: Modelo de embeddings ativo.
        full: ``True`` = tudo é "alterado" (reindexa).

    Returns:
        ``(novos, alterados)``.
    """
    novos, alterados = [], []
    for d in docs:
        atual = existentes.get(d.source_ref)
        if atual is None:
            novos.append(d)
        # Reindexa também quando o modelo de embeddings mudou, mesmo com conteúdo idêntico
        elif full or atual[0] != d.content_hash or atual[1] != modelo:
            alterados.append(d)
    return novos, alterados


def _params(doc, pedaco, vetor: list[float], modelo: str) -> dict:
    """Montar os parâmetros do INSERT de um pedaço."""
    meta = doc.meta or {}
    tags = list(doc.tags or [])
    return {
        "corpus": doc.corpus, "domain": doc.domain, "space": doc.space, "source_ref": doc.source_ref,
        "chunk_idx": pedaco.idx, "note_id": doc.note_id, "path": doc.path, "title": doc.title,
        "section": pedaco.section or None, "header": pedaco.header or doc.title,
        "tema": meta.get("tema"), "tipo": meta.get("tipo"), "autor": meta.get("autor"), "url": meta.get("url"),
        "serie": meta.get("serie"), "ordem": meta.get("ordem"), "cobertura": meta.get("cobertura"),
        "tags": tags, "tags_txt": " ".join(tags), "doc_date": doc.doc_date, "content_hash": doc.content_hash,
        "embed_model": modelo, "texto": pedaco.texto, "embedding": vetor_para_sql(vetor),
    }


def _gravar_documento(cur, doc, vetores: list[list[float]], modelo: str) -> None:
    """Trocar os pedaços antigos de um documento pelos novos (apaga + insere, na mesma transação)."""
    cur.execute("DELETE FROM rag_chunks WHERE source_ref = %s", (doc.source_ref,))
    for pedaco, vetor in zip(doc.pedacos, vetores):
        cur.execute(_INSERT, _params(doc, pedaco, vetor, modelo))


def _ler_existentes(cur) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    """``({ref: (hash, modelo)}, {ref: domínio})`` do que já está indexado."""
    cur.execute("SELECT source_ref, domain, MIN(content_hash), MIN(embed_model) FROM rag_chunks GROUP BY source_ref, domain")
    hashes: dict[str, tuple[str, str]] = {}
    dominios: dict[str, str] = {}
    for ref, dom, h, m in cur.fetchall():
        hashes[ref] = (h, m)
        dominios[ref] = dom
    return hashes, dominios


def sync(trigger: str = "scheduler", full: bool = False, dry_run: bool = False, grupos: list[str] | None = None) -> dict:
    """Rodar um ciclo do indexador.

    Args:
        trigger: Quem disparou (``scheduler`` | ``manual`` | ``cli``) — vai para ``rag_sync_runs``.
        full: Reindexa tudo, mesmo o que não mudou.
        dry_run: Só lê e conta; não vetoriza nem grava nada.
        grupos: Limita a certos grupos de ``exporters.GRUPOS`` (``None`` = todos).

    Returns:
        Resumo: ``status`` (``ok``/``partial``/``error``/``ocupado``), contagens, ``avisos`` e ``duracao_ms``.
    """
    inicio = time.monotonic()
    modelo = config.EMBED_MODEL_ID
    selecionados = {g: v for g, v in exporters.GRUPOS.items() if grupos is None or g in grupos}
    resumo: dict = {"status": "ok", "docs_scanned": 0, "docs_inserted": 0, "docs_updated": 0, "docs_deleted": 0,
                    "chunks_total": 0, "avisos": [], "dry_run": dry_run}

    with get_conn() as conn:
        with conn.cursor() as cur:
            # Advisory lock não-bloqueante: evita dois ciclos simultâneos (ex.: cron + botão manual)
            cur.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,))
            if not cur.fetchone()[0]:
                return {**resumo, "status": "ocupado", "avisos": ["outro ciclo já está rodando"]}
            run_id = None
            try:
                if not dry_run:
                    # Registra o início do ciclo imediatamente para visibilidade no painel
                    cur.execute("INSERT INTO rag_sync_runs (trigger_source) VALUES (%s) RETURNING id", (trigger,))
                    run_id = cur.fetchone()[0]
                    conn.commit()
                _executar(conn, cur, resumo, selecionados, modelo, full, dry_run)
            except EmbedIndisponivel as exc:
                resumo["status"] = "error"
                resumo["avisos"].append(str(exc))
            except Exception as exc:  # noqa: BLE001 — registra no histórico e deixa o chamador decidir
                conn.rollback()
                resumo["status"] = "error"
                resumo["avisos"].append(f"{type(exc).__name__}: {exc}")
                logger.exception("rag_local.sync falhou")
            finally:
                # Limpa eventual transação abortada antes de gravar o desfecho e soltar o lock
                conn.rollback()
                resumo["duracao_ms"] = int((time.monotonic() - inicio) * 1000)
                if run_id is not None:
                    cur.execute(
                        """UPDATE rag_sync_runs SET finished_at = NOW(), status = %s, docs_scanned = %s, docs_inserted = %s,
                           docs_updated = %s, docs_deleted = %s, chunks_total = (SELECT COUNT(*) FROM rag_chunks),
                           duration_ms = %s, details = %s::jsonb, error_message = %s WHERE id = %s""",
                        (resumo["status"], resumo["docs_scanned"], resumo["docs_inserted"], resumo["docs_updated"],
                         resumo["docs_deleted"], resumo["duracao_ms"], json.dumps({"avisos": resumo["avisos"][:200]}),
                         "; ".join(resumo["avisos"])[:500] if resumo["status"] == "error" else None, run_id),
                    )
                    conn.commit()
                # Sempre libera o advisory lock ao encerrar o ciclo
                cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
                conn.commit()
    return resumo


def _executar(conn, cur, resumo: dict, selecionados: dict, modelo: str, full: bool, dry_run: bool) -> None:
    """Corpo do ciclo: ler as origens, decidir mudanças, vetorizar e gravar."""
    docs: list = []
    dominios_ok: set[str] = set()
    for grupo, (dominios, funcao) in selecionados.items():
        # Savepoint isola falhas SQL de um exportador para não abortar os demais na mesma conexão
        cur.execute("SAVEPOINT exportador")
        try:
            lidos = funcao(cur)
            cur.execute("RELEASE SAVEPOINT exportador")
        except Exception as exc:  # noqa: BLE001 — um exportador quebrado não derruba os outros
            cur.execute("ROLLBACK TO SAVEPOINT exportador")
            resumo["status"] = "partial"
            resumo["avisos"].append(f"exportador '{grupo}' falhou: {type(exc).__name__}: {exc}")
            continue
        dominios_ok.update(dominios)
        docs.extend(lidos)
        for d in lidos:
            resumo["avisos"].extend(d.avisos)
    resumo["docs_scanned"] = len(docs)

    # Calcula diff incremental (novos, alterados e remoções protegidas pela trava)
    existentes, dominios_existentes = _ler_existentes(cur)
    novos, alterados = decidir_mudancas(docs, existentes, modelo, full)
    remover, avisos_trava = decidir_remocoes(dominios_existentes, {d.source_ref for d in docs}, dominios_ok,
                                             exporters.DOMINIOS_SEM_TRAVA)
    resumo["avisos"].extend(avisos_trava)
    resumo["docs_inserted"], resumo["docs_updated"], resumo["docs_deleted"] = len(novos), len(alterados), len(remover)
    resumo["chunks_total"] = sum(len(d.pedacos) for d in novos + alterados)
    if dry_run:
        return

    # Vetoriza e grava em lotes com commit periódico para preservar progresso em caso de queda
    feitos = 0
    for doc in novos + alterados:
        vetores = embeddings.embed([p.para_embedding for p in doc.pedacos], kind="passage")
        _gravar_documento(cur, doc, vetores, modelo)
        feitos += 1
        if feitos % DOCS_POR_COMMIT == 0:
            conn.commit()
    if remover:
        cur.execute("DELETE FROM rag_chunks WHERE source_ref = ANY(%s)", (remover,))
    conn.commit()
    if avisos_trava and resumo["status"] == "ok":
        resumo["status"] = "partial"   # trava acionada: o ciclo terminou, mas algo ficou sem remover
