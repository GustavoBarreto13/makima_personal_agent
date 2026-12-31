"""Achar os lançamentos no texto de uma fatura de cartão em PDF (spec 092, FR-048).

PDF não tem linhas nem colunas, só texto solto. Por isso este leitor é cuidadoso: ignora as parcelas das próximas
faturas e devolve os totais escritos no papel, para quem chama conferir se a soma bate.

É um módulo PURO: recebe texto e devolve dados.

Usage:
    lida = ler_texto(texto_do_pdf)
    lida["linhas"]   # [("2026-12-20", "10,00", "PADARIA")]
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from agents.nami.tools import _norm
from agents.nami.tools_installments import parcela_date

_MESES = {m: n for n, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split(), 1)}
_VALOR = r"[-+\u2212\u2013]?[ \t]?(?:R\$[ \t]*)?[-\u2212\u2013]?[ \t]?\d{1,3}(?:\.\d{3})*,\d{2}(?:[ \t]?-)?"
# Uma compra: dia, nome e valor. O nome pode ocupar mais de uma linha; com dois valores seguidos (dólar e real), vale o último.
_COMPRA = re.compile(
    rf"(?<!\S)(?P<dia>\d{{2}}/\d{{2}}(?:/\d{{4}}|/\d{{2}})?|\d{{2}} (?:{'|'.join(_MESES)})(?: \d{{4}})?)\s+(?P<nome>\S.{{1,89}}?)\s+"
    rf"(?P<valor>{_VALOR})(?:[ \t]+(?P<ultimo>{_VALOR}))?(?!\S)", re.I | re.S)
_DATA_CHEIA = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")
_PARCELA = re.compile(r"\b(\d{1,2})\s*(?:/|de)\s*(\d{1,2})\)?\s*$", re.I)
# Parte da fatura que mostra o que ainda vai ser cobrado: contar aqui seria contar duas vezes.
_FUTURAS = re.compile(r"\bproxim[ao]s? faturas?\b|\blancamentos? futuros?\b|\bparcelas? (?:futuras?|a vencer)\b")
_ATUAIS = re.compile(r"^(?:lancamentos?\b(?!.*futur)|compras (?:e saques|nacionais|internacionais)\b|transacoes\b|pagamentos? (?:efetuados?|e financiamentos?)\b)")
# Nomes que são resumo da fatura, e não compra.
_RESUMO = re.compile(r"^(?:sub)?total\b|^saldo\b|^limite\b|^vencimento\b|^(?:pagamento )?minimo\b|^valor\b|^a \d{2}\b|^ate\b")


def secao(linha: str) -> bool | None:
    """Dizer se um título abre a parte das próximas faturas (False), a dos lançamentos de agora (True) ou nenhuma (None)

    Example:
        >>> secao("Compras parceladas - próximas faturas"), secao("Lançamentos: compras e saques"), secao("PADARIA")
        (False, True, None)
    """
    nome = _norm(linha).strip()
    return False if _FUTURAS.search(nome) else True if _ATUAIS.search(nome) else None


def _vencimento(texto: str) -> date | None:
    """Achar o vencimento, que diz o ano das compras; sem ele, vale a data cheia mais nova do papel"""
    def datas(trecho: str) -> list[date]:
        """Datas com ano que existem de verdade."""
        achadas = []
        for d, m, a in _DATA_CHEIA.findall(trecho):
            try:
                achadas.append(date(int(a), int(m), int(d)))
            except ValueError:
                continue
        return achadas
    perto = [d for m in re.finditer(r"vencimento", texto, re.I) for d in datas(texto[m.end():m.end() + 60])[:1]]
    return perto[0] if perto else max(datas(texto), default=None)


def _com_ano(bruto: str, vence: date, parcela: int) -> date | None:
    """Pôr o ano que falta em "20/12" ou "20 DEZ": a compra nunca é depois do vencimento"""
    partes = re.split(r"[/ ]", bruto.lower())
    dia, mes = int(partes[0]), _MESES.get(partes[1]) or int(partes[1])
    anos = [int(partes[2]) + (2000 if len(partes[2]) == 2 else 0)] if len(partes) == 3 else range(vence.year, vence.year - 5, -1)
    for ano in anos:
        try:
            quando = date(ano, mes, dia)
        except ValueError:                  # 29/02 num ano que não tem
            continue
        # A parcela 14 de uma compra de agosto é do agosto retrasado, e não do último.
        velha_demais = len(partes) == 2 and parcela > 1 and quando < vence - timedelta(days=45) and parcela_date(quando, parcela - 1) > vence
        if len(partes) == 3 or (quando <= vence and not velha_demais):
            return quando
    return None


def ler_texto(texto: str) -> dict | None:
    """Separar as compras, as parcelas futuras e os totais

    Args:
        texto: Texto do PDF, com as quebras de linha.

    Returns:
        ``{"linhas": [(dia ISO, valor, nome)], "futuras": quantas ficaram de fora, "totais": valores escritos ao lado de "total"}``,
        ou None quando não há uma data com ano que sirva de referência.
    """
    vence = _vencimento(texto)
    if vence is None:
        return None
    partes: dict[bool, list[str]] = {True: [], False: []}
    agora = True
    for linha in texto.splitlines():
        # Uma linha com compra nunca é título, mesmo que a loja se chame "Lançamentos".
        if not _COMPRA.search(linha) and (nova := secao(linha)) is not None:
            agora = nova
        partes[agora].append(linha)

    def compras(trecho: str) -> list[tuple[str, str, str]]:
        """Compras de uma parte da fatura."""
        achadas = []
        for m in _COMPRA.finditer(trecho):
            # O Nubank escreve o final do cartão antes da loja: "•••• 1234 Padaria".
            nome = re.sub(r"^[^\w\s]{2,}\s*\d{4}\s+", "", " ".join(m["nome"].split()))
            if _RESUMO.search(_norm(nome)) or not re.search(r"[^\W\d_]{2}", re.sub(r"R\$", "", nome)):
                continue
            parcela = _PARCELA.search(nome)
            quando = _com_ano(m["dia"], vence, int(parcela[1]) if parcela else 1)
            valor = re.sub(r"[\u2212\u2013]", "-", m["ultimo"] or m["valor"]).replace(" ", "").replace("+", "")
            if valor.endswith("-"):         # "12,00-" é o mesmo que "-12,00"
                valor = "-" + valor[:-1]
            achadas.append((quando.isoformat() if quando else "", valor, nome))
        return achadas

    totais = re.findall(rf"(?<!\w)total\b(?s:.{{0,90}}?)({_VALOR})", texto, re.I)
    return {"linhas": compras("\n".join(partes[True])), "futuras": len(compras("\n".join(partes[False]))), "totais": totais}
