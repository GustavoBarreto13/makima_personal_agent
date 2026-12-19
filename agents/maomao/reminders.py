"""Lembrete leve de suplementação da Maomao (spec 084, US4).

Roda a cada minuto dentro do scheduler. A regra de "quem lembrar agora" é do motor puro
(``models_pure.due_supplement_reminders``); aqui só lemos o banco, reservamos o lembrete
(no máximo um por suplemento por dia) e mandamos o push.

Sem streaks, sem "você esqueceu": se a janela passou, o lembrete simplesmente não sai.

Usage:
    >>> from agents.maomao.reminders import run
    >>> run()  # doctest: +SKIP
    {'candidatos': 2, 'enviados': 1}
"""

from __future__ import annotations

import logging
from datetime import datetime

from agents.db import run_dml, run_select
from agents.maomao import models_pure as M
from agents.maomao.schema import ensure_schema

logger = logging.getLogger(__name__)


def run(now: datetime | None = None) -> dict:
    """Enviar os lembretes de suplemento que estão na janela agora.

    Args:
        now: Momento de referência (testes). Vazio usa o horário local atual.

    Returns:
        ``{"candidatos": int, "enviados": int}``.

    Raises:
        RuntimeError: Quando algum push não foi entregue (o scheduler transforma em alerta).
    """
    ensure_schema()
    now = now or datetime.now(M.TZ)
    day = now.date()

    sups = run_select("SELECT id, name, dose_note, reminder_time FROM maomao_supplements "
                      "WHERE active AND reminder_time IS NOT NULL")
    if not sups:
        return {"candidatos": 0, "enviados": 0}

    taken = {r["supplement_id"] for r in run_select(
        "SELECT supplement_id FROM maomao_supplement_logs WHERE day = %(d)s", {"d": day})}
    reminded = {r["supplement_id"] for r in run_select(
        "SELECT supplement_id FROM maomao_supplement_reminders WHERE day = %(d)s", {"d": day})}
    due = M.due_supplement_reminders(now, sups, taken, reminded)

    # Import tardio: o scheduler traz o módulo de canais; os testes não precisam dele.
    from scheduler.notify_channels import send_notification  # noqa: PLC0415

    enviados = falhas = 0
    for sup in due:
        # Reserva ANTES de enviar: o INSERT atômico impede duas rodadas de avisarem o mesmo suplemento.
        claimed = run_dml(
            "INSERT INTO maomao_supplement_reminders (supplement_id, day) VALUES (%(s)s, %(d)s) "
            "ON CONFLICT DO NOTHING", {"s": sup["id"], "d": day})
        if not claimed:
            continue
        ok = send_notification(
            M.reminder_text(sup["name"], sup.get("dose_note") or ""),
            title="Maomao", agent="maomao", kind="reminder",
            dedup_key=f"maomao-supp:{sup['id']}:{day.isoformat()}",
        )
        if ok:
            enviados += 1
        else:
            # Libera a reserva: o minuto seguinte tenta de novo até a janela fechar.
            falhas += 1
            run_dml("DELETE FROM maomao_supplement_reminders WHERE supplement_id = %(s)s AND day = %(d)s",
                    {"s": sup["id"], "d": day})
    if falhas:
        raise RuntimeError(f"{falhas} lembrete(s) de suplemento não puderam ser entregues.")
    return {"candidatos": len(due), "enviados": enviados}
