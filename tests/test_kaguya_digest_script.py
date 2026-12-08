"""Ordem do job do digest da Kaguya (scripts/send_kaguya_digest.py).

O digest é gravado ANTES de ser enviado (a resposta do usuário precisa achar a sugestão
pendente) e, se nenhum canal recebe, é marcado como expirado. Sem banco: as funções de
persistência e envio são trocadas por versões falsas que anotam a ordem das chamadas.
"""

import pytest

from scripts import send_kaguya_digest as job


@pytest.fixture
def ordem(monkeypatch):
    """Troca contexto, IA, persistência e envio por falsos; devolve a lista de eventos."""
    eventos: list[str] = []
    monkeypatch.setattr(job, "build_digest_context", lambda: {"today": "2026-12-08"})
    monkeypatch.setattr(job, "generate_suggestion", lambda ctx: {"items": [{"n": 1}]})
    monkeypatch.setattr(job, "build_whatsapp_digest", lambda ctx, sug: "texto")
    monkeypatch.setattr(job, "persist_digest", lambda data, itens: eventos.append("grava") or 42)
    monkeypatch.setattr(job, "discard_digest", lambda digest_id: eventos.append(f"descarta:{digest_id}"))
    return eventos


def test_grava_antes_de_enviar(ordem, monkeypatch):
    monkeypatch.setattr(job, "send_notification", lambda *a, **k: ordem.append("envia") or True)
    assert job.main() == 0
    assert ordem == ["grava", "envia"]


def test_envio_sem_nenhum_canal_descarta_o_digest(ordem, monkeypatch):
    monkeypatch.setattr(job, "send_notification", lambda *a, **k: ordem.append("envia") or False)
    assert job.main() == 1
    assert ordem == ["grava", "envia", "descarta:42"]


def test_falha_ao_gravar_nao_envia(ordem, monkeypatch):
    def _quebra(data, itens):
        raise RuntimeError("banco fora")

    monkeypatch.setattr(job, "persist_digest", _quebra)
    monkeypatch.setattr(job, "send_notification", lambda *a, **k: ordem.append("envia") or True)
    assert job.main() == 1
    assert ordem == []
