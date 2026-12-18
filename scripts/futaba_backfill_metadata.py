"""Preenche os metadados (IGDB) dos jogos da Futaba que ficaram sem ``igdb_id``.

Usage (dentro do container, dry-run por padrão; ``--apply`` grava):
    docker exec makima-web sh -c "cd /app && python -m scripts.futaba_backfill_metadata"
    docker exec makima-web sh -c "cd /app && python -m scripts.futaba_backfill_metadata --apply"

Só toca em dados de catálogo (capa, sinopse, estúdios…): nota, status, sessões e textos ficam como estão.
Jogos que não são jogos (launchers, demos) simplesmente não casam e aparecem na lista "sem match".
"""

from __future__ import annotations

import sys

from agents.db import run_select
from agents.futaba.metadata import enrich_game_metadata
from agents.futaba.tools import refresh_game_metadata


def main(apply: bool) -> None:
    """Percorre os jogos sem IGDB, busca o título limpo e (com ``--apply``) grava os metadados.

    Args:
        apply: ``True`` grava; ``False`` só mostra o que casaria.
    """
    games = run_select("SELECT id, title, steam_appid FROM games WHERE deleted = FALSE AND igdb_id IS NULL ORDER BY title")
    found, missing, clash = [], [], []
    for g in games:
        meta = enrich_game_metadata(title=g["title"], steam_appid=g.get("steam_appid"))
        igdb_id = meta.get("igdb_id")
        if not igdb_id:
            missing.append(g["title"])
            continue
        # Outro jogo do catálogo já tem esse IGDB (índice único): é duplicata, não dá para gravar.
        other = run_select("SELECT title FROM games WHERE igdb_id = %s AND id <> %s AND deleted = FALSE", (igdb_id, g["id"]))
        if other:
            clash.append((g["title"], other[0]["title"]))
            continue
        found.append((g["title"], meta.get("title")))
        if apply:
            refresh_game_metadata(g["id"], igdb_id=igdb_id)
    print(f"{'APLICADO' if apply else 'DRY-RUN'}: {len(found)} casaram, {len(clash)} duplicados, {len(missing)} sem match de {len(games)}")
    for a, b in found:
        print(f"  ok   {a}  ->  {b}")
    for a, b in clash:
        print(f"  dup  {a}  (já existe como '{b}')")
    for a in missing:
        print(f"  sem  {a}")


if __name__ == "__main__":
    main("--apply" in sys.argv)
