"""Alerta diário de orçamento (spec 048, US3).

Verifica os envelopes do mês corrente (`get_budget_status`, já existente) e avisa nos
canais configurados (`scheduler/notify_channels.py` — hoje só WhatsApp) as categorias com
≥90% do limite consumido ou estouradas — distinguindo os dois estados. Silencioso quando
tudo está dentro do limite (FR-004) — não é falha, é sucesso sem envio.

Falha estrutural (DB/envio) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_budget_alert`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.send_budget_alert
"""

import logging
import sys

from agents.motor import motor
from agents.nami.tools import _today_date
from agents.nami.tools_budgets import get_budget_status
from scheduler.notify_channels import send_notification

log = logging.getLogger("budget-alert")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")

_ALERT_THRESHOLD_PCT = 90.0


def _build_message(envelopes: list[dict]) -> str:
    """Monta a mensagem agrupada com as categorias em alerta (FR-007)."""
    lines = ["💸 <b>Nami:</b> alerta de orçamento!", ""]
    for e in envelopes:
        estado = "ESTOUROU" if e["estourado"] else "quase lá"
        lines.append(
            f"{'🔴' if e['estourado'] else '🟡'} <b>{e['categoria']}</b> — {estado} "
            f"(R${e['gasto']:.2f} de R${e['limite']:.2f}, {e['pct_usado']:.0f}%)"
        )
    return "\n".join(lines)


def _dedup_key(month: str, envelopes: list[dict]) -> str:
    """Montar a chave que identifica "esta situação do orçamento neste mês".

    Args:
        month: Mês `AAAA-MM`.
        envelopes: Categorias em alerta (com `categoria` e `estourado`).

    Returns:
        Texto estável, independente da ordem das categorias.

    Example:
        >>> _dedup_key("2026-12", [{"categoria": "Lazer", "estourado": True},
        ...                        {"categoria": "Beleza", "estourado": False}])
        'nami_budget_alert:2026-12:Beleza=quase|Lazer=estourou'
    """
    partes = sorted(f"{e['categoria']}={'estourou' if e['estourado'] else 'quase'}" for e in envelopes)
    return f"nami_budget_alert:{month}:{'|'.join(partes)}"


def main() -> int:
    """Executa o job. Returns 0 em sucesso (com ou sem envio), 1 em falha estrutural."""
    month = _today_date().strftime("%Y-%m")

    try:
        result = get_budget_status(month)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao calcular status do orçamento: %s", exc)
        return 1

    if result.get("status") != "ok":
        log.error("get_budget_status retornou erro: %s", result.get("message"))
        return 1

    envelopes_em_alerta = [e for e in result["envelopes"] if e["pct_usado"] >= _ALERT_THRESHOLD_PCT]

    if not envelopes_em_alerta:
        print(f"[budget-alert] {month}: todas as categorias dentro do limite — nada a enviar")
        return 0

    # Chave de motor (spec 082): em `hermes` o cron nami-orcamento escreve o aviso e este script só não envia.
    # Em `python` e `shadow` o alerta de sempre continua saindo daqui (no shadow o Hermes manda o "(beta)").
    if motor("budget_alert") == "hermes":
        print(f"[budget-alert] {month}: motor=hermes — o aviso fica com o Hermes")
        return 0

    # Mesma situação já avisada neste mês (mesmas categorias, mesmo estado) → não repete.
    # Antes o alerta saía todo dia enquanto a categoria seguisse acima de 90%; agora só
    # volta quando uma categoria nova entra ou uma "quase lá" estoura.
    if not send_notification(
        _build_message(envelopes_em_alerta), title="Nami · Orçamento", link="makima://nami", agent="nami",
        kind="nami_budget_alert", dedup_key=_dedup_key(month, envelopes_em_alerta), skip_if_sent=True,
    ):
        log.error("Falha ao enviar alerta: nenhum canal recebeu a notificação")
        return 1

    print(f"[budget-alert] {month}: {len(envelopes_em_alerta)} categoria(s) em alerta — enviado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
