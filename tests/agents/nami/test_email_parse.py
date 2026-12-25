"""O que um e-mail financeiro conta (spec 092, FR-015 e FR-019). Textos inventados."""

from datetime import date, datetime, timedelta, timezone

import pytest

from agents.nami.email_parse import banco_do_remetente, campos_da_ia, ler_email

AGORA = datetime(2026, 12, 23, 8, 0, tzinfo=timezone(timedelta(hours=-3)))


def email(de="avisos@itau.com.br", assunto="Compra aprovada", texto="", quando="Tue, 22 Dec 2026 23:30:00 -0300"):
    return {"from_addr": de, "from_name": "Loja", "subject": assunto, "texto": texto, "date": quando}


def ia(**c):
    return {"category": "Finance", "financeiro": campos_da_ia({f"fin_{k}": v for k, v in c.items()})}


def test_banco_conhecido_e_lido_sem_ia():
    r = ler_email(email(texto="Compra aprovada no cartão final 1234 no valor de R$ 50,00 em PADARIA SOL"), {}, AGORA)
    assert (r["app"], r["data"], r["lido"]["valor"], r["lido"]["merchant"], r["lido"]["card_last4"]) == (
        "com.itau", date(2026, 12, 22), 50.0, "PADARIA SOL", "1234")


def test_tabela_do_email_vence_a_frase():
    r = ler_email(email(texto="Sua compra foi aprovada.\nValor: R$ 1.050,00\nEstabelecimento: LOJA AZUL\nCartão final 9876"), {}, AGORA)
    assert (r["lido"]["valor"], r["lido"]["merchant"], r["lido"]["card_last4"]) == (1050.0, "LOJA AZUL", "9876")


def test_dominio_falso_nao_passa_por_banco():
    assert banco_do_remetente("x@itau.com.br.golpe.net") is None and banco_do_remetente("x@meuitau.com.br") is None


def test_loja_usa_os_campos_da_classificacao():
    r = ler_email(email(de="r@app.com"), ia(tipo="gasto", valor=39.9, loja="App", forma="credito", data="2026-12-21", parcelas=3), AGORA)
    assert r["data"] == date(2026, 12, 21) and r["lido"] == {
        "kind": "gasto", "valor": 39.9, "merchant": "App", "forma": "credito", "installments": 3, "card_last4": None}


def test_conta_que_chegou_nao_e_gasto():
    assert ler_email(email(de="x@enel.com"), ia(tipo="conta", valor=287.45, loja="Enel", data="2026-12-28"), AGORA) == {
        "tipo": "conta", "cobrador": "Enel", "valor": 287.45, "vencimento": date(2026, 12, 28)}


@pytest.mark.parametrize("campos", [{}, {"tipo": "nada", "valor": 5}, {"tipo": "gasto"}, {"tipo": "gasto", "valor": -3}, {"tipo": "gasto", "valor": "nan"},
                                    {"tipo": "apagar tudo", "valor": 5}])
def test_campo_estranho_da_ia_e_descartado(campos):
    assert ler_email(email(de="x@y.com"), ia(**campos), AGORA) is None


def test_data_absurda_vira_a_da_chegada():
    assert ler_email(email(de="r@app.com"), ia(tipo="gasto", valor=5, data="2020-01-01"), AGORA)["data"] == date(2026, 12, 22)


def test_promocao_do_banco_nao_vira_nada():
    assert ler_email(email(assunto="Oferta", texto="Empréstimo pré-aprovado de até R$ 5.000,00"), {}, AGORA) is None
