"""Testes do digest matinal da Lucy (scripts/send_lucy_digest.py) e do alerta do scheduler.

Cobrem o incidente de 29/11/2026: o Gmail IMAP deu timeout na reconexão usada só para
etiquetar e o digest inteiro foi perdido, mesmo com a classificação já pronta.

Usage:
    pytest tests/test_lucy_digest_script.py
"""

from unittest.mock import MagicMock

import requests

from scheduler import notify
from scripts import send_lucy_digest as digest

# Um email de exemplo, no formato que gmail_imap.fetch_emails devolve.
_EMAIL = {
    "imap_uid": "1",
    "gmail_msgid": "abc",
    "from_name": "Fulano",
    "from_addr": "fulano@example.com",
    "subject": "Oi",
}

# A classificação correspondente, no formato que classify_emails devolve.
_RESULT = {
    "classified": [
        {"uid": "1", "category": "Pessoal", "priority": "alta", "action": "responder", "summary": "resumo"}
    ],
    "usage": {"prompt_tokens": 1, "candidates_tokens": 1},
}


def _prepara(monkeypatch, *, conexao):
    """Troca as dependências externas do script por dublês e devolve (envio, persistencia)."""
    monkeypatch.setattr(digest.gmail_imap, "yesterday_search_criteria", lambda: "CRIT")
    monkeypatch.setattr(digest.gmail_imap, "fetch_emails", lambda criteria, limit: [_EMAIL])
    monkeypatch.setattr(digest, "classify_emails", lambda emails: _RESULT)
    monkeypatch.setattr(digest.gmail_imap, "open_connection", conexao)
    envio = MagicMock(return_value=True)
    persistencia = MagicMock()
    monkeypatch.setattr(digest, "send_notification", envio)
    monkeypatch.setattr(digest, "persist_classified", persistencia)
    return envio, persistencia


def test_digest_e_enviado_mesmo_se_reconexao_para_etiquetar_falhar(monkeypatch):
    """Timeout ao reconectar no IMAP não pode impedir o envio nem o histórico."""

    def conexao_falha():
        raise TimeoutError("The read operation timed out")

    envio, persistencia = _prepara(monkeypatch, conexao=conexao_falha)

    assert digest.main() == 0
    envio.assert_called_once()
    persistencia.assert_called_once()


def test_digest_continua_com_etiquetas_quando_imap_funciona(monkeypatch):
    """Caminho feliz: etiqueta o email, envia e persiste."""
    mail = MagicMock()
    envio, persistencia = _prepara(monkeypatch, conexao=lambda: mail)
    aplicadas = []
    monkeypatch.setattr(digest.gmail_imap, "apply_label", lambda m, uid, cat: aplicadas.append((uid, cat)))

    assert digest.main() == 0
    assert aplicadas == [("1", "Pessoal")]
    mail.logout.assert_called_once()
    envio.assert_called_once()
    persistencia.assert_called_once()


def test_alerta_do_telegram_nao_vaza_o_token_no_log(monkeypatch, caplog):
    """A mensagem de erro do requests traz a URL com o token; ela precisa sair mascarada."""
    token = "123456:SEGREDO"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_ALERT_CHAT_ID", "42")

    def post_falha(url, **kwargs):
        raise requests.HTTPError(f"403 Client Error: Forbidden for url: {url}")

    monkeypatch.setattr(notify.requests, "post", post_falha)

    with caplog.at_level("WARNING", logger="scheduler.notify"):
        notify.send_telegram_alert("job_x", "erro")

    assert "Falha ao enviar alerta" in caplog.text
    assert token not in caplog.text
