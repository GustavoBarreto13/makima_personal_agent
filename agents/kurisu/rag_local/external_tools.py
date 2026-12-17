"""Portas externas do RAG local (spec 085): tools do ``/mcp/rag/`` e funções usadas pela REST ``/api/rag/*``.

PRIVACIDADE: quem chega por aqui é um cliente externo (Claude Code, Cursor, script). Por isso:
- ``rag_search`` só enxerga os corpora de ``RAG_EXTERNAL_CORPORA`` (padrão: só ``biblioteca`` = conhecimento curado);
  diário, finanças, pessoas e tarefas ficam fora, a menos que o Gustavo liste ``operacional`` de propósito;
- ``rag_read_note`` só lê notas dentro de ``KURISU_RAG_FOLDERS``, fora da lixeira e de espaço pessoal;
- cada trecho é cortado em ``MAX_CHARS_EXTERNO`` caracteres.
Todas as respostas são dicts simples (sem exceção para o chamador tratar).
"""

from __future__ import annotations

from agents.db import get_conn
from agents.kurisu.notes import vault_layout
from agents.kurisu.rag_local import config, querylog, search


def _pasta_permitida(path: str) -> bool:
    """A nota está dentro de uma das pastas de conhecimento (``KURISU_RAG_FOLDERS``)?

    Example:
        >>> import os; os.environ["KURISU_RAG_FOLDERS"] = "40 Biblioteca,wiki"
        >>> _pasta_permitida("40 Biblioteca/A.md"), _pasta_permitida("10 Diário/2026.md"), _pasta_permitida("wiki2/x.md")
        (True, False, False)
    """
    # Comparação sem caixa; o `/` no fim evita que `wiki2/x` passe por ser prefixo de `wiki`.
    p = path.lower()
    return any(p == f.lower() or p.startswith(f.lower().rstrip("/") + "/") for f in vault_layout.rag_folders())


def rag_search(query: str, tema: str | None = None, tag: str | None = None, top_k: int = 5, consumidor: str = "mcp_rag") -> dict:
    """Busca semântica + texto na base de conhecimento curada do Gustavo (livros, aulas, artigos, temas).

    Args:
        query: Pergunta em linguagem natural (PT/EN).
        tema: Filtra por tema (ex.: ``neurociencia``).
        tag: Filtra por uma tag.
        top_k: Quantos trechos devolver (1 a 20).
        consumidor: Quem chamou, para o log (``mcp_rag`` ou ``api_rag``).

    Returns:
        ``{"status": "ok"|"vazio"|"indisponivel", "trechos": [{texto, fonte, uri, score, note_id, section, url, tema, tags}],
        "mensagem": str|None}``.
    """
    # Trava o tamanho do pedido (1–20): cliente externo não escolhe quanto custo gera.
    top_k = max(1, min(int(top_k or 5), 20))
    # Só os corpora liberados para fora (padrão: biblioteca); diário e finanças nunca saem por aqui.
    corpora = config.external_corpora()
    with querylog.consumidor(consumidor):
        r = search.buscar(query, corpora=corpora, tema=tema, tag=tag, limite=top_k)
    # Registra no log com os filtros usados (sem o texto da pergunta, só o hash), para as métricas de uso.
    querylog.registrar(fn="biblioteca", motor=r.get("motor"), query=query, status=r["status"],
                       latency_ms=(r.get("embed_ms") or 0) + (r.get("db_ms") or 0), embed_ms=r.get("embed_ms"),
                       db_ms=r.get("db_ms"), n_trechos=len(r["trechos"]),
                       top_score=max((t["score"] for t in r["trechos"]), default=None),
                       filtros={k: v for k, v in (("tema", tema), ("tag", tag)) if v}, consumer=consumidor)
    trechos = []
    for t in r["trechos"]:
        trechos.append({
            # Corta o trecho: limita o quanto de conteúdo sai de uma vez para o cliente externo.
            "texto": t["texto"][:config.MAX_CHARS_EXTERNO], "fonte": t["fonte"], "uri": t["uri"], "score": round(t["score"], 4),
            "note_id": t["note_id"], "section": t["section"], "url": t["url"], "tema": t["tema"], "tags": t["tags"],
        })
    return {"status": r["status"], "trechos": trechos, "mensagem": r["mensagem"]}


