"""Relatório mensal do fechamento (spec 048, US4).

No dia 1º de manhã, fecha o mês anterior: gastos por categoria (top 5), comparação com o
mês anterior a esse, e o score de saúde financeira — tudo reaproveitando tools já
existentes (`get_spending_summary`, `get_financial_health_score`), formatado no estilo da
Nami (HTML). Executado manualmente em outro dia, reporta o último mês fechado (não o
corrente) — mesma lógica de "mês anterior a hoje" independe de quando o script roda.

Falha estrutural (DB/envio) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_monthly_report`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.send_monthly_report
"""

import logging
import sys
from datetime import timedelta

from agents.motor import motor
from agents.nami.tools import _today_date, get_spending_summary
from agents.nami.tools_health import get_financial_health_score
from agents.nami.sigilo import categoria_publica
from scheduler.notify_channels import send_notification

log = logging.getLogger("monthly-report")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def _prev_month_str(year: int, month: int) -> str:
    """Retorna o mês anterior no formato YYYY-MM."""
    if month == 1:
        return f"{year - 1}-12"
    return f"{year}-{month - 1:02d}"


def _last_closed_month() -> str:
    """Retorna o último mês fechado (o mês anterior a hoje) no formato YYYY-MM."""
    # Subtrair 1 dia do dia 1º evita lidar manualmente com virada de ano ou meses de 28/30/31 dias.
    today = _today_date()
    first_of_this_month = today.replace(day=1)
    last_day_prev_month = first_of_this_month - timedelta(days=1)
    return last_day_prev_month.strftime("%Y-%m")


def build_report() -> str:
    """Monta o HTML do relatório do último mês fechado. Levanta exceção em falha de DB."""
    month = _last_closed_month()
    year, m = int(month[:4]), int(month[5:])
    prev_month = _prev_month_str(year, m)

    # Reaproveita as mesmas tools da Nami para manter números e score consistentes com o chat.
    summary = get_spending_summary(period=month, group_by="categoria")
    prev_summary = get_spending_summary(period=prev_month, group_by="categoria")
    health = get_financial_health_score(month)

    total = summary.get("total", 0.0) if summary.get("status") == "ok" else 0.0
    prev_total = prev_summary.get("total", 0.0) if prev_summary.get("status") == "ok" else 0.0

    # Evita divisão por zero quando não houve gastos registrados no mês de comparação.
    variacao = total - prev_total
    variacao_pct = (variacao / prev_total * 100) if prev_total > 0 else None
    seta = "📈" if variacao > 0 else "📉" if variacao < 0 else "➡️"

    # Top 5 categorias do mês
    top_cats = sorted(
        summary.get("summary", {}).items(), key=lambda kv: kv[1], reverse=True,
    )[:5]

    # Monta o corpo em HTML simples compatível com Telegram, Discord e Central de Avisos
    # no tom Nami sem bronca (FR-038): reconhece o hábito de acompanhar + fatos + 1 passo pequeno.
    abertura = (
        "Boa por acompanhar o mês — ter o mapa claro já tira um peso na hora de planejar o próximo."
        if total > 0
        else f"Sem gastos registrados em {month} — tudo bem, o mês novo começa leve daqui."
    )
    lines = [
        f"🧭 <b>Nami:</b> fechamento de {month}",
        abertura,
        "",
        f"<b>Total gasto: R${total:.2f}</b>",
    ]
    for cat, val in top_cats:
        lines.append(f"  {categoria_publica(cat)} · · · R${val:.2f}")

    lines.append("")
    if variacao_pct is not None:
        lines.append(f"{seta} vs. {prev_month}: R${prev_total:.2f} ({variacao_pct:+.1f}%)")
    else:
        lines.append(f"{seta} vs. {prev_month}: R${prev_total:.2f}")

    # Só inclui o bloco de saúde financeira quando o cálculo retornou sucesso.
    if health.get("status") == "ok":
        lines.append("")
        lines.append(f"💚 <b>Saúde financeira: {health['score']}/100</b>")
        health_msg = (health.get("message") or "").replace("Ponto fraco:", "Onde cabe olhar:")
        if health_msg:
            lines.append(health_msg)

    lines.append("")
    if top_cats:
        top_cat, top_val = top_cats[0]
        top_cat = categoria_publica(top_cat)
        if variacao > 0 and prev_total > 0:
            lines.append(
                f"Passo pequeno para o mês novo: <b>{top_cat}</b> puxou mais "
                f"(R${top_val:.2f}) — vale dar uma olhada nela em 2 minutos no app "
                "para escolher o ritmo deste mês."
            )
        else:
            lines.append(
                f"Passo pequeno para o mês novo: <b>{top_cat}</b> foi a maior categoria "
                f"(R${top_val:.2f}) — vale confirmar no app se o plano deste mês está "
                "com a cara que você quer."
            )
    else:
        lines.append(
            "Passo pequeno para o mês novo: quando quiser retomar, abra a Nami e use "
            '"Recomeçar de hoje" — sem precisar pôr o passado em dia.'
        )

    return "\n".join(lines)


def main() -> int:
    """Executa o job. Returns 0 em sucesso, 1 em falha estrutural."""
    try:
        html = build_report()
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao montar o relatório mensal: %s", exc)
        return 1

    # Chave de motor (spec 082): em `hermes` o cron fechamento-mes escreve o relatório; aqui só não envia.
    if motor("monthly_report") == "hermes":
        print("[monthly-report] motor=hermes — o aviso fica com o Hermes")
        return 0

    if not send_notification(html, title="Nami · Relatório do mês", link="makima://nami", agent="nami", long=True, kind="nami_monthly_report"):
        log.error("Falha ao enviar o relatório: nenhum canal recebeu a notificação")
        return 1

    print(f"[monthly-report] relatório de {_last_closed_month()} enviado")
    return 0


if __name__ == "__main__":
    sys.exit(main())
