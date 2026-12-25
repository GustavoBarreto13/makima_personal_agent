"""Ler fatura e extrato em CSV ou OFX, do Nubank e do Itaú (spec 092, FR-048).

É um módulo PURO: recebe os bytes do arquivo e devolve as linhas. O arquivo é só dado.

Sinais: na fatura em CSV a compra é positiva; no extrato e no OFX, dinheiro que sai é negativo. Por isso quem chama diz se
o arquivo é de um cartão ou de uma conta.

Usage:
    linhas = ler_arquivo(conteudo, cartao=True)
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from agents.nami.bank_parse import MAX_LOJA, VALOR_MAXIMO
from agents.nami.tools import _norm

MAX_BYTES = 2 * 1024 * 1024
MAX_LINHAS = 3000

# Nomes de coluna, sem acento, que cada banco usa.
_COLUNAS = {"data": {"data", "date", "data lancamento", "data da compra"}, "valor": {"valor", "amount", "valor (r$)", "valor r$", "valor em r$"},
            "nome": {"descricao", "title", "lancamento", "historico", "estabelecimento", "descricao do lancamento"},
            "id": {"identificador"}}
# O que fica de fora da caixa, e só quando é certeza. Na dúvida a linha vira pendência, e a pessoa ignora.
# Pagar a fatura: na conta, precisa falar de fatura do cartão (ou ser a frase exata do banco); "Pagamento de fatura Vivo" é gasto.
_FATURA_NA_CONTA = re.compile(
    r"^(?:pagamento|pagto|pgto|pag)\.? (?:de |da )?fatura$|\bitaucard\b"
    r"|\bfatura\b.{0,12}\b(?:cartao|credito|nubank|itau|mastercard|visa)\b|\b(?:cartao de credito|cartao credito)\b.{0,12}\bfatura\b"
    r"|^(?:pagamento|pagto|pgto|pag)\.? (?:de |do )?cartao (?:de )?credito\b")
# Na fatura, o pagamento aparece como crédito.
_PAGAMENTO_NO_CARTAO = re.compile(r"^(?:pagamento|pagto|pgto|pag)\b|\bcred(?:ito)? de pagamento\b")
_PROPRIA = re.compile(
    r"\bmesma titularidade\b|\btransf\w* entre contas\b|\brdb\b|\bdinheiro (?:guardado|resgatado)\b|\b(?:guardar|guardado|retirada|resgate)\b.*\b(?:caixinha|cofrinho)\b"
    r"|^(?:aplicacao|resgate)(?: (?:cdb|poup\w*|fundo\w*|automatic\w*|invest\w*|tesouro|lci|lca))?$|\b(?:transf|aplic|resg)\w*\b.*\bpoupanca\b")
_SALDO = re.compile(r"^saldo\b|\bsaldo (?:do dia|anterior|final|em conta|total)\b")
_PARCELA = re.compile(r"\s*[-–(]?\s*(?:parcela\s+)?\b(\d{1,2})\s*(?:/|de)\s*(\d{1,2})\)?\s*$", re.I)


class ArquivoInvalido(ValueError):
    """O arquivo não é um extrato que a Nami conheça; a mensagem pode ser mostrada ao dono"""


def _dinheiro(texto: str) -> Decimal | None:
    """Ler "1.234,56", "-1234.56" ou "R$ 10,00" em centavos exatos

    Example:
        >>> _dinheiro("-1.234,56"), _dinheiro("42.9"), _dinheiro("abc")
        (Decimal('-1234.56'), Decimal('42.90'), None)
    """
    t = re.sub(r"[R$\s\u00a0]", "", texto or "")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    try:
        valor = Decimal(t)
        return valor.quantize(Decimal("0.01")) if valor.is_finite() and abs(valor) <= VALOR_MAXIMO else None
    except InvalidOperation:
        return None


def _dia(texto: str) -> date | None:
    """Ler "2026-12-23", "23/12/2026", "23/12/26" ou "20261223..." (OFX)"""
    t = (texto or "").strip()
    for tamanho, formato in ((10, "%Y-%m-%d"), (10, "%d/%m/%Y"), (8, "%Y%m%d"), (8, "%d/%m/%y")):
        try:
            return datetime.strptime(t[:tamanho], formato).date()
        except ValueError:
            continue
    return None


def _abrir(conteudo: bytes) -> str:
    """Virar texto; bancos ainda usam a codificação antiga do Windows"""
    if not conteudo or len(conteudo) > MAX_BYTES:
        raise ArquivoInvalido("O arquivo está vazio ou passa de 2 MB.")
    if b"\x00" in conteudo or conteudo[:4] in (b"%PDF", b"PK\x03\x04"):
        raise ArquivoInvalido("Preciso do arquivo em CSV ou OFX. O app do banco costuma oferecer um deles em Exportar.")
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", "replace")


def _ofx(texto: str) -> list[tuple]:
    """Tirar os lançamentos do OFX, que muitos bancos escrevem sem fechar as etiquetas"""
    def campo(bloco: str, nome: str) -> str:
        """Valor de uma etiqueta."""
        achado = re.search(rf"<{nome}>([^<\r\n]*)", bloco, re.I)
        return achado[1].strip() if achado else ""
    blocos = re.split(r"<STMTTRN>", texto, flags=re.I)[1:]
    return [(campo(b, "DTPOSTED"), campo(b, "TRNAMT"), campo(b, "MEMO") or campo(b, "NAME"), campo(b, "FITID")) for b in blocos]


def _csv(texto: str) -> list[tuple]:
    """Tirar as linhas do CSV, achando o cabeçalho; sem ele, aceita data;descrição;valor (extrato do Itaú)"""
    amostra = texto[:4000]
    separador = max(";,\t", key=amostra.count)
    linhas = [[c.strip() for c in linha] for linha in csv.reader(io.StringIO(texto), delimiter=separador) if any(c.strip() for c in linha)]
    for n, linha in enumerate(linhas[:15]):
        nomes = [_norm(c).strip() for c in linha]
        onde = {campo: next((i for i, c in enumerate(nomes) if c in aceitos), None) for campo, aceitos in _COLUNAS.items()}
        if None not in (onde["data"], onde["valor"], onde["nome"]):
            pega = lambda linha, i: linha[i] if i is not None and i < len(linha) else ""      # noqa: E731
            return [tuple(pega(resto, onde[c]) for c in ("data", "valor", "nome", "id")) for resto in linhas[n + 1:]]
    # Linha com outro número de colunas segue sem data, para ser contada como "não entendi" em vez de sumir.
    return [(li[0], li[2], li[1], "") if len(li) == 3 else ("", "", " ".join(li), "") for li in linhas]


def _classificar(nome: str, valor: Decimal, cartao: bool) -> tuple[str, str | None]:
    """Dizer o que a linha é e, se ela fica de fora, por quê

    Args:
        nome: Descrição sem acento, em minúsculas.
        valor: Positivo quando o dinheiro saiu.
        cartao: O arquivo é de um cartão?

    Returns:
        ``(gasto | entrada | estorno | fora, motivo)``; `motivo` é saldo, fatura ou propria.
    """
    if _SALDO.search(nome):
        return "fora", "saldo"
    if cartao:
        if valor < 0 and _PAGAMENTO_NO_CARTAO.search(nome):
            return "fora", "fatura"
        return ("gasto" if valor > 0 else "estorno"), None
    if valor > 0 and _FATURA_NA_CONTA.search(nome):
        return "fora", "fatura"
    if _PROPRIA.search(nome):
        return "fora", "propria"
    return ("gasto" if valor > 0 else "entrada"), None


def ler_arquivo(conteudo: bytes, cartao: bool) -> list[dict]:
    """Ler um extrato ou uma fatura

    Args:
        conteudo: Bytes do arquivo.
        cartao: True para fatura de cartão, False para extrato de conta.

    Returns:
        Uma linha por movimentação: ``{ref, kind, motivo, data, valor, merchant, parcela, parcelas, forma}``. `kind` "fora" é linha
        que não vira pendência, e `motivo` diz por quê: fatura, propria, saldo ou ilegivel. `ref` é igual sempre que o mesmo arquivo for lido, mesmo com dois cafés idênticos.

    Raises:
        ArquivoInvalido: Quando não é CSV nem OFX conhecido, está vazio ou é grande demais.
    """
    texto = _abrir(conteudo)
    ofx = "<STMTTRN>" in texto.upper()
    brutas = _ofx(texto) if ofx else _csv(texto)
    if len(brutas) > MAX_LINHAS:
        raise ArquivoInvalido(f"O arquivo tem mais de {MAX_LINHAS} linhas. Exporte um período menor.")
    linhas, vistas = [], Counter()
    for bruto_dia, bruto_valor, bruto_nome, id_banco in brutas:
        dia, valor = _dia(bruto_dia), _dinheiro(bruto_valor)
        nome = " ".join(re.sub(r"[\x00-\x1f]", " ", bruto_nome).split())
        if dia is None or not valor:
            # Cabeçalho repetido, total ou linha estranha: não vira gasto, mas a prévia diz que existiu.
            linhas.append({"ref": None, "kind": "fora", "motivo": "ilegivel", "data": None, "valor": None, "merchant": nome[:MAX_LOJA] or None,
                           "parcela": 1, "parcelas": 1, "forma": None})
            continue
        # Na fatura em CSV a compra é positiva; no resto, o que sai é negativo. Aqui, positivo é sempre o que saiu.
        saiu = valor if cartao and not ofx else -valor
        norm = _norm(nome)
        kind, motivo = _classificar(norm, saiu, cartao)
        parcela = _PARCELA.search(nome) if cartao and kind == "gasto" else None
        n, total = (int(parcela[1]), int(parcela[2])) if parcela else (1, 1)
        if not 2 <= total <= 48 or not 1 <= n <= total:
            parcela, n, total = None, 1, 1
        # A chave não usa o id do banco sozinho: alguns bancos o repetem ou mudam a cada exportação.
        base = f"{dia}|{valor}|{norm}|{id_banco if not ofx else ''}"
        vistas[base] += 1
        forma = "credito" if cartao else "pix" if re.search(r"\bpix\b", norm) else "boleto" if re.search(r"\bboleto\b", norm) else "debito"
        linhas.append({
            "ref": hashlib.sha256(f"{base}|{vistas[base]}".encode()).hexdigest(), "kind": kind, "motivo": motivo, "data": dia, "valor": abs(valor),
            "merchant": _limpar_nome(nome[:parcela.start()] if parcela else nome), "parcela": n, "parcelas": total, "forma": forma})
    if not any(li["data"] for li in linhas):
        raise ArquivoInvalido("Não achei lançamentos neste arquivo. Ele precisa ser a fatura ou o extrato em CSV ou OFX.")
    return linhas


def _limpar_nome(nome: str) -> str | None:
    """Tirar o que o banco escreve antes do nome: "Transferência enviada pelo Pix - Maria - CPF..." vira "Maria"

    Example:
        >>> _limpar_nome("Transferência enviada pelo Pix - Maria Silva - •••.123.456-•• - NU PAGAMENTOS"), _limpar_nome("PIX QRS LOJA 23/12")
        ('Maria Silva', 'LOJA')
    """
    if re.match(r"(?i)(?:transfer[êe]ncia|compra no d[ée]bito|pagamento de boleto|pagamento efetuado|reembolso)\b", nome) and " - " in nome:
        nome = nome.split(" - ")[1]
    nome = re.sub(r"(?i)^(?:pix\s+(?:qrs|transf|enviado|recebido|qr code)|rsc?hop|int|pag boleto|da|ted|doc)\s+", "", nome)
    nome = re.sub(r"\s*\d{2}/\d{2}$", "", nome)
    return nome.strip(" -")[:MAX_LOJA] or None
