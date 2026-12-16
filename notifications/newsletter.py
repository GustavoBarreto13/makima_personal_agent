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

# Segundos de espera máxima ao pedir o descadastro ao servidor do remetente (evita travar a requisição)
_TIMEOUT = 10
# Pega o texto entre "<" e ">" — é assim que o cabeçalho List-Unsubscribe separa seus links
_ANGLE_RE = re.compile(r"<([^>]+)>")


def parse_list_unsubscribe(value: str | None) -> dict[str, list[str]]:
    """Separa o cabeçalho `List-Unsubscribe` (`<https://…>, <mailto:…>`) em `{"https": [...], "mailto": [...]}`."""
    # Dois "baldes": links https (abrimos/chamamos) e mailto (só mostramos ao usuário)
    out: dict[str, list[str]] = {"https": [], "mailto": []}
    # Cada trecho <...> do cabeçalho é um link candidato
    for item in _ANGLE_RE.findall(value or ""):
        item = item.strip()
        low = item.lower()  # minúsculo só para comparar o prefixo; o link guardado mantém a caixa original
        if low.startswith("https://"):
            out["https"].append(item)
        elif low.startswith("mailto:"):
            out["mailto"].append(item)
    return out


def is_safe_https_url(url: str) -> bool:
    """`True` só para https cujo host resolve apenas para endereços públicos (barra SSRF: IP privado, loopback…)."""
    try:
        partes = urlparse(url)
        # Só aceitamos https com host definido; http puro ou links quebrados são recusados
        if partes.scheme != "https" or not partes.hostname:
            return False
        # Resolve o nome do host para IPs de verdade (um host pode apontar para vários)
        infos = socket.getaddrinfo(partes.hostname, partes.port or 443, proto=socket.IPPROTO_TCP)
        enderecos = {info[4][0] for info in infos}  # info[4][0] é o endereço IP de cada resultado
        # SSRF = enganar o servidor para acessar a rede interna; por isso TODO IP precisa ser público (is_global)
        return bool(enderecos) and all(ipaddress.ip_address(a).is_global for a in enderecos)
    except (OSError, ValueError):
        # Falha de DNS ou IP inválido: na dúvida, trata como inseguro
        return False


def upsert_sender(
    from_addr: str,
    from_name: str | None = None,
    list_id: str | None = None,
    list_unsubscribe: str | None = None,
    list_unsubscribe_post: bool = False,
) -> dict:
    """Registra/atualiza o remetente e devolve `{"id", "hidden"}`. Os cabeçalhos novos só substituem os antigos se vierem preenchidos."""
    ensure_schema()  # garante que as tabelas existem (cria sob demanda, uma vez)
    # Endereço em minúsculas e sem espaços: é a chave única do remetente
    addr = (from_addr or "").strip().lower()
    with get_conn() as conn, conn.cursor() as cur:
        # UPSERT: cria o remetente ou, se já existe (mesmo from_addr), só atualiza.
        # COALESCE(NULLIF(novo,''), antigo) = usa o valor novo só se não vier vazio; o flag one-click nunca "desliga".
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
    # A subconsulta conta quantas edições (avisos) cada remetente já tem na central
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
        # Estado único para a tela: descadastrado vence oculto, que vence ativo
        estado = "unsubscribed" if r["unsubscribed_at"] else "hidden" if r["hidden_at"] else "active"
        out.append({
            "id": r["id"],
            "from_addr": r["from_addr"],
            "from_name": r["from_name"] or r["from_addr"],
            # Só dá para descadastrar se o e-mail trouxe o cabeçalho List-Unsubscribe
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
            # COALESCE mantém a data original se já estava oculto (não "renova" o carimbo)
            cur.execute("UPDATE newsletter_senders SET hidden_at = COALESCE(hidden_at, NOW()) WHERE id = %s", (sender_id,))
        else:
            # Reexibir também desfaz o "descadastrado": a pessoa mudou de ideia
            cur.execute("UPDATE newsletter_senders SET hidden_at = NULL, unsubscribed_at = NULL WHERE id = %s", (sender_id,))
        return cur.rowcount > 0  # False = nenhum remetente com esse id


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

    # Caminho 1 (RFC 8058 one-click): o remetente aceita POST automático E o link é https público
    if links["https"] and rows[0]["list_unsubscribe_post"] and is_safe_https_url(links["https"][0]):
        try:
            resp = requests.post(
                links["https"][0],
                data={"List-Unsubscribe": "One-Click"},
                allow_redirects=False,  # não segue redirecionamento: poderia levar a um endereço interno (SSRF)
                timeout=_TIMEOUT,
            )
            if 200 <= resp.status_code < 300:  # qualquer 2xx = remetente aceitou
                resultado = {"action": "done", "message": "Descadastro enviado ao remetente."}
            else:
                log.warning("One-click devolveu %s para o remetente %s", resp.status_code, sender_id)
                resultado = {"action": "open", "url": links["https"][0],
                             "message": "O remetente não aceitou o descadastro automático; abra o link para concluir."}
        except requests.RequestException as exc:  # sem rede, timeout, DNS…
            log.warning("One-click falhou para o remetente %s: %s", sender_id, exc)
            resultado = {"action": "open", "url": links["https"][0],
                         "message": "Não consegui falar com o remetente; abra o link para concluir."}
    elif links["https"]:
        # Caminho 2: só link https (sem one-click) — o usuário abre no navegador para concluir
        resultado = {"action": "open", "url": links["https"][0],
                     "message": "Abra o link para concluir o descadastro."}
    elif links["mailto"]:
        # Caminho 3: só mailto — a Makima nunca envia e-mail (Lucy é somente leitura), então só entrega o link
        resultado = {"action": "open", "url": links["mailto"][0],
                     "message": "Envie o e-mail de descadastro que vai abrir."}
    else:
        # Caminho 4: sem opção de descadastro — só ocultamos da central
        resultado = {"action": "none", "message": "Este e-mail não trazia opção de descadastro; só ocultei."}

    # Em TODOS os casos o remetente fica oculto e marcado como descadastrado (promessa do módulo)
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
