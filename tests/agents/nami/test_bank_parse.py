"""Testes do leitor de notificações do Nubank (agents/nami/bank_parse.py, spec 092).

ORIGEM DOS TEXTOS: em 23/12/2026 ainda NÃO há amostras do celular do dono, e a busca na internet não achou
nenhuma publicação com o texto literal. Por isso TODOS os casos daqui são marcados como HIPOTESE. Quando
chegar um texto real, ele entra em ``REAIS`` com a fonte e a data; a lista vazia é proposital.

Execute com:
    pytest tests/agents/nami/test_bank_parse.py -v
"""

import pytest

from agents.nami.bank_parse import APP_NUBANK, parse_notification

# Textos vistos de verdade: (fonte, título, texto, esperado). Nenhum ainda.
REAIS: list[tuple[str, str, str, dict]] = []

# Textos plausíveis, escritos por nós: (título, texto, campos esperados).
HIPOTESES = [
    # Compras no crédito e no débito
    ("Compra no crédito aprovada", "Compra de R$ 1.299,90 APROVADA em PADARIA PÃO QUENTE para o cartão com final 1234.",
     {"kind": "gasto", "valor": 1299.90, "merchant": "PADARIA PÃO QUENTE", "forma": "credito", "card_last4": "1234"}),
    ("Compra aprovada", "Compra de R$ 40,00 em IFOOD",
     {"kind": "gasto", "valor": 40.0, "merchant": "IFOOD", "forma": "credito", "card_last4": None}),
    ("Compra no débito aprovada", "Compra de R$\u00a08,50 aprovada em Café São João no cartão final 9876",
     {"kind": "gasto", "valor": 8.5, "merchant": "Café São João", "forma": "debito", "card_last4": "9876"}),
    ("Compra aprovada", "Compra de R$ 25 aprovada em Amazon.com.br. Toque para ver os detalhes.",
     {"kind": "gasto", "valor": 25.0, "merchant": "Amazon.com.br"}),
    # Nome de loja com palavra de propaganda: a compra aprovada vence
    ("Compra aprovada", "Compra de R$ 30,00 aprovada em MERCADO DA OFERTA",
     {"kind": "gasto", "merchant": "MERCADO DA OFERTA"}),
    ("Compra aprovada", "Compra de R$ 30,00 aprovada em LOJA X. Seu limite disponível é de R$ 900,00",
     {"kind": "gasto", "valor": 30.0, "merchant": "LOJA X"}),
    # Parceladas: o valor é sempre o TOTAL da compra
    ("Compra no crédito aprovada", "Compra de R$ 600,00 em 12x aprovada em MAGAZINE LUÍZA",
     {"kind": "gasto", "valor": 600.0, "installments": 12, "merchant": "MAGAZINE LUÍZA", "forma": "credito"}),
    ("Compra no crédito aprovada", "Compra em 12x de R$ 50,00 aprovada em MAGAZINE LUÍZA",
     {"kind": "gasto", "valor": 600.0, "installments": 12, "merchant": "MAGAZINE LUÍZA"}),
    ("Compra aprovada", "Compra de R$ 100,00 em 3x de R$ 33,34 em LOJA Y",
     {"kind": "gasto", "valor": 100.0, "installments": 3, "merchant": "LOJA Y"}),
    # Estorno
    ("Compra estornada", "A compra de R$ 59,90 em SPOTIFY foi estornada",
     {"kind": "estorno", "valor": 59.9, "merchant": "SPOTIFY", "forma": "credito"}),
    ("Estorno recebido", "Estorno de R$ 10,00 de UBER no cartão final 1234",
     {"kind": "estorno", "valor": 10.0, "merchant": "UBER", "card_last4": "1234"}),
    # Pix
    ("Transferência enviada", "Você enviou R$ 150,00 para João da Conceição",
     {"kind": "gasto", "valor": 150.0, "merchant": "João da Conceição", "forma": "pix"}),
    ("Pix enviado", "Pix de R$ 12,30 para Ana Souza realizado com sucesso",
     {"kind": "gasto", "valor": 12.3, "merchant": "Ana Souza", "forma": "pix"}),
    ("Transferência recebida", "Você recebeu uma transferência de R$ 1.000,00 de Maria Araújo.",
     {"kind": "entrada", "valor": 1000.0, "merchant": "Maria Araújo", "forma": "pix"}),
    ("Pix recebido", "Você recebeu um Pix de R$ 20,00 de Pedro",
     {"kind": "entrada", "valor": 20.0, "merchant": "Pedro", "forma": "pix"}),
    # Boleto
    ("Boleto pago", "Seu pagamento de R$ 287,45 para ENEL foi realizado",
     {"kind": "gasto", "valor": 287.45, "merchant": "ENEL", "forma": "boleto"}),
    ("Pagamento realizado", "O boleto de R$ 99,00 para CONDOMINIO SOL foi pago",
     {"kind": "gasto", "valor": 99.0, "merchant": "CONDOMINIO SOL", "forma": "boleto"}),
]


