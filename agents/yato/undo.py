"""Desfazer do Yato: guarda o que uma gravação mudou na viagem e devolve tudo como estava (spec 107).

Encurtar uma viagem pode mexer nas datas e em vários lugares do roteiro; refazer a checklist cria vários itens. Em vez
de escrever o inverso de cada ação, este módulo compara a viagem antes e depois e guarda só a diferença (`previous`).
O app manda a diferença de volta se a pessoa tocar em Desfazer.

Cada `previous` leva um carimbo (`mark`) do estado das linhas mexidas. Se alguma mudou de novo depois, nada é desfeito:
apagaria a mudança mais nova. Outras partes da viagem podem mudar à vontade, sem travar o Desfazer.

Gastos ficam de fora: eles vivem também na Nami e têm o próprio caminho (`restore_trip_expense`).

Usage:
    from agents.yato.undo import undo_change, with_undo
    feito = with_undo(trip_id, lambda: delete_itinerary_item(item_id))
    undo_change(trip_id, feito["previous"])
"""

import hashlib
import json
from typing import Any, Callable, Optional

from agents.db import get_conn

# Partes da viagem que uma ação pode mudar. Os nomes são fixos: nunca vêm do pedido.
_TABLES = {
    "items": "trip_items",
    "checklist": "trip_checklist_items",
    "snapshots": "trip_mobility_snapshots",
}
# Colunas da viagem que voltam atrás.
_TRIP_FIELDS = ("title", "start_date", "end_date", "profile", "status", "notes", "deleted")


def _photo(cur, trip_id: str) -> Optional[dict]:
    """Ler a viagem, o roteiro, a checklist e o orçamento planejado."""
    cur.execute(f"SELECT to_jsonb(t) FROM (SELECT {', '.join(_TRIP_FIELDS)} FROM trips WHERE id = %s) t", (trip_id,))
    row = cur.fetchone()
    if not row:
        return None
    photo: dict[str, dict] = {"trip": row[0]}
    for part, table in _TABLES.items():
        cur.execute(f"SELECT id, to_jsonb(x) FROM {table} x WHERE trip_id = %s", (trip_id,))
        photo[part] = {r[0]: r[1] for r in cur.fetchall()}
    # Do orçamento, só o planejado: o gasto real pertence à Nami.
    cur.execute("SELECT category, estimated::float FROM trip_budget_items WHERE trip_id = %s", (trip_id,))
    photo["budget"] = {r[0]: r[1] for r in cur.fetchall()}
    return photo


def _mark(photo: dict, touched: dict[str, list]) -> str:
    """Resumir em um carimbo o estado das linhas mexidas."""
    state = {part: {key: photo[part].get(key) for key in keys} for part, keys in touched.items()}
    return hashlib.sha256(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()


def with_undo(trip_id: str, action: Callable[[], dict]) -> dict:
    """Rodar uma gravação e anotar como desfazê-la

    Args:
        trip_id: Viagem que vai mudar.
        action: A gravação (uma tool do Yato já com os argumentos).

    Returns:
        A resposta da gravação com `previous`, ou a resposta de erro (ou de decisão pendente) sem nada a mais.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            before = _photo(cur, trip_id)
    result = action()
    if before is None or result.get("status") != "ok":
        return result
    with get_conn() as conn:
        with conn.cursor() as cur:
            after = _photo(cur, trip_id)
    if after is None:
        return result
    # Em cada parte: linhas que mudaram (com o valor antigo; None = não existia).
    changed = {
        part: {key: before[part].get(key) for key in {**before[part], **after[part]} if before[part].get(key) != after[part].get(key)}
        for part in before
    }
    changed = {part: rows for part, rows in changed.items() if rows}
    touched = {part: sorted(rows) for part, rows in changed.items()}
    return {**result, "previous": {"changed": changed, "mark": _mark(after, touched)}}


def undo_change(trip_id: str, previous: dict[str, Any]) -> dict:
    """Devolver a viagem ao estado anterior a uma gravação

    Args:
        trip_id: Viagem mudada.
        previous: O que `with_undo` devolveu.

    Returns:
        `{"status": "ok"}`, ou `error` com `conflict: True` se o que seria desfeito mudou depois.
    """
    changed = {p: rows for p, rows in (previous.get("changed") or {}).items() if p in ("trip", "budget", *_TABLES) and isinstance(rows, dict)}
    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura a viagem até o fim, para dois toques em Desfazer não se misturarem.
            cur.execute("SELECT 1 FROM trips WHERE id = %s FOR UPDATE", (trip_id,))
            if not cur.fetchone():
                return {"status": "error", "message": "Essa viagem não existe mais."}
            now = _photo(cur, trip_id)
            if _mark(now, {part: sorted(rows) for part, rows in changed.items()}) != previous.get("mark"):
                return {"status": "error", "conflict": True, "message": "Isso mudou depois. Nada foi desfeito."}

            for part, table in _TABLES.items():
                rows = changed.get(part) or {}
                if not rows:
                    continue
                # Sai a versão nova de cada linha mexida e entra a antiga, com o mesmo id, lugar e ordem.
                cur.execute(f"DELETE FROM {table} WHERE trip_id = %s AND id = ANY(%s)", (trip_id, list(rows)))
                back = [{**row, "id": key, "trip_id": trip_id} for key, row in rows.items() if row]
                cur.execute(f"INSERT INTO {table} SELECT * FROM jsonb_populate_recordset(NULL::{table}, %s::jsonb)", (json.dumps(back),))

            for category, estimated in (changed.get("budget") or {}).items():
                # A linha pode já guardar gastos; então volta só o planejado, e ela nunca é apagada.
                cur.execute("UPDATE trip_budget_items SET estimated = %s, updated_at = NOW() WHERE trip_id = %s AND category = %s",
                            (estimated or 0, trip_id, category))

            fields = {k: v for k, v in (changed.get("trip") or {}).items() if k in _TRIP_FIELDS}
            sets = "".join(f"{k} = p.{k}, " for k in fields)
            cur.execute(f"UPDATE trips t SET {sets}updated_at = clock_timestamp() "
                        "FROM jsonb_populate_record(NULL::trips, %s::jsonb) p WHERE t.id = %s", (json.dumps(fields), trip_id))
    return {"status": "ok", "trip_id": trip_id}
