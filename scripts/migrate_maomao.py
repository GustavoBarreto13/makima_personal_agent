"""Cria/atualiza as tabelas da Maomao (spec 084). Idempotente: pode rodar quantas vezes quiser.

Usage (dentro do container):
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_maomao"

O seed opcional das marmitas da nutricionista entra junto com a Fatia 2 (receitas).
"""

from __future__ import annotations

import sys

from agents.maomao.schema import ensure_schema


def main() -> int:
    """Aplicar o schema e dizer, em uma linha, se deu certo.

    Returns:
        ``0`` se o schema foi aplicado; ``1`` se falhou (código de saída do processo).
    """
    # force=True: ignora o "já aplicado" do processo, caso o script seja importado em testes.
    ok = ensure_schema(force=True)
    print("Maomao: schema aplicado." if ok else "Maomao: falha ao aplicar o schema (veja os logs).")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