@pytest.mark.parametrize("fonte, titulo, texto, esperado", REAIS)
def test_textos_reais(fonte, titulo, texto, esperado):
    lido = parse_notification(APP_NUBANK, titulo, texto)
    assert lido and {k: lido[k] for k in esperado} == esperado


@pytest.mark.parametrize("titulo, texto, esperado", HIPOTESES)
def test_movimentacoes_hipotese(titulo, texto, esperado):
    lido = parse_notification(APP_NUBANK, titulo, texto)
    assert lido is not None
    assert {k: lido[k] for k in esperado} == esperado


# Nada disto é movimentação, mesmo com "R$" no texto (FR-003).
@pytest.mark.parametrize("titulo, texto", [
    ("Só hoje", "Faça uma compra de R$ 50,00 em lojas parceiras e ganhe pontos"),
    ("Oferta para você", "Cashback de até R$ 100,00 no shopping do app"),
    ("Fatura fechada", "Sua fatura fechou em R$ 1.234,56 e vence dia 10"),
    ("Pagamento recebido", "Recebemos o pagamento da sua fatura de R$ 800,00"),
    ("Código de segurança", "Seu código é 123456 para a compra de R$ 90,00"),
    ("Limite aumentado", "Seu novo limite é de R$ 5.000,00"),
    ("Seu saldo", "Seu saldo é de R$ 321,00"),
    ("Compra não aprovada", "A compra de R$ 70,00 em LOJA Z não foi aprovada"),
    ("Compra recusada", "Compra de R$ 70,00 recusada em LOJA Z"),
    ("Empréstimo", "Você tem R$ 3.000,00 de empréstimo disponível"),
    ("Novidade no app", "Conheça as novas caixinhas"),
    ("", ""),
])
def test_o_que_nao_e_movimentacao_nao_gera_nada(titulo, texto):
    assert parse_notification(APP_NUBANK, titulo, texto) is None


def test_valor_em_reais_sem_regra_vira_nao_entendi():
    lido = parse_notification(APP_NUBANK, "Tudo certo", "Movimentação de R$ 45,00 na sua caixinha")
    assert lido["kind"] == "nao_entendi" and lido["valor"] == 45.0


def test_varios_valores_sem_regra_nao_chuta_qual_e_o_certo():
    lido = parse_notification(APP_NUBANK, "Resumo", "Movimentos de R$ 45,00 e R$ 10,00")
    assert lido["kind"] == "nao_entendi" and lido["valor"] is None


def test_compra_em_moeda_estrangeira_pede_o_valor():
    lido = parse_notification(APP_NUBANK, "Compra aprovada", "Compra de US$ 10,00 aprovada em STEAM")
    assert lido["kind"] == "nao_entendi" and lido["valor"] is None and lido["merchant"] == "STEAM"


