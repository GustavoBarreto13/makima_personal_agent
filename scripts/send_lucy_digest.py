"""Digest matinal de emails (Lucy) — job diário agendado (spec 032, US1).

Busca os emails de ontem (America/Sao_Paulo, cap 50), classifica cada um via Gemini,
aplica a label da categoria no Gmail (sem arquivar — decisão do usuário, 2026-08-15),
envia o digest pelos canais configurados (`send_notification`, que também grava na Central de Avisos) e persiste o histórico em `lucy_emails`.

Falha por item (label) é logada e não interrompe o lote (FR-015). Falha
estrutural (IMAP/Gemini/envio/DB) aborta com `sys.exit(1)` — o wrapper do scheduler
(`scheduler/jobs.py::run_lucy_digest`) converte isso em `RuntimeError`.

Usage:
    python -m scripts.send_lucy_digest
"""

import logging
import sys

from agents.lucy import gmail_imap
from agents.motor import motor
from agents.lucy.tools import (
    NEWSLETTER_LABEL,
    NEWSLETTER_SUBCATEGORY,
    ClassificationError,
    build_telegram_digest,
    classify_emails,
    classify_newsletters,
    mark_newsletters,
    persist_classified,
    yesterday_local_date,
)
from scheduler.notify_channels import send_notification

log = logging.getLogger("lucy-digest")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")


def _detect_newsletters(merged: list[dict]) -> dict[str, str]:
    """Entre os e-mails de Knowledge, descobre quais são newsletters (sub-tag).

    Returns:
        `{imap_uid: resumo de 2–3 frases}`. Falha do Gemini aqui não derruba o digest: devolve vazio.
    """
    candidatos = [e for e in merged if e.get("category") == "Knowledge"]
    if not candidatos:
        return {}
    try:
        result = classify_newsletters(candidatos)
    except ClassificationError as exc:
        log.warning("Sem sub-tag Newsletter hoje: %s", exc)
        return {}
    return {c["uid"]: c["summary"] for c in result["classified"] if c["is_newsletter"]}


def _publish_newsletters(newsletters: list[dict]) -> int:
    """Grava cada edição na Central de Avisos (remetente oculto/descadastrado fica de fora).

    Returns:
        Quantas edições novas entraram. Melhor esforço: erro vira log, nunca derruba o digest.
    """
    if not newsletters:
        return 0
    try:
        from notifications import newsletter as nl_senders
        from notifications import store
    except Exception as exc:  # noqa: BLE001
        log.warning("Central de Avisos indisponível: %s", exc)
        return 0

    novas = 0
    for e in newsletters:
        try:
            sender = nl_senders.upsert_sender(
                e.get("from_addr") or "",
                e.get("from_name"),
                e.get("list_id"),
                e.get("list_unsubscribe"),
                "one-click" in (e.get("list_unsubscribe_post") or "").lower(),
            )
            if sender["hidden"]:
                continue
            nid = store.record(
                "newsletter",
                e.get("subject") or "(sem assunto)",
                e.get("html") or e.get("snippet") or "",
                agent="lucy",
                summary=e.get("summary") or None,
                body_format="html",
                source_ref=e.get("gmail_msgid"),
                sender_id=sender["id"],
                dedup_key=f"lucy:{e.get('gmail_msgid')}" if e.get("gmail_msgid") else None,
            )
            novas += 1 if nid else 0
        except Exception as exc:  # noqa: BLE001
            log.warning("Falha ao publicar newsletter uid=%s: %s", e.get("imap_uid"), exc)
    return novas


def main() -> int:
    """Executa o digest diário. Returns 0 em sucesso, 1 em falha estrutural."""
    # Chave de motor (spec 082): em `hermes` o Hermes escreve o aviso (cron digest-lucy, 8h15) e este
    # script só faz a parte mecânica (classificar, etiquetar, gravar). Em `python` e `shadow` o digest
    # de sempre continua saindo daqui; no `shadow` o Hermes manda a versão "(beta)" ao lado, para comparar.
    enviar_digest_python = motor("lucy_digest") != "hermes"
    try:
        criteria = gmail_imap.yesterday_search_criteria()
        emails = gmail_imap.fetch_emails(criteria, limit=50)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (conexão IMAP)
        log.error("Falha ao buscar emails via IMAP: %s", exc)
        return 1

    if not emails:
        log.info("Nenhum email de ontem encontrado.")
        digest_html = build_telegram_digest([], {"prompt_tokens": 0, "candidates_tokens": 0})
        if enviar_digest_python and not send_notification(digest_html, title="Lucy · E-mails", link="makima://makima", agent="lucy", long=True, kind="lucy_digest", dedup_key=f"lucy_digest:{yesterday_local_date()}"):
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

    # Sub-tag Newsletter: segue em Knowledge, ganha a label aninhada e vai ler na Central de Avisos.
    newsletter_summaries = _detect_newsletters(merged)
    for item in merged:
        if item["imap_uid"] in newsletter_summaries:
            item["subcategory"] = NEWSLETTER_SUBCATEGORY
            item["summary"] = newsletter_summaries[item["imap_uid"]] or item["summary"]
    newsletters = [i for i in merged if i.get("subcategory") == NEWSLETTER_SUBCATEGORY]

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
                    if item.get("subcategory") == NEWSLETTER_SUBCATEGORY:
                        gmail_imap.apply_label(mail, uid, NEWSLETTER_LABEL)
                    if category == "Junk":
                        junk_count += 1
                except Exception as exc:  # noqa: BLE001 — falha por item, não derruba o lote
                    log.warning("Falha ao labelar uid=%s: %s", uid, exc)
        finally:
            try:
                mail.logout()
            except Exception as exc:  # noqa: BLE001 — encerrar a sessão não pode derrubar o digest
                log.warning("Falha ao encerrar a conexão IMAP: %s", exc)

    novas = _publish_newsletters(newsletters)
    log.info("%d newsletter(s) detectada(s), %d nova(s) na central", len(newsletters), novas)

    # Newsletters saem da lista do digest: ficam na central, e o digest só conta quantas vieram.
    digest_html = build_telegram_digest(
        [{"category": item["category"], "priority": item["priority"],
          "action": item["action"], "summary": item["summary"]}
         for item in merged if item.get("subcategory") != NEWSLETTER_SUBCATEGORY],
        usage,
        newsletter_count=len(newsletters),
    )
    if enviar_digest_python and not send_notification(digest_html, title="Lucy · E-mails", link="makima://makima", agent="lucy", long=True, kind="lucy_digest", dedup_key=f"lucy_digest:{yesterday_local_date()}"):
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
        mark_newsletters([
            {**r, "list_id": item.get("list_id"), "list_unsubscribe": item.get("list_unsubscribe")}
            for r, item in zip(records, merged) if item.get("subcategory") == NEWSLETTER_SUBCATEGORY
        ])
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao persistir histórico em lucy_emails: %s", exc)
        return 1

    print(f"[lucy-digest] {len(merged)} emails, {junk_count} categorizados como junk")
    return 0


if __name__ == "__main__":
    sys.exit(main())
