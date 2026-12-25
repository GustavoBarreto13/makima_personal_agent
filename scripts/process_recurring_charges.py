"""Job diário de cobranças recorrentes (spec 048, US1+US2).

Um único loop sobre `subscriptions` ativas (assinaturas e contas fixas — spec 044):

- **D-3**: avisa no Telegram que a cobrança vem em 3 dias.
- **No vencimento (ou atrasada — recuperação de job perdido)**:
  - `kind='assinatura'` ou `auto_lancar=True` → lança a despesa automaticamente e rola
    o próximo ciclo, via `mark_subscription_paid` (atômico, já existente da spec 044).
  - Conta com `auto_lancar=False` → vira a pergunta "Pagou a luz?" num aviso próprio, com "Paguei" e "Ainda não"
    (spec 092, FR-040), no lugar da linha que saía no resumo. São no máximo 3 por dia; o resto fica no resumo.
- **Parcela de empréstimo**: a mesma pergunta, no vencimento e até 7 dias depois.

Idempotência (FR-002): o lançamento automático rola `next_billing` para a frente, então
uma reexecução no mesmo dia recalcula `dias_até_vencer` sobre a nova data e não relança.
Os avisos (que não mudam nenhum estado) usam a coluna `subscriptions.last_notice_date`
como trava — no máximo um aviso por dia por recorrência.

Dois agendadores ao mesmo tempo: uma trava do banco deixa um processar por vez, e quem espera relê tudo depois.

Mensagens do dia são agrupadas numa única notificação (FR-007).

Falha estrutural (DB/envio) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_recurring_charges`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.process_recurring_charges
"""

import logging
import sys
from contextlib import contextmanager
from datetime import date
from typing import Iterator

from agents.db import get_conn, run_dml, run_select
from agents.nami.schema import ensure_schema
from agents.nami.tools import PROXIMO_VENCIMENTO_DIAS, _today_date, mark_subscription_paid, vencimento_a_lancar
from agents.nami.tools_ritual import PERGUNTAS_POR_DIA, concluir, itens_a_pagar, perguntar_vencimento, reservar
from scheduler.notify_channels import send_notification

log = logging.getLogger("recurring-charges")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")

# Antecedência (em dias) para o aviso preventivo de cobrança (D-3)
_WARNING_DAYS = 3


def _mark_notice_sent(sub_id: str, today: date) -> bool:
    """Reservar o aviso de hoje desta recorrência; False se outro processo já reservou (FR-002)."""
    return run_dml(
        "UPDATE subscriptions SET last_notice_date = %(today)s "
        "WHERE id = %(id)s AND last_notice_date IS DISTINCT FROM %(today)s::date",
        {"today": today.isoformat(), "id": sub_id},
    ) != 0


@contextmanager
def _um_por_vez() -> Iterator[None]:
    """Deixar só um processo por vez rodar o job; quem espera relê tudo depois e não encontra nada a repetir."""
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('nami:recurring_charges'))")
        yield


def _perguntar(perguntas: list[dict], today: date) -> int:
    """Mandar as perguntas de vencimento do dia e devolver quantas falharam.

    A que falhou perde a reserva: rodar o job de novo no mesmo dia tenta outra vez.
    """
    falhas = 0
    for p in perguntas:
        if perguntar_vencimento(p["tipo"], p["id"], p["name"], p["due"], p["valor"], today):
            if p["tipo"] == "emprestimo":
                concluir(p["chave"], "sent")
            continue
        falhas += 1
        if p["tipo"] == "emprestimo":
            concluir(p["chave"], "failed")
        else:
            run_dml("UPDATE subscriptions SET last_notice_date = NULL WHERE id = %(id)s", {"id": p["id"]})
    return falhas


