"""Lembrete de domingo à noite — revisão semanal do GTD (spec 035, US3).

Checa se alguma revisão foi concluída nos últimos 7 dias corridos (fuso America/Sao_Paulo);
se **não** houve nenhuma, envia um lembrete nos canais configurados
(`scheduler/notify_channels.py` — hoje só WhatsApp) com um resumo curto (tamanho do
inbox + itens "aguardando" antigos). Se já houve revisão na semana, não envia nada — isso
NÃO é falha (FR-007, "somente se").

Falha estrutural (DB/envio) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_weekly_review_reminder`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.send_weekly_review_reminder
"""

import logging
import sys

from agents.kaguya.tools_review import get_reminder_summary
from agents.motor import motor
from scheduler.notify_channels import send_notification

log = logging.getLogger("weekly-review-reminder")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def _build_message(summary: dict) -> str:
    """Monta o texto do lembrete a partir do resumo (contracts/rest-api.md § Telegram)."""
    lines = [
        "🗓 Revisão semanal pendente",
        "",
        "Você não concluiu a revisão esta semana. Te espera:",
        f"• {summary['inbox_count']} item(ns) no inbox",
        f"• {summary['stale_waiting_count']} item(ns) aguardando há mais de uma semana",
        "",
        "Abra o painel e faça a revisão (leva menos de 15 min).",
    ]
    return "\n".join(lines)


def main() -> int:
    """Executa o job. Returns 0 em sucesso (enviou ou não precisava enviar), 1 em falha."""
    try:
        summary = get_reminder_summary()
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao calcular o resumo do lembrete: %s", exc)
        return 1

    if not summary["should_send"]:
        print("[weekly-review-reminder] revisão concluída nos últimos 7 dias — nada a enviar")
        return 0

    # Chave de motor (spec 082): em `hermes` o lembrete é absorvido pelo cron auditoria-domingo (Hermes).
    if motor("weekly_review_reminder") == "hermes":
        print("[weekly-review-reminder] motor=hermes — o lembrete fica com a auditoria-domingo")
        return 0

    if not send_notification(_build_message(summary), title="Kaguya · Revisão semanal", link="makima://kaguya", agent="kaguya", kind="kaguya_review_reminder"):
        log.error("Falha ao enviar o lembrete: nenhum canal recebeu a notificação")
        return 1

    print(
        f"[weekly-review-reminder] lembrete enviado — inbox={summary['inbox_count']}, "
        f"aguardando_antigos={summary['stale_waiting_count']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
