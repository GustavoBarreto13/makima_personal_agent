"""Continuar em outro aparelho (specs 093 e 103): guarda a tela ou o conteúdo enviado até o destino responder.

O destino sempre pergunta antes de abrir. Cada envio vale 24 horas e só pode ser respondido uma vez, mesmo com
dois toques ao mesmo tempo: quem decide é o `UPDATE` com a situação esperada.

Conteúdo (link, texto, arquivo) já está na caixa de entrada quando é enviado. Sem resposta, ele só continua lá.

Usage:
    from webapp.backend import handoff
    handoff.create(email, "id-do-pc", "PC", "id-do-celular", "/kurisu/nota/abc", "Nota")
"""

import re
import uuid

from agents.db import get_conn, run_dml, run_select

# Resposta → (situação que precisa valer agora, situação nova, quem pode responder).
_ANSWERS = {
    "accept": ("pending", "accepted", "to_device"),
    "save": ("pending", "saved", "to_device"),
    "unsave": ("saved", "pending", "to_device"),
    "refuse": ("pending", "refused", "to_device"),
    "reopen": ("refused", "pending", "to_device"),
    "cancel": ("pending", "cancelled", "from_device"),
}

_ready = False


def ensure_schema() -> None:
    """Criar as colunas da spec 103 uma vez por processo (o primeiro deploy não depende do setup de schemas)"""
    global _ready
    if _ready:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """ALTER TABLE device_handoffs ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'screen',
                ADD COLUMN IF NOT EXISTS inbox_id TEXT;
            ALTER TABLE device_handoffs DROP CONSTRAINT IF EXISTS device_handoffs_status_check;
            ALTER TABLE device_handoffs ADD CONSTRAINT device_handoffs_status_check
                CHECK (status IN ('pending', 'accepted', 'refused', 'cancelled', 'saved'));
            ALTER TABLE mobile_devices ADD COLUMN IF NOT EXISTS accepts_items BOOLEAN NOT NULL DEFAULT TRUE,
                ADD COLUMN IF NOT EXISTS accepts_push BOOLEAN NOT NULL DEFAULT TRUE,
                ADD COLUMN IF NOT EXISTS only_active BOOLEAN NOT NULL DEFAULT FALSE,
                ADD COLUMN IF NOT EXISTS active_at TIMESTAMPTZ""")
    _ready = True


def is_screen(path: str) -> bool:
    """Dizer se o caminho é uma tela da Makima, e não outro site, a API ou o login.

    Example:
        >>> is_screen("/kurisu/nota/abc"), is_screen("//outro.com"), is_screen("/api/tasks")
        (True, False, False)
    """
    # "//site" e "/\\site" viram outro endereço quando o navegador interpreta.
    return bool(re.match(r"^/(?![/\\])[^\\\x00-\x1f]*$", path)) and not re.match(r"^/(api|auth|mcp|janela)(/|$|\?)", path)


def create(email: str, from_device: str | None, from_name: str, to_device: str, path: str, title: str,
           inbox_id: str | None = None) -> str:
    """Guardar um envio e devolver o id dele. Com `inbox_id`, é um conteúdo da caixa. Aproveita para apagar os envios antigos."""
    ensure_schema()
    run_dml("DELETE FROM device_handoffs WHERE created_at < NOW() - INTERVAL '7 days'")
    handoff_id = uuid.uuid4().hex
    run_dml(
        """INSERT INTO device_handoffs (id, email, from_device, from_name, to_device, path, title, kind, inbox_id)
        VALUES (%(id)s, %(email)s, %(src)s, %(name)s, %(dst)s, %(path)s, %(title)s, %(kind)s, %(inbox)s)""",
        {"id": handoff_id, "email": email, "src": from_device, "name": from_name, "dst": to_device,
         "path": path, "title": title, "kind": "item" if inbox_id else "screen", "inbox": inbox_id},
    )
    return handoff_id


def pending_and_sent(device_id: str | None) -> dict:
    """Listar o que espera resposta neste aparelho e a situação do que ele enviou.

    Args:
        device_id: Aparelho que pergunta; vazio no navegador comum.

    Returns:
        `{"incoming": [...], "sent": [...]}`. Envio vencido sai de `incoming` e aparece em `sent` como `expired`; se era um
        conteúdo, como `saved`, porque ele continua na caixa. Item de saúde vem sem título, com `private`. `gone` = apagado.
    """
    if not device_id:
        return {"incoming": [], "sent": []}
    ensure_schema()
    from webapp.backend import inbox_store

    inbox_store.ensure_table()
    incoming = run_select(
        """SELECT h.id, h.from_name, h.path, h.kind, h.inbox_id, COALESCE(i.private, FALSE) AS private,
            CASE WHEN i.private THEN '' ELSE COALESCE(NULLIF(i.title, ''), h.title) END AS title,
            h.kind = 'item' AND (i.id IS NULL OR i.status = 'deleted') AS gone
        FROM device_handoffs h LEFT JOIN inbox_items i ON i.id = h.inbox_id
        WHERE h.to_device = %(d)s AND h.status = 'pending' AND h.expires_at > NOW() ORDER BY h.created_at""",
        {"d": device_id},
    )
    sent = run_select(
        """SELECT h.id, d.name AS to_name, h.title, h.kind,
            CASE WHEN h.status <> 'pending' OR h.expires_at > NOW() THEN h.status WHEN h.kind = 'item' THEN 'saved' ELSE 'expired' END AS status
        FROM device_handoffs h JOIN mobile_devices d ON d.id = h.to_device
        WHERE h.from_device = %(d)s AND h.created_at > NOW() - INTERVAL '2 days' ORDER BY h.created_at DESC""",
        {"d": device_id},
    )
    return {"incoming": incoming, "sent": sent}


