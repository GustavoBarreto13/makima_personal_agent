"""Garantia do schema do Caderno: aplica ``schema_pg.sql`` no primeiro acesso do processo.

Mesmo padrão de ``agents/komi/schema.py``: o deploy do código acontece ANTES de alguém rodar uma migração
manual no VPS, então a primeira tool do Caderno cria as tabelas sozinha. O SQL é idempotente, reaplicar é seguro.

Usage:
    >>> from agents.kurisu.notes.schema import ensure_schema
    >>> ensure_schema()   # só consulta o banco na primeira vez do processo
    True
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from agents.db import get_conn

logger = logging.getLogger(__name__)

_SCHEMA_PATH = Path(__file__).with_name("schema_pg.sql")

# Chave do advisory lock: serializa web, mcp e scheduler aplicando o schema ao mesmo tempo.
_ADVISORY_KEY = 780_001

# Versão do schema do Caderno. 2 = fatia 2 (links, referências, pessoas): a subida 1 → 2 reindexa as notas, uma vez.
# 3 = fatia 3 (notas ligadas a itens dos agentes): só tabelas novas, sem migração de dados.
# 4 = fatia 4 (anexos): só tabela nova, sem migração de dados.
# 5 = espelho Git: colunas `git_*` em kurisu_notes e a tabela `kurisu_git_state`, sem migração de dados.
# 6 = `kurisu_git_state.history` (atividade da sincronização), sem migração de dados.
# 7 = `kurisu_merges` (mesclas por IA do espelho, com as duas versões originais), só tabela nova.
# 8 = a prévia da lista passou a ser limpa linha a linha (sem `- [x]`, tabela nem callout): a subida recalcula a coluna.
# 9 = fatia 7a: `kurisu_folder_prefs` (ordem + espaço Trabalho/Pessoal por pasta) e `kurisu_tag_prefs` (ordem das tags), só tabelas novas.
# 10 = cores do texto/fundo: título, prévia, palavras, busca e tags recalculados nas notas com etiqueta de cor.
# 11 = `kurisu_word_log` (palavras escritas por dia, para o contador e a meta do dia), só tabela nova.
# 12 = Futaba nas notas ligadas a itens (troca as restrições CHECK).
# 13 = `kurisu_undo` e `kurisu_undo_texts` (Desfazer durável da organização), só tabelas novas.
# 15 = `kurisu_attachments.private` (anexo que nunca sai da Makima), sem migração de dados.
SCHEMA_VERSION = 15

# Depois de uma falha (banco fora do ar), espera antes de tentar de novo.
_RETRY_SECONDS = 30.0

_trava = threading.Lock()
_aplicado = False
_ultima_falha = 0.0


def ensure_schema(force: bool = False) -> bool:
    """Aplicar o schema do Caderno se ainda não foi aplicado neste processo.

    Args:
        force: Reaplica mesmo que já tenha sido aplicado (testes e scripts).

    Returns:
        ``True`` se o schema está aplicado; ``False`` se não deu agora (falha registrada no log).
    """
    global _aplicado, _ultima_falha

    if _aplicado and not force:
        return True

    with _trava:
        if _aplicado and not force:
            return True
        if not force and _ultima_falha and (time.monotonic() - _ultima_falha) < _RETRY_SECONDS:
            return False
        try:
            sql = _SCHEMA_PATH.read_text(encoding="utf-8")
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL lock_timeout = '5s'")
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (_ADVISORY_KEY,))
                    cur.execute(sql)
                    _migrate(conn, cur)
            _aplicado = True
            return True
        except Exception:  # noqa: BLE001 — falha aqui não pode derrubar a tool
            _ultima_falha = time.monotonic()
            logger.warning("Caderno: não foi possível aplicar o schema agora.", exc_info=True)
            return False


def _migrate(conn, cur) -> None:
    """Rodar as migrações de dados pendentes (na mesma transação e sob o mesmo lock do schema)."""
    cur.execute("SELECT value FROM kurisu_meta WHERE key = 'schema_version'")
    row = cur.fetchone()
    version = int(row[0]) if row else 0
    if version >= SCHEMA_VERSION:
        return
    import psycopg2.extras  # noqa: PLC0415

    from agents.kurisu.notes import tools_links  # noqa: PLC0415 — evita ciclo: tools_links importa tools, que importa este módulo

    if version < 2:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as dict_cur:
            n = tools_links.migrate_v2(dict_cur)
        logger.info("Caderno: schema 1 → 2, %s nota(s) reindexada(s).", n)
    if version < 14:  # a regra da prévia mudou na 8 e na 14 (`%%` e `^id` do Obsidian): um recálculo cobre as duas
        from agents.kurisu.notes import mdparse  # noqa: PLC0415

        cur.execute("SELECT id, body_md, preview FROM kurisu_notes")
        changed = 0
        for note_id, body, old in cur.fetchall():
            new = mdparse.preview(body or "")
            if new != old:  # só a coluna; não é edição do usuário (updated_at e last_source ficam)
                cur.execute("UPDATE kurisu_notes SET preview = %s WHERE id = %s", (new, note_id))
                changed += 1
        logger.info("Caderno: schema → 14, %s prévia(s) recalculada(s).", changed)
    if version < 10:
        # Cores do texto/fundo (<span style="color:#…">/<mark style="background:#…">): o título, a prévia, as palavras,
        # a busca e as tags passaram a ignorar essas etiquetas (antes o "#D44C47" do estilo virava #tag). Só as notas
        # que têm a etiqueta são recalculadas; não é edição do usuário (updated_at e last_source ficam).
        import json  # noqa: PLC0415

        from agents.kurisu.notes import tools  # noqa: PLC0415 — evita ciclo: tools importa este módulo

        cur.execute("SELECT id, body_md FROM kurisu_notes WHERE body_md ~ '<(span|mark) style='")
        rows = cur.fetchall()
        for note_id, body in rows:
            d = tools._derive(body or "")
            cur.execute(
                """UPDATE kurisu_notes SET title = %s, title_norm = %s, preview = %s, frontmatter = %s::jsonb,
                          search_text = %s, search_vec = to_tsvector('portuguese', %s), word_count = %s
                    WHERE id = %s""",
                (d["title"], d["title_norm"], d["preview"], json.dumps(d["frontmatter"]), d["search_text"],
                 d["search_text"], d["words"], note_id),
            )
            cur.execute("DELETE FROM kurisu_note_tags WHERE note_id = %s", (note_id,))
            for tag in d["tags"]:
                cur.execute("INSERT INTO kurisu_note_tags (note_id, tag) VALUES (%s, %s) ON CONFLICT DO NOTHING", (note_id, tag))
        logger.info("Caderno: schema → 10, %s nota(s) com cor reindexada(s).", len(rows))
    if version < 12:
        cur.execute("ALTER TABLE kurisu_note_entities DROP CONSTRAINT IF EXISTS kurisu_note_entities_agent_check")
        cur.execute("ALTER TABLE kurisu_note_entities ADD CONSTRAINT kurisu_note_entities_agent_check CHECK (agent IN ('frieren', 'akane', 'marin', 'mai', 'komi', 'futaba'))")
        cur.execute("ALTER TABLE kurisu_note_entities DROP CONSTRAINT IF EXISTS kurisu_note_entities_entity_type_check")
        cur.execute("ALTER TABLE kurisu_note_entities ADD CONSTRAINT kurisu_note_entities_entity_type_check CHECK (entity_type IN ('book', 'movie', 'anime', 'series', 'person', 'game'))")
    cur.execute(
        "INSERT INTO kurisu_meta (key, value) VALUES ('schema_version', %s) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
        (str(SCHEMA_VERSION),),
    )


def reset_for_tests() -> None:
    """Esquecer que o schema foi aplicado (testes que recriam o banco entre casos)."""
    global _aplicado, _ultima_falha
    _aplicado = False
    _ultima_falha = 0.0
