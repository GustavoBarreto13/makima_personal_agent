"""Testes das tools do digest da Kaguya e da revisão da Violet escritos pelo Hermes (spec 082, Fase 5)."""

import pytest

from agents.kaguya import digest_hermes as K
from agents.kurisu import revisao_hermes as V


@pytest.fixture
def avisos(monkeypatch):
    """Troca o envio de aviso por um falso que guarda a chamada."""
    enviados = []

    def _enviar(**kw):
        enviados.append(kw)
        return {"status": "ok", "id": 1, "duplicado": False}

    import agents.avisos.toolset as T
    monkeypatch.setattr(T, "enviar_aviso", _enviar)
    return enviados


def test_kaguya_motor_python_nao_faz_nada(monkeypatch):
    monkeypatch.setenv("MOTOR_KAGUYA_DIGEST", "python")
    assert K.salvar_digest_dia([{"id": 1, "label": "x"}], "texto")["status"] == "ignored"


def test_kaguya_shadow_envia_mas_nao_grava(monkeypatch, avisos):
    monkeypatch.setenv("MOTOR_KAGUYA_DIGEST", "shadow")
    monkeypatch.setattr(K, "_ids_existentes", lambda ids: set(ids))
    gravou = []
    monkeypatch.setattr(K.D, "persist_digest", lambda *a, **k: gravou.append(a) or 1)
    r = K.salvar_digest_dia([{"id": 7, "label": "Pagar luz", "reason": "vence hoje"}], "Dia leve.")
    assert r["status"] == "success" and r["persistido"] is False and not gravou
    assert avisos[0]["job"] == "kaguya_digest" and "**1.** Pagar luz" in avisos[0]["texto"]


def test_kaguya_hermes_grava_antes_e_descarta_se_o_aviso_falha(monkeypatch):
    monkeypatch.setenv("MOTOR_KAGUYA_DIGEST", "hermes")
    monkeypatch.setattr(K, "_ids_existentes", lambda ids: set(ids))
    monkeypatch.setattr(K.D, "persist_digest", lambda *a, **k: 42)
    descartados = []
    monkeypatch.setattr(K.D, "discard_digest", lambda i: descartados.append(i))
    import agents.avisos.toolset as T
    monkeypatch.setattr(T, "enviar_aviso", lambda **kw: {"status": "error", "message": "sem canal"})
    r = K.salvar_digest_dia([{"id": 7, "label": "x"}], "t")
    assert r["status"] == "error" and descartados == [42]


def test_kaguya_ignora_ids_inventados(monkeypatch, avisos):
    monkeypatch.setenv("MOTOR_KAGUYA_DIGEST", "shadow")
    monkeypatch.setattr(K, "_ids_existentes", lambda ids: set())
    assert K.salvar_digest_dia([{"id": 999, "label": "fantasma"}], "t")["status"] == "error"


def _acoes(n):
    return [{"texto": f"ação {i}", "motivo": "porque"} for i in range(n)]


def test_violet_valida_tom_e_numero_de_acoes(monkeypatch):
    monkeypatch.setenv("MOTOR_VIOLET_WEEKLY_REVIEW", "shadow")
    base = dict(week_start="2026-12-07", verdict="v", essay_md="x" * 300, foi_bem=[], piorou=[], padroes=[])
    assert V.salvar_revisao_semanal(tone="zangado", actions=_acoes(3), **base)["status"] == "error"
    assert V.salvar_revisao_semanal(tone="guia", actions=_acoes(1), **base)["status"] == "error"


def test_violet_shadow_so_avisa_e_nao_grava(monkeypatch, avisos):
    monkeypatch.setenv("MOTOR_VIOLET_WEEKLY_REVIEW", "shadow")
    from agents.kurisu import weekly_review as W
    gravou = []
    monkeypatch.setattr(W, "gravar_revisao", lambda *a, **k: gravou.append(a))
    r = V.salvar_revisao_semanal("2026-12-07", "Semana firme", "guia", "x" * 300, ["a"], ["b"], ["c"], _acoes(3))
    assert r["status"] == "success" and r["gravado"] is False and not gravou
    assert avisos[0]["job"] == "violet_weekly_review"


def test_violet_motor_python_nao_faz_nada(monkeypatch):
    monkeypatch.setenv("MOTOR_VIOLET_WEEKLY_REVIEW", "python")
    r = V.salvar_revisao_semanal("2026-12-07", "v", "guia", "x" * 300, [], [], [], _acoes(3))
    assert r["status"] == "ignored"
