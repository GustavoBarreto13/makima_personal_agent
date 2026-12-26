"""Armazenamento da Central de Avisos (tabela `notifications`).

Camada de lógica pura sobre `agents.db` — usada pelo scheduler (que grava) e pelo router do webapp
(que lê e muda o estado). Nada aqui levanta por "aviso não encontrado": devolve `None`/`0`.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime

from agents.db import get_conn, run_select
from notifications.kinds import DEFAULT_KIND, KINDS, agent_for, get_kind
from notifications.sanitize import sanitize, to_summary
from notifications.schema import ensure_schema

log = logging.getLogger("notifications.store")

# Nomes das "abas" da tela de avisos (cada uma tem seu filtro em _VIEW_WHERE)
VIEWS = ("notifications", "newsletters", "archived", "unread", "all")
# Ações que podem ser aplicadas a vários avisos de uma vez
BULK_ACTIONS = ("read", "unread", "archive", "unarchive", "archive_read")

# Colunas da listagem: de propósito SEM o corpo (pesado); o corpo só vem em get()
_LIST_COLUMNS = (
    "id, kind, agent, title, summary, body_format, link, sender_id, created_at, read_at, archived_at"
)

# Filtro de cada visão (sempre sobre a tabela `notifications`).
_VIEW_WHERE = {
    # Notificações = tudo que não é newsletter (as newsletters têm espaço próprio — spec 078).
    "notifications": "archived_at IS NULL AND kind <> 'newsletter'",
    "unread": "archived_at IS NULL AND read_at IS NULL",
    "all": "archived_at IS NULL",
    "archived": "archived_at IS NOT NULL",
    "newsletters": "archived_at IS NULL AND kind = 'newsletter'",
}


def _iso(value: datetime | None) -> str | None:
    """Data em texto ISO-8601 (formato que o JSON aceita), ou `None` se não houver data."""
    return value.isoformat() if value else None


def _row(r: dict, with_body: bool = False) -> dict:
    """Converte a linha do aviso em dict (com o corpo só quando pedido)."""
    # Dicionário "limpo" para a API: datas viram texto e ganhamos flags prontos (read/archived)
    out = {
        "id": r["id"],
        "kind": r["kind"],
        "kind_label": get_kind(r["kind"])["label"],
        "agent": r["agent"],
        "title": r["title"],
        "summary": r["summary"],
        "body_format": r["body_format"],
        "link": r["link"],
        "sender_id": r.get("sender_id"),
        "created_at": _iso(r["created_at"]),
        "read_at": _iso(r["read_at"]),
        "archived_at": _iso(r["archived_at"]),
        "read": r["read_at"] is not None,  # lido = tem carimbo de leitura
        "archived": r["archived_at"] is not None,
    }
    # O corpo (HTML) só vai quando alguém abre o aviso, para a lista ficar leve
    if with_body:
        out["body"] = r["body"]
        out["source_ref"] = r.get("source_ref")
    return out


def record(
    kind: str | None,
    title: str,
    body: str,
    *,
    agent: str | None = None,
    summary: str | None = None,
    body_format: str = "telegram_html",
    link: str | None = None,
    source_ref: str | None = None,
    sender_id: int | None = None,
    dedup_key: str | None = None,
    action: dict | None = None,
) -> int | None:
    """Grava um aviso na central.

    O corpo é sanitizado aqui — quem chama manda o texto bruto. `dedup_key` repetido não grava de novo.
    `action` diz o que os botões podem fazer: `{"kind", "id", "actions"}` (spec 093).

    Returns:
        O id do aviso novo, ou `None` se o `dedup_key` já existia.
    """
    ensure_schema()  # cria as tabelas na primeira chamada, se ainda não existirem
    # Tipo desconhecido não derruba o envio: cai no tipo padrão do catálogo
    kind = kind if kind in KINDS else DEFAULT_KIND
    # Segurança: o HTML recebido é filtrado (remove scripts etc.) ANTES de ir para o banco
    limpo = sanitize(body, body_format)
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO notifications (kind, agent, title, summary, body, body_format, link,
                                       source_ref, sender_id, dedup_key, action)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            -- Mesma dedup_key = mesmo aviso: não grava de novo (e RETURNING volta vazio)
            ON CONFLICT (dedup_key) DO NOTHING
            RETURNING id
            """,
            (
                kind,
                agent or agent_for(kind),  # sem agente explícito, usa o dono do tipo no catálogo
                (title or "Makima").strip()[:300],  # título nunca vazio e limitado a 300 caracteres
                summary if summary is not None else to_summary(body),  # resumo automático em texto puro
                limpo,
                body_format,
                link,
                source_ref,
                sender_id,
                dedup_key,
                json.dumps(action) if action else None,
            ),
        )
        row = cur.fetchone()
        # Sem linha = o dedup_key já existia, então nada foi gravado
        return row[0] if row else None


