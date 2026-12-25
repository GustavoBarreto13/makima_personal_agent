"""Testes unitários do motor puro de dívidas (agents/nami/debt_math.py — spec 092, US 10).

Cobre: estimativa de custo de atraso (com taxa cadastrada, média BCB e teto legal de 100%),
cálculo do que cabe (folga padrão 10%), 3 ritmos (30/60/90%, Equilibrado marcado, bloqueio
quando não cobre juros), ordens mais cara vs menor primeiro, financiamento imobiliário sem
extra, efeito bola de neve, mês "só o mínimo", comparação de renegociação e "o que pagar
primeiro" sem linguagem de culpa.
"""

from datetime import date

import pytest

from agents.nami import debt_math as dm

HOJE = date(2026, 12, 15)


def _divida(
    id: str,
    tipo: str,
    name: str,
    saldo: float,
    taxa: float = 0.0,
    parcela: float = 0.0,
    subtipo: str = "",
    atrasada: bool = False,
    dias_atraso: int = 0,
    desconto_folha: bool = False,
    recebe_extra: bool | None = None,
) -> dict:
    """Atalho para montar um dicionário normalizado de dívida."""
    sub = subtipo or tipo
    return {
        "id": id,
        "tipo": tipo,
        "subtipo": sub,
        "name": name,
        "saldo": saldo,
        "parcela_minima": parcela,
        "valor_mes_referencia": parcela,
        "taxa_juros_mensal": taxa,
        "taxa_estimada": False,
        "recebe_extra": (sub != "imobiliario" and not desconto_folha) if recebe_extra is None else recebe_extra,
        "desconto_folha": desconto_folha,
        "atrasada": atrasada,
        "dias_atraso": dias_atraso,
        "sistema": "PRICE" if tipo == "emprestimo" else ("ROTATIVO" if tipo == "cartao" else "SEM_JUROS"),
        "amortizacao_sac": 0.0,
    }


# ─── Custo do atraso no cartão (FR-053 / FR-072) ─────────────────────────────

def test_custo_atraso_com_taxa_cadastrada_sempre_marcado_como_estimativa():
    r = dm.estimar_custo_atraso_cartao(1000.0, 15, taxa_juros_mensal=0.12)
    assert r["estimativa"] is True
    assert r["taxa_estimada"] is False
    assert r["dias_atraso"] == 15
    assert r["multa"] == 20.0
    assert r["custo_acumulado"] > 20.0
    assert r["custo_por_dia"] > 0 and r["custo_por_mes"] == 120.0


def test_custo_atraso_sem_taxa_usa_media_bcb_e_respeita_teto_legal_100_pct():
    r = dm.estimar_custo_atraso_cartao(1000.0, 30, taxa_juros_mensal=None)
    assert r["estimativa"] is True and r["taxa_estimada"] is True
    assert r["taxa_usada_mensal"] == dm.TAXA_ROTATIVO_MEDIA_BCB
    assert "Banco Central" in r["aviso_estimativa"]

    # Atraso muito longo não ultrapassa 100% do principal (Lei 14.690/2023).
    longo = dm.estimar_custo_atraso_cartao(1000.0, 600, taxa_juros_mensal=0.15)
    assert longo["teto_legal_atingido"] is True
    assert longo["custo_acumulado"] == 1000.0
    assert longo["custo_por_dia"] == 0.0


# ─── Capacidade: "o que cabe" (FR-067) ───────────────────────────────────────

