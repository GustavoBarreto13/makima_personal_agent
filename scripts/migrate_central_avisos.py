"""Migração da Central de Avisos (spec 078): 3 tabelas novas + colunas da sub-tag Newsletter em `lucy_emails`.

Tudo idempotente (`CREATE TABLE/ADD COLUMN IF NOT EXISTS`). **Dry-run por padrão**: só mostra o que falta;
`--apply` grava. As mesmas definições também são criadas sob demanda pelo código (`notifications.schema.ensure_schema`
e `agents.lucy.tools._ensure_tables`) e por `scripts/setup_schemas.py`; este script existe para conferir antes.

Usage (dentro do container makima-web):
    python -m scripts.migrate_central_avisos            # dry-run
    python -m scripts.migrate_central_avisos --apply
"""

from __future__ import annotations

import argparse
import sys

from agents.db import get_conn, run_select

_TABLES = ("notifications", "notification_prefs", "newsletter_senders")
_LUCY_COLUMNS = ("subcategory", "list_id", "list_unsubscribe")


def _missing() -> tuple[list[str], list[str]]:
    """Tabelas e colunas da Lucy que ainda não existem."""
    tabelas = {r["table_name"] for r in run_select(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_name = ANY(%(t)s)",
        {"t": list(_TABLES) + ["lucy_emails"]},
    )}
    colunas = {r["column_name"] for r in run_select(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'lucy_emails'"
    )} if "lucy_emails" in tabelas else set(_LUCY_COLUMNS)
    return [t for t in _TABLES if t not in tabelas], [c for c in _LUCY_COLUMNS if c not in colunas]


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada: lê os argumentos da linha de comando, executa o script e devolve o código de saída."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="cria o que falta (sem isto, só mostra)")
    args = parser.parse_args(argv)

    tabelas, colunas = _missing()
    print(f"Tabelas a criar: {tabelas or 'nenhuma'}")
    print(f"Colunas a criar em lucy_emails: {colunas or 'nenhuma'}")
    if not (tabelas or colunas):
        print("Nada a fazer.")
        return 0
    if not args.apply:
        print("\nDRY-RUN — nada foi gravado. Rode com --apply para aplicar.")
        return 0

    from notifications.schema import ensure_schema

    ensure_schema()
    with get_conn() as conn, conn.cursor() as cur:
        for col in _LUCY_COLUMNS:
            cur.execute(f"ALTER TABLE lucy_emails ADD COLUMN IF NOT EXISTS {col} TEXT")
    tabelas, colunas = _missing()
    print(f"\nAplicado. Pendências agora: tabelas={tabelas or 'nenhuma'}, colunas={colunas or 'nenhuma'}")
    return 1 if (tabelas or colunas) else 0


if __name__ == "__main__":
    sys.exit(main())