def list_(
    view: str = "unread",
    *,
    agent: str | None = None,
    kind: str | None = None,
    read: bool | None = None,
    limit: int = 40,
    cursor: int | None = None,
) -> dict:
    """Lista paginada por cursor (id decrescente), sem o corpo.

    `read=False` traz só as não lidas e `read=True` só as lidas; `None` não filtra por leitura.

    Returns:
        `{"items": [...], "next_cursor": int | None}`.
    """
    ensure_schema()
    # Começa pelo filtro da aba; visão desconhecida cai em "all". Os demais filtros são somados com AND
    where = [_VIEW_WHERE.get(view, _VIEW_WHERE["all"])]
    params: dict = {}  # valores vão por parâmetro (nunca colados no texto do SQL)
    if agent:
        where.append("agent = %(agent)s")
        params["agent"] = agent
    if kind:
        where.append("kind = %(kind)s")
        params["kind"] = kind
    if read is True:
        where.append("read_at IS NOT NULL")
    elif read is False:
        where.append("read_at IS NULL")
    # Paginação por cursor: "traga os anteriores ao último id que você já viu"
    if cursor:
        where.append("id < %(cursor)s")
        params["cursor"] = cursor
    limit = max(1, min(int(limit), 100))  # entre 1 e 100 itens por página
    params["lim"] = limit + 1  # pedimos 1 a mais só para saber se existe próxima página
    rows = run_select(
        f"SELECT {_LIST_COLUMNS} FROM notifications WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT %(lim)s",
        params,
    )
    tem_mais = len(rows) > limit
    rows = rows[:limit]  # descarta o item "sentinela" extra
    return {
        "items": [_row(r) for r in rows],
        # Só devolve cursor se houver mais; o front o reenvia para pedir a página seguinte
        "next_cursor": rows[-1]["id"] if tem_mais and rows else None,
    }


def dedup_exists(dedup_key: str) -> bool:
    """Dizer se um aviso com esta `dedup_key` já foi gravado.

    Usado por quem não quer REENVIAR pelos canais um aviso que já saiu (ex.: o alerta de
    orçamento, que antes repetia a mesma mensagem todo dia).

    Args:
        dedup_key: Chave de deduplicação do aviso.

    Returns:
        `True` se já existe um aviso com essa chave.
    """
    ensure_schema()
    rows = run_select(
        "SELECT 1 FROM notifications WHERE dedup_key = %(k)s LIMIT 1", {"k": dedup_key}
    )
    return bool(rows)


def id_by_dedup(dedup_key: str) -> int | None:
    """Achar o id do aviso gravado com esta `dedup_key`.

    Args:
        dedup_key: Chave de deduplicação do aviso.

    Returns:
        O id do aviso, ou `None` se não existe.
    """
    ensure_schema()
    rows = run_select(
        "SELECT id FROM notifications WHERE dedup_key = %(k)s LIMIT 1", {"k": dedup_key}
    )
    return rows[0]["id"] if rows else None


def get(notification_id: int) -> dict | None:
    """Um aviso inteiro (com o corpo), ou `None`."""
    ensure_schema()
    rows = run_select(
        f"SELECT {_LIST_COLUMNS}, body, source_ref FROM notifications WHERE id = %(id)s",
        {"id": notification_id},
    )
    return _row(rows[0], with_body=True) if rows else None


def set_state(
    notification_id: int, *, read: bool | None = None, archived: bool | None = None
) -> dict | None:
    """Marca como lida/não lida e/ou arquiva/desarquiva. Devolve o aviso atualizado, ou `None`."""
    ensure_schema()
    # Pedaços do UPDATE; só entram os campos pedidos (None = não mexer)
    sets: list[str] = []
    # COALESCE mantém a data original se já estava lida/arquivada (não "renova" o carimbo)
    if read is True:
        sets.append("read_at = COALESCE(read_at, NOW())")
    elif read is False:
        sets.append("read_at = NULL")
    if archived is True:
        sets.append("archived_at = COALESCE(archived_at, NOW())")
    elif archived is False:
        sets.append("archived_at = NULL")
    if sets:  # nada pedido = nada a gravar
        with get_conn() as conn, conn.cursor() as cur:
            cur.execute(f"UPDATE notifications SET {', '.join(sets)} WHERE id = %s", (notification_id,))
    return get(notification_id)  # devolve o aviso já atualizado (ou None se o id não existe)