def test_calcular_o_que_cabe_usa_folga_padrao_10_pct_e_aceita_override():
    cap = dm.calcular_o_que_cabe(
        renda=5000.0, contas_fixas=1500.0, parcelas_obrigatorias=500.0, gasto_dia_a_dia=1000.0,
    )
    assert cap["folga"] == 500.0 and cap["folga_padrao_usada"] is True
    assert cap["cabe_extra"] == 1500.0 and cap["cabe_extra_positivo"] == 1500.0

    # Folga personalizada substitui os 10%.
    cap2 = dm.calcular_o_que_cabe(5000.0, 1500.0, 500.0, 1000.0, folga=300.0)
    assert cap2["folga"] == 300.0 and cap2["folga_padrao_usada"] is False
    assert cap2["cabe_extra"] == 1700.0

    # Quando não sobra, cabe_extra é negativo mas cabe_extra_positivo é 0.
    apertado = dm.calcular_o_que_cabe(2000.0, 1500.0, 500.0, 500.0)
    assert apertado["cabe_extra"] < 0 and apertado["cabe_extra_positivo"] == 0.0


# ─── Simulação, ordens, imobiliário e bola de neve (FR-056/057/069/072) ──────

def test_mais_cara_primeiro_economiza_juros_e_menor_primeiro_ataca_menor_saldo():
    dividas = [
        _divida("c1", "cartao", "Nubank", saldo=3000.0, taxa=0.12),
        _divida("e1", "emprestimo", "Pessoal", saldo=800.0, taxa=0.02, parcela=200.0),
    ]
    sim_cara = dm.simular_quitacao(dividas, extra_mensal=700.0, ordem="mais_cara", hoje=HOJE)
    sim_menor = dm.simular_quitacao(dividas, extra_mensal=700.0, ordem="menor_primeiro", hoje=HOJE)

    assert sim_cara["proxima_divida"]["name"] == "Nubank"
    assert sim_menor["proxima_divida"]["name"] == "Pessoal"
    assert sim_cara["juros_total"] < sim_menor["juros_total"]
    assert sim_cara["proximo_marco"] is not None


def test_financiamento_imobiliario_recebe_apenas_parcela_normal():
    dividas = [
        _divida("casa", "emprestimo", "Casa", saldo=50000.0, taxa=0.008, parcela=1000.0, subtipo="imobiliario"),
        _divida("p1", "pessoa", "Irmão", saldo=1000.0, taxa=0.0, parcela=0.0),
    ]
    sim = dm.simular_quitacao(dividas, extra_mensal=500.0, ordem="mais_cara", hoje=HOJE)
    # Mesmo tendo juros maiores que a dívida com pessoa, a casa NÃO recebe extra (FR-069).
    assert sim["proxima_divida"]["name"] == "Irmão"
    cron_casa = next(c for c in sim["cronograma_dividas"] if c["id"] == "casa")
    assert cron_casa["extra_mes_1"] == 0.0 and cron_casa["recebe_extra"] is False


def test_efeito_bola_de_neve_passa_parcela_para_proxima_divida():
    dividas = [
        _divida("e1", "emprestimo", "Curto", saldo=400.0, taxa=0.01, parcela=200.0),
        _divida("e2", "emprestimo", "Longo", saldo=3000.0, taxa=0.01, parcela=300.0),
    ]
    com_bola = dm.simular_quitacao(dividas, extra_mensal=0.0, ordem="menor_primeiro", hoje=HOJE)
    so_e2 = dm.simular_quitacao([dividas[1]], extra_mensal=0.0, ordem="menor_primeiro", hoje=HOJE)
    # Quando e1 termina (~2 meses), seus R$ 200 aceleram e2 -> termina antes do que e2 sozinha!
    assert com_bola["meses_total"] < so_e2["meses_total"]


def test_teto_legal_100_pct_aplicado_na_simulacao_de_cartao():
    # Cartão de R$ 1.000 a 15%/mês pagando R$ 160/mês (pouco acima dos juros iniciais) -> acumula muitos juros,
    # mas o teto legal de 100% limita os juros totais do cartão a R$ 1.000.
    dividas = [_divida("c1", "cartao", "Nubank", saldo=1000.0, taxa=0.15)]
    sim = dm.simular_quitacao(dividas, extra_mensal=160.0, ordem="mais_cara", hoje=HOJE)
    assert sim["teto_legal_aplicado"] is True
    assert sim["juros_total"] <= 1000.01


