"""Leitura de boletos e de PDFs que vêm de fora (spec 092, US 11). Todos os boletos são inventados."""

from datetime import date
from decimal import Decimal

import pytest

from agents.nami import boleto, pdf_texto
from agents.nami.boleto import _mod10, _mod11, ler_boleto, ler_linha

HOJE = date(2026, 12, 23)


def linha47(valor="287.45", vence=date(2026, 12, 28), banco="341"):
    """Montar uma linha digitável de banco com os dígitos certos."""
    fator = (vence - date(2025, 2, 22)).days + 1000
    livre, cent = "1234567890123456789012345", f"{int(Decimal(valor) * 100):010d}"
    barra = f"{banco}9{fator}{cent}{livre}"
    dv = 11 - _mod11(barra)
    c1, c2, c3 = f"{banco}9{livre[:5]}", livre[5:15], livre[15:25]
    return f"{c1}{_mod10(c1)}{c2}{_mod10(c2)}{c3}{_mod10(c3)}{dv if 2 <= dv <= 9 else 1}{fator}{cent}"


def linha48(valor="99.90"):
    """Montar uma linha de conta de consumo (começa com 8, conferência módulo 10)."""
    resto = f"{int(Decimal(valor) * 100):011d}" + "0" * 29
    barra = "836" + str(_mod10("836" + resto)) + resto
    return "".join(b + str(_mod10(b)) for b in (barra[i:i + 11] for i in range(0, 44, 11)))


def test_linha_de_banco_da_valor_e_vencimento():
    n = linha47()
    bonita = f"{n[:5]}.{n[5:10]} {n[10:15]}.{n[15:21]} {n[21:26]}.{n[26:32]} {n[32]} {n[33:]}"
    assert boleto.achar_linha(f"Pague até\n{bonita}\nObrigado", HOJE) == {"linha": n, "valor": Decimal("287.45"), "vencimento": date(2026, 12, 28)}


def test_linha_real_publica_antiga_confere():
    # Exemplo de manual da Febraban/Banco do Brasil, com o fator da contagem antiga.
    assert ler_linha("00190.50095 40144.816069 06809.350314 3 37370000000100", date(2007, 12, 1)) == {
        "linha": "00190500954014481606906809350314337370000000100", "valor": Decimal("1"), "vencimento": date(2007, 12, 31)}


def test_conta_de_consumo_da_o_valor():
    assert ler_linha(linha48(), HOJE) == {"linha": linha48(), "valor": Decimal("99.90"), "vencimento": None}


@pytest.mark.parametrize("n", [linha47(), linha48()], ids=["banco", "consumo"])
def test_qualquer_digito_trocado_e_recusado(n):
    trocados = [n[:i] + str((int(n[i]) + 1) % 10) + n[i + 1:] for i in range(len(n))]
    assert not [t for t in trocados if ler_linha(t, HOJE)]


def test_sem_linha_le_o_texto_e_o_que_falta_fica_em_branco():
    lido = ler_boleto("Beneficiário: ENEL SP  CNPJ 00.000\nVencimento: 28/12/2026\nValor do documento R$ 1.287,45", "Boleto", "Fulano", HOJE)
    assert (lido["cobrador"], lido["vencimento"], lido["valor"], lido["saude"]) == ("ENEL SP", date(2026, 12, 28), Decimal("1287.45"), "nao")
    vazio = ler_boleto("Vencimento 31/02/2026", "Segunda via", "", HOJE)
    assert [vazio[c] for c in ("linha", "valor", "vencimento", "cobrador")] == [None] * 4 and vazio["saude"] == "duvida"


def test_fatura_de_cartao_e_reconhecida():
    assert ler_boleto("Fatura do seu cartão de crédito", "Fatura", "Nubank", HOJE)["fatura_de_cartao"]


@pytest.mark.parametrize("conteudo", [b"", b"nao sou pdf", b"%PDF-1.4 quebrado", b"%PDF-" + b"0" * (pdf_texto.MAX_BYTES + 1)],
                         ids=["vazio", "outro-tipo", "quebrado", "enorme"])
def test_pdf_ruim_devolve_none(conteudo):
    assert pdf_texto.extrair_texto(conteudo) is None


def pdf(texto: str) -> bytes:
    """Escrever um PDF mínimo, de uma página, com o texto pedido."""
    corpo = "BT /F1 12 Tf 14 TL 50 750 Td " + " ".join(f"({x}) Tj T*" for x in texto.split("\n")) + " ET"
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>",
            "<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            f"<</Length {len(corpo)}>>stream\n{corpo}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    saida, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(saida))
        saida += f"{i} 0 obj{o}endobj\n".encode()
    xref = len(saida)
    return saida + ("xref\n0 6\n0000000000 65535 f \n" + "".join(f"{p:010d} 00000 n \n" for p in pos)
                    + f"trailer<</Size 6/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF").encode()


def test_pdf_de_verdade_e_lido_e_com_senha_nao():
    pypdf = pytest.importorskip("pypdf")
    import io
    assert linha47() in pdf_texto.extrair_texto(pdf(f"Beneficiario: ENEL\n{linha47()}"))
    w = pypdf.PdfWriter(clone_from=io.BytesIO(pdf("segredo")))
    w.encrypt("senha", algorithm="RC4-128")
    com_senha = io.BytesIO()
    w.write(com_senha)
    assert pdf_texto.extrair_texto(com_senha.getvalue()) is None


def test_pdf_que_trava_e_cortado_pelo_tempo(monkeypatch):
    monkeypatch.setattr(pdf_texto, "MAX_SEGUNDOS", 0.01)
    assert pdf_texto.extrair_texto(pdf("oi")) is None
