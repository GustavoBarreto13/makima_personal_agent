"""Exporters por domínio: leem as tabelas (read-only) e rendem MemoryDocs (spec 028).

Cada exporter recebe um cursor psycopg2 (**SOMENTE SELECT** — FR-002) e o watermark
`since` do último sync, e devolve a lista de `MemoryDoc` novos/alterados do domínio.

Datas sempre em UTC-3: as tabelas com `TIMESTAMPTZ` devem ser convertidas com
`AT TIME ZONE 'America/Sao_Paulo'` (nunca a data UTC do container — bug histórico da
Violet, ver CLAUDE.md). Tabelas com coluna `DATE` (como `journal_pages.date`) já guardam
a data local e podem ser usadas direto.

PILOTO (spec 028, fatia incremental): por enquanto só `export_diario` (Violet) está
implementado — é o **padrão a replicar** nos outros 7 domínios (tarefas, finanças,
pessoas, livros, filmes, animes, séries).
"""

from collections import defaultdict
from datetime import datetime

from agents.kurisu.memory.render import MemoryDoc
from agents.kurisu.notes import vault_layout
from agents.kurisu.notes.paths import is_private


def export_diario(cur, since: "datetime | None") -> list:
    """Exporta os bullets do diário (Violet) como documentos individuais.

    Cada bullet com conteúdo vira um `MemoryDoc` (`source_type="individual"`), datado pela
    data da página do diário (`journal_pages.date` — já é DATE local UTC-3). É o domínio
    da US2 ("o que escrevi no diário sobre X?").

    Args:
        cur: Cursor psycopg2 **read-only**.
        since: Só bullets criados depois deste instante (incremental); `None` = tudo.

    Returns:
        Lista de `MemoryDoc` do domínio "diario".

    Note:
        O filtro incremental usa `journal_bullets.created_at` — pega bullets **novos**.
        Bullets editados (sem mudar `created_at`) só são re-sincronizados num passe full
        (limitação do v1; o `content_hash` no `MemoryDoc` permite ao sync detectar a
        diferença quando reprocessa o domínio inteiro).
    """
    # JOIN bullets→pages para datar cada bullet pela data local da página do diário.
    # Filtro incremental por created_at do bullet; ignora bullets vazios.
    cur.execute(
        """
        SELECT b.id, b.content, p.date
        FROM journal_bullets b
        JOIN journal_pages p ON p.id = b.page_id
        WHERE b.content <> ''
          AND (%(since)s IS NULL OR b.created_at > %(since)s)
        ORDER BY p.date, b.position
        """,
        {"since": since},
    )

    docs: list = []
    for bullet_id, content, page_date in cur.fetchall():
        # Cabeçalho com a data ajuda a citação e dá contexto temporal ao trecho recuperado.
        texto = f"Diário ({page_date.isoformat()}): {content}"
        docs.append(
            MemoryDoc(
                texto=texto,
                domain="diario",
                doc_date=page_date,
                source_ref=f"bullet:{bullet_id}",
                source_type="individual",
            )
        )
    return docs


def export_tarefas(cur, since: "datetime | None") -> list:
    """Exporta as tarefas concluídas (Kaguya) como resumos datados (1 doc por dia).

    Cada dia em que houve conclusões vira um `MemoryDoc` de **resumo** (`source_type="resumo"`)
    listando os títulos das tarefas concluídas naquele dia. É o domínio da US1 ("o que fiz
    esta semana?"). Quando uma nova tarefa é concluída num dia, o texto do resumo muda → o
    `content_hash` muda → o sync reimporta aquele dia.

    Args:
        cur: Cursor psycopg2 **read-only**.
        since: Ignorado no v1 — o resumo precisa do dia **inteiro**, então o exporter sempre
            varre todas as conclusões (o sync já faz o diff por hash). Mantido na assinatura
            por consistência com os demais exporters.

    Returns:
        Lista de `MemoryDoc` do domínio "tarefas" (um por dia de conclusão).
    """
    # Tarefas concluídas (completed_at não nulo) e vivas (deleted_at nulo).
    # A data do dia vem de completed_at convertido para UTC-3 (nunca a data UTC do servidor).
    cur.execute(
        """
        SELECT (t.completed_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia, t.title
        FROM tasks t
        WHERE t.completed_at IS NOT NULL
          AND t.deleted_at IS NULL
        ORDER BY dia, t.title
        """
    )

    # Agrupa os títulos por dia de conclusão.
    por_dia: dict = defaultdict(list)
    for dia, title in cur.fetchall():
        por_dia[dia].append(title)

    docs: list = []
    for dia, titulos in por_dia.items():
        # Texto do resumo: cabeçalho com a data + bullets das tarefas do dia.
        linhas = "\n".join(f"• {t}" for t in titulos)
        texto = f"Tarefas concluídas em {dia.isoformat()}:\n{linhas}"
        docs.append(
            MemoryDoc(
                texto=texto,
                domain="tarefas",
                doc_date=dia,
                source_ref=f"tarefas-dia:{dia.isoformat()}",
                source_type="resumo",
            )
        )
    return docs


