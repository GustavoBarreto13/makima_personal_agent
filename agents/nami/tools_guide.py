"""O passeio da Nami (spec 092, US 8): lembrar que ele já apareceu, para nunca repetir sozinho.

Só esta marca fica no banco, para valer no celular e no computador. O texto do guia mora na tela, em
``webapp/frontend/src/pages/nami/lib/guide.ts``. Não é tool do chat: só o app usa.

Usage:
    from agents.nami.tools_guide import get_guide, mark_tour_seen
"""

from __future__ import annotations

from agents.nami.schema import com_banco
from agents.nami.tools_inbox import cursor_dict


@com_banco
def get_guide() -> dict:
    """Dizer se o passeio, ou o convite para ele, já apareceu

    Returns:
        ``{"status": "ok", "tour_visto": bool}``.
    """
    with cursor_dict() as cur:
        cur.execute("SELECT tour_visto FROM nami_settings WHERE id = 1")
        return {"status": "ok", "tour_visto": cur.fetchone()["tour_visto"]}


@com_banco
def mark_tour_seen() -> dict:
    """Marcar que o passeio já apareceu; repetir não muda nada

    Não há o que desfazer: nenhum dado da pessoa muda, e o passeio continua em "Como funciona".

    Returns:
        ``{"status": "ok", "tour_visto": True}``.
    """
    with cursor_dict() as cur:
        cur.execute("UPDATE nami_settings SET tour_visto = TRUE WHERE id = 1")
    return {"status": "ok", "tour_visto": True}
