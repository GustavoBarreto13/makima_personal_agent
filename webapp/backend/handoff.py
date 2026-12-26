"""Continuar em outro aparelho (spec 093, história 12): guarda a tela enviada até o destino responder.

O destino sempre pergunta antes de abrir. Cada envio vale 24 horas e só pode ser respondido uma vez, mesmo com
dois toques ao mesmo tempo: quem decide é o `UPDATE` com a situação esperada.

Usage:
    from webapp.backend import handoff
    handoff.create(email, "id-do-pc", "PC", "id-do-celular", "/kurisu/nota/abc", "Nota")
"""

import re
import uuid

from agents.db import run_dml, run_select

# Resposta → (situação que precisa valer agora, situação nova, quem pode responder).
_ANSWERS = {
    "accept": ("pending", "accepted", "to_device"),
    "refuse": ("pending", "refused", "to_device"),
    "reopen": ("refused", "pending", "to_device"),
    "cancel": ("pending", "cancelled", "from_device"),
}


def is_screen(path: str) -> bool:
    """Dizer se o caminho é uma tela da Makima, e não outro site, a API ou o login.

    Example:
        >>> is_screen("/kurisu/nota/abc"), is_screen("//outro.com"), is_screen("/api/tasks")
        (True, False, False)
    """
    # "//site" e "/\\site" viram outro endereço quando o navegador interpreta.
    return bool(re.match(r"^/(?![/\\])[^\\\x00-\x1f]*$", path)) and not re.match(r"^/(api|auth|mcp|janela)(/|$|\?)", path)


def create(email: str, from_device: str | None, from_name: str, to_device: str, path: str, title: str) -> str:
    """Guardar um envio e devolver o id dele. Aproveita para apagar os envios antigos."""
    run_dml("DELETE FROM device_handoffs WHERE created_at < NOW() - INTERVAL '7 days'")
    handoff_id = uuid.uuid4().hex
    run_dml(
        """INSERT INTO device_handoffs (id, email, from_device, from_name, to_device, path, title)
        VALUES (%(id)s, %(email)s, %(src)s, %(name)s, %(dst)s, %(path)s, %(title)s)""",
        {"id": handoff_id, "email": email, "src": from_device, "name": from_name, "dst": to_device,
         "path": path, "title": title},
    )
    return handoff_id


def pending_and_sent(device_id: str | None) -> dict:
    """Listar o que espera resposta neste aparelho e a situação do que ele enviou.

    Args:
        device_id: Aparelho que pergunta; vazio no navegador comum.

    Returns:
        `{"incoming": [...], "sent": [...]}`. Envio vencido sai de `incoming` e aparece em `sent` como `expired`.
    """
    if not device_id:
        return {"incoming": [], "sent": []}
    incoming = run_select(
        """SELECT id, from_name, path, title FROM device_handoffs
        WHERE to_device = %(d)s AND status = 'pending' AND expires_at > NOW() ORDER BY created_at""",
        {"d": device_id},
    )
    sent = run_select(
        """SELECT h.id, d.name AS to_name, h.title,
            CASE WHEN h.status = 'pending' AND h.expires_at <= NOW() THEN 'expired' ELSE h.status END AS status
        FROM device_handoffs h JOIN mobile_devices d ON d.id = h.to_device
        WHERE h.from_device = %(d)s AND h.created_at > NOW() - INTERVAL '2 days' ORDER BY h.created_at DESC""",
        {"d": device_id},
    )
    return {"incoming": incoming, "sent": sent}


def answer(handoff_id: str, reply: str, email: str, device_id: str | None) -> bool:
    """Responder a um envio.

    Args:
        handoff_id: Envio respondido.
        reply: `accept`, `refuse`, `reopen` ou `cancel`.
        email: Conta de quem responde.
        device_id: Aparelho que responde; vazio no navegador, que só pode cancelar o que ele mesmo enviou.

    Returns:
        `False` se já foi respondido, venceu ou não cabe a este aparelho responder.
    """
    now, new, owner = _ANSWERS[reply]
    return run_dml(
        f"""UPDATE device_handoffs SET status = %(new)s, answered_at = NOW()
        WHERE id = %(id)s AND email = %(email)s AND status = %(now)s AND expires_at > NOW()
          AND {owner} IS NOT DISTINCT FROM %(d)s""",
        {"id": handoff_id, "email": email, "now": now, "new": new, "d": device_id},
    ) > 0


def refuse_all(device_id: str) -> None:
    """Recusar o que esperava um aparelho que acabou de ser desconectado."""
    run_dml("UPDATE device_handoffs SET status = 'refused', answered_at = NOW() WHERE to_device = %(d)s AND status = 'pending' AND expires_at > NOW()",
            {"d": device_id})


def warn_phone(device_id: str) -> None:
    """Avisar o celular. O texto passa pelo Google, então não diz qual é a tela."""
    from scheduler.notify_channels import push_to_device

    push_to_device(device_id, "Continuar aqui?", "Uma tela foi enviada para este aparelho.")