def answer(handoff_id: str, reply: str, email: str, device_id: str | None) -> bool:
    """Responder a um envio.

    Args:
        handoff_id: Envio respondido.
        reply: `accept`, `save`, `refuse`, `reopen` ou `cancel`.
        email: Conta de quem responde.
        device_id: Aparelho que responde; vazio no navegador, que só pode cancelar o que ele mesmo enviou.

    Returns:
        `False` se já foi respondido, venceu ou não cabe a este aparelho responder.
    """
    now, new, owner = _ANSWERS[reply]
    ensure_schema()
    return run_dml(
        f"""UPDATE device_handoffs SET status = %(new)s, answered_at = NOW()
        WHERE id = %(id)s AND email = %(email)s AND status = %(now)s AND expires_at > NOW()
          AND (%(new)s <> 'saved' OR kind = 'item') AND {owner} IS NOT DISTINCT FROM %(d)s""",
        {"id": handoff_id, "email": email, "now": now, "new": new, "d": device_id},
    ) > 0


def refuse_all(device_id: str) -> None:
    """Encerrar o que esperava um aparelho que acabou de ser desconectado, e o que ele enviou."""
    run_dml("UPDATE device_handoffs SET status = 'cancelled', answered_at = NOW() WHERE from_device = %(d)s AND status = 'pending'", {"d": device_id})
    run_dml("UPDATE device_handoffs SET status = 'refused', answered_at = NOW() WHERE to_device = %(d)s AND status = 'pending' AND expires_at > NOW()",
            {"d": device_id})


def warn_phone(device_id: str) -> None:
    """Avisar o celular. O texto passa pelo Google, então não diz o que é. Com o app aberto, ele só confere na hora."""
    from scheduler.notify_channels import push_to_device

    push_to_device(device_id, "Continuar aqui?", "Algo foi enviado para este aparelho.", {"kind": "handoff"})


# ── O que cada aparelho aceita ────────────────────────────────────────────────

FIELDS = ("name", "accepts_items", "accepts_push")


def edit_device(email: str, device_id: str, changes: dict) -> dict | None:
    """Mudar o nome ou uma permissão de um aparelho.

    Args:
        email: Conta.
        device_id: Aparelho.
        changes: Só os campos de `FIELDS` que mudam.

    Returns:
        Os valores de antes, para o Desfazer, ou `None` se o aparelho não é desta conta.
    """
    ensure_schema()
    where = {"id": device_id, "e": email}
    rows = run_select(f"SELECT {', '.join(FIELDS)} FROM mobile_devices WHERE id = %(id)s AND email = %(e)s AND revoked_at IS NULL", where)
    if not rows:
        return None
    changes = {k: v for k, v in changes.items() if k in FIELDS}
    if changes:
        run_dml(f"UPDATE mobile_devices SET {', '.join(f'{k} = %({k})s' for k in changes)} WHERE id = %(id)s AND email = %(e)s", {**where, **changes})
    return {k: rows[0][k] for k in changes}


def only_active(email: str) -> bool:
    """Dizer se a conta pediu avisos só no aparelho em uso"""
    # Lido pelo JSON da linha: a lista de aparelhos funciona mesmo num banco ainda sem a coluna.
    return bool(run_select("SELECT 1 FROM mobile_devices d WHERE email = %(e)s AND (to_jsonb(d)->>'only_active')::boolean AND revoked_at IS NULL LIMIT 1", {"e": email}))


def set_only_active(email: str, on: bool) -> None:
    """Ligar ou desligar para a conta toda. Desligar apaga a hora do último uso."""
    ensure_schema()
    run_dml("UPDATE mobile_devices SET only_active = %(on)s, active_at = NULL WHERE email = %(e)s AND revoked_at IS NULL", {"e": email, "on": on})


def mark_active(email: str, device_id: str | None) -> None:
    """Anotar que este aparelho está em uso agora. Sem a opção ligada, nada é gravado (FR-010)."""
    if device_id and only_active(email):
        run_dml("UPDATE mobile_devices SET active_at = NOW() WHERE id = %(d)s AND email = %(e)s", {"d": device_id, "e": email})