@pytest.mark.parametrize("app", ["com.itau", "com.whatsapp", "", None, "com.nu.production.falso"])
def test_so_o_nubank_e_lido(app):
    assert parse_notification(app, "Compra aprovada", "Compra de R$ 40,00 em IFOOD") is None


def test_texto_enorme_e_hostil_nao_trava_nem_estoura():
    lido = parse_notification(APP_NUBANK, "Compra aprovada", "Compra de R$ 1,00 aprovada em " + "A. " * 20000)
    assert len(lido["merchant"]) <= 80
    sql = parse_notification(APP_NUBANK, "Compra aprovada", "Compra de R$ 5,00 aprovada em X'); DROP TABLE transactions;--")
    assert sql["merchant"].startswith("X')")     # é só texto; quem grava usa parâmetros


def test_valor_absurdo_nao_vira_gasto():
    lido = parse_notification(APP_NUBANK, "Compra aprovada", "Compra de R$ 99999999999999,00 aprovada em X")
    assert lido["kind"] == "nao_entendi" and lido["valor"] is None


# ─── A1 da revisão: aviso real com rodapé nunca some ─────────────────────────
# Também são HIPÓTESES: movimentações plausíveis combinadas com os rodapés que um app de banco costuma pôr.

MOVIMENTOS = [
    ("Compra aprovada", "Compra de R$ 30,00 aprovada em LOJA X", ("gasto", 30.0, "LOJA X")),
    ("Compra aprovada", "Compra de R$ 40,00 em IFOOD", ("gasto", 40.0, "IFOOD")),
    ("Nubank", "Compra de R$ 40,00 em IFOOD", ("gasto", 40.0, "IFOOD")),
    ("Compra aprovada", "R$ 15,00 em PADARIA SOL no cartão final 1234", ("gasto", 15.0, "PADARIA SOL")),
    ("Compra estornada", "A compra de R$ 59,90 em SPOTIFY foi estornada", ("estorno", 59.9, "SPOTIFY")),
    ("Pix enviado", "Você enviou R$ 150,00 para Ana Souza", ("gasto", 150.0, "Ana Souza")),
    ("Transferência recebida", "Você recebeu uma transferência de R$ 1.000,00 de Maria", ("entrada", 1000.0, "Maria")),
    ("Boleto pago", "Seu pagamento de R$ 287,45 para ENEL foi realizado", ("gasto", 287.45, "ENEL")),
]
RODAPES = [
    "Limite disponível: R$ 900,00", "Seu limite disponível é de R$ 900,00", "Saldo disponível: R$ 321,00",
    "Seu saldo é R$ 321,00", "Sua fatura fecha dia 10", "O valor entra na próxima fatura", "Aproveite as ofertas do app",
    "Ganhe cashback de até R$ 50,00", "Nunca compartilhe sua senha ou código", "Peça mais limite no app",
    "Se não foi realizada por você, bloqueie o cartão", "Caso não tenha sido autorizada, fale com a gente", "Saldo após a compra: R$ 80,00",
]


@pytest.mark.parametrize("rodape", RODAPES)
@pytest.mark.parametrize("titulo, texto, esperado", MOVIMENTOS)
@pytest.mark.parametrize("juncao", [". ", "\n", " | "])
def test_rodape_nao_esconde_nem_muda_a_movimentacao(titulo, texto, esperado, rodape, juncao):
    lido = parse_notification(APP_NUBANK, titulo, texto + juncao + rodape)
    assert lido and (lido["kind"], lido["valor"], lido["merchant"]) == esperado