#: Pastas do Caderno que não entram na memória: a wiki (e o `index.md`) já têm corpus próprio e os modelos são esqueleto.
CADERNO_EXCLUIDAS = vault_layout.caderno_excluded()
CADERNO_MAX_CHARS = 8000


def export_caderno(cur, since: "datetime | None") -> list:
    """Exporta as notas do Caderno (spec 080, fatia 6) — 1 documento por nota, para a busca semântica da Kurisu.

    Fica de fora o que o corpus da wiki já cobre (`wiki/…` e `index.md`) e os modelos. O `source_ref` é
    `note:<id>`, então o nome do arquivo no corpus é `AAAA-MM-DD__note-<id>.md` — é por ele que `notes/ai.py`
    descobre a nota de volta. O texto é o da nota sem o frontmatter, com o título no topo, cortado em
    `CADERNO_MAX_CHARS`. A data do documento é a da última edição em UTC-3. Nota editada muda o hash e é
    reenviada pelo sync; nota na lixeira sai do corpus (o prune cuida).

    Args:
        cur: Cursor psycopg2 **read-only**.
        since: Ignorado — o diff por hash do sync decide o que mudou.

    Returns:
        Lista de `MemoryDoc` do domínio "caderno".
    """
    cur.execute(
        """
        SELECT id, path, title, body_md, (updated_at AT TIME ZONE 'America/Sao_Paulo')::date AS dia
        FROM kurisu_notes
        WHERE deleted_at IS NULL AND btrim(body_md) <> ''
        ORDER BY updated_at
        """
    )
    docs: list = []
    for note_id, path, title, body, dia in cur.fetchall():
        if path == "index.md" or is_private(path) or any(path.startswith(p) for p in CADERNO_EXCLUIDAS):
            continue
        texto = body
        if texto.startswith("---"):                     # frontmatter fora: é metadado, não conteúdo
            fim = texto.find("\n---", 3)
            texto = texto[fim + 4:] if fim >= 0 else texto
        texto = texto.strip()
        if len(texto) < 20:
            continue
        docs.append(
            MemoryDoc(
                texto=f"Nota do Caderno: {title} ({path})\n\n{texto[:CADERNO_MAX_CHARS]}",
                domain="caderno",
                doc_date=dia,
                source_ref=f"note:{note_id}",
                source_type="individual",
            )
        )
    return docs


# --- Próximos exporters a implementar (fase 028 / US4) ---------------------------------
# Ainda faltam 6 dos 8 domínios. Cada novo exporter segue a mesma forma dos acima:
# uma consulta SELECT só de leitura + a montagem de objetos MemoryDoc.
# Duas variações de formato, conforme o dado:
#   - Resumos datados (ex.: finanças): agregam por período e usam source_type="resumo".
#   - Itens individuais (ex.: mídia, pessoas): 1 documento por item, source_type="individual".
# Domínios pendentes: finanças (Nami — resumo datado de gastos), pessoas (Komi — 1 doc por
# pessoa), livros (Frieren), filmes (Akane), animes (Marin) e séries (Mai).
