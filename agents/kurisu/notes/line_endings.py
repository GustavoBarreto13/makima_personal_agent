"""Quebras de linha das notas (spec 090) — motor PURO, sem banco nem rede.

Um arquivo de texto separa as linhas com ``\\n`` (LF: Linux, Mac e o Caderno) ou ``\\r\\n`` (CRLF: Windows). Para quem lê é o
mesmo texto, mas o Git compara os bytes: trocar a quebra marca o arquivo inteiro como alterado. Aqui o texto novo recebe as
quebras do texto que já existia, e só as linhas editadas de verdade ficam diferentes.

Usage:
    >>> keep("a\\nB\\nc\\n", like="a\\r\\nb\\r\\nc\\r\\n")
    'a\\r\\nB\\r\\nc\\r\\n'
"""

from __future__ import annotations

import difflib
import functools
from typing import Callable


def _lines(text: str) -> list[tuple[str, str]]:
    """Separar em ``(conteúdo, quebra)``; a última linha tem quebra vazia. Um ``\\r`` solto no meio é conteúdo."""
    *head, last = text.split("\n")
    out = []
    for raw in head:
        content = raw.rstrip("\r")
        out.append((content, raw[len(content):] + "\n"))
    return [*out, (last, "")]


def to_lf(text: str) -> str:
    """Trocar todas as quebras por ``\\n``

    Args:
        text: Texto com qualquer mistura de quebras.

    Returns:
        O mesmo texto só com ``\\n``.

    Example:
        >>> to_lf("a\\r\\nb\\n")
        'a\\nb\\n'
    """
    return "".join(content + ("\n" if end else "") for content, end in _lines(text)) if "\r" in text else text


def keep(text: str, like: str) -> str:
    """Devolver ``text`` com as quebras de linha de ``like``

    Linha que não mudou fica exatamente como está em ``like``; linha nova ou editada usa a quebra da linha de ``like`` que
    estava no lugar dela. O conteúdo nunca muda, só as quebras. Por isso ``keep(text, like) == like`` responde se os dois
    são o mesmo texto, sem contar as quebras.

    Args:
        text: Texto novo.
        like: Texto que já existia, de onde vêm as quebras.

    Returns:
        O texto novo com as quebras do antigo; sem nenhuma quebra em ``like``, o próprio ``text``.

    Example:
        >>> keep("a\\nnova\\nb\\n", like="a\\r\\nb\\n")
        'a\\r\\nnova\\r\\nb\\n'
    """
    old, new = _lines(like), _lines(text)
    kinds = {end for _, end in old[:-1]}
    if not kinds:
        return text
    # Caso comum: o arquivo usa uma quebra só, então não é preciso descobrir quais linhas mudaram.
    if len(kinds) == 1:
        only = kinds.pop()
        return "".join(content + (only if end else "") for content, end in new)

    # Quebras misturadas: alinhar as linhas dos dois textos para saber de qual linha antiga cada uma herda a quebra.
    source: list[int] = []
    matcher = difflib.SequenceMatcher(None, [c for c, _ in old], [c for c, _ in new])
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        for k in range(j2 - j1):
            if tag == "insert":
                source.append(max(i1 - 1, 0))          # linha nova: segue a de cima
            else:
                source.append(min(i1 + k, i2 - 1))     # igual ou editada: a que estava ali
    # A última linha de `like` não tem quebra: quem herda dela usa a da linha anterior (existe, porque há quebras).
    return "".join(content + (old[min(i, len(old) - 2)][1] if end else "") for (content, end), i in zip(new, source))


def preserved(fn: Callable[..., str]) -> Callable[..., str]:
    """Fazer uma função que reescreve parte de uma nota respeitar as quebras de linha da nota

    A função decorada recebe o texto só com ``\\n`` (é como ela monta as linhas novas) e o resultado volta com as quebras
    do original. Nota que já usa ``\\n`` passa direto.

    Args:
        fn: Função cujo primeiro argumento é o texto da nota e que devolve o texto novo.

    Returns:
        A função com o mesmo contrato, sem misturar quebras.
    """
    @functools.wraps(fn)
    def wrapper(md: str, *args: object, **kwargs: object) -> str:
        if "\r\n" not in (md or ""):
            return fn(md, *args, **kwargs)
        return keep(fn(to_lf(md), *args, **kwargs), like=md)

    return wrapper
