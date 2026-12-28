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
    "id, kind, agent, title, summary, body_format, link, sender_id, created_at, read_at, archived_at, subject, resolved_at, action"
)

# Botões que pedem uma decisão: só estes sobem para o destaque da Central (FR-007).
DECISIONS = ("nami_accept", "nami_paid", "complete")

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
        "subject": r.get("subject"),
        "resolved": r.get("resolved_at") is not None,
        # Ainda espera uma resposta? O botão do aviso e a tela da Central usam o mesmo critério.
        "decision": r.get("resolved_at") is None and any(a in DECISIONS for a in (r.get("action") or {}).get("actions", [])),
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
    subject: str | None = None,
) -> int | None:
    """Grava um aviso na central.

    O corpo é sanitizado aqui — quem chama manda o texto bruto. `dedup_key` repetido não grava de novo.
    `action` diz o que os botões podem fazer: `{"kind", "id", "actions"}` (spec 093).
    `subject` é o item de que o aviso fala (`task:42`): avisos do mesmo item andam juntos (spec 100).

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
                                       source_ref, sender_id, dedup_key, action, subject)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                subject,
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
    subject: str | None = None,
    state: str | None = None,
    group: bool = False,
    limit: int = 40,
    cursor: int | None = None,
) -> dict:
    """Lista paginada por cursor (id decrescente), sem o corpo.

    `read=False` traz só as não lidas e `read=True` só as lidas; `None` não filtra por leitura.
    `state`: `open` (não resolvidas), `decision` (esperam uma resposta) ou `archived`.
    `group=True` traz só o aviso mais novo de cada assunto, com `more` = quantos outros há dele nesta visão.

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
    if subject:
        where.append("subject = %(subject)s")
        params["subject"] = subject
    if state == "archived":
        where[0] = _VIEW_WHERE["archived"]
    elif state in ("open", "decision"):
        where.append("resolved_at IS NULL")
    if state == "decision":
        where.append("action->'actions' ?| %(decisions)s")
        params["decisions"] = list(DECISIONS)
    more = "0"
    if group:
        # O mais novo do assunto representa os outros. Os filtros valem dos dois lados: um lido não esconde um não lido.
        same = " AND ".join(where)
        more = f"(SELECT COUNT(*) FROM notifications o WHERE o.subject = n.subject AND o.id < n.id AND {same})"
        where.append(f"(subject IS NULL OR id = (SELECT MAX(o.id) FROM notifications o WHERE o.subject = n.subject AND {same}))")
    # Paginação por cursor: "traga os anteriores ao último id que você já viu"
    if cursor:
        where.append("id < %(cursor)s")
        params["cursor"] = cursor
    limit = max(1, min(int(limit), 100))  # entre 1 e 100 itens por página
    params["lim"] = limit + 1  # pedimos 1 a mais só para saber se existe próxima página
    rows = run_select(
        f"SELECT {_LIST_COLUMNS}, {more} AS more FROM notifications n WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT %(lim)s",
        params,
    )
    tem_mais = len(rows) > limit
    rows = rows[:limit]  # descarta o item "sentinela" extra
    return {
        "items": [{**_row(r), "more": int(r.get("more") or 0)} for r in rows],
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


def resolve(*subjects: str) -> int:
    """Marcar como resolvidos todos os avisos de um item e tirá-los dos celulares (spec 100).

    O aviso não some da Central: fica lido. Sem nenhum aviso aberto do assunto, não faz nada e não chama o Google.

    Args:
        subjects: Assuntos, como `task:42`.

    Returns:
        Quantos avisos mudaram.
    """
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE notifications SET resolved_at = NOW(), read_at = COALESCE(read_at, NOW()), remind_at = NULL "
            "WHERE subject = ANY(%s) AND resolved_at IS NULL RETURNING subject", (list(subjects),))
        changed = [r[0] for r in cur.fetchall()]
    if changed:
        from notifications.withdraw import withdraw

        for subject in set(changed):
            withdraw(subject)
    return len(changed)


