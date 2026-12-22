"""Copia a configuração do Maestri para arquivos de texto do repositório.

O Maestri guarda roles, notas e presets dentro do próprio aplicativo. Se ele
fechar ou for reinstalado, isso pode se perder. Este script só lê o Maestri e
grava uma cópia em docs/referencia/maestri/, usada para remontar tudo.

Usage:
    python3 scripts/exportar_maestri.py   # rodar no terminal do Maestro
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "docs/referencia/maestri"
ROLES = (
    "Implementador Backend",
    "Implementador Frontend",
    "Revisor Backend",
    "Revisor Frontend",
    "Organizador de Git",
    "Documentador",
)
NOTAS = ("Guia do Fluxo", "Modelos e Reservas")
# E-mails são dados pessoais e não devem ir para o GitHub
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def maestri(*args: str) -> str:
    """Rodar um comando do Maestri e devolver o texto, sem e-mails

    Args:
        *args: Partes do comando, como "role", "list".

    Returns:
        O que o comando escreveu na tela.

    Raises:
        subprocess.CalledProcessError: Se o comando falhar; nada incompleto é gravado.
    """
    saida = subprocess.run(
        ["maestri", *args], capture_output=True, text=True, check=True, timeout=40
    )
    return EMAIL_RE.sub("<email>", saida.stdout)


def limpar_nota(texto: str) -> str:
    """Tirar o número que o Maestri põe no começo de cada linha da nota

    Args:
        texto: Saída de "maestri note read".

    Returns:
        O texto original da nota.

    Example:
        >>> limpar_nota("[1 lines total]\\n1\\t# Oi")
        '# Oi\\n'
    """
    linhas = re.findall(r"^\s*\d+\t(.*)$", texto, re.MULTILINE)
    return "\n".join(linhas) + "\n"


def main() -> None:
    """Ler tudo primeiro e só então gravar, para não deixar cópia pela metade"""
    arquivos: dict[str, str] = {}
    for role in ROLES:
        # A primeira linha é só "Role: Nome", que não faz parte da instrução
        texto = maestri("role", "show", role).split("\n", 1)[1].strip()
        arquivos[f"roles/{role}.md"] = texto + "\n"
    for nota in NOTAS:
        arquivos[f"notas/{nota}.md"] = limpar_nota(maestri("note", "read", nota))

    lista_presets = maestri("preset", "list")
    nomes = re.findall(r'^\s*- "([^"]+)"', lista_presets, re.MULTILINE)
    presets = "\n".join(maestri("preset", "show", nome).strip() + "\n" for nome in nomes)
    arquivos["presets.txt"] = presets
    arquivos["canvas.txt"] = maestri("list")

    for nome, texto in arquivos.items():
        destino = DESTINO / nome
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto, encoding="utf-8")
        print(f"{destino.relative_to(DESTINO.parent)}: {len(texto)} caracteres")


if __name__ == "__main__":
    main()
