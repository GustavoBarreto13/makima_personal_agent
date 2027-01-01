"""Regras puras das metas (spec 113): semana, análise do experimento e a porta da IA.

Sem banco e sem rede: a IA é trocada por uma resposta pronta, e todos os textos são inventados.
"""

from datetime import date, timedelta

import pytest

from agents.kaguya import experiment_adherence as ADH
from agents.kaguya import experiment_analysis as EA
from agents.kaguya import goal_ai
from agents.kaguya import goal_week as GW

SEG = date(2027, 1, 4)  # uma segunda-feira


# ── Semana ───────────────────────────────────────────────────────────────────
def test_o_minimo_vale_a_semana_e_a_proxima_comeca_do_zero():
    logs = {SEG + timedelta(days=1): "minimum"}
    assert GW.week_summary(logs, week_start=SEG, target=3, hard=False)["cared"] is True
    nova = GW.week_summary(logs, week_start=SEG + timedelta(days=7), target=3, hard=False)
    assert (nova["done"], nova["cared"]) == (0, False)
    # Um registro normal não completa o ritmo de 3, mas basta numa semana difícil.
    um = {SEG: "normal"}
    assert GW.week_summary(um, week_start=SEG, target=3, hard=False)["cared"] is False
    assert GW.week_summary(um, week_start=SEG, target=3, hard=True)["cared"] is True


def test_pergunta_do_mes_nao_insiste_e_a_do_prazo_aparece_uma_vez():
    def convite(hoje, ultima=None, status="active"):
        return GW.review_invite(status=status, created_on=date(2027, 1, 31), deadline=date(2027, 4, 10),
                                last_review=ultima, today=hoje)

    assert convite(date(2027, 2, 27)) is None
    assert convite(date(2027, 2, 28)) == "month"                       # 31 de janeiro + 1 mês
    assert convite(date(2027, 3, 1), ultima=date(2027, 2, 28)) is None  # dispensou ontem
    assert convite(date(2027, 4, 10), ultima=date(2027, 4, 1)) == "deadline"
    assert convite(date(2027, 4, 11), ultima=date(2027, 4, 10)) is None
    assert convite(date(2027, 4, 10), status="closed") is None


# ── Análise do experimento ───────────────────────────────────────────────────
def _log(i, done=True, feeling=None, **extra):
    return {"period_date": SEG + timedelta(days=i), "done": done, "feeling": feeling, "note": None, **extra}


def test_poucos_registros_nao_viram_padrao():
    logs = [_log(0, feeling=1), _log(1, feeling=1), _log(2, feeling=5), _log(3, feeling=5), _log(4, feeling=5)]
    out = EA.analyze(logs, cadence="daily", done=5, expected=5)
    assert out["enough"] is False and out["pattern"] is None
    # Dias fechados sozinhos pela Makima não contam como algo que a pessoa registrou.
    out = EA.analyze(logs + [_log(5, done=False, auto_logged=True)], cadence="daily", done=5, expected=6)
    assert out["enough"] is False


def test_diferenca_clara_vem_com_os_dias_que_a_mostram():
    # Segunda a sexta com sensação 2; sábado e domingo com 5.
    logs = [_log(i, feeling=5 if i >= 5 else 2) for i in range(7)]
    padrao = EA.analyze(logs, cadence="daily", done=7, expected=7)["pattern"]
    assert padrao["kind"] == "weekend_feeling"
    assert padrao["a"] == {"avg": 5, "dates": ["2027-01-09", "2027-01-10"]} and len(padrao["b"]["dates"]) == 5


def test_encerrar_antes_congela_a_conta_de_dias():
    def conta(hoje):
        return ADH.summary(start_date=SEG, end_date=SEG + timedelta(days=9), status="completed", today=hoje,
                           closed_on=SEG + timedelta(days=4), logs=[_log(i) for i in range(4)])["periods_expected"]

    assert conta(SEG + timedelta(days=4)) == conta(SEG + timedelta(days=60)) == 5


# ── IA ───────────────────────────────────────────────────────────────────────
@pytest.fixture
def ia(monkeypatch):
    """Troca a IA por uma resposta pronta e guarda o que seria enviado."""
    from agents.journal import values

    enviados, resposta = [], {}
    monkeypatch.setattr(goal_ai, "_ask", lambda prompt, schema: enviados.append(prompt) or resposta.get("out"))
    monkeypatch.setattr(values, "areas_for_goals", lambda: {"available": True, "areas": [
        {"key": "educacao", "label": "Educação", "text": "Quero aprender com calma e dividir o que aprendo.", "importance": 8},
        {"key": "saude", "label": "Saúde", "text": "TEXTO-DE-SAUDE", "importance": 9}]})
    return enviados, resposta


def test_saude_nunca_chega_na_ia(ia):
    enviados, _ = ia
    exp = {"id": 1, "title": "x", "logs": [{"period_date": "2027-01-04", "done": True}], "is_health": True}
    assert goal_ai.compare_value("caminhar", "saude")["status"] == "health"
    assert goal_ai.compare_value("caminhar", "educacao", about_health=True)["status"] == "health"
    assert goal_ai.experiment_ideas("caminhar", "saude")["status"] == "health"
    assert goal_ai.experiment_reading(1, load=lambda _: exp)["status"] == "health"
    # Sem saber se é de saúde, pergunta antes de enviar.
    assert goal_ai.experiment_ideas("caminhar")["status"] == "needs_health_answer"
    assert goal_ai.experiment_reading(1, load=lambda _: {**exp, "is_health": None})["status"] == "needs_health_answer"
    assert enviados == []


def test_citacao_inventada_e_afirmacao_no_lugar_de_pergunta_somem(ia):
    enviados, resposta = ia
    resposta["out"] = {
        "matches": [{"goal_quote": "ler 3 vezes", "value_quote": "aprender com calma", "why": "ler ensina"},
                    {"goal_quote": "ler 3 vezes", "value_quote": "ser o melhor da turma", "why": "inventado"}],
        "questions": ["Com quem você vai dividir?", "Sua meta deveria ser outra."]}
    out = goal_ai.compare_value("Ler 3 vezes por semana", "educacao")
    assert [m["value"] for m in out["matches"]] == ["aprender com calma"]
    assert out["questions"] == ["Com quem você vai dividir?"]
    # Só a área escolhida foi enviada.
    assert len(enviados) == 1 and "TEXTO-DE-SAUDE" not in enviados[0]


def test_ia_fora_do_ar_nao_trava_e_ideias_tem_limite(ia):
    _, resposta = ia
    assert goal_ai.compare_value("ler", "educacao")["status"] == "unavailable"
    sem_ia = goal_ai.experiment_ideas("ler", "educacao")
    assert sem_ia["status"] == "unavailable" and len(sem_ia["ideas"]) == 3
    resposta["out"] = {"ideas": [{"action": "ler 1 página", "days": d} for d in (7, 90, 5, 6, 8)]}
    ideias = goal_ai.experiment_ideas("ler", "educacao")["ideas"]
    assert [i["title"] for i in ideias] == [f"Eu vou ler 1 página por {d} dias" for d in (7, 5, 6)]
