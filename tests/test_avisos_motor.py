"""Testes do domínio MCP `avisos` e da chave de motor por job (spec 082, fase 1)."""

import os

os.environ.setdefault("MAKIMA_MCP_TOKEN", "test-token")

import pytest

from agents import motor as motor_mod
from agents.avisos import toolset
from mcp_servers.makima.registry import DOMAINS
from notifications.kinds import KINDS


# ---------- motor() ----------

def test_motor_padrao_e_python(monkeypatch):
    monkeypatch.delenv("MOTOR_JOB_X", raising=False)
    assert motor_mod.motor("job_x") == "python"
    assert motor_mod.python_deve_rodar("job_x") is True


@pytest.mark.parametrize("valor,esperado", [("shadow", "shadow"), (" HERMES ", "hermes"), ("python", "python")])
def test_motor_le_variavel_ignorando_caixa_e_espaco(monkeypatch, valor, esperado):
    monkeypatch.setenv("MOTOR_JOB_X", valor)
    assert motor_mod.motor("job_x") == esperado


def test_motor_valor_desconhecido_cai_em_python(monkeypatch):
    monkeypatch.setenv("MOTOR_JOB_X", "talvez")
    assert motor_mod.motor("job_x") == "python"


def test_python_so_para_no_modo_hermes(monkeypatch):
    monkeypatch.setenv("MOTOR_JOB_X", "shadow")
    assert motor_mod.python_deve_rodar("job_x") is True
    monkeypatch.setenv("MOTOR_JOB_X", "hermes")
    assert motor_mod.python_deve_rodar("job_x") is False


def test_lucy_digest_e_sempre_hermes_mesmo_com_variavel_antiga(monkeypatch):
    # Job 100% migrado: um MOTOR_LUCY_DIGEST=shadow esquecido no painel não pode reativar o "(beta)" nem o envio antigo.
    for valor in ("shadow", "python", "hermes"):
        monkeypatch.setenv("MOTOR_LUCY_DIGEST", valor)
        assert motor_mod.motor("lucy_digest") == "hermes"
    assert motor_mod.python_deve_rodar("lucy_digest") is False


# ---------- catálogo ----------

def test_todos_os_tipos_permitidos_existem_no_catalogo():
    assert set(toolset.TIPOS_PERMITIDOS) <= set(KINDS)


def test_aviso_de_compra_e_so_da_nami():
    # Desde a spec 092 quem avisa de compra é a Nami, com botões que lançam: texto de fora não pode imitar esse aviso.
    assert "nami_compra_detectada" in KINDS and "nami_compra_detectada" not in toolset.TIPOS_PERMITIDOS


def test_dominio_avisos_registrado():
    assert "avisos" in DOMAINS
    assert [t.__name__ for t in DOMAINS["avisos"]] == ["enviar_aviso"]


# ---------- markdown ----------

def test_markdown_escapa_html_do_modelo():
    saida = toolset.markdown_para_html("<script>alert(1)</script> **ok**")
    assert "<script>" not in saida
    assert "&lt;script&gt;" in saida
    assert "<b>ok</b>" in saida


def test_markdown_link_so_http():
    assert '<a href="https://a.com">x</a>' in toolset.markdown_para_html("[x](https://a.com)")
    # javascript: não vira link
    assert "<a " not in toolset.markdown_para_html("[x](javascript:alert(1))")


def test_markdown_lista_vira_bolinha():
    assert toolset.markdown_para_html("- a\n- b") == "• a\n• b"


# ---------- enviar_aviso ----------

class _FakeStore:
    """Substitui notifications.store: sem banco."""

    def __init__(self, existentes=()):
        self.existentes = set(existentes)

    def dedup_exists(self, chave):
        return chave in self.existentes

    def id_by_dedup(self, chave):
        return 42


@pytest.fixture
def envios(monkeypatch):
    """Captura as chamadas a send_notification e troca o store por um falso."""
    chamadas = []

    def _fake_send(message, **kw):
        chamadas.append({"message": message, **kw})
        return True

    import notifications
    import scheduler.notify_channels as nc

    monkeypatch.setattr(nc, "send_notification", _fake_send)
    fake = _FakeStore()
    monkeypatch.setattr(notifications, "store", fake, raising=False)
    monkeypatch.setitem(__import__("sys").modules, "notifications.store", fake)
    return chamadas


def test_tipo_invalido_e_recusado(envios):
    r = toolset.enviar_aviso("hackeado", "t", "x", "r")
    assert r["status"] == "error" and "Tipo de aviso inválido" in r["message"]
    assert envios == []


def test_titulo_ou_texto_vazio_e_recusado(envios):
    assert toolset.enviar_aviso("makima_semana", " ", "x", "r")["status"] == "error"
    assert toolset.enviar_aviso("makima_semana", "t", "", "r")["status"] == "error"
    assert envios == []


def test_texto_gigante_e_recusado(envios):
    r = toolset.enviar_aviso("makima_semana", "t", "a" * 7000, "r")
    assert r["status"] == "error" and envios == []


def test_aviso_ok_passa_kind_origem_e_dedup(envios):
    r = toolset.enviar_aviso("makima_semana", "Plano", "**Sexta** livre", "Resumo", chave_dedup="semana:1", origem="fechamento-sexta")
    assert r == {"status": "ok", "id": 42, "duplicado": False}
    (c,) = envios
    assert c["kind"] == "makima_semana" and c["source_ref"] == "fechamento-sexta"
    assert c["dedup_key"] == "semana:1" and c["skip_if_sent"] is True
    assert c["message"] == "<b>Sexta</b> livre" and c["long"] is True


def test_sem_chave_gera_uma_unica(envios):
    toolset.enviar_aviso("makima_pendencia", "t", "x", "r")
    toolset.enviar_aviso("makima_pendencia", "t", "x", "r")
    assert envios[0]["dedup_key"] != envios[1]["dedup_key"]


def test_job_em_python_nao_envia(envios, monkeypatch):
    monkeypatch.delenv("MOTOR_BUDGET_ALERT", raising=False)
    r = toolset.enviar_aviso("nami_budget_alert", "t", "x", "r", job="budget_alert")
    assert r["status"] == "ignored" and envios == []


def test_job_em_sombra_marca_beta_e_prefixa_chave(envios, monkeypatch):
    monkeypatch.setenv("MOTOR_BUDGET_ALERT", "shadow")
    toolset.enviar_aviso("nami_budget_alert", "Orçamento", "x", "r", chave_dedup="orc:2026-12", job="budget_alert")
    (c,) = envios
    assert c["title"] == "(beta) Orçamento" and c["dedup_key"] == "shadow:orc:2026-12"


def test_job_em_hermes_envia_normal(envios, monkeypatch):
    monkeypatch.setenv("MOTOR_BUDGET_ALERT", "hermes")
    toolset.enviar_aviso("nami_budget_alert", "Orçamento", "x", "r", chave_dedup="orc:1", job="budget_alert")
    (c,) = envios
    assert c["title"] == "Orçamento" and c["dedup_key"] == "orc:1"


def test_nenhum_canal_recebeu_vira_erro(monkeypatch):
    import scheduler.notify_channels as nc

    import notifications

    monkeypatch.setattr(nc, "send_notification", lambda *a, **k: False)
    # setattr no pacote (e não só em sys.modules): se `notifications.store` já foi importado por outro teste,
    # `from notifications import store` lê o atributo do pacote e acabaria no banco de verdade.
    monkeypatch.setattr(notifications, "store", _FakeStore(), raising=False)
    r = toolset.enviar_aviso("makima_semana", "t", "x", "r")
    assert r["status"] == "error"
