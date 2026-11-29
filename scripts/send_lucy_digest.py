"""Digest matinal de emails (Lucy) — job diário agendado (spec 032, US1).

Busca os emails de ontem (America/Sao_Paulo, cap 50), classifica cada um via Gemini,
aplica a label da categoria no Gmail (sem arquivar — decisão do usuário, 2026-08-15),
envia o digest ao Telegram (parse_mode=HTML) e persiste o histórico em `lucy_emails`.

Falha por item (label) é logada e não interrompe o lote (FR-015). Falha
estrutural (IMAP/Gemini/envio/DB) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_lucy_digest`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.send_lucy_digest
"""

import logging
import sys

from agents.lucy import gmail_imap
from agents.lucy.tools import (
    ClassificationError,
    build_telegram_digest,
    classify_emails,
    persist_classified,
    yesterday_local_date,
)
from scheduler.notify_channels import send_notification

log = logging.getLogger("lucy-digest")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def main() -> int:
    """Executa o digest diário. Returns 0 em sucesso, 1 em falha estrutural."""
    try:
        criteria = gmail_imap.yesterday_search_criteria()
        emails = gmail_imap.fetch_emails(criteria, limit=50)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (conexão IMAP)
        log.error("Falha ao buscar emails via IMAP: %s", exc)
        return 1

    if not emails:
        log.info("Nenhum email de ontem encontrado.")
        digest_html = build_telegram_digest([], {"prompt_tokens": 0, "candidates_tokens": 0})
        if not send_notification(digest_html, title="Lucy · E-mails", link="makima://makima", agent="lucy", long=True):
            log.error("Falha ao enviar digest (sem emails): nenhum canal recebeu")
            return 1
        print("[lucy-digest] 0 emails, nada a processar")
        return 0

    try:
        result = classify_emails(emails)
    except ClassificationError as exc:
        log.error("Falha estrutural na classificação: %s", exc)
        return 1

    classified_by_uid = {c["uid"]: c for c in result["classified"]}
    usage = result["usage"]

    # Mescla dados do email (from_name/subject etc.) com a classificação por uid.
    merged = []
    for e in emails:
        c = classified_by_uid.get(e["imap_uid"])
        if not c:
            continue
        merged.append({**e, **c})

    # Aplica só a label por item — não arquiva (FR-015/R9: falha individual não derruba o lote).
    # Etiquetar é um extra: se a reconexão falhar (ex.: timeout do Gmail em 29/11/2026), o digest
    # já classificado ainda precisa ser enviado e gravado — por isso aqui só avisamos no log.
    junk_count = 0
    mail = None
    try:
        mail = gmail_imap.open_connection()
    except Exception as exc:  # noqa: BLE001 — etiquetar é opcional; não pode perder o digest
        log.warning("Sem etiquetas hoje: falha ao reconectar no IMAP para labelar: %s", exc)

    if mail is not None:
        try:
            for item in merged:
                uid = item["imap_uid"]
                category = item["category"]
                try:
                    gmail_imap.apply_label(mail, uid, category)
                    if category == "Junk":
                        junk_count += 1
                except Exception as exc:  # noqa: BLE001 — falha por item, não derruba o lote
                    log.warning("Falha ao labelar uid=%s: %s", uid, exc)
        finally:
            try:
                mail.logout()
            except Exception as exc:  # noqa: BLE001 — encerrar a sessão não pode derrubar o digest
                log.warning("Falha ao encerrar a conexão IMAP: %s", exc)

    digest_html = build_telegram_digest(
        [{"category": item["category"], "priority": item["priority"],
          "action": item["action"], "summary": item["summary"]} for item in merged],
        usage,
    )
    if not send_notification(digest_html, title="Lucy · E-mails", link="makima://makima", agent="lucy", long=True):
        log.error("Falha ao enviar digest: nenhum canal recebeu")
        return 1

    received_date = yesterday_local_date()
    records = [
        {
            "gmail_uid": item.get("gmail_msgid"),
            "from_name": item.get("from_name"),
            "from_addr": item.get("from_addr"),
            "subject": item.get("subject"),
            "category": item["category"],
            "priority": item["priority"],
            "summary": item["summary"],
            "action": item["action"],
            "received_date": received_date,
        }
        for item in merged
    ]
    try:
        persist_classified(records)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao persistir histórico em lucy_emails: %s", exc)
        return 1

    print(f"[lucy-digest] {len(merged)} emails, {junk_count} categorizados como junk")
    return 0


if __name__ == "__main__":
    sys.exit(main())
