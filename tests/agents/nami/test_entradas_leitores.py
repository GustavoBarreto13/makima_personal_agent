"""Leitura e conciliação das entradas da Nami, sem banco (spec 092, US 2, 9 e 11). Todos os dados são inventados."""

import io
import json
import random
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agents.nami import fatura_ia, pdf_texto
from agents.nami.bank_parse import APP_ITAU, parse_notification
from agents.nami.boleto import _mod10, _mod11, achar_linha, e_de_saude, ler_boleto, ler_linha
from agents.nami.email_parse import banco_do_remetente, campos_da_ia, ler_email
from agents.nami.extrato import AVISO_IA, AVISO_SOMA, ArquivoInvalido, ler_arquivo, ler_com_aviso
from agents.nami.pareamento import conciliar, conciliar_conjunto

HOJE = date(2026, 12, 23)


def linha47(valor="287.45", vence=date(2026, 12, 28), banco="341"):
    """Montar uma linha digitável de banco com os dígitos certos."""
    fator = (vence - date(2025, 2, 22)).days + 1000
    livre, cent = "1234567890123456789012345", f"{int(Decimal(valor) * 100):010d}"
    dv = 11 - _mod11(f"{banco}9{fator}{cent}{livre}")
    c1, c2, c3 = f"{banco}9{livre[:5]}", livre[5:15], livre[15:25]
    return f"{c1}{_mod10(c1)}{c2}{_mod10(c2)}{c3}{_mod10(c3)}{dv if 2 <= dv <= 9 else 1}{fator}{cent}"


def linha48(valor="99.90"):
    """Montar uma linha de conta de consumo (começa com 8, conferência módulo 10)."""
    resto = f"{int(Decimal(valor) * 100):011d}" + "0" * 29
    barra = "836" + str(_mod10("836" + resto)) + resto
    return "".join(b + str(_mod10(b)) for b in (barra[i:i + 11] for i in range(0, 44, 11)))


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


def test_aviso_do_itau_le_o_que_conhece_e_nunca_some_com_dinheiro():
    def le(texto):
        r = parse_notification(APP_ITAU, "Itaú", texto)
        return r and (r["kind"], r["valor"], r["merchant"], r["forma"], r["card_last4"], r["installments"])
    esperado = {
        "ITAU: COMPRA APROVADA CARTAO FINAL 1234 R$ 1.250,00 MAGAZINE LUIZA 23/12 as 10:31": ("gasto", 1250.0, "MAGAZINE LUIZA", "credito", "1234", 1),
        "Compra aprovada no seu cartão ****9876, R$ 32,90 - IFOOD *REST. Limite disponível R$ 900,00": ("gasto", 32.9, "IFOOD *REST", "credito", "9876", 1),
        "Compra aprovada em 3x no cartão final 1234 no valor de R$ 300,00 em RENNER": ("gasto", 300.0, "RENNER", "credito", "1234", 3),
        "Você recebeu um Pix de R$ 80,00 de João Souza": ("entrada", 80.0, "João Souza", "pix", None, 1),
        "Pagamento de boleto realizado no valor de R$ 287,45 para ENEL SP": ("gasto", 287.45, "ENEL SP", "boleto", None, 1),
        "Compra cancelada no cartão final 1234 de R$ 50,00 em PADARIA SOL": ("estorno", 50.0, "PADARIA SOL", "credito", "1234", 1),
        "Movimento estranho de R$ 12,00": ("nao_entendi", 12.0, None, None, None, 1),
        "Compra não aprovada R$ 50,00 LOJA": None, "Sua fatura fechou em R$ 900,00": None}
    assert {t: le(t) for t in esperado} == esperado


