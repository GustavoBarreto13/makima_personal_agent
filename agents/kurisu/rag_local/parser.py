"""Limpeza e metadados de uma nota do Cofre para o RAG local (spec 085) — motor PURO, sem banco nem rede.

O que faz com o texto de uma nota:
- tira o BOM UTF-8 e normaliza ``CRLF`` → ``LF`` (para o ``content_hash`` não mudar à toa);
- separa o frontmatter (YAML) do corpo — o YAML nunca entra no vetor, só vira colunas/tags;
- lê as chaves em português (``titulo``, ``tipo``, ``tema``, ``tags``, ``autor``, ``url``, ``serie``, ``ordem``, ``cobertura``).

Usage:
    >>> meta, corpo, avisos = ler_nota("\\ufeff---\\ntitulo: Caixa d'água\\ntema: habitos\\ntags: [a, b]\\n---\\n# Caixa\\ntexto")
    >>> meta["tema"], meta["tags"], corpo.startswith("# Caixa")
    ('habitos', ['a', 'b'], True)
"""

from __future__ import annotations

import hashlib

from agents.kurisu.notes import mdparse

#: Chaves do frontmatter que viram colunas de ``rag_chunks`` (texto simples).
CHAVES_TEXTO = ("titulo", "tipo", "tema", "autor", "url", "serie", "cobertura")


def normalizar_texto(md: str) -> str:
    """Tirar o BOM UTF-8 e trocar quebras de linha ``CRLF``/``CR`` por ``LF``.

    Args:
        md: Texto cru da nota.

    Returns:
        Texto limpo (vazio quando ``md`` é ``None``).

    Example:
        >>> normalizar_texto("\\ufeffa\\r\\nb\\rc")
        'a\\nb\\nc'
    """
    # Remove BOM UTF-8 (comum em notas editadas no Windows) e padroniza quebras de linha para LF
    texto = (md or "").lstrip("﻿")
    return texto.replace("\r\n", "\n").replace("\r", "\n")


def hash_conteudo(*partes: str) -> str:
    """SHA-256 estável de um documento (depois da normalização), usado no diff incremental.

    Args:
        *partes: Pedaços de texto que formam a identidade do documento (ex.: caminho + corpo).

    Returns:
        Hash hexadecimal de 64 caracteres.

    Example:
        >>> hash_conteudo("a", "b") == hash_conteudo("a", "b")
        True
        >>> hash_conteudo("a\\r\\nb") == hash_conteudo("a\\nb")
        True
    """
    h = hashlib.sha256()
    for p in partes:
        h.update(normalizar_texto(p).encode("utf-8"))
        h.update(b"\x1f")   # separador, para ("ab", "c") ≠ ("a", "bc")
    return h.hexdigest()


def _como_lista(valor: object) -> list[str]:
    """``"a, b"`` ou ``["a", "b"]`` → ``["a", "b"]`` (sem vazios, sem ``#`` na frente, sem repetição).

    Example:
        >>> _como_lista("neuro, #sono")
        ['neuro', 'sono']
    """
    # Aceita tanto lista YAML quanto string separada por vírgula; deduplica preservando ordem
    if isinstance(valor, list):
        itens = [str(v) for v in valor]
    elif isinstance(valor, str):
        itens = valor.split(",")
    else:
        itens = []
    limpos = [i.strip().lstrip("#").strip() for i in itens]
    return list(dict.fromkeys(i for i in limpos if i))


def _como_inteiro(valor: object) -> int | None:
    """Inteiro ou ``None`` (``"3"`` → 3, ``"abc"`` → ``None``).

    Example:
        >>> _como_inteiro("3"), _como_inteiro("x"), _como_inteiro(None)
        (3, None, None)
    """
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def ler_nota(md: str) -> tuple[dict, str, list[str]]:
    """Separar metadados e corpo de uma nota, sem deixar o YAML cru poluir o vetor.

    Args:
        md: Texto cru da nota (com ou sem frontmatter, com ou sem BOM).

    Returns:
        ``(meta, corpo, avisos)``. ``meta`` tem ``titulo, tipo, tema, autor, url, serie, cobertura`` (texto ou ``None``),
        ``tags`` (lista) e ``ordem`` (inteiro ou ``None``). ``corpo`` é o texto sem o frontmatter. ``avisos`` lista
        problemas que não impedem a indexação (BOM, YAML sem fechamento).

    Example:
        >>> meta, corpo, avisos = ler_nota("sem yaml\\nnada")
        >>> meta["tags"], corpo, avisos
        ([], 'sem yaml\\nnada', [])
        >>> ler_nota("---\\ntitulo: X\\nsem fechar")[2]
        ['frontmatter sem fechamento (ignorado)']
    """
    avisos: list[str] = []
    if (md or "").startswith("﻿"):
        avisos.append("BOM UTF-8 removido")
    texto = normalizar_texto(md)

    bloco, corpo = mdparse.split_frontmatter(texto)
    if bloco is None and texto.startswith("---"):
        # Abriu o YAML e nunca fechou: trata tudo como corpo (sem metadados) e avisa.
        avisos.append("frontmatter sem fechamento (ignorado)")
    dados = mdparse.parse_frontmatter(texto) if bloco is not None else {}

    # Extrai apenas as chaves conhecidas do frontmatter; valores vazios ou não-string viram None
    meta: dict = {}
    for chave in CHAVES_TEXTO:
        valor = dados.get(chave)
        meta[chave] = str(valor).strip() or None if isinstance(valor, str) else None
    meta["tags"] = _como_lista(dados.get("tags"))
    meta["ordem"] = _como_inteiro(dados.get("ordem"))
    return meta, corpo, avisos
