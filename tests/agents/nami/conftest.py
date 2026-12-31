"""Preparação comum dos testes da Nami."""

import pytest


@pytest.fixture(autouse=True)
def _sem_ia_de_verdade(monkeypatch):
    """Tirar a chave do Gemini: nenhum teste pode mandar um arquivo para fora nem gastar cota."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
