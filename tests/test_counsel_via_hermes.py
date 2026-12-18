"""Testes do botão do Conselho do Dia que pede ao Hermes, com plano B (spec 088) — sem rede nem banco.

O que vale é o BANCO: só conta como "via Hermes" se o conselho ficou com model='hermes' e atualizado depois do pedido.
"""

from datetime import datetime, timedelta, timezone

from agents.kurisu import counsel
from webapp.backend import config, counsel_via_hermes as H

T0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)


def _prepara(monkeypatch, estados, hermes_ok=True):
    """Troca banco, Hermes e Gemini por falsos. `estados` = sequência devolvida por `_estado` (antes, depois)."""
    seq = iter(estados)
    chamadas = {"hermes": 0, "gemini": 0}
    monkeypatch.setattr(config, "HERMES_API_URL", "http://hermes:8642")
    monkeypatch.setattr(H, "_estado", lambda d, t: next(seq))

    def _pedir(date):
        chamadas["hermes"] += 1
        if not hermes_ok:
            raise RuntimeError("Hermes fora do ar")

    monkeypatch.setattr(H, "_pedir_ao_hermes", _pedir)
    monkeypatch.setattr(counsel, "get_conselho", lambda d, t=1: {"essay_md": "texto"})

    def _gemini(d, t=1):
        chamadas["gemini"] += 1
        return {"status": "ok", "counsel": {"essay_md": "antigo"}}

    monkeypatch.setattr(counsel, "gerar_conselho", _gemini)
    return chamadas


def test_hermes_gravou_de_verdade_nao_chama_o_gemini(monkeypatch):
    c = _prepara(monkeypatch, [None, {"model": "hermes", "updated_at": T0}])
    r = H.gerar_via_hermes("2026-12-18")
    assert r["status"] == "ok" and r["counsel"]["via"] == "hermes" and c == {"hermes": 1, "gemini": 0}


def test_regerar_exige_atualizacao_mais_nova(monkeypatch):
    c = _prepara(monkeypatch, [{"model": "hermes", "updated_at": T0}, {"model": "hermes", "updated_at": T0 + timedelta(seconds=30)}])
    assert H.gerar_via_hermes("2026-12-18")["counsel"]["via"] == "hermes" and c["gemini"] == 0


def test_hermes_respondeu_mas_nao_gravou_cai_no_gemini(monkeypatch):
    """Resposta educada do Hermes sem gravar no banco não conta: o plano B entra."""
    c = _prepara(monkeypatch, [{"model": "gemini", "updated_at": T0}, {"model": "gemini", "updated_at": T0}])
    r = H.gerar_via_hermes("2026-12-18")
    assert r["counsel"]["via"] == "gemini" and c == {"hermes": 1, "gemini": 1}


def test_hermes_fora_do_ar_cai_no_gemini(monkeypatch):
    c = _prepara(monkeypatch, [None], hermes_ok=False)
    assert H.gerar_via_hermes("2026-12-18")["counsel"]["via"] == "gemini" and c["gemini"] == 1


def test_sem_hermes_configurado_usa_o_gemini(monkeypatch):
    c = _prepara(monkeypatch, [])
    monkeypatch.setattr(config, "HERMES_API_URL", "")
    assert H.gerar_via_hermes("2026-12-18")["counsel"]["via"] == "gemini" and c["hermes"] == 0


def test_erro_do_dia_vazio_passa_adiante(monkeypatch):
    _prepara(monkeypatch, [None], hermes_ok=False)
    monkeypatch.setattr(counsel, "gerar_conselho", lambda d, t=1: {"status": "error", "message": "nada escrito"})
    assert H.gerar_via_hermes("2026-12-18") == {"status": "error", "message": "nada escrito"}
