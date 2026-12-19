"""Cria/atualiza as tabelas da Maomao (spec 084). Idempotente: pode rodar quantas vezes quiser.

Usage (dentro do container):
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_maomao"

O seed opcional das marmitas da nutricionista entra junto com a Fatia 2 (receitas).
"""

from __future__ import annotations

import argparse
import sys

from agents.maomao.schema import ensure_schema


def main(argv: list[str] | None = None) -> int:
    """Aplicar o schema (e, com ``--seed``, a base da nutricionista) e dizer se deu certo.

    Args:
        argv: Argumentos da linha de comando (``None`` = ``sys.argv``).

    Returns:
        ``0`` se tudo foi aplicado; ``1`` se falhou (código de saída do processo).
    """
    parser = argparse.ArgumentParser(description="Aplica o schema da Maomao.")
    parser.add_argument("--seed", action="store_true", help="carrega a base modular da nutricionista (idempotente)")
    args = parser.parse_args(argv)

    # force=True: ignora o "já aplicado" do processo, caso o script seja importado em testes.
    ok = ensure_schema(force=True)
    print("Maomao: schema aplicado." if ok else "Maomao: falha ao aplicar o schema (veja os logs).")
    if not ok:
        return 1
    if args.seed:
        # Import aqui: só carrega as tools (e o banco) quando o seed foi realmente pedido.
        from agents.maomao.tools_recipes import seed_nutritionist_recipes  # noqa: PLC0415

        res = seed_nutritionist_recipes()
        print(f"Maomao seed: {res.get('inserted', 0)} novas, {res.get('skipped', 0)} já existiam."
              if res.get("status") == "ok" else f"Maomao seed: {res.get('message')}")
        return 0 if res.get("status") == "ok" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
