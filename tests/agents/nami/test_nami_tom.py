"""Testes do tom "Nami sem bronca" (spec 092, US 6, FR-038).

Garante que a personalidade da Nami em todos os canais editados (ADK, Hermes, claude.ai,
documentação e scripts agendados) nunca reclama, ironiza ou culpa, traz fato + um passo
pequeno quando algo passa do limite e elogia o hábito de conferir.
"""

from datetime import date
from pathlib import Path
from unittest.mock import patch
import zipfile

from agents.nami.agent import nami_agent
from scripts import process_recurring_charges, send_budget_alert, send_monthly_report

ROOT = Path(__file__).resolve().parents[3]

_FRASES_PROIBIDAS = (
    "OUTRO gasto",
    "Você vai me arruinar",
    "fique furiosa",
    "comemore com ganância",
    "Tom ganancioso",
    "obcecada por dinheiro",
    "raiva/euforia",
    "ESTOUROU",
    "alerta de orçamento!",
    "sugira UM corte concreto",
)


def _ler(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# ─── Personalidade e skills ───────────────────────────────────────────────────


def test_agent_py_segue_tom_sem_bronca():
    instrucao = nami_agent.instruction
    for proibida in _FRASES_PROIBIDAS:
        assert proibida not in instrucao, f"Frase proibida encontrada em agent.py: {proibida!r}"
    assert "sem bronca" in instrucao.lower()
    assert "passo pequeno" in instrucao.lower()
    assert "hábito de conferir" in instrucao.lower()
    assert 'Sempre comece com "Nami:"' in instrucao


def test_agents_md_secao_personalidade_sem_bronca():
    texto = _ler("agents/nami/AGENTS.md")
    inicio = texto.index("## Personalidade e formatação")
    fim = texto.index("### Templates HTML", inicio)
    secao = texto[inicio:fim]
    for proibida in _FRASES_PROIBIDAS:
        assert proibida not in secao
    assert "sem bronca" in secao.lower()
    assert "passo pequeno" in secao.lower()
    assert "hábito de conferir" in secao.lower()


def test_skills_hermes_e_claude_ai_tem_regras_de_tom_sem_bronca():
    for rel in (
        "hermes/skills/nami-financas/SKILL.md",
        "claude_ai/skills/nami-financas/SKILL.md",
    ):
        texto = _ler(rel)
        for proibida in _FRASES_PROIBIDAS:
            assert proibida not in texto, f"{rel}: {proibida!r}"
        assert "sem bronca" in texto.lower(), rel
        assert "passo pequeno" in texto.lower(), rel
        assert "hábito de conferir" in texto.lower(), rel
        assert "recomeçar de hoje" in texto.lower(), rel


def test_rotinas_makima_nami_orcamento_e_fechamento_mes_sem_bronca():
    texto = _ler("hermes/skills/rotinas-makima/SKILL.md")
    i_orc = texto.index("- **nami-orcamento**")
    i_fec = texto.index("- **fechamento-mes**")
    i_dig = texto.index("- **digest-dia**")
    orc = texto[i_orc:i_fec]
    fec = texto[i_fec:i_dig]

    for bloco in (orc, fec):
        assert "FR-038" in bloco
        assert "sem bronca" in bloco.lower()
        assert "passo pequeno" in bloco.lower()
    assert "sugira UM corte concreto" not in orc
    assert "nami_budget_alert:<AAAA-MM>:<Cat=quase|estourou>" in orc
    assert "hábito" in fec.lower()
    assert "nami_monthly_report:<AAAA-MM>" in fec


def test_build_skills_empacota_nami_financas_atualizada(tmp_path, monkeypatch):
    from claude_ai import build_skills

    monkeypatch.setattr(build_skills, "DIST_DIR", tmp_path)
    gerados = build_skills.build(["nami-financas"])
    assert len(gerados) == 1 and gerados[0].name == "nami-financas.zip"
    with zipfile.ZipFile(gerados[0]) as zf:
        conteudo = zf.read("nami-financas/SKILL.md").decode("utf-8")
    assert "Tom (sem bronca)" in conteudo
    assert "hábito de conferir" in conteudo.lower()


# ─── Scripts agendados ────────────────────────────────────────────────────────


def test_budget_alert_passou_do_limite_traz_fato_e_passo_pequeno():
    envelopes = [
        {"categoria": "Lazer", "gasto": 320.0, "limite": 200.0, "pct_usado": 160.0, "estourado": True},
    ]
    msg = send_budget_alert._build_message(envelopes, today=date(2026, 11, 21))
    assert "passou do limite em <b>R$120.00</b>" in msg
    assert "faltam 10 dias no mês" in msg
    assert "R$12.00/dia" in msg
    assert "Passo pequeno:" in msg
    assert "ESTOUROU" not in msg and "alerta de orçamento!" not in msg


def test_budget_alert_ultimo_dia_do_mes_propoe_ajuste_para_proximo_mes():
    envelopes = [
        {"categoria": "Comer Fora", "gasto": 550.0, "limite": 500.0, "pct_usado": 110.0, "estourado": True},
    ]
    msg = send_budget_alert._build_message(envelopes, today=date(2026, 11, 30))
    assert "último dia do mês" in msg
    assert "Passo pequeno:" in msg


def test_budget_alert_apenas_perto_do_limite_mostra_ritmo_diario():
    envelopes = [
        {"categoria": "Mercado", "gasto": 540.0, "limite": 600.0, "pct_usado": 90.0, "estourado": False},
    ]
    msg = send_budget_alert._build_message(envelopes, today=date(2026, 11, 25))
    assert "perto do limite, restam <b>R$60.00</b>" in msg
    assert "R$10.00/dia" in msg
    assert "fecha no azul" in msg


def test_monthly_report_elogia_habito_suaviza_ponto_fraco_e_da_passo_pequeno():
    resumos = {
        "2026-10": {"status": "ok", "total": 1800.0, "summary": {"Comer Fora": 900.0, "Mercado": 600.0, "Lazer": 300.0}},
        "2026-09": {"status": "ok", "total": 1500.0, "summary": {}},
    }
    saude = {
        "status": "ok",
        "score": 68,
        "message": "Saúde financeira em 2026-10: 68/100. Ponto forte: dívida de cartão (25/25). Ponto fraco: taxa de gasto (10/25).",
    }
    with patch.object(send_monthly_report, "_today_date", return_value=date(2026, 11, 1)), \
         patch.object(send_monthly_report, "get_spending_summary", side_effect=lambda period, group_by: resumos[period]), \
         patch.object(send_monthly_report, "get_financial_health_score", return_value=saude):
        texto = send_monthly_report.build_report()

    assert "Boa por acompanhar o mês" in texto
    assert "Ponto fraco:" not in texto
    assert "Onde cabe olhar:" in texto
    assert "Passo pequeno para o mês novo:" in texto
    assert "Comer Fora" in texto


def test_monthly_report_mes_sem_gastos_acolhe_sem_culpa():
    resumos = {
        "2026-10": {"status": "ok", "total": 0.0, "summary": {}},
        "2026-09": {"status": "ok", "total": 0.0, "summary": {}},
    }
    with patch.object(send_monthly_report, "_today_date", return_value=date(2026, 11, 1)), \
         patch.object(send_monthly_report, "get_spending_summary", side_effect=lambda period, group_by: resumos[period]), \
         patch.object(send_monthly_report, "get_financial_health_score", return_value={"status": "error"}):
        texto = send_monthly_report.build_report()

    assert "Sem gastos registrados em 2026-10" in texto
    assert "Recomeçar de hoje" in texto
    assert "sumiu" not in texto.lower()


def test_recurring_charges_tom_calmo_com_passo_simples():
    hoje = date(2026, 11, 20)
    subs = [
        {"id": "1", "name": "Spotify", "categoria": "Moradia", "valor": 21.9, "ciclo": "mensal", "next_billing": "2026-11-20",
         "kind": "assinatura", "auto_lancar": True, "next_billing_day": 20, "quitados": None},
        {"id": "2", "name": "Luz", "categoria": "Moradia", "valor": 240.0, "ciclo": "mensal", "next_billing": "2026-11-20",
         "kind": "conta_fixa", "auto_lancar": False, "next_billing_day": 20, "quitados": None},
        {"id": "3", "name": "Internet", "categoria": "Moradia", "valor": 119.9, "ciclo": "mensal", "next_billing": "2026-11-23",
         "kind": "conta_fixa", "auto_lancar": False, "next_billing_day": 23, "quitados": None},
    ]
    with patch.object(process_recurring_charges, "_today_date", return_value=hoje), \
         patch.object(process_recurring_charges, "ensure_schema"), \
         patch.object(process_recurring_charges, "run_select", return_value=subs), \
         patch.object(process_recurring_charges, "_desde", return_value=None), \
         patch.object(process_recurring_charges, "_lancados_sem_aviso", return_value=[{"id": "t", "name": "Spotify", "categoria": "Assinaturas", "valor": 21.9}]), \
         patch.object(process_recurring_charges, "ja_avisados", return_value=set()), \
         patch.object(process_recurring_charges, "vagas_de_pergunta", return_value=3), \
         patch.object(process_recurring_charges, "valores_do_mes", return_value={}), \
         patch.object(process_recurring_charges, "itens_a_pagar", return_value={}), \
         patch.object(process_recurring_charges, "pay_subscription", return_value={"status": "ok"}):
        resumo = process_recurring_charges.process()

    html = resumo["html"]
    assert "Já lançadas no seu mapa" in html
    assert "Vencem em 3 dias" in html
    # A conta que o dono paga à mão virou a pergunta "Pagou a luz?", num aviso próprio com botões (FR-040).
    assert [p["name"] for p in resumo["perguntas"]] == ["Luz"] and "Luz" not in html
    assert "⚠️" not in html
    assert "Cobrando em 3 dias" not in html
