"""Leitor do Itaú (spec 092, US 9): formatos públicos conhecidos. O texto real do celular ainda não foi visto."""

import pytest

from agents.nami.bank_parse import APP_ITAU, parse_notification


@pytest.mark.parametrize("texto, kind, valor, loja, forma, final, vezes", [
    ("Compra aprovada no cartão final 1234 no valor de R$ 50,00 em PADARIA SOL dia 23/12 às 10:31", "gasto", 50.0, "PADARIA SOL", "credito", "1234", 1),
    ("ITAU: COMPRA APROVADA CARTAO FINAL 1234 R$ 1.250,00 MAGAZINE LUIZA 23/12 as 10:31", "gasto", 1250.0, "MAGAZINE LUIZA", "credito", "1234", 1),
    ("Compra aprovada no seu cartão ****9876, R$ 32,90 - IFOOD *REST. Limite disponível R$ 900,00", "gasto", 32.9, "IFOOD *REST", "credito", "9876", 1),
    ("Compra aprovada em 3x no cartão final 1234 no valor de R$ 300,00 em RENNER", "gasto", 300.0, "RENNER", "credito", "1234", 3),
    ("Você enviou um Pix de R$ 120,00 para Maria Silva em 23/12", "gasto", 120.0, "Maria Silva", "pix", None, 1),
    ("Você recebeu um Pix de R$ 80,00 de João Souza", "entrada", 80.0, "João Souza", "pix", None, 1),
    ("Pagamento de boleto realizado no valor de R$ 287,45 para ENEL SP", "gasto", 287.45, "ENEL SP", "boleto", None, 1),
    ("Compra cancelada no cartão final 1234 de R$ 50,00 em PADARIA SOL", "estorno", 50.0, "PADARIA SOL", "credito", "1234", 1),
])
def test_formatos_conhecidos(texto, kind, valor, loja, forma, final, vezes):
    assert parse_notification(APP_ITAU, "Itaú", texto) == {
        "kind": kind, "valor": valor, "merchant": loja, "forma": forma, "card_last4": final, "installments": vezes}


@pytest.mark.parametrize("texto", ["Movimento estranho de R$ 12,00", "Débito automático de R$ 77,00 SABESP efetuado"])
def test_o_que_nao_bate_vira_nao_entendi_e_nunca_some(texto):
    assert parse_notification(APP_ITAU, "Itaú", texto)["kind"] == "nao_entendi"


@pytest.mark.parametrize("texto", ["Compra não aprovada R$ 50,00 LOJA", "Sua fatura fechou em R$ 900,00", "Aumente seu limite para R$ 5.000,00"])
def test_o_que_nao_e_movimentacao_e_ignorado(texto):
    assert parse_notification(APP_ITAU, "Itaú", texto) is None
