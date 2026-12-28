"""Leitura de recibo: do texto que o celular leu da foto saem loja, valor e data (spec 099).

Motor PURO (sem banco, sem rede, sem IA). A foto nunca chega aqui: o texto é lido no próprio aparelho.
Regra principal: **na dúvida, o campo volta vazio**. Um valor errado que parece certo é pior do que um campo para
preencher.

Usage:
    >>> r = parse_receipt("PADARIA DO BAIRRO\\nTOTAL R$ 18,50\\n15/11/2026", date(2026, 11, 15))
    >>> (r["store"], r["amount"], r["date"])
    ('Padaria do Bairro', 18.5, '2026-11-15')
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta

# Dinheiro com centavos, que é como todo recibo escreve. Sem centavos poderia ser quantidade, código ou CNPJ.
_MONEY_RE = re.compile(r"(?<![\d.,/-])(\d{1,3}(?:\.\d{3})+|\d{1,6})\s?,\s?(\d{2})(?![\d%])")
_DATE_RE = re.compile(r"(?<!\d)(\d{2})[/.-](\d{2})[/.-](\d{4}|\d{2})(?!\d)")
# Linhas que dizem o valor pago, da mais certa para a menos certa.
_TOTALS = (
    re.compile(r"\b(?:valor|total)\s+(?:a\s+)?pag(?:o|ar)\b|\bvalor\s+(?:da\s+)?(?:compra|venda|transacao|cobrado)\b"),
    re.compile(r"\btotal\b"),
    re.compile(r"\bvalor\b"),
)
# "Total" também aparece nestas, e nenhuma é o que saiu do bolso.
_NOT_TOTAL_RE = re.compile(r"sub\s*-?\s*total|desconto|tributo|imposto|itens|troco|acrescimo|taxa|recebido|dinheiro|aprox|economi|unit|pontos")
# Linhas do topo que não são o nome da loja.
_NOT_STORE_RE = re.compile(
    r"cnpj|cpf|\bie\b|inscr|cupom|fiscal|nfc|danfe|documento|extrato|recibo|comprovante|via\b|cliente|estabelecimento|autoriz|telefone|\btel\b"
    r"|\brua\b|\bav\b|avenida|\bcep\b|bairro:|www|http|@|data|hora|caixa|operador|visa|mastercard|\belo\b|debito|credito|pix\b|total|valor|aprovad"
    r"|obrigad|volte sempre|bem.?vindo")
_SMALL = {"da", "de", "do", "das", "dos", "e", "em", "na", "no"}
# Recibo mais velho do que isto quase sempre é erro de leitura (2016 no lugar de 2026).
_MAX_AGE = timedelta(days=366)


def _norm(text: str) -> str:
    """Minúsculas sem acento"""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")


def _values(line: str) -> list[float]:
    """Valores em dinheiro de uma linha"""
    return [int(a.replace(".", "")) + int(b) / 100 for a, b in _MONEY_RE.findall(line)]


def _amount(lines: list[str]) -> float | None:
    """Achar o valor pago. `None` quando nenhuma linha diz, ou quando duas dizem valores diferentes."""
    for words in _TOTALS:
        found: set[float] = set()
        for i, line in enumerate(lines):
            norm = _norm(line)
            if not words.search(norm) or _NOT_TOTAL_RE.search(norm):
                continue
            values = _values(line)
            # O leitor costuma separar a coluna do valor: ele vem sozinho na linha de baixo.
            if not values and i + 1 < len(lines) and not re.search(r"[a-z]{3}", _norm(lines[i + 1])):
                values = _values(lines[i + 1])
            if len(values) == 1:
                found.add(values[0])
            elif values:
                return None
        found.discard(0.0)
        if found:
            return found.pop() if len(found) == 1 else None
    return None


def _date(lines: list[str], today: date) -> date | None:
    """Achar a data da compra. Validade, vencimento e datas impossíveis não valem."""
    found: set[date] = set()
    for line in lines:
        if re.search(r"valid|venc|troca ate|nascim", _norm(line)):
            continue
        for d, m, y in _DATE_RE.findall(line):
            try:
                day = date(int(y) + (2000 if len(y) == 2 else 0), int(m), int(d))
            except ValueError:
                continue
            if today - _MAX_AGE <= day <= today:
                found.add(day)
    return found.pop() if len(found) == 1 else None


def _store(lines: list[str]) -> str:
    """Achar o nome da loja: a primeira linha do topo que parece um nome. Vazio se nenhuma parecer."""
    for line in lines[:6]:
        norm = _norm(line)
        letters = sum(c.isalpha() for c in norm)
        if letters < 3 or letters < len(norm.replace(" ", "")) * 0.6 or _NOT_STORE_RE.search(norm):
            continue
        name = re.sub(r"\s+(?:ltda|eireli|me|epp|s\.?/?a)\.?$", "", re.sub(r"\s+", " ", line).strip(" .-*:"), flags=re.I)
        if name.isupper():
            name = " ".join(w.lower() if i and w.lower() in _SMALL else w.capitalize() for i, w in enumerate(name.split()))
        return name[:80]
    return ""


def parse_receipt(text: str, today: date) -> dict:
    """Tirar loja, valor e data do texto de um recibo. Não grava nada.

    Args:
        text: Texto lido da foto, uma linha por linha do papel.
        today: Hoje, no fuso de São Paulo.

    Returns:
        ``{"store": str, "amount": float | None, "date": "AAAA-MM-DD" | None}``. Campo incerto volta vazio.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    day = _date(lines, today)
    return {"store": _store(lines), "amount": _amount(lines), "date": day.isoformat() if day else None}