def test_linha_digitavel_so_vale_se_todos_os_digitos_conferem():
    n = linha47()
    bonita = f"{n[:5]}.{n[5:10]} {n[10:15]}.{n[15:21]} {n[21:26]}.{n[26:32]} {n[32]} {n[33:]}"
    assert achar_linha(f"Pague\n{bonita}\nfim", HOJE) == {"linha": n, "valor": Decimal("287.45"), "vencimento": date(2026, 12, 28)}
    # Exemplo público de manual, com a contagem antiga do vencimento.
    antiga = ler_linha("00190.50095 40144.816069 06809.350314 3 37370000000100", date(2007, 12, 1))
    assert (antiga["valor"], antiga["vencimento"]) == (Decimal("1"), date(2007, 12, 31))
    assert ler_linha(linha48(), HOJE)["valor"] == Decimal("99.90")
    for certa in (n, linha48()):
        assert not [i for i in range(len(certa)) if ler_linha(certa[:i] + str((int(certa[i]) + 1) % 10) + certa[i + 1:], HOJE)]
    vazio = ler_boleto("Vencimento 31/02/2026", "Segunda via", "", HOJE)
    assert [vazio[c] for c in ("linha", "valor", "vencimento", "cobrador")] == [None] * 4


def test_pdf_ruim_com_senha_ou_lento_devolve_none_e_o_bom_e_lido(monkeypatch):
    for ruim in (b"", b"nao sou pdf", b"%PDF-1.4 quebrado", b"%PDF-" + b"0" * (pdf_texto.MAX_BYTES + 1)):
        assert pdf_texto.extrair_texto(ruim) is None
    pypdf = pytest.importorskip("pypdf")
    assert linha47() in pdf_texto.extrair_texto(pdf(f"Beneficiario: ENEL\n{linha47()}"))
    w, com_senha = pypdf.PdfWriter(clone_from=io.BytesIO(pdf("segredo"))), io.BytesIO()
    w.encrypt("senha", algorithm="RC4-128")
    w.write(com_senha)
    assert pdf_texto.extrair_texto(com_senha.getvalue()) is None
    monkeypatch.setattr(pdf_texto, "MAX_SEGUNDOS", 0.01)
    assert pdf_texto.extrair_texto(pdf("oi")) is None


def test_so_empresa_conhecida_pelo_nome_inteiro_nao_e_saude():
    duvidosos = ["Clinicas Net", "Claro Diagnostico", "Light Lab", "Prefeitura - Taxa Hospitalar", "Condominio Med.", "Instituto Aguas Claras", "Drogasil",
                 "Vivo Saude", "Enel e Hospital", "Dr. Net", "Condominio Sol", "", None]
    assert [n for n in duvidosos if e_de_saude(n) == "nao"] == []
    assert {e_de_saude(n) for n in ("Enel", "ENEL DISTRIBUICAO SAO PAULO S.A.", "Telefonica Brasil S/A", "CPFL Paulista")} == {"nao"}
    textos = ["Taxa hospitalar", "Hospitais", "Clinicas", "Paciente: Fulano", "Diagnósticos", "convênio médico"]
    assert [t for t in textos if e_de_saude("Enel", texto=t) == "nao"] == []


