"""Ler fatura e extrato em CSV, OFX, Excel (.xlsx), PDF ou imagem, do Nubank e do Itaú (spec 092, FR-048).

Recebe os bytes do arquivo e devolve as linhas, sem banco. O arquivo é só dado. Excel e PDF são abertos num processo separado.
Regras fixas leem primeiro; a IA (`fatura_ia.py`) só entra quando elas não bastam.

Sinais: na fatura em CSV, Excel ou PDF a compra é positiva; no extrato e no OFX, dinheiro que sai é negativo. Por isso quem chama diz se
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
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from agents.nami.bank_parse import MAX_LOJA, VALOR_MAXIMO
from agents.nami.fatura_ia import ler_com_ia
from agents.nami.fatura_pdf import ler_texto, secao
from agents.nami.pdf_texto import extrair_texto
from agents.nami.planilha import ler_planilha
from agents.nami.tools import _norm
from agents.nami.tools_installments import parcela_date

MAX_BYTES = 5 * 1024 * 1024
MAX_LINHAS = 3000

# Nomes de coluna, sem acento, que cada banco usa.
_COLUNAS = {"data": {"data", "date", "data lancamento", "data da compra"}, "valor": {"valor", "amount", "valor (r$)", "valor r$", "valor em r$"},
            "nome": {"descricao", "title", "lancamento", "historico", "estabelecimento", "descricao do lancamento"},
            "id": {"identificador"}, "parcela": {"parcelamento", "parcela", "parcelas"}}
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
_TOTAL = re.compile(r"^(?:sub)?total\b")
_SALDO = re.compile(r"^saldo\b|\bsaldo (?:do dia|anterior|final|em conta|total)\b|\bvalor da fatura anterior\b")
_FATURA_ANTERIOR = re.compile(r"\bvalor da fatura anterior\b")
_PARCELA = re.compile(r"\s*[-–(]?\s*(?:parcela\s+)?\b(\d{1,2})\s*(?:/|de)\s*(\d{1,2})\)?\s*$", re.I)

# O Excel do Itaú gruda no nome a cidade (até 13 letras) e o país: "PADARIA SOLSAO PAULOBRA". Só sai a cidade que está nesta lista.
_CIDADES = ("sao paulo", "rio de janeir", "belo horizont", "brasilia", "curitiba", "porto alegre", "salvador", "fortaleza", "recife", "goiania", "belem",
            "manaus", "florianopolis", "vitoria", "campinas", "guarulhos", "osasco", "barueri", "santo andre", "sao bernardo", "sao caetano d", "santos",
            "sorocaba", "ribeirao pret", "sao jose dos", "jundiai", "diadema", "maua", "cotia", "niteroi", "uberlandia", "joinville", "londrina", "natal",
            "sao francisco", "san francisco", "san francis", "san jose", "new york", "seattle", "los angeles", "dublin", "london", "londres", "amsterdam",
            "luxembourg", "stockholm", "singapore", "lisboa", "lanarca")
# Em compra pela internet, no lugar da cidade pode vir um telefone.
_CIDADE_E_PAIS = re.compile(rf"\s*(?:\d{{8,}}|{'|'.join(_CIDADES)})\s*(?:bra|usa|can|mex|arg|chl|ury|irl|gbr|nld|lux|swe|deu|fra|esp|prt|cyp|sgp)$")

FORMATOS = "CSV, OFX, Excel (.xlsx), PDF ou imagem"
_IMAGENS = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG": "image/png"}
AVISO_SOMA = "A soma do que li não bate com nenhum total escrito na fatura. Pode faltar ou sobrar alguma compra: confira com calma."
AVISO_IA = "Li este arquivo com IA e não achei um total para conferir a soma. Dê uma olhada antes de aceitar."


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
    if conteudo[:4] == b"\xd0\xcf\x11\xe0":
        raise ArquivoInvalido("Este é um Excel antigo (.xls) ou com senha. Abra no computador, salve como .xlsx sem senha e tente de novo.")
    if b"\x00" in conteudo:
        raise ArquivoInvalido(f"Não conheço este tipo de arquivo. Preciso dele em {FORMATOS}.")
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


def _achar_colunas(linha: list[str]) -> dict[str, int | None] | None:
    """Reconhecer o cabeçalho e dizer em que posição está cada campo; None se a linha não é um cabeçalho"""
    nomes = [_norm(c).strip() for c in linha]
    onde = {campo: next((i for i, c in enumerate(nomes) if c in aceitos), None) for campo, aceitos in _COLUNAS.items()}
    return None if None in (onde["data"], onde["valor"], onde["nome"]) else onde


def _pegar(linha: list[str], onde: dict[str, int | None]) -> tuple:
    """Tirar data, valor, nome e id de uma linha; célula que não existe vira texto vazio"""
    dia, valor, nome, id_banco, parcela = (linha[i] if (i := onde[c]) is not None and i < len(linha) else "" for c in ("data", "valor", "nome", "id", "parcela"))
    # O Itaú põe "Parcela 2 de 6" numa coluna só dela; no fim do nome, ela é lida como nos outros bancos.
    return dia, valor, f"{nome} {parcela}" if _PARCELA.fullmatch(parcela) else nome, id_banco


def _sem_cidade(nome: str) -> str:
    """Tirar a cidade e o país que o Excel do Itaú gruda no nome da loja

    Example:
        >>> _sem_cidade("PADARIA SOLSAO PAULOBRA"), _sem_cidade("parc  LOJA AZULCuritibaBRA"), _sem_cidade("Bar do Recife")
        ('PADARIA SOL', 'LOJA AZUL', 'Bar do Recife')
    """
    parcela = _PARCELA.search(nome)         # "LOJA SAO PAULOBRA Parcela 2 de 6": a parcela volta para o fim
    nome, fim = (nome[:parcela.start()], nome[parcela.start():]) if parcela else (nome, "")
    # `_norm` só tira acento e maiúscula: quando o tamanho não muda, a posição achada vale no nome original.
    simples = _norm(nome)
    achado = _CIDADE_E_PAIS.search(simples) if len(simples) == len(nome) else None
    return re.sub(r"^parc\s+", "", nome[:achado.start()] if achado and achado.start() > 0 else nome) + fim


def _total_bate(escrito: str, valores: list[tuple[str, str]]) -> bool:
    """Dizer se um total do Excel é a soma das linhas acima dele, com ou sem os pagamentos e o que veio da fatura anterior"""
    soma, compras = Decimal(0), Decimal(0)
    for valor, nome in valores:
        v, norm = _dinheiro(valor) or Decimal(0), _norm(nome)
        soma += v
        if not _SALDO.search(norm) and not (v < 0 and _PAGAMENTO_NO_CARTAO.search(norm)):
            compras += v
    return _dinheiro(escrito) in (soma, compras)


def _excel(folhas: list[list[list[str]]]) -> tuple[list[tuple], int, bool]:
    """Tirar as linhas do Excel, onde títulos, totais e mais de um cabeçalho se misturam às compras

    Returns:
        ``(linhas, quantas são das próximas faturas, as somas batem)``. Sem total escrito, não há o que conferir e as somas "batem".
    """
    achadas, futuras, bate = [], 0, True
    for folha in folhas:
        onde, agora, desde = None, True, len(achadas)       # `desde`: onde começou o trecho que o próximo total soma
        for linha in folha:
            if novo := _achar_colunas(linha):
                onde = novo
                continue
            bruta = _pegar(linha, onde) if onde else ("", "", "", "")
            tem_dia, frase = _dia(bruta[0]) is not None, _norm(" ".join(c for c in linha if c)).strip()
            if not tem_dia and (nova := secao(frase)) is not None:
                agora = nova
            if not tem_dia and _TOTAL.search(frase):
                if agora and _dinheiro(bruta[1]) is not None:
                    # O total pode ser só deste trecho (compras no Brasil) ou de tudo até aqui.
                    bate = bate and any(_total_bate(bruta[1], [(v, n) for _, v, n, _ in achadas[k:]]) for k in (desde, 0))
                    desde = len(achadas)
                continue
            # Título e saldo não são movimentação. Linha com valor e sem data segue, para ser contada como "não entendi".
            if not bruta[1] and (not tem_dia or _SALDO.search(_norm(bruta[2]))):
                continue
            if agora:
                achadas.append((*bruta[:2], _sem_cidade(bruta[2]), bruta[3]))
            else:
                futuras += 1
    return achadas, futuras, bate


def _csv(texto: str) -> list[tuple]:
    """Tirar as linhas do CSV, achando o cabeçalho; sem ele, aceita data;descrição;valor (extrato do Itaú)"""
    amostra = texto[:4000]
    separador = max(";,\t", key=amostra.count)
    linhas = [[c.strip() for c in linha] for linha in csv.reader(io.StringIO(texto), delimiter=separador) if any(c.strip() for c in linha)]
    for n, linha in enumerate(linhas[:15]):
        if onde := _achar_colunas(linha):
            return [_pegar(resto, onde) for resto in linhas[n + 1:]]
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


def _no_mes_da_cobranca(linhas: list[dict]) -> None:
    """Levar a parcela antiga para o mês em que ela é cobrada

    O Itaú repete a data da compra em toda parcela: a 5/10 de agosto aparece na fatura de dezembro com a data de agosto, e o
    gasto cairia no mês errado. Parcela com data dentro do período da fatura fica como está.
    """
    ultima = max((li["data"] for li in linhas if li["data"] and li["parcela"] == 1), default=None)
    for li in linhas:
        if ultima and li["data"] and li["parcela"] > 1 and li["data"] < ultima - timedelta(days=31):
            cobrada = parcela_date(li["data"], li["parcela"] - 1)
            if cobrada <= ultima + timedelta(days=31):
                li["data"] = cobrada


def ler_arquivo(conteudo: bytes, cartao: bool) -> list[dict]:
    """Ler só as linhas de um extrato ou de uma fatura; ver `ler_com_aviso`"""
    return ler_com_aviso(conteudo, cartao)[0]


def ler_com_aviso(conteudo: bytes, cartao: bool) -> tuple[list[dict], str | None]:
    """Ler um extrato ou uma fatura e dizer se a leitura merece uma conferida

    Args:
        conteudo: Bytes do arquivo.
        cartao: True para fatura de cartão, False para extrato de conta.

    Returns:
        ``(linhas, aviso)``. O aviso só vem quando a soma não bate com o total escrito, ou não há total para conferir uma leitura da IA.
        Uma linha por movimentação: ``{ref, kind, motivo, data, valor, merchant, parcela, parcelas, forma}``. `kind` "fora" é linha
        que não vira pendência, e `motivo` diz por quê: fatura, propria, saldo, futura ou ilegivel. `ref` é igual sempre que o mesmo arquivo for lido, mesmo com dois cafés idênticos.

    Raises:
        ArquivoInvalido: Quando não é um formato conhecido, está vazio, tem senha ou é grande demais.
    """
    if not conteudo or len(conteudo) > MAX_BYTES:
        raise ArquivoInvalido("O arquivo está vazio ou passa de 5 MB.")
    if b"%PDF-" in conteudo[:1024]:
        return _ler_pdf(conteudo, cartao)
    if mime := next((m for inicio, m in _IMAGENS.items() if conteudo.startswith(inicio)), None):
        if achado := _pela_ia(conteudo, mime, cartao, []):
            return achado
        raise ArquivoInvalido("Não consegui ler esta imagem agora. Tente de novo ou use o arquivo do banco.")
    bate = True
    if conteudo[:4] == b"PK\x03\x04":
        folhas = ler_planilha(conteudo, MAX_LINHAS)
        if folhas is None:
            raise ArquivoInvalido("Não consegui abrir este Excel. Baixe de novo no banco ou salve como CSV e tente outra vez.")
        texto = "\n".join(" | ".join(linha) for folha in folhas for linha in folha)
        (brutas, futuras, bate), ofx = _excel(folhas), False
    else:
        texto = _abrir(conteudo)
        ofx = "<STMTTRN>" in texto.upper()
        brutas, futuras = _ofx(texto) if ofx else _csv(texto), 0
    linhas = _montar(brutas, futuras, cartao, ofx)
    if any(li["data"] for li in linhas):
        return linhas, AVISO_SOMA if cartao and not bate else None
    # Nenhuma linha com data: as colunas têm nomes que as regras não conhecem.
    if not ofx and (achado := _pela_ia(texto.encode(), "text/plain", cartao, [])):
        return achado
    raise ArquivoInvalido(f"Não achei lançamentos neste arquivo. Ele precisa ser a fatura ou o extrato em {FORMATOS}.")


def _soma(linhas: list[dict]) -> Decimal:
    """Somar as compras e tirar os estornos, para comparar com o total escrito na fatura"""
    return sum((li["valor"] if li["kind"] == "gasto" else -li["valor"] for li in linhas if li["kind"] in ("gasto", "estorno")), Decimal(0))


def _pela_ia(conteudo: bytes, mime: str, cartao: bool, totais: list[str]) -> tuple[list[dict], str | None] | None:
    """Ler com IA e conferir a soma com os totais do papel; None se ela falhou ou não achou nada"""
    lida = ler_com_ia(conteudo, mime, cartao)
    if lida is None:
        return None
    linhas = _montar(lida["linhas"], lida["futuras"], cartao, False)
    if not any(li["data"] for li in linhas):
        return None
    escritos = {_dinheiro(t) for t in (*totais, lida["total"] or "")} - {None}
    if not cartao or not escritos:          # extrato não traz um total de gastos para comparar
        return linhas, AVISO_IA
    return linhas, None if _soma(linhas) in escritos else AVISO_SOMA


def _ler_pdf(conteudo: bytes, cartao: bool) -> tuple[list[dict], str | None]:
    """Ler um PDF: pelas regras, se a soma confere; senão, pela IA; e, sem ela, pelas regras com um aviso"""
    texto = extrair_texto(conteudo, inteiro=True)
    # Só a fatura do cartão tem regras: no extrato em PDF não dá para saber pelo texto o que entrou e o que saiu.
    lida = ler_texto(texto) if texto and cartao else None
    linhas = _montar([(*li, "") for li in lida["linhas"]], lida["futuras"], True, False) if lida else []
    achou = any(li["data"] for li in linhas)
    if achou and _soma(linhas) in {_dinheiro(t) for t in lida["totais"]}:
        return linhas, None
    if achado := _pela_ia(conteudo, "application/pdf", cartao, lida["totais"] if lida else []):
        return achado
    if achou:
        return linhas, AVISO_SOMA
    raise ArquivoInvalido("Não consegui ler este PDF agora. Se ele pede senha, baixe uma versão sem senha ou use o Excel.")


def _montar(brutas: list[tuple], futuras: int, cartao: bool, ofx: bool) -> list[dict]:
    """Transformar as linhas cruas em movimentações, já classificadas

    Args:
        brutas: ``(dia, valor, nome, id do banco)`` em texto.
        futuras: Quantas linhas das próximas faturas ficaram de fora.
        cartao: É fatura de cartão?
        ofx: Veio de um OFX, em que o que sai é sempre negativo?

    Raises:
        ArquivoInvalido: Quando há linhas demais.
    """
    if len(brutas) > MAX_LINHAS:
        raise ArquivoInvalido(f"O arquivo tem mais de {MAX_LINHAS} linhas. Exporte um período menor.")
    linhas, vistas = [], Counter()
    for bruto_dia, bruto_valor, bruto_nome, id_banco in brutas:
        dia, valor = _dia(bruto_dia), _dinheiro(bruto_valor)
        nome = " ".join(re.sub(r"[\x00-\x1f]", " ", bruto_nome).split())
        if dia is None or not valor:
            # Cabeçalho repetido, total ou linha estranha: não vira gasto, mas a prévia diz que existiu.
            # O valor da fatura anterior fica guardado: é ele que diz qual pagamento quitou uma fatura já fechada.
            anterior = abs(valor) if valor and _FATURA_ANTERIOR.search(_norm(nome)) else None
            linhas.append({"ref": None, "kind": "fora", "motivo": "saldo" if _SALDO.search(_norm(nome)) else "ilegivel", "data": None, "valor": anterior, "merchant": nome[:MAX_LOJA] or None,
                           "parcela": 1, "parcelas": 1, "forma": None})
            continue
        # Na fatura em CSV, Excel ou PDF a compra é positiva; no resto, o que sai é negativo. Aqui, positivo é sempre o que saiu.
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
    if cartao:
        _no_mes_da_cobranca(linhas)
    linhas += [{"ref": None, "kind": "fora", "motivo": "futura", "data": None, "valor": None, "merchant": None, "parcela": 1, "parcelas": 1,
                "forma": None} for _ in range(futuras)]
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