@pytest.mark.parametrize("titulo, texto, esperado", [
    # Rodapé antes da movimentação, ou na mesma frase
    ("Compra aprovada", "Limite disponível: R$ 900,00. Compra de R$ 30,00 aprovada em LOJA X", ("gasto", 30.0, "LOJA X", "credito")),
    ("Nubank", "Compra de R$ 30,00 em LOJA X, limite disponível R$ 900,00", ("gasto", 30.0, "LOJA X", "credito")),
    # Estorno que cita a fatura
    ("Estorno na fatura", "Estorno de R$ 59,90 de SPOTIFY na sua fatura", ("estorno", 59.9, "SPOTIFY", "credito")),
    ("Estorno", "A compra de R$ 59,90 em SPOTIFY foi estornada na sua fatura", ("estorno", 59.9, "SPOTIFY", "credito")),
    # Pix no crédito sai do cartão
    ("Pix no crédito enviado", "Você enviou R$ 100,00 para Ana usando o cartão de crédito. O valor vem na próxima fatura", ("gasto", 100.0, "Ana", "credito")),
    ("Pix enviado", "Você enviou R$ 100,00 para Ana no crédito, cobrado na próxima fatura", ("gasto", 100.0, "Ana", "credito")),
    # Loja com palavra de descarte
    ("Compra aprovada", "Compra de R$ 20,00 aprovada em SALDO CERTO", ("gasto", 20.0, "SALDO CERTO", "credito")),
])
def test_avisos_reais_que_sumiam(titulo, texto, esperado):
    lido = parse_notification(APP_NUBANK, titulo, texto)
    assert lido and (lido["kind"], lido["valor"], lido["merchant"], lido["forma"]) == esperado


@pytest.mark.parametrize("titulo, texto, valor", [
    ("Pagamento", "Pagamento de R$ 50,00 realizado. Saldo disponível: R$ 10,00", 50.0),
    ("Nubank", "Você pagou R$ 50,00 com seu saldo", 50.0),
    ("Compra", "Compra de R$ 30,00 em MERCADO DA OFERTA", 30.0),                  # compra sem "aprovada" + palavra de promoção
    ("Débito automático", "Débito de R$ 80,00 com desconto", 80.0),
    ("Nubank", "Débito de R$ 80,00 feito, aproveite o app", 80.0),
    ("Caixinha", "Movimentação de R$ 45,00. Seu saldo é R$ 300,00", 45.0),
    ("Boleto pago", "Boleto da fatura de R$ 90,00 para VIVO foi pago", 90.0),
    ("Compra aprovada", "Compra de R$ 20,00 aprovada em NEGADAO LANCHES", 20.0),   # parece recusa, mas foi aprovada
])
def test_na_duvida_com_valor_pergunta_em_vez_de_descartar(titulo, texto, valor):
    lido = parse_notification(APP_NUBANK, titulo, texto)
    assert lido and (lido["kind"], lido["valor"]) == ("nao_entendi", valor)


def test_valor_do_limite_nunca_vira_o_valor_da_compra():
    lido = parse_notification(APP_NUBANK, "Compra aprovada", "Compra aprovada em LOJA X. Limite disponível: R$ 900,00")
    assert lido["kind"] == "nao_entendi" and lido["valor"] is None


@pytest.mark.parametrize("titulo, texto", [
    ("Limite Pix", "Seu limite de Pix agora é R$ 5.000,00"), ("Fatura", "Sua fatura fechou em R$ 900,00. Pague com Pix"),
    ("Fatura paga", "Pagamento de R$ 800,00 da sua fatura realizado"), ("Aproveite", "Use seu saldo e ganhe até R$ 20,00")])
def test_aviso_sem_movimentacao_continua_sem_gerar_nada(titulo, texto):
    assert parse_notification(APP_NUBANK, titulo, texto) is None


# ─── B2: loja chamada "2x" não é parcelamento ────────────────────────────────

@pytest.mark.parametrize("texto, parcelas, loja", [
    ("Compra de R$ 50,00 aprovada em 2x", 1, "2x"), ("Compra de R$ 50,00 aprovada em 2X MODAS", 1, "2X MODAS"),
    ("Compra de R$ 90,00 em 3x aprovada em 2X MODAS", 3, "2X MODAS"), ("Compra de R$ 90,00 aprovada em LOJA em 3x", 3, "LOJA"),
    ("Compra de R$ 50,00 aprovada em LOJA 2x no cartão final 1234", 1, "LOJA 2x")])
