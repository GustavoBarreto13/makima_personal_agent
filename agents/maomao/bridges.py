"""Pontes da Maomao com outros agentes (spec 084).

Regra: a Maomao nunca escreve nas tabelas de outro agente. Aqui só existem leituras
(Violet) e, nas próximas fatias, chamadas às tools públicas da Nami e da Kaguya.

Usage:
    >>> from agents.maomao.bridges import get_violet_day_context
    >>> get_violet_day_context("2026-12-18")  # doctest: +SKIP
    {'available': False, 'emotions': []}
"""

from __future__ import annotations

import logging
from datetime import date

from agents.db import run_select

logger = logging.getLogger(__name__)


def get_violet_day_context(day: date) -> dict:
    """Ler (somente leitura) o que a Violet registrou no dia: emoções e intensidade.

    A Violet não guarda sono nem estresse como números; ela guarda registros emocionais
    (emoção + intensidade 0–10). Devolvemos isso como contexto; sono, estresse e cansaço
    continuam vindo do fallback opcional da própria Maomao.

    Args:
        day: Dia local consultado.

    Returns:
        ``{"available": bool, "emotions": [{"name", "intensity"}]}``. Se a Violet não tem
        nada no dia (ou o banco dela não responde), ``available`` é ``False`` e a lista vem
        vazia — a Maomao nunca insiste nem trava por causa disso.
    """
    try:
        # Junta registro emocional -> página do dia -> nome da emoção.
        rows = run_select(
            """
            SELECT e.name AS name, l.intensity AS intensity
              FROM journal_emotion_logs l
              JOIN journal_pages p ON p.id = l.page_id
              LEFT JOIN journal_emotions e ON e.id = l.emotion_id
             WHERE p.date = %(day)s
             ORDER BY l.created_at
            """,
            {"day": day},
        )
    except Exception:  # noqa: BLE001 — a ponte é opcional: qualquer falha vira "sem dados"
        logger.info("Maomao: contexto da Violet indisponível.", exc_info=True)
        return {"available": False, "emotions": []}

    emotions = [{"name": r.get("name") or "", "intensity": r.get("intensity")} for r in rows]
    return {"available": bool(emotions), "emotions": emotions}


def send_shopping_to_nami(items: list[dict | str], list_name: str = "Mercado") -> dict:
    """Enviar itens de compra para a lista da Nami (a Maomao só usa as tools públicas dela).

    A Nami separa itens por vírgula, então cada item é limpo (sem vírgulas) antes de
    juntar tudo numa frase só. Se já existe outra lista ativa (ex.: "Farmácia") e a
    "Mercado" ainda não existe, ela é criada antes — senão a Nami recusaria o envio.
    Itens que já estão pendentes na lista não duplicam (a própria Nami cuida disso).

    Args:
        items: Itens como dicionário (``name``/``qty``/``unit``) ou texto simples.
        list_name: Nome da lista de destino (padrão ``"Mercado"``).

    Returns:
        ``{"status": "ok", "sent_count", "list_name", "items", "message"}`` ou
        ``{"status": "error", "message"}`` em português.

    Example:
        >>> send_shopping_to_nami([])
        {'status': 'error', 'message': 'Não há itens para enviar para a Nami.'}
    """
    from agents.maomao import models_pure as M  # noqa: PLC0415 — evita ciclo de import

    # Agrupa pelo nome: o mesmo ingrediente em unidades diferentes vira UMA linha ("Arroz (2 xíc + 500g)"),
    # porque a Nami descarta o segundo item de mesmo nome.
    groups: dict[str, dict] = {}
    for item in items or []:
        if isinstance(item, dict):
            name = " ".join(str(item.get("name", "")).replace(",", " ").split())
            part = M.shopping_line({**item, "name": name})[len(name):].strip() if name else ""
        else:
            # Texto solto do MCP ("Arroz 2 xícaras"): separa nome e quantidade como a Nami faz.
            from agents.nami.tools_shopping import _parse_item_text  # noqa: PLC0415

            name, part = _parse_item_text(" ".join(str(item).replace(",", " ").split()))
        if not name:
            continue
        group = groups.setdefault(name.lower(), {"name": name, "parts": []})
        if part and part not in group["parts"]:
            group["parts"].append(part)
    lines = [
        g["name"] if not g["parts"]
        else f"{g['name']} {g['parts'][0]}" if len(g["parts"]) == 1
        else f"{g['name']} ({' + '.join(g['parts'])})"
        for g in groups.values()
    ]
    if not lines:
        return {"status": "error", "message": "Não há itens para enviar para a Nami."}

    target = (list_name or "Mercado").strip() or "Mercado"
    try:
        # Import lazy: a Nami é outro agente e só é carregada quando realmente usamos a ponte.
        from agents.nami import tools_shopping as nami  # noqa: PLC0415
        from agents.nami.tools import _norm  # noqa: PLC0415

        # Lista de destino por IGUALDADE exata do nome (a busca por prefixo da Nami confundiria
        # "Mercado" com "Mercado do mês"); se não existe, cria e usa o id direto.
        active = nami.list_shopping_lists("ativa").get("lists", [])
        match = next((l for l in active if _norm(l["name"]) == _norm(target)), None)
        if match:
            list_id = match["id"]
        else:
            created = nami.create_shopping_list(target)
            if created.get("status") == "error":
                return {"status": "error", "message": created.get("message", "Não consegui criar a lista na Nami.")}
            list_id = created["id"]
        res = nami.add_shopping_items(items=", ".join(lines), list_id=list_id)
    except Exception:  # noqa: BLE001 — a Nami pode estar fora do ar; nunca vaza detalhe técnico
        logger.warning("Maomao: falha ao enviar compras para a Nami.", exc_info=True)
        return {"status": "error", "message": "Não consegui falar com a Nami agora. Tente de novo em instantes."}

    if res.get("status") != "ok":
        return {"status": "error", "message": res.get("message", "A Nami não aceitou os itens.")}
    created_items = res.get("items", [])
    return {
        "status": "ok",
        "sent_count": len(created_items),
        "list_name": res.get("list_name", target),
        "items": created_items,
        "message": res.get("message", ""),
    }