def bulk(
    action: str,
    *,
    ids: list[int] | None = None,
    view: str | None = None,
    agent: str | None = None,
) -> list[int]:
    """Ação em lote. Devolve os ids que mudaram de fato (o front usa para o "Desfazer").

    Args:
        action: um de `BULK_ACTIONS`.
        ids: avisos explícitos. Se vier vazio, vale o filtro de `view`/`agent`.
        view: visão a atingir quando não há `ids` (ex.: "marcar todas como lidas" na aba Não lidas).
        agent: restringe a um agente.
    """
    # Erro de programação (não de usuário): ação fora da lista fechada
    if action not in BULK_ACTIONS:
        raise ValueError(f"ação desconhecida: {action!r}")
    ensure_schema()

    # Para cada ação: o que gravar (efeito) e quais linhas valem a pena mexer (condicao).
    # A condição evita "mudar" o que já está no estado desejado — assim o retorno lista só o que mudou de fato.
    efeito, condicao = {
        "read": ("read_at = NOW()", "read_at IS NULL"),
        "unread": ("read_at = NULL", "read_at IS NOT NULL"),
        "archive": ("archived_at = NOW()", "archived_at IS NULL"),
        "unarchive": ("archived_at = NULL", "archived_at IS NOT NULL"),
        "archive_read": ("archived_at = NOW()", "archived_at IS NULL AND read_at IS NOT NULL"),
    }[action]

    where = [condicao]
    params: dict = {}
    if ids:  # ids explícitos têm prioridade sobre qualquer visão
        where.append("id = ANY(%(ids)s)")
        params["ids"] = [int(i) for i in ids]
    else:
        # "Arquivar lidos" sem visão vale para tudo; as demais ações sem visão assumem a aba "all"
        if view or action != "archive_read":
            where.append(_VIEW_WHERE.get(view or "all", _VIEW_WHERE["all"]))
        if agent:
            where.append("agent = %(agent)s")
            params["agent"] = agent

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            # efeito/condições vêm de tabelas fixas acima (nunca do usuário); valores vão em params
            f"UPDATE notifications SET {efeito} WHERE {' AND '.join(where)} RETURNING id",
            params,
        )
        return [r[0] for r in cur.fetchall()]


def unread_count() -> dict:
    """Quantas não lidas (fora do arquivo).

    `total`/`by_agent` contam só notificações (o sino); as newsletters não lidas vêm à parte em `newsletters`.
    """
    ensure_schema()
    rows = run_select(
        """
        SELECT agent, kind = 'newsletter' AS is_news, COUNT(*)::int AS n FROM notifications
         WHERE archived_at IS NULL AND read_at IS NULL
         GROUP BY agent, is_news
        """
    )
    by_agent: dict[str, int] = {}  # não lidas por agente (alimenta as bolinhas do sino)
    newsletters = 0  # newsletters contam à parte, fora do total do sino
    for r in rows:
        if r["is_news"]:
            newsletters += r["n"]
        else:
            by_agent[r["agent"]] = by_agent.get(r["agent"], 0) + r["n"]
    return {"total": sum(by_agent.values()), "by_agent": by_agent, "newsletters": newsletters}


def purge(*, reminder_days: int = 7, archived_days: int = 180) -> dict:
    """Limpeza diária: lembretes lidos há mais de N dias vão para o arquivo; arquivados muito antigos saem.

    Newsletters e digests ficam até o usuário arquivar.
    """
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        # Passo 1: lembretes já lidos há mais de N dias vão para o arquivo (ainda recuperáveis)
        cur.execute(
            """
            UPDATE notifications SET archived_at = NOW()
             WHERE kind IN ('reminder', 'kaguya_review_reminder')
               AND archived_at IS NULL AND read_at IS NOT NULL
               AND read_at < NOW() - make_interval(days => %s)
            """,
            (reminder_days,),
        )
        arquivados = cur.rowcount  # quantas linhas o passo 1 mexeu
        # Passo 2: o que está arquivado há muito tempo é apagado de vez
        cur.execute(
            "DELETE FROM notifications WHERE archived_at < NOW() - make_interval(days => %s)",
            (archived_days,),
        )
        apagados = cur.rowcount
    return {"archived": arquivados, "deleted": apagados}
