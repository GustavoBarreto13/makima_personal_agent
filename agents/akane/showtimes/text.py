"""Normalização de texto para comparar nomes de filmes e cinemas.

Usage:
    from agents.akane.showtimes.text import normalizar
    normalizar("Duna: Parte Dois")  # → "duna parte dois"
"""

import re           # Troca pontuação por espaço
import unicodedata  # Separa a letra do acento para poder descartá-lo


def normalizar(texto: str | None) -> str:
    """Normalizar um texto: minúsculo, sem acento e sem pontuação.

    É o que permite "DÚNA", "duna" e "Duna:" serem tratados como o mesmo nome.

    Args:
        texto: Texto original (pode ser None).

    Returns:
        Texto em minúsculas, sem acentos, com espaços simples.

    Example:
        >>> normalizar("Amélie: O Fabuloso Destino!")
        'amelie o fabuloso destino'
        >>> normalizar(None)
        ''
    """
    if not texto:
        return ""
    # NFD separa "é" em "e" + acento; depois descartamos só os acentos (categoria "Mn")
    decomposto = unicodedata.normalize("NFD", texto.strip().lower())
    sem_acento = "".join(c for c in decomposto if unicodedata.category(c) != "Mn")
    # Qualquer coisa que não seja letra/número vira espaço (assim "x-men" == "x men")
    so_palavras = re.sub(r"[^a-z0-9]+", " ", sem_acento)
    return so_palavras.strip()
