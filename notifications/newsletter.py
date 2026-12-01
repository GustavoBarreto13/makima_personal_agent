"""Remetentes de newsletter: ocultar na central e descadastrar de verdade (spec 078).

- **Ocultar**: o remetente (`newsletter_senders.hidden_at`) deixa de gerar avisos; só vale na Makima.
- **Descadastrar**: usa o cabeçalho `List-Unsubscribe` do último e-mail.
  - Com `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (RFC 8058) e URL https, o servidor faz o POST
    por conta própria (`action="done"`).
  - Só URL https, ou só `mailto:`, ou se o POST falhar: devolve `action="open"` + o link para o front abrir
    (a Lucy é somente leitura — a Makima nunca envia e-mail).
  - Em todos os casos o remetente fica oculto e marcado como descadastrado.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import socket
from urllib.parse import urlparse

import requests

from agents.db import get_conn, run_select
from notifications.schema import ensure_schema

log = logging.getLogger("notifications.newsletter")

_TIMEOUT = 10
_ANGLE_RE = re.compile(r"<([^>]+)>")


def parse_list_unsubscribe(value: str | None) -> dict[str, list[str]]:
    """Separa o cabeçalho `List-Unsubscribe` (`<https://…>, <mailto:…>`) em `{"https": [...], "mailto": [...]}`."""
    out: dict[str, list[str]] = {"https": [], "mailto": []}
    for item in _ANGLE_RE.findall(value or ""):
        item = item.strip()
        low = item.lower()
        if low.startswith("https://"):
            out["https"].append(item)
        elif low.startswith("mailto:"):
            out["mailto"].append(item)
    return out


def is_safe_https_url(url: str) -> bool:
    """`True` só para https cujo host resolve apenas para endereços públicos (barra SSRF: IP privado, loopback…)."""
    try:
        partes = urlparse(url)
        if partes.scheme != "https" or not partes.hostname:
            return False
        infos = socket.getaddrinfo(partes.hostname, partes.port or 443, proto=socket.IPPROTO_TCP)
        enderecos = {info[4][0] for info in infos}
        return bool(enderecos) and all(ipaddress.ip_address(a).is_global for a in enderecos)
    except (OSError, ValueError):
        return False


def upsert_sender(
    from_addr: str,
    from_name: str | None = None,
    list_id: str | None = None,
    list_unsubscribe: str | None = None,
    list_unsubscribe_post: bool = False,
) -> dict:
    """Registra/atualiza o remetente e devolve `{"id", "hidden"}`. Os cabeçalhos novos só substituem os antigos se vierem preenchidos."""
    ensure_schema()
    addr = (from_addr or "").strip().lower()
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO newsletter_senders (from_addr, from_name, list_id, list_unsubscribe,
                                            list_unsubscribe_post, last_seen_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
            ON CONFLICT (from_addr) DO UPDATE SET
                from_name             = COALESCE(NULLIF(EXCLUDED.from_name, ''), newsletter_senders.from_name),
                list_id               = COALESCE(NULLIF(EXCLUDED.list_id, ''), newsletter_senders.list_id),
                list_unsubscribe      = COALESCE(NULLIF(EXCLUDED.list_unsubscribe, ''), newsletter_senders.list_unsubscribe),
                list_unsubscribe_post = EXCLUDED.list_unsubscribe_post OR newsletter_senders.list_unsubscribe_post,
                last_seen_at          = NOW()
            RETURNING id, hidden_at IS NOT NULL
            """,
            (addr, from_name or "", list_id or "", list_unsubscribe or "", bool(list_unsubscribe_post)),
        )
        sender_id, hidden = cur.fetchone()
    return {"id": sender_id, "hidden": hidden}


def list_senders() -> list[dict]:
    """Remetentes com a quantidade de edições guardadas e o estado (ativa / oculta / descadastrada)."""
    ensure_schema()
    rows = run_select(
        """
        SELECT s.id, s.from_addr, s.from_name, s.list_id, s.list_unsubscribe, s.list_unsubscribe_post,
               s.hidden_at, s.unsubscribed_at, s.last_seen_at,
               (SELECT COUNT(*)::int FROM notifications n WHERE n.sender_id = s.id) AS editions
          FROM newsletter_senders s
         ORDER BY s.last_seen_at DESC
        """
    )
    out = []
    for r in rows:
        estado = "unsubscribed" if r["unsubscribed_at"] else "hidden" if r["hidden_at"] else "active"
        out.append({
            "id": r["id"],
            "from_addr": r["from_addr"],
            "from_name": r["from_name"] or r["from_addr"],
            "can_unsubscribe": bool(r["list_unsubscribe"]),
            "state": estado,
            "editions": r["editions"],
            "last_seen_at": r["last_seen_at"].isoformat() if r["last_seen_at"] else None,
        })
    return out


def set_hidden(sender_id: int, hidden: bool) -> bool:
    """Oculta (ou volta a exibir) o remetente. Voltar a exibir também limpa o "descadastrado"."""
    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        if hidden:
            cur.execute("UPDATE newsletter_senders SET hidden_at = COALESCE(hidden_at, NOW()) WHERE id = %s", (sender_id,))
        else:
            cur.execute("UPDATE newsletter_senders SET hidden_at = NULL, unsubscribed_at = NULL WHERE id = %s", (sender_id,))
        return cur.rowcount > 0


def unsubscribe(sender_id: int) -> dict:
    """Descadastra o remetente.

    Returns:
        `{"action": "done" | "open" | "none", "url"?: str, "message": str}`.
        `None`-like quando o remetente não existe: `{"action": "missing"}`.
    """
    ensure_schema()
    rows = run_select(
        "SELECT list_unsubscribe, list_unsubscribe_post FROM newsletter_senders WHERE id = %(id)s",
        {"id": sender_id},
    )
    if not rows:
        return {"action": "missing", "message": "Remetente não encontrado."}

    links = parse_list_unsubscribe(rows[0]["list_unsubscribe"])
    resultado: dict

    if links["https"] and rows[0]["list_unsubscribe_post"] and is_safe_https_url(links["https"][0]):
        try:
            resp = requests.post(
                links["https"][0],
                data={"List-Unsubscribe": "One-Click"},
                allow_redirects=False,
                timeout=_TIMEOUT,
            )
            if 200 <= resp.status_code < 300:
                resultado = {"action": "done", "message": "Descadastro enviado ao remetente."}
            else:
                log.warning("One-click devolveu %s para o remetente %s", resp.status_code, sender_id)
                resultado = {"action": "open", "url": links["https"][0],
                             "message": "O remetente não aceitou o descadastro automático; abra o link para concluir."}
        except requests.RequestException as exc:
            log.warning("One-click falhou para o remetente %s: %s", sender_id, exc)
            resultado = {"action": "open", "url": links["https"][0],
                         "message": "Não consegui falar com o remetente; abra o link para concluir."}
    elif links["https"]:
        resultado = {"action": "open", "url": links["https"][0],
                     "message": "Abra o link para concluir o descadastro."}
    elif links["mailto"]:
        resultado = {"action": "open", "url": links["mailto"][0],
                     "message": "Envie o e-mail de descadastro que vai abrir."}
    else:
        resultado = {"action": "none", "message": "Este e-mail não trazia opção de descadastro; só ocultei."}

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(
            """
            UPDATE newsletter_senders
               SET hidden_at = COALESCE(hidden_at, NOW()), unsubscribed_at = COALESCE(unsubscribed_at, NOW())
             WHERE id = %s
            """,
            (sender_id,),
        )
    return resultado
