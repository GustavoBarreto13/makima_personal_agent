"""Testa o retry com backoff da leitura de emails da Lucy (sem rede)."""

import imaplib

import pytest

from agents.lucy import gmail_imap


def test_repete_e_funciona_na_terceira(monkeypatch):
    esperas = []
    monkeypatch.setattr(gmail_imap.time, "sleep", esperas.append)
    chamadas = {"n": 0}

    def instavel():
        chamadas["n"] += 1
        if chamadas["n"] < 3:
            raise TimeoutError("The read operation timed out")
        return ["ok"]

    assert gmail_imap._with_retry(instavel) == ["ok"]
    assert chamadas["n"] == 3
    assert esperas == [5, 15]


def test_desiste_depois_de_tres_tentativas(monkeypatch):
    monkeypatch.setattr(gmail_imap.time, "sleep", lambda s: None)

    def sempre_falha():
        raise imaplib.IMAP4.error("sessão derrubada")

    with pytest.raises(imaplib.IMAP4.error):
        gmail_imap._with_retry(sempre_falha)


def test_nao_repete_erro_de_programacao(monkeypatch):
    monkeypatch.setattr(gmail_imap.time, "sleep", lambda s: None)
    chamadas = {"n": 0}

    def bug():
        chamadas["n"] += 1
        raise KeyError("bug")

    with pytest.raises(KeyError):
        gmail_imap._with_retry(bug)
    assert chamadas["n"] == 1
