"""Tirar o texto de um PDF que veio de fora, sem deixar um arquivo ruim derrubar quem pediu (spec 092, FR-060).

O arquivo é lido num processo separado, com limite de tamanho, páginas, memória e tempo. PDF quebrado, com senha ou
feito para travar só devolve None. Usa `pypdf`, que não executa nada do arquivo.

Usage:
    texto = extrair_texto(conteudo_do_pdf)
"""

from __future__ import annotations

import logging
import subprocess
import sys

logger = logging.getLogger(__name__)

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGINAS = 4                 # o boleto está sempre nas primeiras
MAX_PAGINAS_FATURA = 30         # fatura inteira; acima disso, não é uma fatura comum
MAX_LETRAS = 20_000
MAX_SEGUNDOS = 15
_MAX_MEMORIA = 512 * 1024 * 1024


def e_pdf(conteudo: bytes) -> bool:
    """Conferir o tamanho e a assinatura do arquivo; a extensão e o tipo do e-mail podem mentir"""
    return 0 < len(conteudo) <= MAX_BYTES and b"%PDF-" in conteudo[:1024]


def rodar_separado(modulo: str, conteudo: bytes, *opcoes: str) -> bytes | None:
    """Abrir um arquivo de fora num processo à parte, que pode travar ou estourar sem derrubar a Makima

    Args:
        modulo: Módulo que sabe ler o arquivo (recebe os bytes pela entrada e responde pela saída).
        conteudo: Bytes do arquivo.
        opcoes: Argumentos extras do módulo.

    Returns:
        O que o módulo respondeu, ou None se ele falhou ou demorou demais.
    """
    try:
        feito = subprocess.run([sys.executable, "-m", modulo, *opcoes], input=conteudo, capture_output=True, timeout=MAX_SEGUNDOS)
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Nami: um arquivo não pôde ser lido (%s)", type(exc).__name__)
        return None
    # O erro do outro processo não vai para o log: poderia citar o conteúdo do arquivo.
    return feito.stdout if feito.returncode == 0 else None


def limitar_processo() -> None:
    """Limitar a memória e o tempo do processo atual; só quem roda separado chama"""
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (_MAX_MEMORIA, _MAX_MEMORIA))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_SEGUNDOS, MAX_SEGUNDOS))


def extrair_texto(conteudo: bytes, inteiro: bool = False) -> str | None:
    """Ler o texto de um PDF

    Args:
        conteudo: Bytes do arquivo.
        inteiro: False lê só as primeiras páginas (boleto). True lê tudo e, se passar do limite, desiste: uma fatura pela
            metade esconderia compras.

    Returns:
        O texto (vazio se o PDF for só imagem), ou None se não deu para abrir.
    """
    if not e_pdf(conteudo):
        return None
    saida = rodar_separado("agents.nami.pdf_texto", conteudo, *(["inteiro"] if inteiro else []))
    if saida is None:
        return None
    texto = saida.decode("utf-8", "ignore")
    return texto if inteiro else texto[:MAX_LETRAS]


def _ler() -> int:
    """Rodar no processo separado: PDF pela entrada, texto pela saída"""
    import io

    limitar_processo()
    from pypdf import PdfReader

    inteiro = sys.argv[1:] == ["inteiro"]
    leitor = PdfReader(io.BytesIO(sys.stdin.buffer.read(MAX_BYTES + 1)))
    # Muito banco tranca só a edição: esses abrem com a senha vazia. Os que pedem senha de verdade ficam de fora.
    if leitor.is_encrypted and not leitor.decrypt(""):
        return 2
    if inteiro:
        if len(leitor.pages) > MAX_PAGINAS_FATURA:
            return 3
        for pagina in leitor.pages:
            sys.stdout.buffer.write(((pagina.extract_text() or "") + "\n").encode("utf-8", "ignore"))
        return 0
    letras = 0
    for i in range(min(len(leitor.pages), MAX_PAGINAS)):
        texto = (leitor.pages[i].extract_text() or "") + "\n"
        sys.stdout.buffer.write(texto.encode("utf-8", "ignore"))
        letras += len(texto)
        if letras > MAX_LETRAS:
            break
    return 0


if __name__ == "__main__":
    sys.exit(_ler())
