"""Testes do motor puro das metas (spec 092, US 5): sem banco, só datas e dinheiro inventados."""

import random
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from agents.nami import goal_math as g

SEXTA = date(2026, 12, 25)


def test_viagem_de_julho_por_semana_e_por_mes():
    alvo = date(2027, 7, 1)
    semanal = g.por_semana(D(6000), SEXTA, alvo, None)
    assert g.semanas_ate(alvo, SEXTA) == 28 and semanal == D("214.29")
    assert g.por_mes(semanal, D(6000)) == D("928.59")


@pytest.mark.parametrize("alvo, semanas", [
    (SEXTA, 1), (date(2026, 12, 27), 1), (date(2026, 12, 28), 1), (date(2026, 12, 29), 2),
    (date(2026, 12, 24), 0), (date(2020, 1, 1), 0),
])
def test_semanas_ate_a_data(alvo, semanas):
    assert g.semanas_ate(alvo, SEXTA) == semanas


def test_data_que_passou_nao_pede_tudo_de_uma_vez():
    assert g.por_semana(D(500), SEXTA, date(2026, 12, 1), None) == 0


def test_sem_data_usa_o_valor_da_semana_e_estima_o_dia():
    assert g.por_semana(D(500), SEXTA, None, D(150)) == D(150)
    assert g.por_semana(D(80), SEXTA, None, D(150)) == D(80)
    assert g.por_semana(D(80), SEXTA, None, None) == 0
    assert g.data_estimada(D(500), D(150), SEXTA) == date(2027, 1, 17)
    assert g.data_estimada(D(500), D(0), SEXTA) is None and g.data_estimada(D(0), D(0), SEXTA) == SEXTA
    assert g.data_estimada(D(10**8), D("0.01"), SEXTA) is None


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


def test_sorteio_reserva_nunca_passa_do_livre_e_a_ordem_vale():
    r = random.Random(7)
    for _ in range(3000):
        base, antes, semana = (D(r.randint(a, b)) / 100 for a, b in ((-50_000, 500_000), (0, 100_000), (0, 100_000)))
        dias = r.randint(1, 31)
        pedidos = [(str(i), D(r.randint(0, 80_000)) / 100) for i in range(r.randint(0, 5))]
        reservas = g.repartir_reserva(base, antes, semana, dias, pedidos)
        total = sum(reservas.values(), D(0))
        assert total <= max(base - antes - semana, D(0))
        faltou = False
        for meta, pedido in pedidos:
            assert not (faltou and reservas.get(meta))
            faltou = faltou or reservas.get(meta, D(0)) < pedido


def test_compra_a_vista_e_parcelada():
    r = g.comparar_compra(D(3000), 12, D("289.90"), D(200))
    assert (r["avista"]["total"], r["parcelado"]["total"], r["diferenca"]) == (D(3000), D("3478.80"), D("478.80"))
    assert r["parcelado"]["cabe"] is False


def test_divida_dois_caminhos_e_economia():
    cartao = {"id": "c", "tipo": "cartao", "name": "Nubank", "saldo": 5000.0, "taxa_juros_mensal": 0.1, "parcela_minima": 0.0}
    r = g.caminhos_da_divida(cartao, 0, SEXTA)
    menor, maior = r["opcoes"]
    assert menor["quita"] and maior["quita"] and menor["meses"] == 12 and maior["meses"] == 6
    assert menor["mes"] == "2027-12" and r["economia"] == menor["juros"] - maior["juros"] > 0
    pessoa = {"id": "p", "tipo": "pessoa", "name": "Ana", "saldo": 600.0, "taxa_juros_mensal": 0.0, "parcela_minima": 200.0}
    r = g.caminhos_da_divida(pessoa, 200, SEXTA)
    assert [o["meses"] for o in r["opcoes"]] == [3, 2] and r["economia"] == 0


def test_pagamento_que_nao_cobre_os_juros_diz_que_nao_acaba():
    emprestimo = {"id": "l", "tipo": "emprestimo", "name": "Banco", "saldo": 5000.0, "taxa_juros_mensal": 0.1, "parcela_minima": 0.0}
    r = g.caminhos_da_divida(emprestimo, 0, SEXTA, [100, 900])
    assert r["opcoes"][0]["quita"] is False and r["opcoes"][1]["quita"] is True and r["economia"] is None