def process() -> dict:
    """Processa todas as recorrências ativas. Returns um resumo com contadores e o HTML da mensagem.

    Levanta exceção em erro estrutural (DB) — quem chama decide o tratamento.
    """
    today = _today_date()
    ensure_schema()      # a coluna `subscription_due` pode ainda não existir no primeiro uso

    rows = run_select(
        """
        SELECT id, name, valor, ciclo, next_billing::text AS next_billing,
               COALESCE(kind, 'assinatura') AS kind, COALESCE(auto_lancar, TRUE) AS auto_lancar,
               last_notice_date::text AS last_notice_date, next_billing_day,
               (SELECT ARRAY_AGG(DISTINCT DATE_TRUNC('month', t.subscription_due)::date) FROM transactions t
                 WHERE t.subscription_id = subscriptions.id AND t.deleted = FALSE AND t.subscription_due IS NOT NULL) AS quitados
          FROM subscriptions
         WHERE status = 'ativa' AND (deleted = FALSE OR deleted IS NULL)
        """,
    )

    launched: list[str] = []
    warned_d3: list[str] = []
    pending_confirmation: list[str] = []
    errors: list[str] = []
    perguntas: list[dict] = []
    # O valor da pergunta é o de "A pagar" (que pode ter sido corrigido pela conta que chegou por e-mail).
    a_pagar = itens_a_pagar()

    for sub in rows:
        next_billing = date.fromisoformat(sub["next_billing"]) if sub["next_billing"] else None
        if next_billing is None:
            continue

        # Trava diária para avisos (lançamento automático é idempotente via avanço de next_billing)
        already_notified_today = sub["last_notice_date"] == today.isoformat()
        days_until = (next_billing - today).days

        if days_until <= 0:
            # Só o vencimento atual: meses esquecidos não são lançados nem lembrados.
            next_billing = vencimento_a_lancar(sub, today)
            if next_billing is None:
                continue
            # No vencimento ou atrasada (job perdido) — lança com a DATA DEVIDA, não hoje.
            if sub["auto_lancar"]:
                result = mark_subscription_paid(
                    id=sub["id"], valor=float(sub["valor"]), data=next_billing.isoformat(),
                )
                if result.get("status") == "ok":
                    launched.append(f"• <b>{sub['name']}</b> — R${float(sub['valor']):.2f}")
                else:
                    errors.append(f"{sub['name']}: {result.get('message')}")
            elif not already_notified_today:
                if sub["kind"] != "renda" and (today - next_billing).days > PROXIMO_VENCIMENTO_DIAS:
                    continue  # já perguntou por uma semana: insistir vira cobrança. A conta segue em "A pagar", no app.
                if not _mark_notice_sent(sub["id"], today):
                    continue
                item = a_pagar.get(("conta", sub["id"], next_billing.isoformat()))
                valor = float(item["valor"] if item else sub["valor"])
                if sub["kind"] != "renda" and len(perguntas) < PERGUNTAS_POR_DIA:
                    perguntas.append({"tipo": "conta", "id": sub["id"], "name": sub["name"], "due": next_billing, "valor": valor})
                    continue
                # Entrada que ainda não caiu, ou conta além das 3 perguntas do dia: uma linha no resumo.
                passo = ("quando cair, toque em Recebi no app" if sub["kind"] == "renda"
                         else "quando pagar, toque em Paguei no app ou me diga o valor")
                pending_confirmation.append(f"• <b>{sub['name']}</b> — previsto R${valor:.2f} ({passo})")
        elif days_until == _WARNING_DAYS and not already_notified_today:
            # Aviso preventivo D-3: marca last_notice_date para não repetir se o job rodar novamente no dia
            data_fmt = next_billing.strftime("%d/%m")
            if _mark_notice_sent(sub["id"], today):
                warned_d3.append(f"• <b>{sub['name']}</b> — R${float(sub['valor']):.2f} em {data_fmt}")

    # Parcela de empréstimo: pergunta no vencimento e nos 7 dias seguintes; depois fica só em "A pagar".
    for (tipo, id_, vence), item in a_pagar.items():
        due = date.fromisoformat(vence)
        if tipo != "emprestimo" or not 0 <= (today - due).days <= PROXIMO_VENCIMENTO_DIAS or len(perguntas) >= PERGUNTAS_POR_DIA:
            continue
        chave = f"vence:emprestimo:{id_}:{today.isoformat()}"
        if reservar(chave):
            perguntas.append({"tipo": tipo, "id": id_, "name": item["name"], "due": due, "valor": float(item["valor"]), "chave": chave})

    # Monta a mensagem agrupada (FR-007) — tom leve e factual (FR-038); só envia se houver algo a dizer.
    blocks: list[str] = []
    if launched:
        blocks.append("✅ <b>Já lançadas no seu mapa</b>\n" + "\n".join(launched))
    if warned_d3:
        blocks.append("🔔 <b>Vencem em 3 dias</b>\n" + "\n".join(warned_d3))
    if pending_confirmation:
        blocks.append("🗓️ <b>Contas para confirmar quando pagar</b>\n" + "\n".join(pending_confirmation))
    if errors:
        blocks.append("ℹ️ <b>Não consegui lançar sozinha</b>\n" + "\n".join(errors))

    html = (
        "🧭 <b>Nami:</b> resumo das suas contas recorrentes\n\n" + "\n\n".join(blocks)
        if blocks else ""
    )
    return {
        "html": html,
        "launched": len(launched), "warned_d3": len(warned_d3),
        "pending_confirmation": len(pending_confirmation), "errors": len(errors),
        "perguntas": perguntas,
    }


def main() -> int:
    """Executa o job. Returns 0 em sucesso (com ou sem envio), 1 em falha estrutural."""
    try:
        with _um_por_vez():
            summary = process()
            falhas = _perguntar(summary.get("perguntas", []), _today_date())
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao processar cobranças recorrentes: %s", type(exc).__name__)
        return 1
    if falhas:
        log.error("Falha ao enviar %d pergunta(s) de vencimento: nenhum canal recebeu", falhas)

    if not summary["html"]:
        print(f"[recurring-charges] sem resumo hoje; perguntas={len(summary.get('perguntas', []))}")
        return 1 if falhas else 0

    if not send_notification(summary["html"], title="Nami · Contas recorrentes", link="makima://nami", agent="nami", kind="nami_recurring"):
        log.error("Falha ao enviar notificação: nenhum canal recebeu")
        return 1

    print(
        f"[recurring-charges] lançadas={summary['launched']}, avisos_d3={summary['warned_d3']}, "
        f"pendentes_confirmacao={summary['pending_confirmation']}, erros={summary['errors']}"
    )
    # Retorna código 1 se houve erro parcial em algum lançamento, mesmo após enviar o resumo
    if summary["errors"] > 0 or falhas:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