def test_mes_so_o_minimo_recalcula_termino():
    dividas = [_divida("e1", "emprestimo", "Pessoal", saldo=3000.0, taxa=0.02, parcela=200.0)]
    normal = dm.simular_quitacao(dividas, extra_mensal=500.0, hoje=HOJE, apenas_minimo_mes_atual=False)
    minimo = dm.simular_quitacao(dividas, extra_mensal=500.0, hoje=HOJE, apenas_minimo_mes_atual=True)
    assert minimo["meses_total"] >= normal["meses_total"]
    assert minimo["parte_mes_emprestimos_extra"] == 0.0


# ─── Ritmos e renegociação (FR-068 / FR-070) ─────────────────────────────────

def test_montar_ritmos_oferece_tres_com_equilibrado_marcado():
    dividas = [_divida("e1", "emprestimo", "Carro", saldo=6000.0, taxa=0.015, parcela=400.0)]
    cap = dm.calcular_o_que_cabe(renda=5000.0, contas_fixas=1500.0, parcelas_obrigatorias=400.0, gasto_dia_a_dia=1000.0)
    res = dm.montar_ritmos(dividas, cap, ordem="mais_cara", hoje=HOJE)

    assert [r["id"] for r in res["ritmos"]] == ["leve", "equilibrado", "rapido"]
    assert [r["pct_do_que_cabe"] for r in res["ritmos"]] == [30, 60, 90]
    assert res["ritmo_marcado"] == "equilibrado"
    assert [r["marcado"] for r in res["ritmos"]] == [False, True, False]
    # Rápido termina antes ou igual ao Equilibrado, que termina antes ou igual ao Leve.
    assert res["ritmos"][2]["meses_total"] <= res["ritmos"][1]["meses_total"] <= res["ritmos"][0]["meses_total"]


def test_montar_ritmos_nunca_oferece_ritmo_que_nao_cobre_juros():
    # Cartão de R$ 5.000 a 14%/mês -> juros do mês 1 = R$ 700. Cabe R$ 1.000 -> Leve (300) e Equilibrado (600) NÃO cobrem!
    # Só o Rápido (900) cobre os juros!
    dividas = [_divida("c1", "cartao", "Nubank", saldo=5000.0, taxa=0.14, atrasada=True)]
    cap = dm.calcular_o_que_cabe(renda=4000.0, contas_fixas=1600.0, parcelas_obrigatorias=0.0, gasto_dia_a_dia=1000.0)
    # folga 400 -> cabe_extra = 1000 -> leve 300, equilibrado 600, rapido 900.
    res = dm.montar_ritmos(dividas, cap, hoje=HOJE)
    assert [r["id"] for r in res["ritmos"]] == ["rapido"]
    assert res["ritmos_bloqueados"] == ["leve", "equilibrado"]
    assert res["ritmo_marcado"] == "rapido"
    assert res["minimo_para_cair"] > 700.0
    assert res["renegociar_recomendado"] is True

    # Quando NEM o Rápido cobre os juros -> nenhum ritmo oferecido + renegociar já!
    cap_baixo = dm.calcular_o_que_cabe(renda=2500.0, contas_fixas=1500.0, parcelas_obrigatorias=0.0, gasto_dia_a_dia=500.0)
    res_baixo = dm.montar_ritmos(dividas, cap_baixo, hoje=HOJE)
    assert res_baixo["ritmos"] == []
    assert res_baixo["nao_cabe_no_orcamento"] is True
    assert res_baixo["renegociar_recomendado"] is True
    assert res_baixo["valor_possivel_oferecer"] == cap_baixo["cabe_extra_positivo"]