def reopen(*subjects: str) -> int:
    """Desfazer `resolve`: os avisos do item voltam a esperar resposta (continuam lidos)"""
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE notifications SET resolved_at = NULL WHERE subject = ANY(%s) AND resolved_at IS NOT NULL", (list(subjects),))
        return cur.rowcount


def snooze(notification_id: int, minutes: int = 60) -> str:
    """Guardar o "Lembrar depois" de um aviso. Só vale uma vez e não muda a data do item (FR-006).

    Returns:
        `ok`, `again` (já estava marcado ou já repetiu), `done` (resolvido ou arquivado) ou `missing`.
    """
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE notifications SET remind_at = NOW() + make_interval(mins => %s) WHERE id = %s AND remind_at IS NULL "
            "AND reminded_at IS NULL AND resolved_at IS NULL AND archived_at IS NULL", (minutes, notification_id))
        if cur.rowcount:
            return "ok"
        cur.execute("SELECT resolved_at IS NOT NULL OR archived_at IS NOT NULL FROM notifications WHERE id = %s", (notification_id,))
        row = cur.fetchone()
    return "missing" if row is None else "done" if row[0] else "again"


def unsnooze(notification_id: int) -> bool:
    """Desfazer o "Lembrar depois", se ele ainda não repetiu"""
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE notifications SET remind_at = NULL WHERE id = %s AND remind_at IS NOT NULL", (notification_id,))
        return cur.rowcount > 0


def claim_reminders() -> list[dict]:
    """Pegar os avisos cuja hora de repetir chegou. Pegar e marcar são o mesmo comando, então cada um sai uma vez só.

    Returns:
        `[{"id", "kind", "agent", "title", "summary", "link", "subject", "action"}]`.
    """
    import psycopg2.extras

    ensure_schema()
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "UPDATE notifications SET remind_at = NULL, reminded_at = NOW() WHERE remind_at <= NOW() AND resolved_at IS NULL "
            "AND archived_at IS NULL RETURNING id, kind, agent, title, summary, link, subject, action")
        return [dict(r) for r in cur.fetchall()]


def hold(notification_id: int, minutes: int, push: dict) -> bool:
    """Segurar o push de um aviso: a pessoa está no computador, que já o mostra (spec 103).

    Args:
        notification_id: Aviso gravado.
        minutes: Quanto esperar por uma resposta.
        push: O que mandar ao celular depois, sem o token dos botões.
    """
    import json

    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("UPDATE notifications SET held_until = NOW() + make_interval(mins => %s), held_push = %s WHERE id = %s",
                    (minutes, json.dumps(push), notification_id))
        return cur.rowcount > 0


def claim_held() -> list[dict]:
    """Pegar os avisos segurados que ninguém respondeu. O lido, resolvido ou arquivado enquanto isso é esquecido.

    Returns:
        `[{"id", "kind", "agent", "title", "subject", "action", "push", "waited"}]`; `waited` = minutos desde que o aviso nasceu.
    """
    import psycopg2.extras

    ensure_schema()
    with get_conn() as conn, conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            "WITH due AS (SELECT id, held_push FROM notifications WHERE held_until <= NOW() FOR UPDATE SKIP LOCKED) "
            "UPDATE notifications n SET held_until = NULL, held_push = NULL FROM due WHERE n.id = due.id "
            "RETURNING n.id, n.kind, n.agent, n.title, n.subject, n.action, due.held_push AS push, "
            "EXTRACT(EPOCH FROM NOW() - n.created_at)::int / 60 AS waited, "
            "(n.read_at IS NOT NULL OR n.resolved_at IS NOT NULL OR n.archived_at IS NOT NULL) AS over")
        return [dict(r) for r in cur.fetchall() if not r["over"]]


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
        # Passo 3: escolhas de aparelhos que foram desconectados (spec 100)
        cur.execute("SELECT to_regclass('mobile_devices')")
        if cur.fetchone()[0]:
            cur.execute("DELETE FROM notification_device_prefs p WHERE NOT EXISTS (SELECT 1 FROM mobile_devices d WHERE d.id = p.device_id AND d.revoked_at IS NULL)")
    return {"archived": arquivados, "deleted": apagados}
