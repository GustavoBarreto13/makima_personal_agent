"""Filtro do webhook `banco` (spec 082, Fase 6): deixa passar só notificação de banco que fale de dinheiro.

O Hermes passa o JSON do webhook na entrada padrão. Saída vazia = ignora a chamada (sem custo de LLM). Roda no
container do Hermes, por isso usa só a biblioteca padrão.

Usage:
    echo '{"app":"com.nu.production","titulo":"Compra aprovada","texto":"R$ 40,00 em IFOOD"}' | python banco_filtro.py
"""

from __future__ import annotations

import json
import re
import sys

# Pedaços de nome de pacote/app de bancos e carteiras. Só é filtro grosso: a skill decide o resto.
_APPS = ("nu", "itau", "bradesco", "santander", "inter", "c6", "picpay", "mercadopago", "caixa", "bb", "wallet", "pay")
_DINHEIRO = re.compile(r"R\$\s?\d")


def deve_passar(payload: dict) -> bool:
    """Dizer se a notificação parece de banco e traz um valor em reais.

    Args:
        payload: JSON do webhook (`app`, `titulo`, `texto`).

    Returns:
        True se o app parece de banco e o texto tem "R$ <número>".

    Example:
        >>> deve_passar({"app": "com.nu.production", "titulo": "Compra", "texto": "R$ 40,00 em IFOOD"})
        True
        >>> deve_passar({"app": "com.whatsapp", "titulo": "Ana", "texto": "R$ 10"})
        False
        >>> deve_passar({"app": "com.nu.production", "titulo": "Oferta", "texto": "ganhe pontos"})
        False
    """
    app = str(payload.get("app", "")).lower()
    texto = f"{payload.get('titulo', '')} {payload.get('texto', '')}"
    return any(parte in app for parte in _APPS) and bool(_DINHEIRO.search(texto))


def main() -> int:
    """Ler o JSON da entrada e imprimi-lo de volta só se passar no filtro."""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0  # JSON inválido: silêncio
    if isinstance(payload, dict) and deve_passar(payload):
        print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
