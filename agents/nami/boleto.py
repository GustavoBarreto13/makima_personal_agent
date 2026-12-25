"""Ler um boleto: linha digitável, valor, vencimento, quem cobra e se é de saúde (spec 092, US 11).

É um módulo PURO: recebe texto e devolve dados. O que não der para ler com certeza fica em branco para o dono preencher.
A linha digitável traz dígitos de conferência; se eles não batem, ela é descartada em vez de adivinhada.

Usage:
    dados = ler_boleto(texto_do_pdf, assunto, remetente, hoje)
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

from agents.nami.tools import _norm

# Nomes de empresas que cobram contas da casa: servem para ligar "Enel" à conta "Luz" e para saber que não é saúde.
EMPRESAS: dict[str, str] = {
    "luz": r"enel|cpfl|cemig|light|copel|celesc|neoenergia|coelba|equatorial|energisa|edp|elektro|energia",
    "agua": r"sabesp|copasa|cedae|sanepar|embasa|caesb|corsan|compesa|saneamento|aguas?",
    "gas": r"comgas|naturgy|ultragaz|liquigas|gas",
    "internet": r"vivo|claro|tim|oi|net|algar|brisanet|telefonica|telecom|internet",
    "aluguel": r"quinto ?andar|imobiliaria|aluguel|locacao",
    "condominio": r"condominio",
    "escola": r"escola|colegio|faculdade|universidade|curso",
    "imposto": r"iptu|ipva|detran|prefeitura|receita federal|sefaz",
}
# Palavras que o dono usa para a mesma conta.
SINONIMOS = {"energia": "luz", "eletricidade": "luz", "telefone": "internet", "celular": "internet", "wifi": "internet", "banda": "internet",
             "faculdade": "escola", "colegio": "escola", "iptu": "imposto", "ipva": "imposto"}
_SAUDE = re.compile(
    r"\b(?:hospital|clinica|medic\w*|saude|unimed|amil|sulamerica|hapvida|notre ?dame|prevent senior|odonto\w*|dent\w*|laborator\w*|"
    r"exames?|fleury|dasa|farmacia|drogaria|psic\w*|terap\w*|fisio\w*|consulta|nutri\w*|gastro\w*|infus\w*)\b")

_L47 = re.compile(r"(?<!\d)(?:\d{5}\.?\d{5}\s+\d{5}\.?\d{6}\s+\d{5}\.?\d{6}\s+\d\s+\d{14}|\d{47})(?!\d)")
_L48 = re.compile(r"(?<!\d)(?:\d{11}[\s-]*\d(?:\s+\d{11}[\s-]*\d){3}|\d{48})(?!\d)")
_VENCE = re.compile(r"venc\w*[^\d]{0,60}(\d{2})[/.-](\d{2})[/.-](\d{4})", re.I)
_VALOR = re.compile(r"(?:valor\s+(?:do\s+documento|total|a\s+pagar|cobrado|da\s+(?:conta|fatura))|total\s+a\s+pagar)[^\d]{0,40}"
                    r"(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})", re.I)
_COBRADOR = re.compile(r"(?:benefici[áa]rio|cedente|favorecido)(?:\s+(?:final|original))?\s*[:\-]?\s*\n?\s*([^\n:]{3,80})", re.I)


def _mod10(bloco: str) -> int:
    """Dígito de conferência módulo 10: multiplica por 2 e 1 alternados, da direita para a esquerda"""
    soma = sum(sum(map(int, str(int(d) * (2 if i % 2 == 0 else 1)))) for i, d in enumerate(reversed(bloco)))
    return (10 - soma % 10) % 10


def _mod11(bloco: str) -> int:
    """Resto da conta módulo 11, com pesos de 2 a 9 da direita para a esquerda"""
    return sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(bloco))) % 11


def _dia_do_fator(fator: int, hoje: date) -> date | None:
    """Trocar o "fator de vencimento" pela data. A contagem recomeçou em 1000 no dia 22/02/2025, então vale a mais perto de hoje.

    Example:
        >>> _dia_do_fator(1000, date(2025, 3, 1)), _dia_do_fator(0, date(2025, 3, 1))
        (datetime.date(2025, 2, 22), None)
    """
    if fator < 1000:
        return None
    opcoes = (date(1997, 10, 7) + timedelta(days=fator), date(2025, 2, 22) + timedelta(days=fator - 1000))
    return min(opcoes, key=lambda d: abs((d - hoje).days))


def ler_linha(linha: str, hoje: date) -> dict | None:
    """Conferir e abrir uma linha digitável

    Args:
        linha: 47 dígitos (boleto de banco) ou 48 (conta de luz, água, imposto), com ou sem pontos e espaços.
        hoje: Dia de hoje em São Paulo.

    Returns:
        ``{linha, valor, vencimento}``, com None no que a linha não diz; ou None se algum dígito não confere.
    """
    n = re.sub(r"\D", "", linha)
    if len(n) == 47:
        campos = (n[0:10], n[10:21], n[21:32])
        barra = n[0:4] + n[33:47] + n[4:9] + n[10:20] + n[21:31]      # o código de barras sem o dígito geral
        geral = 11 - _mod11(barra)
        if any(_mod10(c[:-1]) != int(c[-1]) for c in campos) or (geral if 2 <= geral <= 9 else 1) != int(n[32]):
            return None
        valor, vence = Decimal(n[37:47]) / 100, _dia_do_fator(int(n[33:37]), hoje)
    elif len(n) == 48 and n[0] == "8":
        def digito(bloco: str) -> int:
            """O 3º número diz qual conta de conferência usar."""
            if n[2] in "67":
                return _mod10(bloco)
            resto = _mod11(bloco)
            return 0 if resto in (0, 1) else 1 if resto == 10 else 11 - resto
        blocos = [n[i:i + 12] for i in range(0, 48, 12)]
        barra = "".join(b[:11] for b in blocos)
        if any(digito(b[:11]) != int(b[11]) for b in blocos) or digito(barra[:3] + barra[4:]) != int(barra[3]):
            return None
        valor, vence = (Decimal(barra[4:15]) / 100 if n[2] in "68" else None), None
    else:
        return None
    return {"linha": n, "valor": valor or None, "vencimento": vence}


def achar_linha(texto: str, hoje: date) -> dict | None:
    """Achar no texto a primeira linha digitável que confere"""
    for achado in [*_L47.finditer(texto), *_L48.finditer(texto)]:
        if lida := ler_linha(achado.group(0), hoje):
            return lida
    return None


def tipo_de_conta(nome: str | None) -> str | None:
    """Dizer de que tipo é a empresa ou a conta: "Enel" e "Conta de luz" são "luz"

    Example:
        >>> tipo_de_conta("ENEL DISTRIBUICAO SP"), tipo_de_conta("Conta de luz"), tipo_de_conta("Zé")
        ('luz', 'luz', None)
    """
    texto = _norm(nome or "")
    for palavra in re.findall(r"[a-z]+", texto):
        palavra = SINONIMOS.get(palavra, palavra)
        if palavra in EMPRESAS:
            return palavra
    return next((tipo for tipo, empresas in EMPRESAS.items() if re.search(rf"\b(?:{empresas})\b", texto)), None)


def e_de_saude(cobrador: str | None, assunto: str = "", texto: str = "") -> str:
    """Dizer se o boleto é de saúde: "sim", "nao" ou "duvida" (que é tratada como saúde)

    Só é "nao" quando se sabe quem cobra e nada no boleto lembra saúde.

    Example:
        >>> e_de_saude("Unimed SP"), e_de_saude("Enel"), e_de_saude("Zé Cobranças"), e_de_saude("Enel", texto="consulta medica")
        ('sim', 'nao', 'duvida', 'duvida')
    """
    if _SAUDE.search(_norm(f"{cobrador or ''} {assunto}")):
        return "sim"
    return "nao" if tipo_de_conta(cobrador) and not _SAUDE.search(_norm(texto)) else "duvida"


def ler_boleto(texto: str, assunto: str, remetente: str, hoje: date) -> dict:
    """Juntar o que dá para saber de um boleto

    Args:
        texto: Texto do PDF e do e-mail.
        assunto: Assunto do e-mail.
        remetente: Nome de quem mandou, usado quando o boleto não diz quem cobra.
        hoje: Dia de hoje em São Paulo.

    Returns:
        ``{linha, valor, vencimento, cobrador, saude, fatura_de_cartao}``; o que não deu para ler vem None.
    """
    lida = achar_linha(texto, hoje) or {"linha": None, "valor": None, "vencimento": None}
    vence, valor = lida["vencimento"], lida["valor"]
    if vence is None and (m := _VENCE.search(texto)):
        try:
            vence = date(int(m[3]), int(m[2]), int(m[1]))
        except ValueError:
            vence = None
    if valor is None and (m := _VALOR.search(texto)):
        valor = Decimal(m[1].replace(".", "").replace(",", ".")) or None
    achado = _COBRADOR.search(texto)
    # O nome acaba onde começam o CNPJ, a agência ou uma coluna vizinha do boleto.
    nome = re.split(r"\s{3,}|\s*(?:-\s*)?(?:CNPJ|CPF|Ag[êe]ncia|\d{2}\.\d{3}\.)", achado[1], flags=re.I)[0].strip(" -:|.") if achado else ""
    cobrador = re.sub(r"\s+", " ", nome or remetente or "").strip()[:80] or None
    tudo = _norm(f"{assunto} {texto[:3000]}")
    return {**lida, "valor": valor, "vencimento": vence, "cobrador": cobrador, "saude": e_de_saude(cobrador, assunto, texto),
            "fatura_de_cartao": bool(re.search(r"\bfatura\b", tudo) and re.search(r"\bcartao(?: de credito)?\b|\bmastercard\b|\bvisa\b", tudo))}
