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
MAX_LETRAS = 20_000
MAX_SEGUNDOS = 15
_MAX_MEMORIA = 512 * 1024 * 1024


def e_pdf(conteudo: bytes) -> bool:
    """Conferir o tamanho e a assinatura do arquivo; a extensão e o tipo do e-mail podem mentir"""
    return 0 < len(conteudo) <= MAX_BYTES and b"%PDF-" in conteudo[:1024]


def extrair_texto(conteudo: bytes) -> str | None:
    """Ler o texto das primeiras páginas

    Args:
        conteudo: Bytes do arquivo.

    Returns:
        O texto (vazio se o PDF for só imagem), ou None se não deu para abrir.
    """
    if not e_pdf(conteudo):
        return None
    try:
        feito = subprocess.run([sys.executable, "-m", "agents.nami.pdf_texto"], input=conteudo, capture_output=True, timeout=MAX_SEGUNDOS)
    except (subprocess.TimeoutExpired, OSError) as exc:
        logger.warning("Nami: um PDF não pôde ser lido (%s)", type(exc).__name__)
        return None
    # O erro do outro processo não vai para o log: poderia citar o conteúdo do boleto.
    return feito.stdout.decode("utf-8", "ignore")[:MAX_LETRAS] if feito.returncode == 0 else None


def _ler() -> int:
    """Rodar no processo separado: PDF pela entrada, texto pela saída"""
    import io
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (_MAX_MEMORIA, _MAX_MEMORIA))
    resource.setrlimit(resource.RLIMIT_CPU, (MAX_SEGUNDOS, MAX_SEGUNDOS))
    from pypdf import PdfReader

    leitor = PdfReader(io.BytesIO(sys.stdin.buffer.read(MAX_BYTES + 1)))
    if leitor.is_encrypted:
        return 2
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
