"""Histórico do chat do app com o Hermes (tabela `app_chat_messages`).

A conversa do app é própria (não é a do WhatsApp/Telegram); a memória de longo prazo do Hermes é
compartilhada, mas o histórico mostrado aqui vive neste banco e some quando o usuário limpa.
A tabela é criada sob demanda (`CREATE TABLE IF NOT EXISTS`) para o primeiro deploy não depender de
rodar o setup de schemas; a mesma definição está em `webapp/backend/schema_pg.sql`.
"""

import json
from uuid import uuid4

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

-- Spec 099: fotos enviadas com a mensagem (ids em kurisu_attachments).
ALTER TABLE app_chat_messages ADD COLUMN IF NOT EXISTS images JSONB NOT NULL DEFAULT '[]'::jsonb;

CREATE TABLE IF NOT EXISTS app_chat_sessions (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL,
    title TEXT NOT NULL,
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    seed TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS app_chat_sessions_owner ON app_chat_sessions (email, created_at DESC);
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
    email: str, role: str, content: str, actions: list[dict] | None = None, thread_id: str | None = None,
    images: list[str] | None = None,
) -> int:
    """Grava uma mensagem e devolve o id.

    Args:
        email: Usuário logado.
        role: `user` ou `assistant`.
        content: Texto da mensagem.
        actions: Cartões "o que foi feito" (só nas respostas).
        thread_id: Conversa dedicada (ex.: `aviso-41` ou sessão `s-<hex>`); `None` = chat do dia.
        images: Ids das fotos que foram com a mensagem.

    Returns:
        O id da mensagem gravada.

    Raises:
        LookupError: A sessão pessoal foi excluída (ou é de outra pessoa) antes da gravação.
    """
    ensure_table()
    with get_conn() as conn, conn.cursor() as cur:
        if thread_id and thread_id.startswith("s-"):
            # Confere (e trava até o commit) que a sessão ainda existe e é do usuário: assim uma resposta
            # que chega depois de "Excluir" não ressuscita mensagens numa sessão apagada.
            cur.execute("SELECT id FROM app_chat_sessions WHERE email=%s AND id=%s FOR SHARE", (email, thread_id))
            if not cur.fetchone():
                raise LookupError("Sessão excluída")
        cur.execute(
            "INSERT INTO app_chat_messages (email, role, content, actions, thread_id, images) "
            "VALUES (%s, %s, %s, %s::jsonb, %s, %s::jsonb) RETURNING id",
            # ensure_ascii=False guarda acentos legíveis no JSONB em vez de \uXXXX.
            (email, role, content, json.dumps(actions or [], ensure_ascii=False), thread_id, json.dumps(images or [])),
        )
        return cur.fetchone()[0]


def list_messages(email: str, limit: int = 60, thread_id: str | None = None, before: int | None = None) -> list[dict]:
    """Últimas `limit` mensagens, da mais antiga para a mais nova.

    Args:
        email: Usuário logado.
        limit: Quantas mensagens (1 a 200).
        thread_id: Conversa dedicada; `None` = só o chat do dia (as conversas de aviso não aparecem nele).
        before: Paginação para trás: só mensagens com id menor que este ("Mensagens anteriores").
    """
    ensure_table()
    # Garante limite seguro entre 1 e 200 mensagens para evitar cargas excessivas no front.
    rows = run_select(
        """
        SELECT id, role, content, actions, images, created_at FROM app_chat_messages
         -- IS NOT DISTINCT FROM trata NULL = NULL como igual (chat do dia), o que `=` não faz
         WHERE email = %(e)s AND thread_id IS NOT DISTINCT FROM %(t)s AND (%(before)s::bigint IS NULL OR id < %(before)s) ORDER BY id DESC LIMIT %(n)s
        """,
        {"before": before, "e": email, "n": max(1, min(limit, 200)), "t": thread_id},
    )
    out = [
        {"id": r["id"], "role": r["role"], "content": r["content"], "actions": r["actions"] or [], "images": r["images"] or [], "created_at": r["created_at"].isoformat()}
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


def sessions(email: str, thread_id: str | None = None) -> list[dict]:
    """Listar as sessões pessoais do usuário (spec 087), das mais novas às mais antigas.

    O filtro por `email` garante que ninguém lê a sessão de outra pessoa: uma sessão
    alheia simplesmente não aparece (e o router responde 404).

    Args:
        email: Dono das sessões.
        thread_id: Se informado (`s-<hex>`), devolve só essa sessão, já com o `seed`
            (mensagem citada como contexto inicial). Na listagem o `seed` vem nulo para
            não trafegar textos longos à toa.

    Returns:
        Lista de dicts com `id`, `title`, `archived` e `seed`.
    """
    ensure_table()
    return run_select("""
        SELECT id, title, archived, CASE WHEN %(id)s IS NOT NULL THEN seed END AS seed
        FROM app_chat_sessions WHERE email=%(email)s AND (%(id)s::text IS NULL OR id=%(id)s)
        ORDER BY created_at DESC
    """, {"id": thread_id, "email": email})


def create_session(email: str, title: str, message_id: int | None) -> str | None:
    """Criar uma sessão pessoal, vazia ou partindo de uma mensagem ("Continuar em nova sessão").

    Args:
        email: Dono da sessão.
        title: Título já validado (1–100 caracteres).
        message_id: Mensagem do próprio usuário usada como contexto inicial, ou None
            para começar vazia.

    Returns:
        O id da nova sessão (`s-` + 32 hex), ou None se a mensagem não existe ou é de outra pessoa.
    """
    ensure_table()
    # id aleatório e impossível de adivinhar; o prefixo "s-" separa das conversas de aviso ("aviso-<id>").
    thread_id = "s-" + uuid4().hex
    with get_conn() as conn, conn.cursor() as cur:
        seed = None
        if message_id is not None:
            # FOR SHARE: trava a mensagem até o fim da transação para ela não sumir no meio da cópia.
            cur.execute("SELECT content FROM app_chat_messages WHERE email=%s AND id=%s FOR SHARE",
                        (email, message_id))
            row = cur.fetchone()
            if not row:
                return None
            seed = row[0][:4000]
        cur.execute("INSERT INTO app_chat_sessions (id,email,title,seed) VALUES (%s,%s,%s,%s)",
                    (thread_id, email, title, seed))
    return thread_id


def change_session(email: str, thread_id: str, *, title: str | None = None,
                   archived: bool | None = None, delete: bool = False) -> bool:
    """Renomear, arquivar/restaurar ou excluir uma sessão pessoal do usuário.

    Args:
        email: Dono da sessão (sessões de outra pessoa nunca são afetadas).
        thread_id: Id da sessão (`s-<hex>`).
        title: Novo título, ou None para manter.
        archived: True arquiva, False restaura, None mantém.
        delete: True exclui a sessão e só as mensagens dela, na mesma transação.

    Returns:
        True se a sessão existia e foi alterada; False se não foi encontrada.
    """
    ensure_table()
    with get_conn() as conn, conn.cursor() as cur:
        if delete:
            cur.execute("DELETE FROM app_chat_sessions WHERE email=%s AND id=%s", (email, thread_id))
            if not cur.rowcount:
                return False
            cur.execute("DELETE FROM app_chat_messages WHERE email=%s AND thread_id=%s", (email, thread_id))
            return True
        cur.execute("""UPDATE app_chat_sessions SET title=COALESCE(%s,title), archived=COALESCE(%s,archived)
                       WHERE email=%s AND id=%s""", (title, archived, email, thread_id))
        return bool(cur.rowcount)