def test_loja_2x_nao_e_parcelamento(texto, parcelas, loja):
    lido = parse_notification(APP_NUBANK, "Compra aprovada", texto)
    assert (lido["installments"], lido["merchant"], lido["kind"]) == (parcelas, loja, "gasto")


def test_texto_hostil_no_tamanho_maximo_e_lido_rapido():
    import time
    inicio = time.perf_counter()
    for pedaco in ("compra ", "R$ 1 ", "se ", "em 2x ", "a", " ", "boleto ", "limite de ", "| ", "não "):
        parse_notification(APP_NUBANK, pedaco * 200, pedaco * 1000)
    assert time.perf_counter() - inicio < 2


# ─── R3 da revisão: o que ainda vai acontecer não é movimentação ─────────────

@pytest.mark.parametrize("titulo, texto", [
    ("Boleto", "Seu boleto de R$ 120,00 vence amanhã"),
    ("Boleto", "Boleto de R$ 120,00 para ENEL. Vence amanhã."),
    ("Lembrete", "Sua conta de R$ 120,00 vence hoje"),
    ("Lembrete", "Sua compra de R$ 200,00 vence amanhã"),
    ("Pix agendado", "Pix de R$ 50,00 para Ana agendado para 28/12"),
    ("Pix agendado", "Seu Pix de R$ 50,00 será enviado amanhã"),
    ("Transferência agendada", "A transferência de R$ 50,00 para Ana vai ser realizada em 28/12"),
    ("Pagamento agendado", "Pagamento de R$ 99,00 agendado"),
    ("Boleto", "O boleto de R$ 99,00 ainda não foi pago e vence amanhã"),
    ("Caixinha", "Seu dinheiro rendeu R$ 1,23 este mês"),
    ("Compra", "A compra de R$ 70,00 em LOJA Z não foi realizada"),            # recusa continua sendo recusa
])
def test_agendado_a_vencer_e_rendimento_nao_geram_nada(titulo, texto):
    assert parse_notification(APP_NUBANK, titulo, texto) is None


@pytest.mark.parametrize("titulo, texto, kind, valor", [
    # Há movimentação concluída: a palavra não esconde o aviso.
    ("Compra aprovada", "Compra de R$ 20,00 aprovada em VENCE TUDO", "gasto", 20.0),
    ("Nubank", "Compra de R$ 20,00 em VENCE TUDO", "gasto", 20.0),
    ("Compra aprovada", "Compra de R$ 20,00 aprovada em LOJA X. Sua fatura vence dia 10", "gasto", 20.0),
    ("Pix enviado", "Você enviou R$ 50,00 para Ana. Era um Pix agendado", "gasto", 50.0),
    ("Pix recebido", "Você recebeu um Pix de R$ 100,00 de Ana. Seu dinheiro já rendeu hoje", "entrada", 100.0),
    ("Pagamento agendado", "Seu pagamento agendado de R$ 99,00 foi realizado", "nao_entendi", 99.0),
    ("Nubank", "Seu dinheiro rendeu R$ 5,00. Você recebeu um Pix de R$ 100,00 de Ana", "nao_entendi", None),
    ("Nubank", "Sua compra de R$ 200,00 em MAGALU vence amanhã", "nao_entendi", 200.0),
    # Sem nenhuma dessas palavras, a dúvida continua virando pergunta.
    ("Crédito", "R$ 5.000,00 pré-aprovado para você", "nao_entendi", 5000.0),
    ("Débito automático", "Débito automático de R$ 80,00 ENEL", "nao_entendi", 80.0),
])
def test_movimentacao_concluida_vence_a_palavra_de_futuro(titulo, texto, kind, valor):
    lido = parse_notification(APP_NUBANK, titulo, texto)
    assert lido and (lido["kind"], lido["valor"]) == (kind, valor)
