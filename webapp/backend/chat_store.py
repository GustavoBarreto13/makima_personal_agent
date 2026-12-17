"""Histórico do chat do app com o Hermes (tabela `app_chat_messages`).

A conversa do app é própria (não é a do WhatsApp/Telegram); a memória de longo prazo do Hermes é
compartilhada, mas o histórico mostrado aqui vive neste banco e some quando o usuário limpa.
A tabela é criada sob demanda (`CREATE TABLE IF NOT EXISTS`) para o primeiro deploy não depender de
rodar o setup de schemas; a mesma definição está em `webapp/backend/schema_pg.sql`.
"""

import json

from agents.db import get_conn, run_select

# Evita rodar o DDL a cada chamada: depois da 1ª vez no processo, ensure_table vira no-op.
_READY = False
_DDL = """
CREATE TABLE IF NOT EXISTS app_chat_messages (
    id         BIGSERIAL   PRIMARY KEY,
    email      TEXT        NOT NULL,
    role       TEXT        NOT NULL CHECK (role IN ('user', 'assistant')),
    content    TEXT        NOT NULL,
    actions    JSONB       NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_app_chat_messages_email ON app_chat_messages (email, id DESC);
-- Spec 082: conversa sobre um aviso ("Conversar sobre isso"). NULL = chat do dia (como sempre foi);
-- 'aviso-<id>' = conversa dedicada a um aviso da Central. Idempotente: roda a cada boot sem custo.
ALTER TABLE app_chat_messages ADD COLUMN IF NOT EXISTS thread_id TEXT;
CREATE INDEX IF NOT EXISTS idx_app_chat_messages_thread ON app_chat_messages (email, thread_id, id DESC);
"""


def ensure_table() -> None:
    """Cria a tabela uma vez por processo (idempotente)."""
    # `global` porque a flag é do módulo e precisa sobreviver entre chamadas.
    global _READY
    if _READY:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_DDL)
    _READY = True


def add_message(
    email: str, role: str, content: str, actions: list[dict] | None = None, thread_id: str | None = None
) -> int:
    """Grava uma mensagem e devolve o id.

    Args:
        email: Usuário logado.
        role: `user` ou `assistant`.
        content: Texto da mensagem.
        actions: Cartões "o que foi feito" (só nas respostas).
        thread_id: Conversa dedicada (ex.: `aviso-41`); `None` = chat do dia.
    """
    ensure_table()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO app_chat_messages (email, role, content, actions, thread_id) "
            "VALUES (%s, %s, %s, %s::jsonb, %s) RETURNING id",
            # ensure_ascii=False guarda acentos legíveis no JSONB em vez de \uXXXX.
            (email, role, content, json.dumps(actions or [], ensure_ascii=False), thread_id),
        )
        return cur.fetchone()[0]


def list_messages(email: str, limit: int = 60, thread_id: str | None = None) -> list[dict]:
    """Últimas `limit` mensagens, da mais antiga para a mais nova.

    Args:
        email: Usuário logado.
        limit: Quantas mensagens (1 a 200).
        thread_id: Conversa dedicada; `None` = só o chat do dia (as conversas de aviso não aparecem nele).
    """
    ensure_table()
    # Garante limite seguro entre 1 e 200 mensagens para evitar cargas excessivas no front.
    rows = run_select(
        """
        SELECT id, role, content, actions, created_at FROM app_chat_messages
         -- IS NOT DISTINCT FROM trata NULL = NULL como igual (chat do dia), o que `=` não faz
         WHERE email = %(e)s AND thread_id IS NOT DISTINCT FROM %(t)s ORDER BY id DESC LIMIT %(n)s
        """,
        {"e": email, "n": max(1, min(limit, 200)), "t": thread_id},
    )
    out = [
        {"id": r["id"], "role": r["role"], "content": r["content"], "actions": r["actions"] or [], "created_at": r["created_at"].isoformat()}
        for r in rows
    ]
    # A query traz as mais novas primeiro (para o LIMIT pegar as últimas); invertemos para a tela ler de cima para baixo.
    return list(reversed(out))


def delete_message(email: str, message_id: int) -> None:
    """Apagar uma mensagem do usuário (usado quando o Hermes falha e a pergunta ficaria sem resposta)."""
    ensure_table()
    # Filtra por email + id para impedir que um usuário apague mensagem de outro.
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM app_chat_messages WHERE email = %s AND id = %s", (email, message_id))


def session_anchor(email: str) -> tuple[str, int | None]:
    """Devolver a data local de hoje e o id da primeira mensagem de hoje deste usuário.

    O chat do app monta o id da sessão do Hermes com esses dois valores. Assim a sessão
    vira sozinha a cada dia (o Hermes guarda a data em que a conversa começou e errava
    "hoje" numa sessão aberta há semanas) e, depois de "limpar histórico", a primeira
    mensagem nova tem outro id e abre uma sessão nova lá também.

    Args:
        email: Usuário logado.

    Returns:
        `("AAAA-MM-DD", id)` com a data em America/Sao_Paulo; `id` é `None` se ainda não
        há mensagem hoje.
    """
    ensure_table()
    # Consulta a data local e a primeira mensagem do dia em uma única ida ao banco para evitar drift de relógio.
    rows = run_select(
        """
        SELECT (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AS hoje,
               (SELECT MIN(id) FROM app_chat_messages
                 WHERE email = %(e)s
                   AND thread_id IS NULL  -- conversas de aviso não mexem na sessão do dia
                   AND (created_at AT TIME ZONE 'America/Sao_Paulo')::date
                       = (NOW() AT TIME ZONE 'America/Sao_Paulo')::date) AS primeira
        """,
        {"e": email},
    )
    return rows[0]["hoje"].isoformat(), rows[0]["primeira"]


def clear_messages(email: str) -> int:
    """Apaga o histórico do CHAT DO DIA deste usuário. Devolve quantas mensagens saíram.

    As conversas dedicadas a avisos (`thread_id` preenchido) ficam: pertencem ao aviso, não ao dia.
    """
    ensure_table()
    # Mantém apenas conversas de aviso (`thread_id IS NOT NULL`) intactas ao limpar o chat do dia.
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM app_chat_messages WHERE email = %s AND thread_id IS NULL", (email,))
        return cur.rowcount


def thread_has_messages(email: str, thread_id: str) -> bool:
    """Dizer se a conversa dedicada já tem mensagens (vira "Continuar conversa" na tela do aviso).

    Args:
        email: Usuário logado.
        thread_id: Ex.: `aviso-41`.

    Returns:
        `True` se há pelo menos uma mensagem nessa conversa.
    """
    ensure_table()
    # LIMIT 1 evita varrer o histórico inteiro da thread só para saber se ela já existe.
    rows = run_select(
        "SELECT 1 FROM app_chat_messages WHERE email = %(e)s AND thread_id = %(t)s LIMIT 1",
        {"e": email, "t": thread_id},
    )
    return bool(rows)
