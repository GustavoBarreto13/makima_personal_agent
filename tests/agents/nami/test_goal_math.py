"""Testes do motor puro das metas (spec 092, US 5): sem banco, só datas e dinheiro inventados."""

import random
from datetime import date, timedelta
from decimal import Decimal as D

from agents.nami import goal_math as g

SEXTA = date(2026, 12, 25)


def test_valor_da_semana_com_e_sem_data():
    alvo = date(2027, 7, 1)
    semanal = g.por_semana(D(6000), SEXTA, alvo, None)
    assert (g.semanas_ate(alvo, SEXTA), semanal, g.por_mes(semanal, D(6000))) == (28, D("214.29"), D("928.59"))
    # Bordas: hoje, domingo, a segunda que vem e o dia seguinte. Data que passou não pede tudo de uma vez.
    dias = [SEXTA, date(2026, 12, 27), date(2026, 12, 28), date(2026, 12, 29), date(2026, 12, 24)]
    assert [g.semanas_ate(d, SEXTA) for d in dias] == [1, 1, 1, 2, 0]
    assert g.por_semana(D(500), SEXTA, dias[-1], None) == 0
    # Sem data vale o que a pessoa disse, até o que falta, e a data é estimada.
    assert [g.por_semana(D(80), SEXTA, None, v) for v in (D(50), D(150), None)] == [50, 80, 0]
    assert g.data_estimada(D(500), D(150), SEXTA) == date(2027, 1, 17) and g.data_estimada(D(500), D(0), SEXTA) is None


def test_nao_cabe_da_duas_saidas_que_fecham_a_conta():
    r = g.conferir_se_cabe(D(6000), SEXTA, date(2027, 7, 1), None, D(400))
    assert r["cabe"] is False and r["cabe_por_semana"] == D("92.30")
    nova = r["saidas"]["nova_data"]
    assert r["saidas"]["valor_necessario"] == {"data": date(2027, 7, 1), "por_semana": D("214.29")}
    # Trocar a data pela sugerida faz a meta caber de verdade.
    assert g.conferir_se_cabe(D(6000), SEXTA, nova["data"], None, D(400))["cabe"] is True
    assert g.conferir_se_cabe(D(6000), SEXTA, date(2027, 7, 1), None, D(-50))["saidas"]["nova_data"] is None
    assert g.conferir_se_cabe(D(6000), SEXTA, date(2027, 7, 1), None, D(5000))["saidas"] is None
    # 24 anos guardando R$ 23 por semana não é uma saída.
    assert g.conferir_se_cabe(D(30000), SEXTA, date(2027, 7, 1), None, D(100))["saidas"]["nova_data"] is None


def test_sorteio_a_data_sugerida_sempre_cabe_e_o_valor_sempre_chega():
    r = random.Random(92)
    for _ in range(3000):
        falta, hoje = D(r.randint(1, 5_000_000)) / 100, SEXTA + timedelta(days=r.randint(0, 800))
        alvo = hoje + timedelta(days=r.randint(0, 900))
        semanal = g.por_semana(falta, hoje, alvo, None)
        n = g.semanas_ate(alvo, hoje)
        assert falta <= semanal * n < falta + n * g.CENTAVO + g.CENTAVO
        saidas = g.conferir_se_cabe(falta, hoje, alvo, None, D(r.randint(0, 300_000)) / 100)["saidas"]
        if saidas and saidas["nova_data"]:
            nova = saidas["nova_data"]
            assert g.por_semana(falta, hoje, nova["data"], None) <= nova["por_semana"]


def test_compra_a_vista_e_parcelada():
    r = g.comparar_compra(D(3000), 12, D("289.90"), D(200))
    assert (r["avista"]["total"], r["parcelado"]["total"], r["diferenca"]) == (D(3000), D("3478.80"), D("478.80"))
    assert r["parcelado"]["cabe"] is False


def test_divida_dois_caminhos_economia_e_juros_que_nao_fecham():
    divida = {"id": "c", "tipo": "cartao", "name": "Nubank", "saldo": 5000.0, "taxa_juros_mensal": 0.1, "parcela_minima": 0.0}
    r = g.caminhos_da_divida(divida, 0, SEXTA)
    menor, maior = r["opcoes"]
    assert (menor["meses"], menor["mes"], maior["meses"]) == (12, "2027-12", 6)
    assert r["economia"] == menor["juros"] - maior["juros"] > 0
    # Pagar menos que os juros nunca acaba: a Nami diz isso em vez de inventar uma economia.
    r = g.caminhos_da_divida({**divida, "tipo": "emprestimo"}, 0, SEXTA, [100, 900])
    assert [o["quita"] for o in r["opcoes"]] == [False, True] and r["economia"] is None
