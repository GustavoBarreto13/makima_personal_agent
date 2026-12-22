"""Confere a parte mecânica do manual da Makima no cofre do Obsidian.

Só lê arquivos, nunca altera nada. Verifica o cabeçalho (frontmatter) das notas,
os links [[assim]] e se o índice cita todas as notas.

Usage:
    python3 .claude/skills/manual-makima/scripts/confere_manual.py [pasta_do_cofre]
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

# Lugar padrão do cofre na VPS; outro caminho pode ser passado no comando
COFRE_PADRAO = "/opt/Obisidan-Knowledge-Base"
INDICE = "00 - Índice Geral"
CHAVES = ("tipo", "produto", "secao", "ordem", "atualizado")

# Pega o destino de [[Nota]], [[Nota|apelido]], [[Nota#seção]] e ![[imagem.png]]
LINK_RE = re.compile(r"\[\[([^\]|#\\]+)")
# Trechos de código mostram links de exemplo, que não precisam existir
CODIGO_RE = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)


def ler_cabecalho(texto: str) -> dict[str, str]:
    """Ler o frontmatter, o bloco entre as duas linhas "---" no topo da nota

    Args:
        texto: Conteúdo completo da nota.

    Returns:
        Chaves e valores do cabeçalho; vazio se a nota não tiver um.

    Example:
        >>> ler_cabecalho("---\\ntipo: documentacao\\n---\\n# Oi")
        {'tipo': 'documentacao'}
    """
    partes = texto.split("---\n", 2)
    # Sem as duas linhas "---", ou com texto antes da primeira, não há cabeçalho
    if len(partes) < 3 or partes[0].strip():
        return {}
    pares = (linha.split(":", 1) for linha in partes[1].splitlines() if ":" in linha)
    return {chave.strip(): valor.strip() for chave, valor in pares}


def extrair_links(texto: str) -> set[str]:
    """Listar os destinos dos links internos da nota, sem pasta e sem ".md"

    Args:
        texto: Conteúdo completo da nota.

    Returns:
        Nomes das notas ou anexos citados.

    Example:
        >>> extrair_links("veja [[Pasta/Nota|aqui]] e `[[exemplo]]`")
        {'Nota'}
    """
    destinos = LINK_RE.findall(CODIGO_RE.sub("", texto))
    return {d.strip().split("/")[-1].removesuffix(".md") for d in destinos}


def nomes_do_cofre(cofre: Path) -> set[str]:
    """Juntar os nomes de todos os arquivos que um link pode apontar

    Args:
        cofre: Pasta raiz do cofre.

    Returns:
        Nomes das notas (sem ".md") e dos anexos (com a extensão).
    """
    nomes: set[str] = set()
    for _, pastas, arquivos in os.walk(cofre):
        # Pastas ocultas (.git, .obsidian) são grandes e não têm notas
        pastas[:] = [p for p in pastas if not p.startswith(".")]
        nomes.update(a.removesuffix(".md") for a in arquivos)
    return nomes


def conferir(cofre: Path) -> tuple[int, list[str]]:
    """Conferir todas as notas do manual

    Args:
        cofre: Pasta raiz do cofre.

    Returns:
        Quantidade de notas lidas e a lista de problemas encontrados.
    """
    manual = cofre / "70 Documentação" / "Makima"
    textos = {n: n.read_text(encoding="utf-8") for n in sorted(manual.rglob("*.md"))}
    existentes = nomes_do_cofre(cofre)
    problemas: list[str] = []
    citadas: set[str] = set()

    for nota, texto in textos.items():
        nome = nota.relative_to(manual)
        cabecalho = ler_cabecalho(texto)
        links = extrair_links(texto)
        if nota.stem == INDICE:
            citadas = links

        faltando = [c for c in CHAVES if not cabecalho.get(c)]
        # Só as notas da pasta de agentes dizem a qual agente pertencem
        if cabecalho.get("secao") == "Agentes" and not cabecalho.get("agente"):
            faltando.append("agente")
        if faltando:
            problemas.append(f"{nome}: falta no cabeçalho: {', '.join(faltando)}")
        data = cabecalho.get("atualizado", "")
        if data and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", data):
            problemas.append(f"{nome}: 'atualizado' deve ser AAAA-MM-DD, está '{data}'")
        for destino in sorted(links - existentes):
            problemas.append(f"{nome}: link para nota que não existe: [[{destino}]]")

    # Nota fora do índice existe, mas ninguém a encontra
    for nota in textos:
        if nota.stem != INDICE and nota.stem not in citadas:
            problemas.append(f"{nota.relative_to(manual)}: não aparece no índice")
    return len(textos), problemas


def main() -> int:
    """Rodar a conferência e mostrar o resultado

    Returns:
        0 se estiver tudo certo; 1 se houver problema ou nenhuma nota.
    """
    cofre = Path(sys.argv[1] if len(sys.argv) > 1 else COFRE_PADRAO)
    total, problemas = conferir(cofre)
    # Zero notas quase sempre é caminho errado; dizer "ok" enganaria
    if total == 0:
        print(f"Nenhuma nota encontrada em {cofre}. Confira o caminho.")
        return 1
    for problema in problemas:
        print(f"- {problema}")
    print(f"{total} notas conferidas, {len(problemas)} problema(s).")
    return 1 if problemas else 0


if __name__ == "__main__":
    sys.exit(main())