def rag_read_note(path: str) -> dict:
    """Ler uma nota INTEIRA da biblioteca de conhecimento, pelo caminho (``uri`` de um trecho sem o ``#pedaço``).

    Args:
        path: Caminho da nota no Caderno (ex.: ``40 Biblioteca/Artigos/Caixa.md``). Só vale dentro das pastas de conhecimento.

    Returns:
        ``{"status": "ok", "path", "title", "body_md"}`` ou ``{"status": "negado"|"nao_encontrada", "mensagem": str}``.
    """
    # Aceita o `uri` do trecho como veio (`kurisu://caminho#pedaço`) e normaliza para um caminho limpo.
    path = (path or "").strip().removeprefix("kurisu://").split("#", 1)[0].strip("/")
    # Barra caminho vazio, `..` (tentativa de sair da pasta) e qualquer pasta fora das de conhecimento.
    if not path or ".." in path.split("/") or not _pasta_permitida(path):
        return {"status": "negado", "mensagem": "Esta nota está fora da base de conhecimento acessível."}
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            # Junta a preferência da pasta para saber o espaço; deleted_at IS NULL exclui a lixeira.
            "SELECT n.path, n.title, n.body_md, COALESCE(p.space, 'personal') FROM kurisu_notes n "
            "LEFT JOIN kurisu_folder_prefs p ON p.path = n.folder WHERE lower(n.path) = lower(%s) AND n.deleted_at IS NULL",
            (path,),
        )
        linha = cur.fetchone()
    # Espaço de trabalho nunca sai por aqui; a resposta é igual à de "não existe" para não revelar que a nota existe.
    if not linha or linha[3] == "work":
        return {"status": "nao_encontrada", "mensagem": "Nota não encontrada."}
    return {"status": "ok", "path": linha[0], "title": linha[1], "body_md": linha[2]}


def rag_status() -> dict:
    """Estado do índice local: backend ativo, modelo, quantos pedaços e quando foi o último ciclo.

    Returns:
        ``{"backend", "modelo", "chunks", "documentos", "ultimo_sync": {...}|None}`` — números agregados, sem conteúdo.
    """
    with get_conn() as conn, conn.cursor() as cur:
        # Só números agregados dos corpora externos; nada de conteúdo.
        cur.execute("SELECT COUNT(*), COUNT(DISTINCT source_ref) FROM rag_chunks WHERE corpus = ANY(%s)", (list(config.external_corpora()),))
        chunks, docs = cur.fetchone()
        cur.execute("SELECT status, started_at, finished_at FROM rag_sync_runs ORDER BY started_at DESC LIMIT 1")
        ult = cur.fetchone()
    return {"backend": config.backend(), "modelo": config.EMBED_MODEL_ID, "chunks": chunks, "documentos": docs,
            "ultimo_sync": None if not ult else {"status": ult[0], "inicio": ult[1].isoformat(), "fim": ult[2].isoformat() if ult[2] else None}}


#: Tools expostas em ``/mcp/rag/`` (só leitura). ``consumidor`` não aparece para o cliente externo.
def _rag_search_mcp(query: str, tema: str | None = None, tag: str | None = None, top_k: int = 5) -> dict:
    """Busca semântica + texto na base de conhecimento curada do Gustavo (livros, aulas, artigos, temas).

    Args:
        query: Pergunta em linguagem natural (PT/EN).
        tema: Filtra por tema (ex.: ``neurociencia``).
        tag: Filtra por uma tag.
        top_k: Quantos trechos devolver (1 a 20).
    """
    return rag_search(query, tema=tema, tag=tag, top_k=top_k, consumidor="mcp_rag")


# O FastMCP expõe a função pelo __name__: renomeamos para o cliente ver `rag_search`, sem o parâmetro interno `consumidor`.
_rag_search_mcp.__name__ = "rag_search"
RAG_TOOLS = [_rag_search_mcp, rag_read_note, rag_status]
