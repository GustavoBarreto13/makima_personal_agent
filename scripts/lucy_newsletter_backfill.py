"""Piloto da sub-tag Newsletter da Lucy (spec 078) — reclassifica o que está em Knowledge.

Busca os e-mails com a label `Knowledge` dos últimos N dias (default 7), pergunta ao Gemini quais são
newsletters (com resumo de 2–3 frases) e, com `--apply`, aplica a label aninhada
`Knowledge/Newsletter` no Gmail e grava `subcategory='Newsletter'` (+ `list_id` / `list_unsubscribe`)
em `lucy_emails`. O e-mail continua em Knowledge — newsletter é só uma sub-tag.

**Dry-run por padrão**: imprime a tabela de veredictos para você conferir; nada é gravado.

Usage (dentro do container makima-web):
    python -m scripts.lucy_newsletter_backfill                 # dry-run, 7 dias
    python -m scripts.lucy_newsletter_backfill --days 14
    python -m scripts.lucy_newsletter_backfill --apply
"""

from __future__ import annotations

import argparse
import logging
import sys
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from agents.lucy import gmail_imap
from agents.lucy.tools import (
    NEWSLETTER_LABEL,
    ClassificationError,
    classify_newsletters,
    mark_newsletters,
)

log = logging.getLogger("lucy-newsletter-backfill")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")

# Fuso do usuário: a data de recebimento gravada é a LOCAL, não a UTC do servidor.
_TZ = ZoneInfo("America/Sao_Paulo")
# E-mails por chamada ao Gemini: lote pequeno evita estourar o contexto e limita o prejuízo de uma falha.
_BATCH = 40


def _local_date(date_header: str) -> str | None:
    """Data local (UTC-3) de um cabeçalho Date; None se não der para ler."""
    try:
        return parsedate_to_datetime(date_header).astimezone(_TZ).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        # Cabeçalho ausente ou malformado: melhor sem data do que derrubar o script inteiro.
        return None


def _short(text: str, n: int) -> str:
    """Encurtar o texto numa linha de `n` caracteres, terminando em reticências"""
    text = (text or "").replace("\n", " ").strip()
    return text if len(text) <= n else text[: n - 1] + "…"


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada: lê os argumentos da linha de comando, executa o script e devolve o código de saída."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--days", type=int, default=7, help="janela em dias (default 7)")
    parser.add_argument("--limit", type=int, default=200, help="máximo de e-mails (default 200)")
    parser.add_argument("--apply", action="store_true", help="aplica label no Gmail e grava no banco")
    parser.add_argument(
        "--to-inbox", action="store_true",
        help="com --apply, também publica as edições na Central de Avisos (texto na íntegra)",
    )
    args = parser.parse_args(argv)
    # --to-inbox publica de verdade; sem --apply o script é só simulação, então a combinação não faz sentido.
    if args.to_inbox and not args.apply:
        parser.error("--to-inbox só vale junto com --apply")

    try:
        emails = gmail_imap.fetch_emails(gmail_imap.knowledge_last_days_criteria(args.days), limit=args.limit)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (IMAP)
        log.error("Falha ao buscar e-mails via IMAP: %s", exc)
        return 1

    if not emails:
        print(f"[newsletter-backfill] nenhum e-mail em Knowledge nos últimos {args.days} dias")
        return 0

    # Índice por uid para cruzar o veredito do Gemini com o e-mail original.
    by_uid = {e["imap_uid"]: e for e in emails}
    verdicts: dict[str, dict] = {}
    try:
        for i in range(0, len(emails), _BATCH):
            result = classify_newsletters(emails[i : i + _BATCH])
            # Cada lote devolve veredictos independentes; juntamos todos no mesmo dicionário.
            verdicts.update({c["uid"]: c for c in result["classified"]})
    except ClassificationError as exc:
        log.error("Falha estrutural na classificação: %s", exc)
        return 1

    # Separa o que o Gemini marcou como newsletter do resto, que fica só em Knowledge.
    newsletters = [(by_uid[uid], v) for uid, v in verdicts.items() if v["is_newsletter"]]
    others = [by_uid[uid] for uid in by_uid if not verdicts.get(uid, {}).get("is_newsletter")]

    print(f"\n=== NEWSLETTERS ({len(newsletters)}) ===")
    for e, v in newsletters:
        # "lista" = tem cabeçalho List-Id/Unsubscribe (sinal forte de newsletter); ajuda a conferir o veredito do Gemini.
        marca = "lista" if e.get("has_list_headers") else "sem cabeçalho"
        print(f"- {_short(e.get('from_name') or e.get('from_addr'), 28):28} | {_short(e['subject'], 52):52} | {marca}")
        print(f"    {_short(v['summary'], 160)}")
    print(f"\n=== FICAM SÓ EM KNOWLEDGE ({len(others)}) ===")
    for e in others:
        marca = "lista" if e.get("has_list_headers") else "sem cabeçalho"
        print(f"- {_short(e.get('from_name') or e.get('from_addr'), 28):28} | {_short(e['subject'], 52):52} | {marca}")

    # Dry-run por padrão: tudo acima só leu e imprimiu. A partir daqui o script muda o Gmail e o banco.
    if not args.apply:
        print("\n[newsletter-backfill] DRY-RUN — nada foi gravado. Rode com --apply para aplicar.")
        return 0

    # `mail` fica None até abrir a conexão, para o `finally` saber se há o que fechar.
    mail = None
    try:
        mail = gmail_imap.open_connection()
        # Cria a label aninhada Knowledge/Newsletter se ainda não existir (idempotente).
        gmail_imap.ensure_label(mail, NEWSLETTER_LABEL)
        for e, _ in newsletters:
            try:
                gmail_imap.apply_label(mail, e["imap_uid"], NEWSLETTER_LABEL)
            except Exception as exc:  # noqa: BLE001 — falha por item não derruba o lote
                log.warning("Falha ao labelar uid=%s: %s", e["imap_uid"], exc)
    except Exception as exc:  # noqa: BLE001
        log.error("Falha ao aplicar labels no Gmail: %s", exc)
        return 1
    finally:
        if mail is not None:
            try:
                mail.logout()
            except Exception:  # noqa: BLE001
                pass

    # Formato esperado por mark_newsletters: grava a sub-tag e os dados de descadastro em lucy_emails.
    records = [
        {
            "gmail_uid": e.get("gmail_msgid"),
            "from_name": e.get("from_name"),
            "from_addr": e.get("from_addr"),
            "subject": e.get("subject"),
            "summary": v["summary"],
            "received_date": _local_date(e.get("date", "")),
            "list_id": e.get("list_id"),
            "list_unsubscribe": e.get("list_unsubscribe"),
        }
        for e, v in newsletters
    ]
    try:
        mark_newsletters(records)
    except Exception as exc:  # noqa: BLE001 — falha estrutural (DB)
        log.error("Falha ao gravar em lucy_emails: %s", exc)
        return 1

    print(f"\n[newsletter-backfill] {len(newsletters)} newsletters marcadas com '{NEWSLETTER_LABEL}'")

    if args.to_inbox:
        # Import tardio: só carrega o digest (e suas dependências) quando --to-inbox foi pedido.
        from scripts.send_lucy_digest import _publish_newsletters

        novas = _publish_newsletters([{**e, "summary": v["summary"]} for e, v in newsletters])
        print(f"[newsletter-backfill] {novas} edição(ões) nova(s) publicada(s) na Central de Avisos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
