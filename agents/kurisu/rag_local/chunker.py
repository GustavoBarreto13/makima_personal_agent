"""Corte de uma nota em pedaços por seção ``##`` (spec 085) — motor PURO, sem banco nem rede.

Regras (FR-003):
- cada seção ``##`` autossuficiente vira um pedaço; o bloco ``> [!resumo]`` vira o primeiro pedaço ("Resumo");
- seção com mais de ``MAX_PALAVRAS`` (~350, o e5 lê no máximo 512 tokens) é subdividida por ``###`` e, se ainda
  passar, por parágrafo;
- ``## Minhas notas`` vazia (ou só com placeholder) é descartada;
- ``##`` dentro de bloco de código não corta;
- cabeçalho de cada pedaço: ``Título › Seção | tema | caminho``.

Usage:
    >>> r = cortar_nota("# Caixa\\n\\n## Ideia\\nTexto da ideia, com mais de vinte caracteres.\\n\\n## Minhas notas\\n", "Caixa", "40 Biblioteca/Caixa.md", "habitos")
    >>> [(p.section, p.header) for p in r]
    [('Ideia', 'Caixa › Ideia | habitos | 40 Biblioteca/Caixa.md')]
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from agents.kurisu.rag_local.config import MAX_PALAVRAS

# Nomes de seção (minúsculos) que podem ficar vazios sem valer um pedaço: é onde o usuário escreve à mão.
#: Seções cujo conteúdo vazio/placeholder é descartado.
SECOES_OPCIONAIS = {"minhas notas"}
#: Seções puramente de metadado/referência (URL já vai nos metadados da nota) — nunca viram pedaço.
SECOES_IGNORADAS = {"source"}
#: Menor pedaço que vale indexar (caracteres).
MIN_CHARS = 20
# Abertura/fechamento de bloco de código (``` ou ~~~): dentro dele "##" é código, não título.
_FENCE = re.compile(r"^\s*(```|~~~)")
# Cabeçalho Markdown: grupo 1 = os "#" (nível), grupo 2 = o texto; "#" finais são ignorados.
_H = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
# Comentário HTML (<!-- -->), multilinha (re.S); placeholders de modelo vêm assim.
_COMENTARIO_HTML = re.compile(r"<!--.*?-->", re.S)


@dataclass
class Pedaco:
    """Um pedaço pronto para vetorizar.

    Attributes:
        idx: Posição do pedaço na nota (0, 1, 2…) — parte da chave ``(source_ref, chunk_idx)``.
        section: Nome da seção (``"Resumo"``, ``"Ideia"``, ``"Ideia › Detalhe"``…).
        header: ``Título › Seção | tema | caminho``.
        texto: Corpo do pedaço (sem o cabeçalho).
    """

    idx: int
    section: str
    header: str
    texto: str

    @property
    def para_embedding(self) -> str:
        """Texto que vai para o modelo: cabeçalho + corpo (o cabeçalho ajuda a achar por título/tema)."""
        return f"{self.header}\n{self.texto}"


def contar_palavras(texto: str) -> int:
    """Contar palavras (separadas por espaço).

    Example:
        >>> contar_palavras("uma  frase com\\nquatro")
        4
    """
    return len(texto.split())


def montar_cabecalho(titulo: str, secao: str, tema: str | None, caminho: str) -> str:
    """Montar o cabeçalho canônico ``Título › Seção | tema | caminho`` (partes vazias saem).

    Example:
        >>> montar_cabecalho("Caixa", "Ideia", "habitos", "40 Biblioteca/Caixa.md")
        'Caixa › Ideia | habitos | 40 Biblioteca/Caixa.md'
        >>> montar_cabecalho("Caixa", "", None, "x.md")
        'Caixa | x.md'
    """
    primeira = f"{titulo} › {secao}" if secao else titulo
    return " | ".join(p for p in (primeira, tema or "", caminho) if p)


def _limpo(texto: str) -> str:
    """Tirar comentários HTML e espaços sobrando; o que sobra é o conteúdo real."""
    return _COMENTARIO_HTML.sub("", texto).strip()


def _secoes(corpo: str, nivel: int) -> tuple[str, list[tuple[str, str]]]:
    """Separar o texto em ``(introdução, [(título, texto), …])`` pelos cabeçalhos do ``nivel`` dado.

    Ignora cabeçalhos dentro de blocos de código. Cabeçalhos mais fundos (``###`` quando ``nivel=2``) ficam no texto.

    Example:
        >>> _secoes("intro\\n## A\\num\\n## B\\ndois", 2)
        ('intro', [('A', 'um'), ('B', 'dois')])
    """
    # `intro` guarda o que vem antes do primeiro cabeçalho do nível pedido.
    intro: list[str] = []
    secoes: list[tuple[str, list[str]]] = []
    # Liga/desliga a cada cerca de código, para ignorar "##" dentro dela.
    dentro_de_codigo = False
    for linha in corpo.split("\n"):
        if _FENCE.match(linha):
            dentro_de_codigo = not dentro_de_codigo
        m = None if dentro_de_codigo else _H.match(linha)
        # Só o nível exato abre seção nova; níveis mais fundos continuam sendo texto da seção atual.
        if m and len(m.group(1)) == nivel:
            secoes.append((m.group(2).strip(), []))
        elif secoes:
            secoes[-1][1].append(linha)
        else:
            intro.append(linha)
    return "\n".join(intro).strip(), [(t, "\n".join(ls).strip()) for t, ls in secoes]


def _dividir_paragrafos(texto: str, limite: int) -> list[str]:
    """Agrupar parágrafos em blocos de até ``limite`` palavras; parágrafo gigante é cortado por palavras.

    Example:
        >>> _dividir_paragrafos("a b\\n\\nc d\\n\\ne f", 4)
        ['a b\\n\\nc d', 'e f']
    """
    blocos: list[str] = []
    atual: list[str] = []
    n_atual = 0
    for par in (p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()):
        n = contar_palavras(par)
        # Parágrafo maior que o limite sozinho: fecha o bloco aberto e corta o parágrafo por palavras.
        if n > limite:
            if atual:
                blocos.append("\n\n".join(atual))
                atual, n_atual = [], 0
            palavras = par.split()
            blocos.extend(" ".join(palavras[i:i + limite]) for i in range(0, len(palavras), limite))
            continue
        # Acrescentar estouraria o limite: fecha o bloco e começa outro.
        if n_atual + n > limite and atual:
            blocos.append("\n\n".join(atual))
            atual, n_atual = [], 0
        atual.append(par)
        n_atual += n
    if atual:
        blocos.append("\n\n".join(atual))
    return blocos


def _extrair_resumo(corpo: str) -> tuple[str, str]:
    """Tirar o callout ``> [!resumo]`` do corpo: ``(texto_do_resumo, corpo_sem_o_resumo)``.

    Example:
        >>> _extrair_resumo("> [!resumo]\\n> Ponto um.\\n> Ponto dois.\\n\\n## A\\nx")
        ('Ponto um.\\nPonto dois.', '\\n## A\\nx')
    """
    linhas = corpo.split("\n")
    # Procura a linha "> [!resumo]"; o callout continua enquanto as linhas começarem com ">".
    for i, linha in enumerate(linhas):
        if re.match(r"^>\s*\[!resumo\]", linha, re.I):
            fim = i + 1
            while fim < len(linhas) and linhas[fim].startswith(">"):
                fim += 1
            texto = "\n".join(re.sub(r"^>\s?", "", l) for l in linhas[i + 1:fim]).strip()
            return texto, "\n".join(linhas[:i] + linhas[fim:])
    return "", corpo


def cortar_nota(corpo: str, titulo: str, caminho: str, tema: str | None = None, max_palavras: int = MAX_PALAVRAS) -> list[Pedaco]:
    """Cortar o corpo de uma nota (já sem frontmatter) em pedaços prontos para indexar.

    Args:
        corpo: Texto da nota sem o frontmatter.
        titulo: Título da nota (vai no cabeçalho).
        caminho: Caminho da nota no Cofre (vai no cabeçalho).
        tema: Tema do frontmatter (vai no cabeçalho), se houver.
        max_palavras: Limite de palavras por pedaço.

    Returns:
        Lista de ``Pedaco`` numerados de 0 a N-1. Vazia quando a nota não tem conteúdo indexável.

    Example:
        >>> corpo = "> [!resumo]\\n> A ideia central do texto em uma frase.\\n\\n## Parte um\\n" + "palavra " * 6 + "\\n"
        >>> [p.section for p in cortar_nota(corpo, "T", "a.md")]
        ['Resumo', 'Parte um']
    """
    # O resumo vira pedaço próprio, então sai do corpo para não ser indexado duas vezes.
    resumo, resto = _extrair_resumo(corpo)
    # O "# Título" do topo é o próprio título: não precisa ir no texto de nenhum pedaço.
    resto = re.sub(r"^\s*#\s+.*\n?", "", resto, count=1)
    intro, secoes = _secoes(resto, 2)

    # Lista (nome da seção, texto) na ordem em que aparecem; depois é subdividida se for longa.
    candidatos: list[tuple[str, str]] = []
    if _limpo(resumo):
        candidatos.append(("Resumo", resumo))
    if _limpo(intro) and len(_limpo(intro)) >= MIN_CHARS:
        candidatos.append(("Início", intro))
    for nome, texto in secoes:
        chave = nome.strip().lower()
        if chave in SECOES_IGNORADAS:
            continue   # "## Source" só tem link/metadado e rouba vaga do conteúdo real
        if chave in SECOES_OPCIONAIS and not _limpo(texto):
            continue   # "## Minhas notas" vazia
        candidatos.append((nome, texto))

    pedacos: list[Pedaco] = []
    for nome, texto in candidatos:
        partes: list[tuple[str, str]] = [(nome, texto)]
        # Seção longa: tenta subdividir por "###" (o modelo de embedding lê no máximo 512 tokens).
        if contar_palavras(texto) > max_palavras:
            intro3, subs = _secoes(texto, 3)
            partes = ([(nome, intro3)] if _limpo(intro3) else []) + [(f"{nome} › {t}", x) for t, x in subs] if subs else [(nome, texto)]
        for sub_nome, sub_texto in partes:
            # Ainda longo (sem ### ou ### gigante): quebra por parágrafo.
            for bloco in (_dividir_paragrafos(sub_texto, max_palavras) if contar_palavras(sub_texto) > max_palavras else [sub_texto]):
                limpo = _limpo(bloco)
                # Pedaço minúsculo (ou só comentário) não ajuda a busca: descarta.
                if len(limpo) < MIN_CHARS:
                    continue
                pedacos.append(Pedaco(
                    idx=len(pedacos),
                    section=sub_nome,
                    header=montar_cabecalho(titulo, sub_nome, tema, caminho),
                    texto=limpo,
                ))
    return pedacos


def pedacos_simples(
    texto: str,
    header: str,
    section: str = "",
    max_palavras: int = MAX_PALAVRAS,
    min_chars: int = MIN_CHARS,
) -> list[Pedaco]:
    """Cortar um documento SEM seções ``##`` (diário, tarefas, finanças) em pedaços de até ``max_palavras``, por linha.

    Args:
        texto: Texto do documento.
        header: Cabeçalho comum a todos os pedaços.
        section: Nome da seção (vazio na maioria dos casos).
        max_palavras: Limite de palavras por pedaço.
        min_chars: Tamanho mínimo em caracteres para um pedaço entrar no índice (padrão ``MIN_CHARS``).

    Returns:
        Lista de ``Pedaco`` (vazia se o texto for curto demais).

    Example:
        >>> [p.texto for p in pedacos_simples("aaaaaaaaaa bbbbbbbbbb\\ncccccccccc dddddddddd\\neeeeeeeeee ffffffffff", "H", max_palavras=4)]
        ['aaaaaaaaaa bbbbbbbbbb\\ncccccccccc dddddddddd', 'eeeeeeeeee ffffffffff']
    """
    # Mesmo agrupamento de _dividir_paragrafos, mas a unidade é a linha (diário e tarefas não têm parágrafos).
    blocos: list[str] = []
    atual: list[str] = []
    n_atual = 0
    for linha in (l for l in texto.split("\n") if l.strip()):
        n = contar_palavras(linha)
        if n > max_palavras:
            palavras = linha.split()
            if atual:
                blocos.append("\n".join(atual))
                atual, n_atual = [], 0
            blocos.extend(" ".join(palavras[i:i + max_palavras]) for i in range(0, len(palavras), max_palavras))
            continue
        if n_atual + n > max_palavras and atual:
            blocos.append("\n".join(atual))
            atual, n_atual = [], 0
        atual.append(linha)
        n_atual += n
    if atual:
        blocos.append("\n".join(atual))
    return [Pedaco(i, section, header, b) for i, b in enumerate(b for b in blocos if len(b.strip()) >= min_chars)]
