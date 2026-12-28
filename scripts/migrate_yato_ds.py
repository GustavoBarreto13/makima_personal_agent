"""Preparar o banco do Yato para a spec 107: lixeira e lugares sem dia.

O que faz (rodar duas vezes não muda nada, e nenhuma linha é alterada):
  1. Cria `deleted_at` em `trip_items` e `trip_checklist_items`.
  2. Deixa `trip_items.day_date` e `trip_items.period` aceitarem vazio.

Sem `--apply` é um ensaio: só mostra o que falta. Aplicar ANTES de publicar o código novo, que já lê as colunas.

Usage:
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_yato_ds"           # ensaio
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_yato_ds --apply"   # grava
"""

import argparse

from agents.db import get_conn, run_select

_SCHEMA = """
ALTER TABLE trip_items ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
ALTER TABLE trip_items ALTER COLUMN day_date DROP NOT NULL;
ALTER TABLE trip_items ALTER COLUMN period DROP NOT NULL;
ALTER TABLE trip_checklist_items ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
"""


def main(apply: bool = False) -> dict:
    """Rodar o ensaio ou a migração

    Args:
        apply: False só confere; True grava, tudo ou nada.

    Returns:
        `{"trash_missing", "still_required", "applied"}`: tabelas sem lixeira e colunas ainda obrigatórias, como
        estavam antes de rodar.
    """
    columns = run_select(
        "SELECT table_name, column_name, is_nullable FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name IN ('trip_items', 'trip_checklist_items')")
    with_trash = {c["table_name"] for c in columns if c["column_name"] == "deleted_at"}
    result = {
        "trash_missing": sorted({"trip_items", "trip_checklist_items"} - with_trash),
        "still_required": sorted(c["column_name"] for c in columns
                                 if c["table_name"] == "trip_items" and c["column_name"] in ("day_date", "period") and c["is_nullable"] == "NO"),
        "applied": apply,
    }
    if apply:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(_SCHEMA)
    print(("Gravado. Antes estava assim: " if apply else "Ensaio, nada foi gravado: ") + str(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="gravar (sem isto, só ensaia)")
    main(parser.parse_args().apply)
