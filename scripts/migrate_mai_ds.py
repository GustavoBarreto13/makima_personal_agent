"""Preparar o banco da Mai para a spec 106: favoritas e o dia em que cada série foi largada.

O que faz:
  1. Cria a coluna `series.date_abandoned` e a tabela `series_favorites`. Rodar duas vezes não muda nada.
  2. Preenche `date_abandoned` das séries já largadas com o dia da última alteração, em São Paulo: é a melhor
     estimativa, porque esse dia nunca foi guardado.

Sem `--apply` é um ensaio: só conta, sem gravar. Aplicar ANTES de publicar o código novo, que já lê a coluna.

Usage:
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_mai_ds"           # ensaio
    docker exec makima-web sh -c "cd /app && python -m scripts.migrate_mai_ds --apply"   # grava
"""

import argparse

from agents.db import get_conn, run_select

_SCHEMA = """
ALTER TABLE series ADD COLUMN IF NOT EXISTS date_abandoned DATE;
CREATE TABLE IF NOT EXISTS series_favorites (
    series_id TEXT    PRIMARY KEY REFERENCES series(id) ON DELETE CASCADE,
    position  INTEGER NOT NULL
);
"""


def main(apply: bool = False) -> dict:
    """Rodar o ensaio ou a migração

    Args:
        apply: False só conta; True grava, tudo ou nada.

    Returns:
        `{"column_missing", "table_missing", "to_fill", "applied"}`.
    """
    state = run_select(
        """
        SELECT NOT EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_schema = current_schema() AND table_name = 'series' AND column_name = 'date_abandoned') AS column_missing,
               to_regclass('series_favorites') IS NULL AS table_missing
        """)[0]
    # A coluna pode ainda não existir no ensaio; aí toda série largada está por preencher.
    empty = "" if state["column_missing"] else " AND date_abandoned IS NULL"
    to_fill = run_select(f"SELECT COUNT(*)::int AS n FROM series WHERE status = 'abandonada'{empty}")[0]["n"]
    if apply:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(_SCHEMA)
                cur.execute("UPDATE series SET date_abandoned = (updated_at AT TIME ZONE 'America/Sao_Paulo')::date "
                            "WHERE status = 'abandonada' AND date_abandoned IS NULL")
    result = {**state, "to_fill": to_fill, "applied": apply}
    print(("Gravado: " if apply else "Ensaio, nada foi gravado: ") + str(result))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="gravar (sem isto, só ensaia)")
    main(parser.parse_args().apply)