def test_email_financeiro_vira_gasto_conta_ou_nada():
    agora = datetime(2026, 12, 23, 8, 0, tzinfo=timezone(timedelta(hours=-3)))

    def le(de="r@app.com", texto="", assunto="Compra aprovada", **ia):
        email = {"from_addr": de, "from_name": "Loja", "subject": assunto, "texto": texto, "date": "Tue, 22 Dec 2026 23:30:00 -0300"}
        return ler_email(email, {"category": "Finance", "financeiro": campos_da_ia({f"fin_{k}": v for k, v in ia.items()})}, agora)
    banco = le("avisos@itau.com.br", "Sua compra foi aprovada.\nValor: R$ 1.050,00\nEstabelecimento: LOJA AZUL\nCartão final 9876")
    assert (banco["data"], banco["lido"]["valor"], banco["lido"]["merchant"], banco["lido"]["card_last4"]) == (date(2026, 12, 22), 1050.0, "LOJA AZUL", "9876")
    assert banco_do_remetente("x@itau.com.br.golpe.net") is None and banco_do_remetente("x@meuitau.com.br") is None
    loja = le(tipo="gasto", valor=39.9, loja="App", forma="credito", data="2020-01-01", parcelas=3)
    assert loja["data"] == date(2026, 12, 22) and (loja["lido"]["valor"], loja["lido"]["installments"]) == (39.9, 3)     # data absurda vira a da chegada
    assert le(tipo="conta", valor=287.45, loja="Enel", data="2026-12-28") == {"tipo": "conta", "cobrador": "Enel", "valor": 287.45, "vencimento": date(2026, 12, 28)}
    for ruim in ({}, {"tipo": "nada", "valor": 5}, {"tipo": "gasto", "valor": -3}, {"tipo": "gasto", "valor": "nan"}, {"tipo": "apagar tudo", "valor": 5}):
        assert le(**ruim) is None
    assert le("a@nubank.com.br", "Empréstimo pré-aprovado de até R$ 5.000,00", "Oferta") is None


def test_extrato_so_deixa_de_fora_o_que_e_certeza():
    def conta(nome, valor):
        [li] = ler_arquivo(f"Data,Valor,Identificador,Descrição\n20/12/2026,{valor},a,{nome}\n".encode(), cartao=False)
        return li["kind"], li["motivo"]
    esperado = {
        ("Pagamento efetuado - Enel", "-90.00"): ("gasto", None), ("Pagamento recebido - Cliente ABC", "500.00"): ("entrada", None),
        ("Pagamento cartao de debito - Padaria", "-8.00"): ("gasto", None), ("Resgate Modas", "-50.00"): ("gasto", None),
        ("Pagamento de fatura Vivo", "-70.00"): ("gasto", None), ("Pagamento de fatura", "-900.00"): ("fora", "fatura"),
        ("Pagamento fatura cartao Nubank", "-900.00"): ("fora", "fatura"), ("Aplicação RDB", "-200.00"): ("fora", "propria")}
    assert {c: conta(*c) for c in esperado} == esperado
    cartao = ler_arquivo(b"date,title,amount\n2026-12-10,Pagamento recebido,-900.00\n2026-12-11,Pagamento Escola,80.00\n2026-12-11,Loja,-30.00\nsem data,X,9\n", cartao=True)
    assert [(li["kind"], li["motivo"]) for li in cartao] == [("fora", "fatura"), ("gasto", None), ("estorno", None), ("fora", "ilegivel")]
    # No OFX do cartão o sinal é o contrário do CSV.
    ofx = "<OFX>" + "".join(f"<STMTTRN>\n<DTPOSTED>20261220\n<TRNAMT>{v}\n<MEMO>CAFÉ\n" for v in ("-10.00", "4.00"))
    assert [(li["kind"], li["valor"]) for li in ler_arquivo(ofx.encode("cp1252"), cartao=True)] == [("gasto", Decimal("10.00")), ("estorno", Decimal("4.00"))]
    for errado in (b"", b"%PDF-1.4", b"PK\x03\x04", b"oi", b"a;b\n1;2", b"date,title,amount\n", b"\xff\xfe\x00"):
        with pytest.raises(ArquivoInvalido):
            ler_arquivo(errado, cartao=True)


def excel(*folhas) -> bytes:
    """Escrever um Excel com as folhas pedidas; cada folha é uma lista de linhas."""
    openpyxl = pytest.importorskip("openpyxl")
    livro, saida = openpyxl.Workbook(), io.BytesIO()
    livro.remove(livro.active)
    for linhas in folhas:
        folha = livro.create_sheet()
        for linha in linhas:
            folha.append(linha)
    livro.save(saida)
    return saida.getvalue()


