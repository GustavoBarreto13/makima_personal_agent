"""Desfazer da Mai: guarda o que uma gravação mudou e devolve tudo como estava (spec 106).

Marcar uma temporada ou começar a reassistir mexe na série, em vários episódios e às vezes no diário. Em vez de
escrever o inverso de cada ação, este módulo compara a série antes e depois e guarda só a diferença. O app recebe a
diferença (`previous`) e a manda de volta se a pessoa tocar em Desfazer.

Nada é desfeito se a série mudou de novo nesse meio-tempo (`updated_at` diferente): apagaria a mudança mais nova.

Usage:
    from agents.mai.undo import undo_change, with_undo
    feito = with_undo(series_id, lambda: rate_series(series_id, 4.5))
    undo_change(series_id, feito["previous"], feito["updated_at"])
"""

import json
from typing import Any, Callable, Optional

from agents.db import get_conn, run_select

# Colunas da série que alguma ação muda. Metadados do TMDB ficam de fora: não são escolha da pessoa.
_FIELDS = (
    "status", "rating", "rating_source", "notes", "date_started", "date_finished", "date_abandoned",
    "episodes_watched", "is_rewatching", "rewatch_count", "current_cycle", "rewatch_dates",
)


def _photo(series_id: str) -> Optional[dict]:
    """Ler o estado atual da série, dos episódios marcados e do diário."""
    rows = run_select(
        f"SELECT to_jsonb(t) AS row, updated_at::text AS updated_at FROM (SELECT {', '.join(_FIELDS)} FROM series WHERE id = %(id)s) t, "
        "LATERAL (SELECT updated_at FROM series WHERE id = %(id)s) u",
        {"id": series_id},
    )
    if not rows:
        return None
    seen = run_select(
        "SELECT season_number AS s, episode_number AS e, watched_date::text AS d FROM series_episodes "
        "WHERE series_id = %(id)s AND watched", {"id": series_id})
    again = run_select(
        "SELECT cycle AS c, season_number AS s, episode_number AS e, watched_date::text AS d FROM series_episode_watches "
        "WHERE series_id = %(id)s", {"id": series_id})
    logs = run_select("SELECT id, to_jsonb(l) AS row FROM series_watch_logs l WHERE series_id = %(id)s", {"id": series_id})
    return {
        "updated_at": rows[0]["updated_at"],
        "fields": rows[0]["row"],
        "seen": {(r["s"], r["e"]): r["d"] for r in seen},
        "again": {(r["c"], r["s"], r["e"]): r["d"] for r in again},
        "logs": {r["id"]: r["row"] for r in logs},
    }


def _changes(before: dict, after: dict) -> dict:
    """Separar o que mudou: `back` tem o valor antigo, `gone` o que não existia antes."""
    return {
        "back": [[*k, v] for k, v in before.items() if after.get(k, "?") != v],
        "gone": [list(k) for k in after if k not in before],
    }


def with_undo(series_id: str, action: Callable[[], dict]) -> dict:
    """Rodar uma gravação e anotar como desfazê-la

    Args:
        series_id: Série que vai mudar.
        action: A gravação (uma tool da Mai já com os argumentos).

    Returns:
        A resposta da gravação com `previous` e `updated_at`, ou a resposta de erro sem nada a mais.
    """
    before = _photo(series_id)
    result = action()
    if before is None or result.get("status") != "ok":
        return result
    after = _photo(series_id)
    if after is None:
        return result
    logs_before, logs_after = before["logs"], after["logs"]
    previous = {
        "fields": {k: v for k, v in before["fields"].items() if after["fields"][k] != v},
        "seen": _changes(before["seen"], after["seen"]),
        "again": _changes(before["again"], after["again"]),
        "logs": {
            "back": [row for key, row in logs_before.items() if logs_after.get(key) != row],
            "gone": [key for key in logs_after if key not in logs_before],
        },
    }
    return {**result, "previous": previous, "updated_at": after["updated_at"]}


