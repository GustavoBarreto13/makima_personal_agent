"""Desfazer de uma sessão registrada na Marin: devolve o anime exatamente ao estado de antes.

Registrar um episódio mexe em muita coisa de uma vez: progresso, situação, datas e até abre (ou conclui) uma rodada de
reassistida sozinho. Só apagar a sessão não basta: o anime completo ficava preso em "Reassistindo 0/12". Por isso este
módulo tira uma "foto" do anime antes e outra depois do registro. O app recebe as duas em `previous` e as manda de volta
se a pessoa tocar em Desfazer. É a mesma ideia de `agents/mai/undo.py`, só com o que uma sessão de anime muda.

Nada é desfeito se o progresso mudou de novo nesse meio-tempo: apagaria a mudança mais nova. Curtir, anotar ou dar nota
ao anime não conta como mudança, porque o Desfazer não toca nesses campos.

Usage:
    from agents.marin.undo import undo_log, with_undo
    feito = with_undo(anime_id, lambda: log_watch(anime_id, 1, 1))
    undo_log(anime_id, feito["log_id"], feito["previous"])
"""

import json
from typing import Any, Callable

from agents.db import get_conn, run_select

# Colunas que registrar uma sessão pode mudar. `score` fica de fora: a nota digitada no registro é da SESSÃO
# (watch_logs.rating) e sai junto com ela; a nota do anime nunca muda ao registrar.
_FIELDS = (
    "status", "episodes_watched", "is_rewatching", "current_cycle", "rewatch_count", "rewatch_dates",
    "date_started", "date_finished", "date_abandoned",
)
# As mesmas colunas escritas para o SQL. Os nomes vêm da lista acima, nunca do pedido do app.
_COLUMNS = ", ".join(_FIELDS)


def _photo(anime_id: str) -> dict[str, Any] | None:
    """Ler o estado atual do anime e o dia em que cada episódio foi marcado como visto."""
    # to_jsonb transforma datas e listas em texto simples, que viaja até o app e volta igual.
    rows = run_select(
        f"SELECT to_jsonb(t) AS row FROM (SELECT {_COLUMNS} FROM anime WHERE id = %(id)s AND deleted = FALSE) t",
        {"id": anime_id},
    )
    if not rows:
        return None
    seen = run_select(
        "SELECT number, watched_date::text AS day FROM episodes WHERE anime_id = %(id)s AND watched", {"id": anime_id})
    return {"fields": rows[0]["row"], "seen": {r["number"]: r["day"] for r in seen}}


def with_undo(anime_id: str, action: Callable[[], dict]) -> dict:
    """Registrar uma sessão e anotar como desfazê-la

    Args:
        anime_id: ID interno do anime que vai mudar.
        action: O registro (`log_watch` já com os argumentos).

    Returns:
        A resposta do registro com `previous` a mais, ou a resposta de erro como veio.
    """
    before = _photo(anime_id)
    result = action()
    # Sem foto de antes (ex.: chamaram pelo título em vez do ID) ou com erro, não há o que anotar.
    if before is None or result.get("status") != "ok":
        return result
    after = _photo(anime_id)
    if after is None:
        return result
    previous = {
        "before": before["fields"],
        "after": after["fields"],
        # Só os episódios que mudaram: [número, estava visto?, dia em que foi visto].
        "episodes": [
            [number, number in before["seen"], before["seen"].get(number)]
            for number, day in after["seen"].items() if before["seen"].get(number, "?") != day
        ],
    }
    return {**result, "previous": previous}


def undo_log(anime_id: str, log_id: str, previous: dict[str, Any]) -> dict:
    """Apagar a sessão recém-registrada e devolver o anime ao estado de antes

    Uma reassistida que já estava aberta antes do registro continua aberta, porque a foto de antes diz isso.

    Args:
        anime_id: ID interno do anime.
        log_id: Sessão que o registro criou.
        previous: O que `with_undo` devolveu.

    Returns:
        `{"status": "ok"}`, ou `error` com `conflict: True` se o anime mudou depois do registro.
    """
    # Só aceita colunas conhecidas: o que não está em _FIELDS é ignorado.
    before = {k: v for k, v in previous["before"].items() if k in _FIELDS}
    changed = {"status": "error", "conflict": True, "message": "O anime mudou depois disso. Nada foi desfeito."}

    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura o anime até o fim, para dois toques em Desfazer não se misturarem.
            cur.execute(f"SELECT {_COLUMNS} FROM anime WHERE id = %(id)s AND deleted = FALSE FOR UPDATE", {"id": anime_id})
            if not cur.fetchone():
                return {"status": "error", "message": "Esse anime não está mais no catálogo."}

            # Duas conferências: o anime está como o registro o deixou, e nenhuma sessão mais nova entrou.
            cur.execute(
                f"""
                SELECT (SELECT to_jsonb(t) FROM (SELECT {_COLUMNS} FROM anime WHERE id = %(id)s) t) = %(after)s::jsonb
                       AND NOT EXISTS (SELECT 1 FROM watch_logs n WHERE n.anime_id = w.anime_id AND n.created_at > w.created_at)
                FROM watch_logs w WHERE w.id = %(log)s AND w.anime_id = %(id)s
                """,
                {"id": anime_id, "log": log_id, "after": json.dumps(previous["after"])},
            )
            row = cur.fetchone()
            if not row or not row[0]:
                return changed

            cur.execute("DELETE FROM watch_logs WHERE id = %(log)s", {"log": log_id})

            # Devolve a marca de cada episódio (visto ou não, e em que dia).
            cur.execute(
                """
                UPDATE episodes e SET watched = (b->>1)::boolean, watched_date = (b->>2)::date
                FROM jsonb_array_elements(%(eps)s::jsonb) b
                WHERE e.anime_id = %(id)s AND e.number = (b->>0)::int
                """,
                {"id": anime_id, "eps": json.dumps(previous.get("episodes") or [])},
            )

            # jsonb_populate_record devolve cada valor ao tipo da coluna (data, lista, número). local_updated_at recebe
            # a hora de agora para o próximo sync saber que a mudança daqui é mais nova que a do MyAnimeList.
            sets = "".join(f"{k} = p.{k}, " for k in before)
            cur.execute(
                f"""
                UPDATE anime a SET {sets}updated_at = clock_timestamp(), local_updated_at = clock_timestamp()
                FROM jsonb_populate_record(NULL::anime, %(p)s::jsonb) p WHERE a.id = %(id)s
                """,
                {"id": anime_id, "p": json.dumps(before)},
            )

    # Import aqui dentro porque só é preciso depois de gravar: MyAnimeList, nota do Caderno e calendário.
    from agents.marin.tools import _push_note, _push_state, _touch_calendar
    _push_state(anime_id)
    _push_note(anime_id)
    _touch_calendar()
    return {"status": "ok", "id": anime_id, "message": "Registro desfeito."}
