"""Entender um e-mail financeiro: gasto, entrada, estorno ou conta que chegou (spec 092, FR-015 e FR-019).

É um módulo PURO. Quando quem escreve é um banco conhecido, tenta ler sem IA; senão, usa os campos que a classificação
diária da Lucy já devolveu (nenhuma chamada a mais). O e-mail é só dado: o máximo que ele faz é virar uma pendência.

Usage:
    lido = ler_email(email, classificacao, hoje)
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Any
from zoneinfo import ZoneInfo

from agents.nami.bank_parse import APP_ITAU, APP_NUBANK, MAX_LOJA, VALOR_MAXIMO, _ajeitar_itau, ler_aviso

_TZ = ZoneInfo("America/Sao_Paulo")
_BANCOS = ((APP_NUBANK, r"(?:^|[@.])nubank\.com\.br$"), (APP_ITAU, r"(?:^|[@.])(?:itau|itau-unibanco|itaucard)\.com\.br$"))
_FORMAS = {"credito", "debito", "pix", "boleto"}
_ROTULOS = {
    "valor": r"valor(?:\s+(?:da\s+compra|total|pago))?\s*:?\s*R\$\s*([\d.]+,\d{2})",
    "loja": r"(?:estabelecimento|favorecido|destinat[áa]rio|loja)\s*:\s*([^\n|]{2,80}?)(?=\s{2,}|\s+(?:data|valor|cart[ãa]o|hora|cnpj|cpf)\b|\n|$)",
    "final": r"(?:final|\*{2,}|x{4})\s*:?\s*(\d{4})\b",
    "parcelas": r"\b(\d{1,2})\s?x\s+de\s+R\$",
}


def banco_do_remetente(endereco: str | None) -> str | None:
    """Dizer se o endereço é do Nubank ou do Itaú (o domínio inteiro, não só um pedaço do nome)

    Example:
        >>> banco_do_remetente("avisos@itau.com.br"), banco_do_remetente("a@itau.com.br.golpe.net")
        ('com.itau', None)
    """
    dominio = (endereco or "").strip().lower().rpartition("@")[2]
    return next((app for app, padrao in _BANCOS if re.search(padrao, dominio)), None)


def quando_chegou(cabecalho: str | None, padrao: datetime) -> datetime:
    """Ler a hora do e-mail e trazê-la para São Paulo; sem ela, vale `padrao`"""
    try:
        lido = parsedate_to_datetime(cabecalho or "")
        return (lido.replace(tzinfo=_TZ) if lido.tzinfo is None else lido).astimezone(_TZ)
    except (TypeError, ValueError, OverflowError):
        return padrao


def _numero(valor: Any) -> float | None:
    """Aceitar só um valor em reais que faça sentido"""
    try:
        n = float(valor)
    except (TypeError, ValueError):
        return None
    return round(n, 2) if math.isfinite(n) and 0.01 <= n <= float(VALOR_MAXIMO) else None


def _dia(texto: Any) -> date | None:
    """Ler uma data AAAA-MM-DD"""
    try:
        return date.fromisoformat(str(texto or "")[:10])
    except ValueError:
        return None


def campos_da_ia(item: dict) -> dict | None:
    """Conferir os campos financeiros que vieram junto da classificação; None quando não há movimentação nem conta"""
    tipo = item.get("fin_tipo")
    if tipo not in ("gasto", "entrada", "estorno", "conta") or (valor := _numero(item.get("fin_valor"))) is None:
        return None
    final, vezes = str(item.get("fin_final") or ""), item.get("fin_parcelas")
    return {"tipo": tipo, "valor": valor, "loja": " ".join(str(item.get("fin_loja") or "").split())[:MAX_LOJA] or None,
            "forma": item.get("fin_forma") if item.get("fin_forma") in _FORMAS else None, "data": _dia(item.get("fin_data")),
            "final": final if re.fullmatch(r"\d{4}", final) else None,
            "parcelas": vezes if isinstance(vezes, int) and 2 <= vezes <= 48 else 1}


def _do_banco(app: str, assunto: str, texto: str) -> dict | None:
    """Ler o e-mail de um banco sem IA; None na dúvida"""
    corpo = _ajeitar_itau(texto) if app == APP_ITAU else texto
    lido = ler_aviso(assunto, corpo)
    if lido is None or lido["kind"] == "nao_entendi":
        return None
    # Muitos e-mails trazem uma tabelinha "Estabelecimento: X"; ela é mais certa que a frase.
    achados = {c: m[1].strip() for c, p in _ROTULOS.items() if (m := re.search(p, texto, re.I))}
    if "valor" in achados and "parcelas" not in achados and lido["installments"] == 1:
        lido["valor"] = _numero(achados["valor"].replace(".", "").replace(",", ".")) or lido["valor"]
    return {**lido, "merchant": achados.get("loja", lido["merchant"]), "card_last4": lido["card_last4"] or achados.get("final")}


def ler_email(email: dict, classificacao: dict, agora: datetime) -> dict | None:
    """Dizer o que um e-mail conta

    Args:
        email: `from_addr`, `subject`, `texto` e `date`.
        classificacao: O que a Lucy devolveu, com `financeiro` quando houver.
        agora: Agora em São Paulo.

    Returns:
        ``{"tipo": "movimento", "app", "lido", "data", "ocorreu"}`` ou
        ``{"tipo": "conta", "cobrador", "valor", "vencimento"}`` ou None.
    """
    chegou, fin = quando_chegou(email.get("date"), agora), classificacao.get("financeiro")
    app = banco_do_remetente(email.get("from_addr"))
    if app and (lido := _do_banco(app, email.get("subject") or "", email.get("texto") or "")):
        return {"tipo": "movimento", "app": app, "lido": lido, "data": chegou.date(), "ocorreu": chegou}
    if not fin or classificacao.get("category") == "Junk":
        return None
    if fin["tipo"] == "conta":
        return {"tipo": "conta", "cobrador": fin["loja"] or email.get("from_name"), "valor": fin["valor"], "vencimento": fin["data"]}
    # A data dita no e-mail só vale perto da chegada: evita uma leitura errada jogar o gasto para outro mês.
    dia = fin["data"] if fin["data"] and chegou.date() - timedelta(days=31) <= fin["data"] <= chegou.date() else chegou.date()
    return {"tipo": "movimento", "app": app, "data": dia, "ocorreu": chegou,
            "lido": {"kind": fin["tipo"], "valor": fin["valor"], "merchant": fin["loja"] or email.get("from_name") or None,
                     "forma": fin["forma"], "installments": fin["parcelas"] if fin["tipo"] == "gasto" else 1, "card_last4": fin["final"]}}
