"""Nomes das pastas do vault que a Kurisu usa — fonte única, configurável por ambiente (motor PURO, só biblioteca padrão).

Antes, o nome de cada pasta (``Filmes``, ``Notas do dia``, ``Modelos``…) estava escrito à mão em sete lugares. Agora
cada um lê daqui. **O padrão de cada pasta é o nome que ela já tem hoje**, então publicar este código sozinho não
muda nada: a mudança só acontece quando a variável de ambiente é definida.

Como mudar o lugar de uma pasta (ex.: ``Filmes`` → ``50 Mídia/Filmes``), nesta ordem e na mesma janela:

1. Renomear a pasta **pelo Caderno** (``rename_folder``): ele move as notas, reescreve os links e o espelho Git propaga
   o movimento para o repositório. Nunca com ``git mv`` no vault — o espelho veria apagados + novos.
2. Definir ``KURISU_FOLDER_FILMES="50 Mídia/Filmes"`` e reiniciar ``makima-web``, ``makima-mcp`` e ``makima-scheduler``.

Variáveis (todas opcionais):

* ``KURISU_FOLDER_<CHAVE>`` — ``FILMES``, ``LIVROS``, ``SERIES``, ``ANIMES``, ``PESSOAS``, ``MODELOS``, ``DIARIO``.
  Aceita pasta aninhada (``50 Mídia/Filmes``).
* ``KURISU_RAG_FOLDERS`` — pastas do vault que alimentam o corpus RAG da wiki (padrão ``wiki``).
* ``KURISU_CADERNO_EXTRA_EXCLUDED`` — outras pastas que o exporter ``caderno`` (memória operacional) deve ignorar,
  além das do RAG e dos modelos (ex.: ``90 Sistema``).

Usage:
    >>> folder("filmes")
    'Filmes'
    >>> parse_list("20 Notas, 30 Temas/ ,,20 Notas")
    ('20 Notas', '30 Temas')
    >>> caderno_excluded()
    ('wiki/', 'Modelos/')
"""

from __future__ import annotations

import os

#: Chave → nome atual da pasta no vault. É o que vale quando a variável de ambiente não está definida.
DEFAULTS: dict[str, str] = {
    "filmes": "Filmes",
    "livros": "Livros",
    "series": "Séries",
    "animes": "Animes",
    "pessoas": "Pessoas",
    "modelos": "Modelos",
    # O recurso "nota do dia" saiu em jan/2027: nada mais é criado aqui. O nome continua porque as notas antigas são
    # um diário, e a busca geral, o "Continuar" e os modos do Hoje precisam reconhecer a pasta para não mostrá-las.
    "diario": "Notas do dia",
}

ENV_PREFIX = "KURISU_FOLDER_"
DEFAULT_RAG_FOLDERS = ("wiki",)


def _validate(key: str, value: str) -> str:
    """Caminho de pasta que veio do ambiente → caminho limpo, ou o que a política escolhida mandar.

    Política: **valor inválido derruba a configuração** (``ValueError``), em vez de cair no padrão. Cair no padrão
    deixaria o serviço subir gravando notas novas na pasta antiga enquanto o resto do acervo já foi para a nova,
    e esse erro só apareceria semanas depois. Inválido = caminho absoluto, ``\\``, segmento vazio (``a//b``),
    ``.``/``..`` ou caractere proibido no Windows (``: * ? " < > |``) ou de controle.
    """
    limpo = value.strip()
    if limpo.startswith("/") or limpo.endswith("/"):   # barra nas pontas é só capricho de quem digitou; absoluto de verdade tem drive
        limpo = limpo.strip("/")
    erro = None
    # Rejeita caminhos Windows/absolutos, caracteres proibidos e traversal (., .., segmentos vazios)
    if "\\" in limpo:
        erro = "barra invertida (use /)"
    elif len(limpo) > 1 and limpo[1] == ":":
        erro = "caminho absoluto"
    elif any(c in limpo for c in '*?"<>|:') or any(ord(c) < 32 for c in limpo):
        erro = "caractere proibido"
    else:
        segmentos = limpo.split("/")
        if "" in segmentos:
            erro = "segmento vazio"
        elif any(s.strip() in {".", ".."} for s in segmentos):
            erro = "'.' ou '..'"
    if erro:
        raise ValueError(f"{ENV_PREFIX}{key.upper()}={value!r} inválido: {erro}")
    return limpo


def folder(key: str) -> str:
    """Pasta configurada para ``key`` (``DEFAULTS`` se a variável ``KURISU_FOLDER_<KEY>`` está ausente ou vazia)."""
    raw = os.environ.get(ENV_PREFIX + key.upper(), "")
    if not raw.strip():
        return DEFAULTS[key]
    # Se após remover barras nas pontas ficar vazio (ex.: "/"), recai no padrão
    return _validate(key, raw) or DEFAULTS[key]


def parse_list(raw: str) -> tuple[str, ...]:
    """``"20 Notas, 30 Temas/"`` → ``("20 Notas", "30 Temas")`` (sem vazios, sem barras nas pontas, sem repetição)."""
    out: list[str] = []
    for part in (raw or "").split(","):
        item = part.strip().strip("/")
        if item:
            out.append(item)
    # dict.fromkeys deduplica preservando a ordem original de declaração
    return tuple(dict.fromkeys(out))


def rag_folders() -> tuple[str, ...]:
    """Pastas do vault que o sync do corpus RAG da wiki lê (padrão ``("wiki",)``)."""
    return parse_list(os.environ.get("KURISU_RAG_FOLDERS", "")) or DEFAULT_RAG_FOLDERS


def caderno_excluded() -> tuple[str, ...]:
    """Prefixos (com ``/`` no fim) que o exporter ``caderno`` ignora: o que já tem corpus próprio e os modelos."""
    extra = parse_list(os.environ.get("KURISU_CADERNO_EXTRA_EXCLUDED", ""))
    pastas = (*rag_folders(), folder("modelos"), *extra)
    # Barra final garante match por prefixo de diretório (evita excluir "wiki2/" por engano)
    return tuple(dict.fromkeys(p + "/" for p in pastas))