# A mesma fatura inventada, como sairia no Excel (ainda aberta) e no PDF (já fechada, com uma compra a mais).
FATURA_EXCEL = [
    ["Banco Inventado"], ["Vencimento", None, None, datetime(2027, 1, 10)], ["FULANO - final 1234"], ["data", "lançamento", None, "valor"],
    [datetime(2026, 12, 5), "PAGAMENTO DEB AUTOMATICO", None, -900], ["12/12/2026", "PADARIA SOL", None, 10.0],
    [datetime(2026, 8, 15), "LOJA AZUL 05/10", None, 100], ["21/12/2026", "LOJA VERDE", None, "-30,00"], ["Total nacional", None, None, 80],
    ["Lançamentos internacionais"], ["data", "lançamento", "valor (US$)", "valor (R$)"], ["22/12/2026", "APP DE FORA", 2, 11.04],
    ["Compras parceladas - próximas faturas"], ["data", "lançamento", None, "valor"], [datetime(2026, 8, 15), "LOJA AZUL 06/10", None, 100]]
FATURA_PDF = """Vencimento: 10/01/2027
Total desta fatura R$ 1.099,54
Pagamentos efetuados
05/12 PAGAMENTO DEB AUTOMATICO -900,00
Lancamentos: compras e saques
12/12 PADARIA SOL 10,00
ALIMENTACAO .SAO PAULO
15/08 LOJA AZUL 05/10 100,00
21/12 LOJA VERDE 30,00-
22/12 APP DE FORA 2,00 11,04
02/01 CAFE CEDO 8,50
Total dos lancamentos atuais 99,54
Compras parceladas - proximas faturas
15/08 LOJA AZUL 06/10 100,00
Total para proximas faturas 500,00"""


