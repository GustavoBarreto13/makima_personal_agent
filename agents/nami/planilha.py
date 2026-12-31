"""Virar texto as linhas de um Excel (.xlsx) que veio de fora (spec 092, FR-048).

O arquivo é aberto num processo separado, com limite de memória e tempo, como os PDFs (`pdf_texto.py`). Só os valores das
células são lidos: fórmula, macro, imagem e link são ignorados.

Usage:
    folhas = ler_planilha(conteudo)   # [[["Data", "Valor"], ["2026-12-20", "10.00"]]]: folhas, linhas e células
"""

from __future__ import annotations

import json
import sys

from agents.nami.pdf_texto import limitar_processo, rodar_separado

MAX_COLUNAS = 40            # uma fatura tem menos de dez; o resto seria lixo


def ler_planilha(conteudo: bytes, max_linhas: int) -> list[list[list[str]]] | None:
    """Ler as células preenchidas de todas as folhas

    Args:
        conteudo: Bytes do `.xlsx`.
        max_linhas: Quantas linhas preenchidas interessam. Lê até uma a mais, para quem chama perceber que passou.

    Returns:
        Uma lista por folha, com as linhas em texto: data como "2026-12-20" e número como "1234.56". None se não abriu.
    """
    saida = rodar_separado("agents.nami.planilha", conteudo, str(max_linhas))
    return json.loads(saida) if saida is not None else None


def _texto(celula: object) -> str:
    """Escrever uma célula de um jeito só, sem depender de como o Excel a mostra

    Example:
        >>> from datetime import datetime
        >>> _texto(datetime(2026, 12, 20)), _texto(1234.5), _texto(None), _texto(" Padaria ")
        ('2026-12-20', '1234.50', '', 'Padaria')
    """
    from datetime import date

    if celula is None or isinstance(celula, bool):
        return ""
    if isinstance(celula, date):            # `datetime` também é um `date`
        return celula.isoformat()[:10]
    if isinstance(celula, float):           # 12.3 pode vir como 12.299999; centavo é o que importa
        return f"{celula:.2f}"
    return str(celula).strip()


def _ler() -> int:
    """Rodar no processo separado: Excel pela entrada, JSON pela saída"""
    import io

    limitar_processo()
    from openpyxl import load_workbook

    max_linhas, total, folhas = int(sys.argv[1]), 0, []
    # `read_only` lê aos poucos e `data_only` pega o resultado das fórmulas, sem calcular nada.
    livro = load_workbook(io.BytesIO(sys.stdin.buffer.read()), read_only=True, data_only=True)
    for folha in livro.worksheets:
        folha.reset_dimensions()            # alguns bancos gravam o tamanho errado, e aí só viria a primeira célula
        linhas: list[list[str]] = []
        for bruta in folha.iter_rows(values_only=True, max_col=MAX_COLUNAS):
            linha = [_texto(c) for c in bruta]
            if any(linha):
                linhas.append(linha)
                total += 1
            if total > max_linhas:
                break
        folhas.append(linhas)
        if total > max_linhas:
            break
    sys.stdout.write(json.dumps(folhas))
    return 0


if __name__ == "__main__":
    sys.exit(_ler())
