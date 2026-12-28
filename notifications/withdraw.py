"""Tirar dos celulares o aviso de um item já resolvido (spec 100).

Manda uma mensagem só de dados, que não aparece para a pessoa: `{"kind": "notice_done", "subject": "task:42"}`. Vai só o número do
item, porque a mensagem passa pelo Google. O aparelho que resolveu já trocou o próprio aviso por "Feito · Desfazer", e esse não sai.

Usage:
    from notifications.withdraw import withdraw
    withdraw("task:42")
"""

import logging
import os
import threading

log = logging.getLogger("notifications.withdraw")


def withdraw(subject: str) -> None:
    """Pedir aos celulares que tirem o aviso deste assunto. Roda à parte e nunca levanta erro."""
    if not os.environ.get("FIREBASE_CREDENTIALS_JSON"):
        return

    def send() -> None:
        try:
            from scheduler.notify_channels import push_silent

            push_silent({"kind": "notice_done", "subject": subject}, collapse=None, urgent=True)
        except Exception as exc:  # noqa: BLE001 — o aviso só fica na tela mais um pouco
            log.warning("não consegui retirar um aviso (%s)", type(exc).__name__)

    threading.Thread(target=send, daemon=True).start()
