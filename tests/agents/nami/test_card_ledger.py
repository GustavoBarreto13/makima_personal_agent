"""Testes da conta pura do cartão no plano de dívidas (spec 092, US 10, FR-071).

A regra-mãe é conferida por sorteio, com semente fixa, em qualquer ordem de compra, estorno, pagamento,
parcelamento e exclusão: ``dívida antiga + faturas novas - crédito = Despesa - Receita - Transferência``.
Não usa banco.

Usage:
    pytest tests/agents/nami/test_card_ledger.py
"""

import random
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agents.nami.card_ledger import calcular_razao

# Cartão que fecha dia 6 e vence dia 13; plano salvo em 15/12/2026 ao meio-dia (UTC).
CORTE = {"congelado_data": "2026-12-15", "congelado_em": "2026-12-15T12:00:00+00:00"}
ANTES = datetime(2026, 12, 15, 11, tzinfo=timezone.utc)
DEPOIS = datetime(2026, 12, 15, 13, tzinfo=timezone.utc)
J8 = date(2027, 1, 8)
JAN = (2027, 1)


def _tx(id: str, tipo: str, valor: float, dia: date, quando: datetime | None = DEPOIS, source: str = "manual") -> dict:
    """Montar um lançamento de cartão inventado."""
    return {"id": id, "tipo": tipo, "valor": valor, "data": dia, "created_at": quando, "source": source}


def _razao(txs: list[dict], hoje: date = J8, parcelamentos: dict | None = None):
    """Calcular o razão com o cartão e o corte padrão dos testes."""
    return calcular_razao(txs, CORTE, 6, hoje, parcelamentos or {})


VELHA = _tx("v", "Despesa", 8000, date(2026, 7, 15), ANTES)
NOVA = _tx("n", "Despesa", 300, date(2026, 12, 20))


def test_regra_mae_por_sorteio():
    """A soma fecha com a dívida real em qualquer mistura, e crédito só existe com tudo pago."""
    rng = random.Random(92)
    for _ in range(4000):
        txs, parcelamentos = [], {}
        for i in range(rng.randint(1, 4)):
            tipo = rng.choice(["Despesa", "Despesa", "Despesa", "Receita", "Transferencia"])
            txs.append(_tx(f"a{i}", tipo, rng.randint(1, 900000) / 100, date(2026, 7, 1) + timedelta(rng.randint(0, 160)), ANTES))
        for i in range(rng.randint(0, 12)):
            tipo = rng.choice(["Despesa", "Despesa", "Receita", "Transferencia", "Transferencia"])
            fonte = rng.choice(["plano_dividas", "webapp", "parcelamento_fatura"]) if tipo == "Transferencia" else "manual"
            # Datas de novembro são lançamentos retroativos; as de março e abril ainda são futuras em parte das conferências.
            dia = date(2026, 11, 1) + timedelta(rng.randint(0, 180))
            quando = rng.choice([DEPOIS + timedelta(minutes=i), DEPOIS + timedelta(minutes=i), None])
            txs.append(_tx(f"d{i}", tipo, rng.randint(1, 300000) / 100, dia, quando, fonte))
            if fonte == "parcelamento_fatura" and rng.random() < 0.8:
                parcelamentos[f"d{i}"] = rng.choice(["2026-08", "2026-12", "2027-01", "2027-02"])
        if rng.random() < 0.3:
            txs.pop(rng.randrange(len(txs)))  # apagar ou desfazer qualquer lançamento
        for hoje in (date(2026, 12, 15), J8, date(2027, 2, 14), date(2027, 4, 30)):
            r = _razao(txs, hoje, parcelamentos)
            real = sum(
                (1 if t["tipo"] == "Despesa" else -1) * Decimal(str(t["valor"])) for t in txs if t["data"] <= hoje
            )
            contexto = (txs, parcelamentos, hoje)
            assert r.antiga + r.total_novas - r.credito == real, contexto
            assert r.antiga >= 0 and r.credito >= 0 and all(v >= 0 for v in r.novas.values()), contexto
            assert r.credito == 0 or r.antiga + r.total_novas == 0, contexto
            assert sum(r.antigas.values()) == r.antiga, contexto
            assert all(r.pago_plano_mes.get(m, 0) <= v for m, v in r.pago_mes.items()), contexto


def test_estorno_abate_faturas_novas_antes_da_divida_antiga_e_nao_conta_como_pago():
    r = _razao([VELHA, NOVA, _tx("e", "Receita", 500, date(2026, 12, 22))])
    assert r.antiga == 7800 and r.total_novas == 0
    assert r.pago_mes == {}


def test_pagamento_do_plano_abate_a_divida_antiga_e_so_a_sobra_vai_para_a_nova():
    velha = {**VELHA, "valor": 480}
    r = _razao([velha, NOVA, _tx("p", "Transferencia", 600, J8, source="plano_dividas")])
    assert r.antiga == 0 and r.novas[JAN] == 180
    assert r.pago_mes == {"2027-01": 480} and r.pago_plano_mes == {"2027-01": 480}


