"""Atualização diária das séries que estão sendo vistas (job `mai_metadata_sync` do scheduler).

Busca no TMDB datas, episódios e temporadas novas. Sem isso, só chegava novidade quando a pessoa tocava em
"Atualizar dados". Entram as séries em andamento e as que estão sendo reassistidas; as outras não têm pressa.

Usage:
    from agents.mai.refresh import refresh_watching
    refresh_watching()  # {"status": "ok", "checked": 4, "updated": 4, "errors": []}
"""

import logging

from agents.db import run_select
from agents.mai.tools import _sync_metadata

logger = logging.getLogger(__name__)


def refresh_watching() -> dict:
    """Atualizar os metadados de todas as séries em andamento ou sendo reassistidas

    Uma série com problema não impede as outras: o erro dela é anotado e a fila continua.

    Returns:
        dict com `status` ('ok', ou 'error' se alguma série falhou), `checked` (quantas foram tentadas), `updated`
        (quantas deram certo) e `errors` (lista de `{"series_id", "title", "message"}`).
    """
    # Série adicionada só pelo título não tem tmdb_id, então não há o que buscar.
    rows = run_select(
        """
        SELECT id, title FROM series
        WHERE deleted = FALSE AND tmdb_id IS NOT NULL AND (status = 'assistindo' OR is_rewatching)
        ORDER BY title
        """
    )
    errors = []
    for row in rows:
        try:
            result = _sync_metadata(row["id"], touch=False)
            problem = result.get("message") if result["status"] != "ok" else None
        except Exception as exc:  # noqa: BLE001 — falha inesperada de uma série não pode parar a fila
            logger.exception("Falha ao atualizar a série %s", row["id"])
            problem = str(exc)
        if problem:
            errors.append({"series_id": row["id"], "title": row["title"], "message": problem})
    return {"status": "error" if errors else "ok", "checked": len(rows), "updated": len(rows) - len(errors), "errors": errors}