def undo_change(series_id: str, previous: dict[str, Any], expected_updated_at: str) -> dict:
    """Devolver a série ao estado anterior a uma gravação

    Args:
        series_id: Série mudada.
        previous: O que `with_undo` devolveu.
        expected_updated_at: `updated_at` logo depois da gravação.

    Returns:
        `{"status": "ok"}`, ou `error` com `conflict: True` se a série mudou depois.
    """
    fields = {k: v for k, v in (previous.get("fields") or {}).items() if k in _FIELDS}
    seen, again, logs = (previous.get(k) or {} for k in ("seen", "again", "logs"))
    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura a série até o fim, para dois toques em Desfazer não se misturarem.
            cur.execute("SELECT updated_at::text AS at FROM series WHERE id = %s AND deleted = FALSE FOR UPDATE", (series_id,))
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Essa série não está mais no catálogo."}
            now = row["at"] if isinstance(row, dict) else row[0]
            if now != expected_updated_at:
                return {"status": "error", "conflict": True, "message": "A série mudou depois disso. Nada foi desfeito."}
            args = {"id": series_id}

            cur.execute(
                "UPDATE series_episodes e SET watched = FALSE, watched_date = NULL FROM jsonb_array_elements(%(g)s::jsonb) g "
                "WHERE e.series_id = %(id)s AND e.season_number = (g->>0)::int AND e.episode_number = (g->>1)::int",
                {**args, "g": json.dumps(seen.get("gone") or [])})
            cur.execute(
                "UPDATE series_episodes e SET watched = TRUE, watched_date = (b->>2)::date FROM jsonb_array_elements(%(b)s::jsonb) b "
                "WHERE e.series_id = %(id)s AND e.season_number = (b->>0)::int AND e.episode_number = (b->>1)::int",
                {**args, "b": json.dumps(seen.get("back") or [])})

            cur.execute(
                "DELETE FROM series_episode_watches w USING jsonb_array_elements(%(g)s::jsonb) g "
                "WHERE w.series_id = %(id)s AND w.cycle = (g->>0)::int AND w.season_number = (g->>1)::int AND w.episode_number = (g->>2)::int",
                {**args, "g": json.dumps(again.get("gone") or [])})
            cur.execute(
                "INSERT INTO series_episode_watches (series_id, cycle, season_number, episode_number, watched_date) "
                "SELECT %(id)s, (b->>0)::int, (b->>1)::int, (b->>2)::int, (b->>3)::date FROM jsonb_array_elements(%(b)s::jsonb) b "
                "ON CONFLICT (series_id, cycle, season_number, episode_number) DO UPDATE SET watched_date = EXCLUDED.watched_date",
                {**args, "b": json.dumps(again.get("back") or [])})

            back = [{**log, "series_id": series_id} for log in logs.get("back") or []]
            cur.execute("DELETE FROM series_watch_logs WHERE series_id = %(id)s AND id = ANY(%(ids)s) "
                        "RETURNING watched_date::text AS day, review",
                        {**args, "ids": [*(logs.get("gone") or []), *(log["id"] for log in back)]})
            # Dias cujo texto pode ter ficado na nota do Caderno.
            days = {day for day, review in (r.values() if isinstance(r, dict) else r for r in cur.fetchall()) if review}
            cur.execute("INSERT INTO series_watch_logs SELECT * FROM jsonb_populate_recordset(NULL::series_watch_logs, %s::jsonb)",
                        (json.dumps(back),))

            # Os nomes vêm de _FIELDS, nunca do pedido; jsonb_populate_record cuida dos tipos (data, lista, número).
            sets = "".join(f"{k} = p.{k}, " for k in fields)
            cur.execute(f"UPDATE series s SET {sets}updated_at = clock_timestamp() "
                        "FROM jsonb_populate_record(NULL::series, %(p)s::jsonb) p WHERE s.id = %(id)s",
                        {**args, "p": json.dumps(fields)})
    from agents.kurisu.notes import entities
    from agents.mai.tools import _push_note, _touch_calendar
    # O push só escreve, nunca apaga. Sem tirar esses dias da nota, o texto desfeito voltaria à série quando a nota fosse
    # salva. O push seguinte repõe o que ainda existe no mesmo dia.
    for day in days:
        entities.drop_session("mai", "series", series_id, day)
    _push_note(series_id)
    _touch_calendar()
    return {"status": "ok", "series_id": series_id}
