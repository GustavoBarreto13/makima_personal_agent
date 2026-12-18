"""Gerar o Conselho do Dia pedindo ao Hermes (botão do app) — com plano B no Gemini (spec 088, Fase 5).

O app não escreve o conselho: manda ao Hermes um pedido curto (sessão própria, sem poluir o chat do dia).
O Hermes, seguindo a skill ``violet-diario``, chama ``preparar_conselho_do_dia`` e ``salvar_conselho_do_dia``.
**A prova de que deu certo é o banco**, não a resposta do Hermes: só vale se ``journal_counsel`` ficou com
``model = 'hermes'`` e ``updated_at`` mais novo que antes do pedido. Qualquer falha (Hermes fora do ar,
demora, não gravou) cai no caminho antigo ``counsel.gerar_conselho`` — o botão nunca fica sem resposta.

Usage:
    from webapp.backend.counsel_via_hermes import gerar_via_hermes
    resultado = gerar_via_hermes("2026-12-18")
"""

from __future__ import annotations

import logging
import time
from typing import Optional

import httpx

from agents.db import run_select
from agents.kurisu import counsel
from webapp.backend import config

log = logging.getLogger(__name__)

# O Hermes escreve com a base consultada: dá tempo, mas não prende o botão para sempre.
_TIMEOUT = httpx.Timeout(10.0, read=170.0)


def _estado(date: str, type_id: int) -> Optional[dict]:
    """Ler (modelo, última atualização) do conselho do dia, ou ``None`` se ainda não existe."""
    linhas = run_select(
        """SELECT c.model, c.updated_at FROM journal_counsel c JOIN journal_pages p ON p.id = c.page_id
           WHERE p.date = %(d)s AND p.type_id = %(t)s""",
        {"d": date, "t": type_id},
    )
    return dict(linhas[0]) if linhas else None


def _pedir_ao_hermes(date: str) -> None:
    """Mandar o pedido ao Hermes e esperar a resposta (o texto dela não é usado: o banco é a prova).

    Raises:
        RuntimeError: Se o Hermes responder com erro HTTP.
        httpx.HTTPError: Em falha de rede ou tempo esgotado.
    """
    pedido = (
        f"Gere o Conselho do Dia de {date} seguindo a skill violet-diario: chame preparar_conselho_do_dia(date='{date}'), "
        f"escreva o conselho e grave com salvar_conselho_do_dia(date='{date}', ...). Não responda com o texto, só confirme."
    )
    headers = {"Content-Type": "application/json",
               # Sessão própria por dia e por tentativa: não mistura com o chat do app.
               "X-Hermes-Session-Id": f"app-conselho:{date}:{int(time.time())}"}
    if config.HERMES_API_KEY:
        headers["Authorization"] = f"Bearer {config.HERMES_API_KEY}"
    resp = httpx.post(
        f"{config.HERMES_API_URL}/v1/chat/completions", headers=headers, timeout=_TIMEOUT,
        json={"model": config.HERMES_API_MODEL, "messages": [{"role": "user", "content": pedido}], "stream": False},
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Hermes respondeu {resp.status_code}")


def gerar_via_hermes(date: str, type_id: int = 1) -> dict:
    """Gerar o conselho pelo Hermes; se não gravar de verdade, gerar pelo caminho antigo.

    Args:
        date: Dia do conselho (``AAAA-MM-DD``).
        type_id: Tipo de diário (padrão 1).

    Returns:
        O mesmo formato de ``counsel.gerar_conselho``: ``{"status": "ok", "counsel": {...}}`` (com
        ``via`` = ``hermes`` ou ``gemini``) ou ``{"status": "error", "message"}``.
    """
    if not config.HERMES_API_URL:
        return _plano_b(date, type_id, "Hermes não configurado")
    antes = _estado(date, type_id)
    try:
        _pedir_ao_hermes(date)
    except Exception as exc:  # noqa: BLE001 — qualquer falha cai no plano B
        return _plano_b(date, type_id, f"falha ao falar com o Hermes: {exc}")
    depois = _estado(date, type_id)
    gravou = bool(depois and depois.get("model") == "hermes"
                  and (not antes or depois["updated_at"] > antes["updated_at"]))
    if not gravou:
        return _plano_b(date, type_id, "o Hermes não gravou o conselho")
    c = counsel.get_conselho(date, type_id)
    return {"status": "ok", "counsel": {**(c or {}), "via": "hermes"}}


def _plano_b(date: str, type_id: int, motivo: str) -> dict:
    """Caminho antigo (Gemini, 3 passos) quando o Hermes não entregou."""
    log.warning("conselho: plano B (Gemini) — %s", motivo)
    r = counsel.gerar_conselho(date, type_id)
    if r.get("status") == "ok":
        r["counsel"]["via"] = "gemini"
    return r
