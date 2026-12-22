"""Flashcards como documentos do RAG local — ponte Cards → Kurisu (spec 089, T059).

Uma nota vira um documento quando ao menos um card vivo dela mora num baralho com
``rag_indexed = TRUE``. Tudo é leitura. Retirar do índice não exige passo próprio: o que deixa de
ser exportado (nota ou baralho apagado, baralho desmarcado) é removido no ciclo seguinte do
indexador, e desfazer a ação traz o documento de volta no ciclo depois.

Usage:
    >>> from agents.kurisu.cards import rag_exporter
    >>> documentos = rag_exporter.exportar_flashcards(cursor)
"""

from __future__ import annotations

from agents.kurisu.cards.templates import clean_text
from agents.kurisu.rag_local import chunker, parser
from agents.kurisu.rag_local.exporters import Documento

#: Domínio (e grupo) dos flashcards no índice.
DOMINIO = "flashcards"


def exportar_flashcards(cur) -> list[Documento]:
    """Exportar as notas dos baralhos marcados para o índice

    Args:
        cur: Cursor somente leitura.

    Returns:
        Um ``Documento`` por nota (``anki-note:<id>``). Lista vazia se os cards nunca foram usados
        neste banco (tabelas ainda não criadas).
    """
    # O schema dos cards nasce no primeiro uso; sem ele não há o que exportar (e não é uma falha).
    cur.execute("SELECT to_regclass('anki_notes')")
    if cur.fetchone()[0] is None:
        return []
    cur.execute(
        """
        SELECT n.id, n.fields, n.kurisu_notes, n.tags, n.sort_field,
               array_agg(DISTINCT d.name ORDER BY d.name),
               (n.updated_at AT TIME ZONE 'America/Sao_Paulo')::date,
               t.fields
        FROM anki_notes n
        JOIN anki_notetypes t ON t.id = n.notetype_id
        JOIN anki_cards c ON c.note_id = n.id AND c.deleted_at IS NULL
        -- card emprestado a um baralho filtrado continua pertencendo ao baralho de origem
        JOIN anki_decks d ON d.id = COALESCE(c.orig_deck_id, c.deck_id)
        WHERE n.deleted_at IS NULL AND d.deleted_at IS NULL AND d.rag_indexed
        GROUP BY n.id, t.id
        ORDER BY n.id
        """
    )
    documentos: list[Documento] = []
    for note_id, campos, anotacoes, tags, ordenacao, baralhos, dia, modelo in cur.fetchall():
        # O jsonb não guarda a ordem dos campos: quem manda é a lista do tipo de nota (o resto vai no fim).
        ordem = {campo["name"]: posicao for posicao, campo in enumerate(modelo or [])}
        em_ordem = sorted((campos or {}).items(), key=lambda par: (ordem.get(par[0], len(ordem)), par[0]))
        linhas = [f"{nome}: {limpo}" for nome, valor in em_ordem
                  if (limpo := clean_text(str(valor or ""), keep_cloze=False))]
        if anotacoes and (limpo := clean_text(anotacoes, keep_cloze=False)):
            linhas.append(f"Anotações: {limpo}")
        # Nota só com imagem ou áudio não tem o que pesquisar.
        if not linhas:
            continue
        if tags:
            linhas.append("Tags: " + ", ".join(tags))
        titulo = clean_text(ordenacao or "", keep_cloze=False)[:120] or f"Card {note_id}"
        cabecalho = f"Flashcard | {', '.join(baralhos)}"
        texto = "\n".join(linhas)
        # Flashcards legítimos podem ser bem curtos (ex.: kanji + tradução curta com < 20 chars);
        # qualquer nota com texto limpo entra no índice (min_chars=1) — só notas sem texto (só mídia) ficam fora.
        documentos.append(Documento(
            source_ref=f"anki-note:{note_id}", corpus="operacional", domain=DOMINIO, grupo=DOMINIO,
            content_hash=parser.hash_conteudo(cabecalho, texto),
            pedacos=chunker.pedacos_simples(texto, cabecalho, min_chars=1),
            title=titulo, doc_date=dia, tags=[DOMINIO],
        ))
    return [d for d in documentos if d.pedacos]