def test_montar_ritmos_deficit_so_com_emprestimos_leva_a_renegociacao():
    # Renda 2.000, contas fixas 1.200, gasto dia a dia 500, folga 200 -> sobram 100 antes das parcelas,
    # mas o empréstimo cobra 500/mês (cabe_extra = -400). Não deve fabricar 3 ritmos idênticos!
    dividas = [_divida("e1", "emprestimo", "Moto", saldo=6000.0, taxa=0.02, parcela=500.0)]
    cap = dm.calcular_o_que_cabe(renda=2000.0, contas_fixas=1200.0, parcelas_obrigatorias=500.0, gasto_dia_a_dia=500.0)
    res = dm.montar_ritmos(dividas, cap, hoje=HOJE)
    assert cap["cabe_extra"] == -400.0
    assert res["ritmos"] == []
    assert res["nao_cabe_no_orcamento"] is True
    assert res["renegociar_recomendado"] is True
    assert res["valor_possivel_oferecer"] == 100.0


def test_montar_ritmos_bloqueados_expoe_minimo_total_e_aviso():
    dividas = [
        _divida("c1", "cartao", "Nubank", saldo=5000.0, taxa=0.14, atrasada=True),
        _divida("e1", "emprestimo", "Moto", saldo=3000.0, taxa=0.015, parcela=300.0),
    ]
    cap = dm.calcular_o_que_cabe(renda=4500.0, contas_fixas=1600.0, parcelas_obrigatorias=300.0, gasto_dia_a_dia=1150.0)
    # folga 450 -> cabe_extra = 1000 -> leve 300 e equilibrado 600 bloqueados; rapido 900 passa.
    res = dm.montar_ritmos(dividas, cap, hoje=HOJE)
    assert res["ritmos_bloqueados"] == ["leve", "equilibrado"]
    assert res["minimo_total_mes"] == round(300.0 + res["minimo_para_cair"], 2)
    assert res["aviso_minimo_para_cair"] and "juros" in res["aviso_minimo_para_cair"]


def test_comparar_proposta_renegociacao_mostra_economia_e_se_cabe():
    dividas = [_divida("c1", "cartao", "Nubank", saldo=3000.0, taxa=0.14, atrasada=True)]
    comp = dm.comparar_proposta_renegociacao(
        dividas_alvo=dividas,
        proposta_parcelas=12,
        proposta_valor_parcela=320.0,  # total 3840 (~4% a.m.) vs rotativo 14% a.m.
        extra_atual=500.0,
        capacidade_extra=600.0,
        hoje=HOJE,
    )
    assert comp["proposta"]["total_pago"] == 3840.0
    assert comp["proposta"]["cabe_no_mes"] is True
    assert comp["economia_juros"] > 0
    assert comp["vale_a_pena"] is True


# ─── Mês apertado: o que pagar primeiro (FR-058) ─────────────────────────────

def test_o_que_pagar_primeiro_protege_cartao_atrasado_antes_de_pessoa_sem_culpa():
    dividas = [
        _divida("p1", "pessoa", "Mãe", saldo=500.0, taxa=0.0, parcela=250.0),
        _divida("e1", "emprestimo", "Carro", saldo=5000.0, taxa=0.015, parcela=500.0),
        _divida("c1", "cartao", "Nubank", saldo=1200.0, taxa=0.14, parcela=400.0, atrasada=True, dias_atraso=8),
        _divida("f1", "emprestimo", "Consignado", saldo=3000.0, taxa=0.018, parcela=300.0, desconto_folha=True),
    ]
    res = dm.ordenar_o_que_pagar_primeiro(dividas, valor_disponivel=950.0)
    assert [o["name"] for o in res["ordem"]] == ["Nubank", "Carro", "Mãe"]
    assert [o["cabe_no_valor"] for o in res["ordem"]] == [True, True, False]
    assert len(res["desconto_folha"]) == 1 and res["desconto_folha"][0]["name"] == "Consignado"
    # Sem tom de culpa.
    msg_low = res["mensagem"].lower()
    for palavra_proibida in ("culpa", "irrespons", "vergonha", "falha"):
        assert palavra_proibida not in msg_low
