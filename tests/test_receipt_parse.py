"""Recibos inventados (spec 099): o que está claro é lido, e o que é dúvida volta vazio."""

from datetime import date

import pytest

from agents.nami.receipt_parse import parse_receipt

HOJE = date(2026, 11, 15)


# (texto do recibo, loja, valor, data)
@pytest.mark.parametrize("texto, loja, valor, data", [
    ("PADARIA DO BAIRRO LTDA\nCNPJ 12.345.678/0001-90\nPAO FRANCES 5,00\nCAFE 6,50\nTOTAL R$ 11,50\n15/11/2026 08:12", "Padaria do Bairro", 11.5, "2026-11-15"),
    ("Mercado Sol\nSubtotal 90,00\nDesconto 10,00\nTotal 80,00\nDinheiro 100,00\nTroco 20,00\n14/11/26", "Mercado Sol", 80.0, "2026-11-14"),
    ("FARMACIA VIDA\nQTD TOTAL DE ITENS 3\nVALOR TOTAL R$ 1.234,56\nVALOR A PAGAR R$ 1.200,00\nData 10/11/2026", "Farmacia Vida", 1200.0, "2026-11-10"),
    ("COMPROVANTE\nVISA CREDITO\nPOSTO CENTRAL\n12/11/2026 18:40\nVALOR: 150,00\nAPROVADO", "Posto Central", 150.0, "2026-11-12"),
    ("Livraria Lua\nTOTAL\n59,90\n01/11/2026", "Livraria Lua", 59.9, "2026-11-01"),
    ("CUPOM FISCAL\nRESTAURANTE DA PRAÇA\nTotal a pagar 72,30\nTroca até 30/11/2026\n13-11-2026", "Restaurante da Praça", 72.3, "2026-11-13"),
    ("PET SHOP AMIGO\nVALOR PAGO R$ 45,00\nVALOR PAGO R$ 45,00\n09.11.2026", "Pet Shop Amigo", 45.0, "2026-11-09"),
    ("Via do cliente\nCinema Azul\nValor da compra 28,00\n08/11/2026", "Cinema Azul", 28.0, "2026-11-08"),
    ("ESTACIONAMENTO NORTE\nEntrada 07/11/2026 10:00\nSaida 07/11/2026 12:00\nTOTAL 15,00", "Estacionamento Norte", 15.0, "2026-11-07"),
    ("LOJA MODELO S.A.\nTributos aprox. total 4,20\nTOTAL R$ 30,00\n06/11/2026", "Loja Modelo", 30.0, "2026-11-06"),
    ("Sorveteria\nTotal R$ 9 , 90\n05/11/2026", "Sorveteria", 9.9, "2026-11-05"),
    ("12.345.678/0001-90\nRua das Flores, 10\nAçougue Bom Corte\nTOTAL 64,00\n04/11/2026", "Açougue Bom Corte", 64.0, "2026-11-04"),
    # ── dúvida: o campo volta vazio ──
    ("Mercado Sol\nPAO 5,00\nLEITE 6,00\n14/11/2026", "Mercado Sol", None, "2026-11-14"),
    ("Mercado Sol\nTOTAL 80,00\nTOTAL 90,00\n14/11/2026", "Mercado Sol", None, "2026-11-14"),
    ("Mercado Sol\nTOTAL 80\n14/11/2026", "Mercado Sol", None, "2026-11-14"),
    ("Mercado Sol\nTOTAL 80,00\n14/11/2026\n12/11/2026", "Mercado Sol", 80.0, None),
    ("Mercado Sol\nTOTAL 80,00\n14/11/2016", "Mercado Sol", 80.0, None),
    ("Mercado Sol\nTOTAL 80,00\n20/11/2026", "Mercado Sol", 80.0, None),
    ("CNPJ 12.345.678/0001-90\n||| 0012 34\nTOTAL 80,00\n31/02/2026", "", 80.0, None),
    ("", "", None, None),
])
def test_le_o_que_esta_claro_e_deixa_a_duvida_vazia(texto, loja, valor, data):
    assert parse_receipt(texto, HOJE) == {"store": loja, "amount": valor, "date": data}
