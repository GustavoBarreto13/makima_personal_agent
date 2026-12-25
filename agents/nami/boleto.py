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
# Empresas que com certeza não são de saúde. É uma lista de PERMISSÃO: só entra quem tem o nome inteiro reconhecido.
_NAO_SAO_SAUDE = {
    "enel", "eletropaulo", "cpfl", "cpfl paulista", "cpfl piratininga", "cemig", "light", "copel", "celesc", "neoenergia", "neoenergia coelba", "coelba",
    "equatorial", "energisa", "edp", "elektro", "neoenergia elektro", "sabesp", "copasa", "cedae", "sanepar", "embasa", "caesb", "corsan", "compesa",
    "comgas", "naturgy", "ultragaz", "liquigas", "vivo", "telefonica", "telefonica vivo", "claro", "net", "claro net", "tim", "oi", "algar", "algar telecom",
    "brisanet", "netflix", "spotify", "quintoandar", "quinto andar", "detran", "receita federal", "nubank", "nu pagamentos", "itau", "itau unibanco", "itaucard",
}
# Quem emite cartão de crédito: a fatura deles a Nami já acompanha em Cartões.
_EMISSORES = {"nubank", "nu pagamentos", "nu financeira", "itau", "itau unibanco", "itaucard", "banco itaucard"}
# Palavras de razão social que não dizem o que a empresa faz.
_DE_EMPRESA = {"sa", "s", "a", "ltda", "me", "eireli", "epp", "cia", "companhia", "do", "da", "de", "e", "brasil", "br", "sp", "rj", "mg", "pr", "sc", "ba", "rs",
               "sao", "paulo", "distribuicao", "distribuidora", "energia", "eletrica", "eletricidade", "com", "www", "instituicao", "pagamento", "ip"}
# Começos de palavra que sugerem saúde, em qualquer lugar do boleto (vale para plural e para nome de rede).
_SAUDE = re.compile(
    r"\b(?:hospit|clinic|medic|saude|unimed|amil\b|sulamerica|hapvida|notre ?dame|prevent senior|odonto|dentist|dental|laborat|diagnos|exame|fleury|dasa\b|"
    r"farmac|drog|psic|terap|fisio|consulta med|consultorio|paciente|convenio|cirurg|enferm|ambulat|nutri|gastro|infus|vacin|radiolog|ultrassom|oncolog|"
    r"cardiolog|ortoped|dermato|pediatr|ginecolog|oftalmo|optica|crm\b|cro\b)")
# Abreviações: só contam no nome de quem cobra e no assunto (num endereço, "Dr." é nome de rua).
_SAUDE_CURTA = re.compile(r"\b(?:lab|med|dr|dra|hosp|clin|odont)\b")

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


def _nome_inteiro(nome: str | None, lista: set[str]) -> bool:
    """Dizer se o nome, sem as palavras de razão social, é exatamente um dos nomes da lista"""
    limpo = [p for p in re.findall(r"[a-z0-9]+", _norm(nome or "")) if p not in _DE_EMPRESA]
    return bool(limpo) and any(limpo == [p for p in n.split() if p not in _DE_EMPRESA] for n in lista)


def sugere_saude(texto: str | None) -> bool:
    """Dizer se um texto tem algum sinal de saúde

    Example:
        >>> sugere_saude("Taxa hospitalar"), sugere_saude("Conta de luz")
        (True, False)
    """
    return bool(_SAUDE.search(_norm(texto or "")))


def tem_abreviacao_de_saude(texto: str | None) -> bool:
    """Dizer se há uma abreviação de saúde ("Dr.", "Lab"); só vale para nomes, porque num endereço "Dr." é nome de rua"""
    return bool(_SAUDE_CURTA.search(_norm(texto or "")))


def e_de_saude(cobrador: str | None, assunto: str = "", texto: str = "") -> str:
    """Dizer se o boleto é de saúde: "sim", "nao" ou "duvida" (que é tratada como saúde)

    É uma permissão, não uma proibição: só é "nao" quando quem cobra é uma empresa conhecida, pelo nome INTEIRO, e nada no
    boleto sugere saúde. Nome desconhecido, abreviado ou com qualquer palavra a mais é dúvida.

    Example:
        >>> e_de_saude("Unimed SP"), e_de_saude("ENEL DISTRIBUICAO SAO PAULO S.A."), e_de_saude("Light Lab"), e_de_saude("Enel", texto="exames")
        ('sim', 'nao', 'sim', 'duvida')
    """
    quem = f"{cobrador or ''} {assunto}"
    if sugere_saude(quem) or tem_abreviacao_de_saude(quem):
        return "sim"
    return "nao" if _nome_inteiro(cobrador, _NAO_SAO_SAUDE) and not sugere_saude(texto) else "duvida"


def e_emissor_de_cartao(nome: str | None) -> bool:
    """Dizer se é um banco que emite cartão, pelo nome inteiro"""
    return _nome_inteiro(nome, _EMISSORES)


def ler_boleto(texto: str, assunto: str, remetente: str, hoje: date) -> dict:
    """Juntar o que dá para saber de um boleto

    Args:
        texto: Texto do PDF e do e-mail.
        assunto: Assunto do e-mail.
        remetente: Nome de quem mandou, usado quando o boleto não diz quem cobra.
        hoje: Dia de hoje em São Paulo.

    Returns:
        ``{linha, valor, vencimento, cobrador, saude, suspeita, fatura_de_cartao}``; o que não deu para ler vem None.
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
    return {**lida, "valor": valor, "vencimento": vence, "cobrador": cobrador, "saude": e_de_saude(cobrador, assunto, texto), "suspeita": sugere_saude(f"{assunto} {texto}"),
            "fatura_de_cartao": bool(e_emissor_de_cartao(cobrador) and re.search(r"\bfatura\b", tudo) and re.search(r"\bcartao(?: de credito)?\b|\bmastercard\b|\bvisa\b", tudo))}