def test_fatura_em_excel_e_pdf_le_as_mesmas_compras_e_deixa_o_futuro_de_fora(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    def resumo(conteudo):
        linhas, aviso = ler_com_aviso(conteudo, cartao=True)
        return [(li["kind"], li["motivo"], li["data"], li["valor"] and float(li["valor"]), li["merchant"], li["parcela"]) for li in linhas], aviso
    aberta = [("fora", "fatura", date(2026, 12, 5), 900.0, "PAGAMENTO DEB AUTOMATICO", 1), ("gasto", None, date(2026, 12, 12), 10.0, "PADARIA SOL", 1),
              ("gasto", None, date(2026, 12, 15), 100.0, "LOJA AZUL", 5),       # a compra é de agosto, mas a 5ª parcela pesa em dezembro
              ("estorno", None, date(2026, 12, 21), 30.0, "LOJA VERDE", 1), ("gasto", None, date(2026, 12, 22), 11.04, "APP DE FORA", 1)]
    futura = ("fora", "futura", None, None, None, 1)
    assert resumo(excel(FATURA_EXCEL, [["Só um aviso do banco"]])) == ([*aberta, futura], None)
    pytest.importorskip("pypdf")
    # 02/01 é do ano do vencimento; 12/12, do ano anterior.
    assert resumo(pdf(FATURA_PDF)) == ([*aberta, ("gasto", None, date(2027, 1, 2), 8.5, "CAFE CEDO", 1), futura], None)
    # Uma compra que o leitor perdeu não passa calada: a soma deixa de bater.
    assert resumo(pdf(FATURA_PDF.replace("02/01 CAFE", "CAFE")))[1]
    # Sem a IA, o extrato em PDF não é lido (as regras não sabem o sinal); e o Excel antigo ou quebrado diz o que fazer.
    for errado, cartao in ((pdf(FATURA_PDF), False), (b"\xd0\xcf\x11\xe0" + b"\x00" * 50, True), (b"PK\x03\x04quebrado", True)):
        with pytest.raises(ArquivoInvalido):
            ler_arquivo(errado, cartao=cartao)


def test_excel_do_itau_le_a_parcela_da_coluna_tira_a_cidade_e_confere_o_subtotal():
    """O jeito do Excel real do Itaú, com dados inventados: parcela em coluna própria, cidade grudada e a fatura anterior no começo."""
    def itau(subtotal):
        return excel([["Importante: este arquivo é editável"], [None, "Fatura Aberta - Janeiro/2027", None, None, "Valor (parcial)"], [None, None, None, None, subtotal],
                      [None, "Data", "Lançamento", "Parcelamento", "Valor", "Titularidade"], [None, None, "Valor da fatura anterior", None, 900],
                      [None, datetime(2026, 12, 26), "BAR *SOLSAO PAULOBRA", None, 12.25, "Titular"], [None, datetime(2026, 12, 23), "PAGAMENTO COM SALDO", None, -950, "Titular"],
                      [None, datetime(2026, 12, 14), "Credito LOJA AZULCURITIBABRA", None, -20, "Titular"],
                      [None, datetime(2026, 12, 14), "parc  LOJA AZULCURITIBABRA", "Parcela 1 de 12", 10, "Titular"],
                      [None, datetime(2025, 7, 10), "CELULAR        SAO PAULO     BRA", "Parcela 18 de 20", 50, "Titular"],
                      [None, None, "Subtotal", None, subtotal], ["Mais informações:"]])
    linhas, aviso = ler_com_aviso(itau(2.25), cartao=True)          # 900 + 12,25 - 950 - 20 + 10 + 50
    assert aviso is None and ler_com_aviso(itau(12.25), cartao=True)[1] == AVISO_SOMA
    assert [(li["kind"], li["motivo"], li["merchant"], li["parcela"], li["parcelas"], li["data"]) for li in linhas] == [
        ("fora", "saldo", "Valor da fatura anterior", 1, 1, None), ("gasto", None, "BAR *SOL", 1, 1, date(2026, 12, 26)),
        ("fora", "fatura", "PAGAMENTO COM SALDO", 1, 1, date(2026, 12, 23)), ("estorno", None, "Credito LOJA AZUL", 1, 1, date(2026, 12, 14)),
        ("gasto", None, "LOJA AZUL", 1, 12, date(2026, 12, 14)), ("gasto", None, "CELULAR", 18, 20, date(2026, 12, 10))]


def test_ia_so_entra_quando_as_regras_nao_bastam_e_a_soma_continua_sendo_conferida(monkeypatch):
    pytest.importorskip("pypdf")
    pedidos = []

    def ia(total, *linhas):
        """Trocar o Gemini por uma resposta pronta; cada linha é (dia, nome, valor, entrou, próxima fatura)."""
        campos = ("data", "nome", "valor", "entrou", "proxima_fatura")
        resposta = json.dumps({"linhas": [dict(zip(campos, li)) for li in linhas], "total_dos_lancamentos": total})
        monkeypatch.setattr(fatura_ia, "_perguntar", lambda conteudo, mime, cartao: pedidos.append(mime) or resposta)

    def le(conteudo, cartao=True):
        linhas, aviso = ler_com_aviso(conteudo, cartao)
        return [(li["kind"], float(li["valor"])) for li in linhas if li["data"]], aviso
    monkeypatch.setenv("GEMINI_API_KEY", "de-mentira")
    compras = [("2026-12-12", "PADARIA SOL", 10, False, False), ("2026-12-21", "LOJA VERDE", 30, True, False), ("2026-12-20", "MERCADO", 119.54, False, False),
               ("2026-12-15", "LOJA AZUL 06/10", 100, False, True)]
    ia(None, *compras)
    # A soma das regras bateu: a fatura nem sai da Makima.
    assert le(pdf(FATURA_PDF))[1] is None and pedidos == []
    # As regras perderam uma compra: vale a IA, conferida com o total que está no papel (99,54).
    furado = pdf(FATURA_PDF.replace("02/01 CAFE", "CAFE"))
    assert le(furado) == ([("gasto", 10.0), ("estorno", 30.0), ("gasto", 119.54)], None)
    ia(None, *compras[:2])
    assert le(furado)[1] == AVISO_SOMA
    # Planilha com colunas de nome desconhecido e foto: só a IA lê; sem total escrito, pede uma conferida.
    assert le(excel([["Quando", "Onde", "Quanto"], ["12/12/2026", "PADARIA SOL", 10]]))[1] == AVISO_IA
    assert le(b"\xff\xd8\xff foto")[1] == AVISO_IA and pedidos[-2:] == ["text/plain", "image/jpeg"]
    # No extrato da conta, o que sai é gasto e o que entra é entrada.
    assert le(pdf("Extrato"), cartao=False)[0] == [("gasto", 10.0), ("entrada", 30.0)]


def gasto(id="a", valor="8.50", loja="Padaria Pão Quente", dia=23, card="c", source="email", status="pending", fontes=(), **mais):
    """Montar um gasto inventado; serve de movimentação e de candidato."""
    return {"id": id, "kind": "gasto", "valor": Decimal(valor), "data": HOJE.replace(day=dia), "merchant": loja, "installments": 1,
            "account_id": None, "card_id": card, "source": source, "status": status, "fontes": set(fontes), **mais}


def test_conciliar_junta_so_o_certo_e_pergunta_na_duvida():
    casos = [
        (gasto(loja="PADARIA PAO QUENTE SAO PAULO BR"), "certo"), (gasto(dia=21), "certo"), (gasto(dia=20), "novo"), (gasto(valor="8.51"), "novo"),
        (gasto(card="outro"), "novo"), (gasto(card=None), "certo"), (gasto(loja=None), "certo"), (gasto(loja=None, card=None), "talvez"),
        (gasto(loja="Farmácia Azul"), "talvez"), (gasto(kind="entrada"), "novo"), (gasto(installments=2), "novo"),
        (gasto(fontes=["email"]), "talvez"), (gasto(status="ignored"), "certo")]
    assert [conciliar(gasto("novo"), [c])[0] for c, _ in casos] == [v for _, v in casos]
    assert conciliar(gasto(), [gasto("a", status="ignored"), gasto("b", dia=22)])[1]["id"] == "b"
    assert conciliar(gasto(), [gasto("a", loja="Farmácia Azul"), gasto("b")])[1]["id"] == "b"


def test_sorteio_a_ordem_nao_muda_nada_e_cada_gasto_responde_uma_vez():
    for semente in range(300):
        sorte = random.Random(semente)

        def um(n, **mais):
            return gasto(f"g{n}", valor=sorte.choice(["8.50", "12.00"]), loja=sorte.choice(["Padaria Sol", "Farmacia Azul", None]), dia=sorte.randint(20, 23),
                         card=sorte.choice(["c", "c", None]), **mais)
        cands = [um(n, status=sorte.choice(["pending", "accepted", "ignored"]), fontes=sorte.choice([(), (), ("import",)])) for n in range(sorte.randint(0, 6))]
        linhas = [um(n, source="import") for n in range(sorte.randint(1, 8))]

        def resposta(movs, cs):
            r = conciliar_conjunto(movs, cs)
            usados = [c["id"] for _, c in r if c]
            assert len(usados) == len(set(usados)), semente
            return Counter((str(m["data"]), str(m["valor"]), m["merchant"], m["card_id"], v, c and c["id"]) for m, (v, c) in zip(movs, r))
        base = resposta(linhas, cands)
        for _ in range(4):
            assert resposta(sorte.sample(linhas, len(linhas)), sorte.sample(cands, len(cands))) == base, semente
    # N compras iguais de verdade casam com N; a seguinte é nova.
    for n in range(1, 6):
        r = [v for v, _ in conciliar_conjunto([gasto("m", source="import")] * (n + 1), [gasto(f"g{i}") for i in range(n)])]
        assert (r.count("certo"), r.count("novo")) == (n, 1)