def test_outro_pagamento_abate_fechadas_depois_antiga_depois_aberta():
    # Em 08/01 a fatura de janeiro fechou; a compra de 07/01 está na de fevereiro, ainda aberta.
    aberta = _tx("n2", "Despesa", 50, date(2027, 1, 7))
    velha = {**VELHA, "valor": 100}
    r = _razao([velha, NOVA, aberta, _tx("p", "Transferencia", 420, J8, source="webapp")])
    assert r.novas == {JAN: 0, (2027, 2): 30} and r.antiga == 0
    assert r.pago_mes == {"2027-01": 100} and r.pago_plano_mes == {}


def test_parcelamento_abate_a_fatura_parcelada_e_nao_conta_como_pago():
    # Duas faturas antigas (agosto e outubro): parcelar a de outubro deixa a de agosto em aberto.
    outra = _tx("v2", "Despesa", 1000, date(2026, 9, 15), ANTES)
    acerto = _tx("s", "Transferencia", 1000, J8, source="parcelamento_fatura")
    r = _razao([VELHA, outra, NOVA, acerto], parcelamentos={"s": "2026-10"})
    assert r.antigas == {(2026, 8): 8000, (2026, 10): 0} and r.novas[JAN] == 300 and r.pago_mes == {}
    # Fatura nova: a parte nova dela primeiro, e o resto na dívida antiga.
    r2 = _razao([VELHA, NOVA, {**acerto, "valor": 400}], parcelamentos={"s": "2027-01"})
    assert r2.novas[JAN] == 0 and r2.antiga == 7900


def test_corte_usa_data_e_momento_do_lancamento():
    # Lançada depois do plano com data de antes: é compra nova. Sem momento gravado, vale só a data.
    retroativa = _tx("r", "Despesa", 70, date(2026, 12, 10))
    sem_momento = _tx("s", "Despesa", 30, date(2026, 12, 10), None)
    r = _razao([VELHA, retroativa, sem_momento])
    assert r.antiga == 8030 and r.novas == {JAN: 70}


def test_sobra_vira_credito_e_abate_a_proxima_compra_e_futuro_nao_conta():
    velha = {**VELHA, "valor": 100}
    pago = _tx("p", "Transferencia", 250, date(2026, 12, 16), source="webapp")
    assert _razao([velha, pago, NOVA], date(2026, 12, 18)).credito == 150
    r = _razao([velha, pago, NOVA])
    assert r.credito == 0 and r.novas[JAN] == 150


# ─── Parte do mês já coberta pelo gasto (compra deste mês, anterior ao plano) ───

def _lanc(id_: str, tipo: str, valor: float, dia: str, source: str = "", novo: bool = False) -> dict:
    """Lançamento simples; ``novo`` diz se foi feito depois do corte do plano."""
    criado = datetime.fromisoformat("2026-12-15T15:00:00+00:00" if novo else "2026-12-14T12:00:00+00:00")
    return {"id": id_, "tipo": tipo, "valor": valor, "data": date.fromisoformat(dia), "created_at": criado, "source": source}


_CORTE_DEZ = {"congelado_data": "2026-12-15", "congelado_em": "2026-12-15T12:00:00+00:00"}


@pytest.mark.parametrize("extras,no_gasto,parcelamentos,esperado", [
    # Só a compra do mês cobre; os 300 de julho são de meses anteriores.
    ([], {"dez"}, {}, (1000.0, 300.0)),
    # Compra fora do gasto (recomeço do acompanhamento ou outro mês) não cobre nada.
    ([], set(), {}, (0.0, 1300.0)),
    # Estorno que abateu a dívida antiga já voltou para o livre: cobre só o gasto líquido.
    ([_lanc("est", "Receita", 900.0, "2026-12-15", novo=True)], {"dez", "est"}, {}, (100.0, 300.0)),
    # Estorno de compra nova não mexe na cobertura das antigas.
    ([_lanc("n1", "Despesa", 200.0, "2026-12-15", novo=True), _lanc("n2", "Receita", 200.0, "2026-12-15", novo=True)],
     {"dez", "n1", "n2"}, {}, (1000.0, 300.0)),
    # Pagar no mês não muda a conta do início do mês.
    ([_lanc("pg", "Transferencia", 480.0, "2026-12-15", "plano_dividas", novo=True)], {"dez"}, {}, (1000.0, 300.0)),
    # Fatura de janeiro parcelada: a compra saiu da dívida antiga e não pode cobrir os 300 de julho.
    ([_lanc("ac", "Transferencia", 1000.0, "2026-12-15", "parcelamento_fatura", novo=True)], {"dez"}, {"ac": "2027-01"}, (0.0, 300.0)),
])
def test_cobertura_separa_compras_do_mes_da_divida_de_meses_anteriores(extras, no_gasto, parcelamentos, esperado):
    base = [_lanc("jul", "Despesa", 300.0, "2026-07-15"), _lanc("dez", "Despesa", 1000.0, "2026-12-10")]
    razao = calcular_razao(base + extras, _CORTE_DEZ, 6, date(2026, 12, 15), parcelamentos)
    assert tuple(float(v) for v in razao.cobertura(no_gasto, "2026-12")) == esperado
