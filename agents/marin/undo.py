"""Desfazer da Marin: devolve o anime (ou a lista) exatamente ao estado de antes de uma gravação.

Registrar um episódio mexe em muita coisa de uma vez: progresso, situação, datas e até abre (ou conclui) uma rodada de
reassistida sozinho. Trocar a situação, dar nota, etiquetar, reassistir e apagar uma sessão também mudam mais do que
parece (apagar uma sessão recalcula o progresso inteiro, por exemplo). Por isso este módulo tira uma "foto" do anime
antes e outra depois da gravação. O app recebe as duas em `previous` e as manda de volta se a pessoa tocar em Desfazer.

Nada é desfeito se o que a foto mostra mudou de novo nesse meio-tempo: apagaria a mudança mais nova. Cada foto só guarda
as colunas que a ação muda, então dar nota não impede de desfazer um episódio, e vice-versa.

Usage:
    from agents.marin.undo import undo_change, with_undo
    feito = with_undo(anime_id, lambda: log_watch(anime_id, 1, 1))
    undo_change(anime_id, feito["previous"], feito["log_id"])
    nota = with_undo(anime_id, lambda: rate_anime(anime_id, 8), ("score",))
    undo_change(anime_id, nota["previous"])
"""

import json
from typing import Any, Callable

from agents.db import get_conn, run_select

# Colunas que registrar ou apagar uma sessão, trocar a situação e reassistir podem mudar. `score` fica de fora: a nota
# digitada no registro é da SESSÃO (watch_logs.rating) e sai junto com ela; a nota do anime nunca muda ao registrar.
_FIELDS = (
    "status", "episodes_watched", "is_rewatching", "current_cycle", "rewatch_count", "rewatch_dates",
    "date_started", "date_finished", "date_abandoned",
)
# Tudo o que o Desfazer aceita devolver. Os nomes que vão para o SQL saem daqui, nunca do pedido do app.
_ALLOWED = (*_FIELDS, "score", "tags")
# A sessão mais nova do anime (o id desempata sessões do mesmo instante).
_LAST_LOG_SQL = "SELECT id FROM watch_logs WHERE anime_id = %(id)s ORDER BY created_at DESC, id DESC LIMIT 1"


def _photo(anime_id: str, fields: tuple[str, ...] = _FIELDS) -> dict[str, Any] | None:
    """Ler as colunas pedidas do anime, o dia em que cada episódio foi visto e a sessão mais nova."""
    # to_jsonb transforma datas e listas em texto simples, que viaja até o app e volta igual.
    rows = run_select(
        f"SELECT to_jsonb(t) AS row FROM (SELECT {', '.join(fields)} FROM anime WHERE id = %(id)s AND deleted = FALSE) t",
        {"id": anime_id},
    )
    if not rows:
        return None
    seen = run_select(
        "SELECT number, watched_date::text AS day FROM episodes WHERE anime_id = %(id)s AND watched", {"id": anime_id})
    last = run_select(_LAST_LOG_SQL, {"id": anime_id})
    return {
        "fields": rows[0]["row"],
        "seen": {r["number"]: r["day"] for r in seen},
        "last_log": last[0]["id"] if last else None,
    }


def with_undo(
    anime_id: str, action: Callable[[], dict], fields: tuple[str, ...] = _FIELDS, removes: str | None = None,
) -> dict:
    """Rodar uma gravação e anotar como desfazê-la

    Args:
        anime_id: ID interno do anime que vai mudar.
        action: A gravação (uma tool da Marin já com os argumentos).
        fields: Colunas que a gravação muda. O padrão é o progresso; a nota usa `("score",)` e as etiquetas, `("tags",)`.
        removes: ID da sessão que a gravação apaga, para a linha inteira ser guardada.

    Returns:
        A resposta da gravação com `previous` a mais, ou a resposta de erro como veio.
    """
    before = _photo(anime_id, fields)
    removed = run_select("SELECT to_jsonb(w) AS row FROM watch_logs w WHERE id = %(id)s", {"id": removes}) if removes else []
    result = action()
    # Sem foto de antes (ex.: chamaram pelo título em vez do ID) ou com erro, não há o que anotar. A comparação é com
    # "error" porque update_anime_status devolve a situação nova em `status` ("pausado"), e não "ok".
    if before is None or result.get("status") == "error":
        return result
    after = _photo(anime_id, fields)
    if after is None:
        return result
    was, now = before["seen"], after["seen"]
    previous = {
        "before": before["fields"],
        "after": after["fields"],
        # Só os episódios que mudaram: [número, estava visto?, dia em que foi visto].
        "episodes": [[n, n in was, was.get(n)] for n in sorted({*was, *now}) if was.get(n, "?") != now.get(n, "?")],
        "last_log": after["last_log"],
        "removed": removed[0]["row"] if removed else None,
    }
    return {**result, "previous": previous}


def undo_change(anime_id: str, previous: dict[str, Any], log_id: str | None = None) -> dict:
    """Devolver o anime ao estado anterior a uma gravação

    Uma reassistida que já estava aberta antes continua aberta, porque a foto de antes diz isso.

    Args:
        anime_id: ID interno do anime.
        previous: O que `with_undo` devolveu.
        log_id: Sessão que a gravação criou e que deve sair. None se ela não criou sessão.

    Returns:
        `{"status": "ok"}`, ou `error` com `conflict: True` se o anime mudou depois da gravação.
    """
    before, after = previous["before"], previous["after"]
    # Só aceita colunas conhecidas: o que não está em _ALLOWED é ignorado.
    cols = [c for c in _ALLOWED if c in before and c in after]
    if not cols:
        return {"status": "error", "message": "Não há o que desfazer neste pedido."}
    progress = "status" in cols  # mexeu no progresso (e talvez em sessões), não só na nota ou nas etiquetas

    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura o anime até o fim, para dois toques em Desfazer não se misturarem.
            cur.execute(
                f"SELECT to_jsonb(t) FROM (SELECT {', '.join(cols)} FROM anime WHERE id = %(id)s AND deleted = FALSE FOR UPDATE) t",
                {"id": anime_id},
            )
            row = cur.fetchone()
            if not row:
                return {"status": "error", "message": "Esse anime não está mais no catálogo."}

            # Duas conferências: o anime está como a gravação o deixou, e nenhuma sessão mais nova entrou.
            changed = row[0] != {c: after[c] for c in cols}
            if progress and not changed:
                cur.execute(_LAST_LOG_SQL, {"id": anime_id})
                last = cur.fetchone()
                changed = (last[0] if last else None) != (log_id or previous.get("last_log"))
            if changed:
                return {"status": "error", "conflict": True, "message": "O anime mudou depois disso. Nada foi desfeito."}

            # Tira a sessão que a gravação criou, ou devolve a que ela apagou (a mesma linha, com a data de criação).
            gone = None
            if log_id:
                cur.execute("DELETE FROM watch_logs WHERE id = %(log)s AND anime_id = %(id)s RETURNING watched_date::text, notes",
                            {"log": log_id, "id": anime_id})
                gone = cur.fetchone()
            if previous.get("removed"):
                cur.execute(
                    "INSERT INTO watch_logs SELECT * FROM jsonb_populate_record(NULL::watch_logs, %(r)s::jsonb) "
                    "ON CONFLICT (id) DO NOTHING",
                    {"r": json.dumps({**previous["removed"], "anime_id": anime_id})},
                )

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
            # a hora de agora para o próximo sync saber que a mudança daqui é mais nova que a do MyAnimeList. Etiqueta
            # só existe aqui, então não mexe nessa hora.
            sets = "".join(f"{c} = p.{c}, " for c in cols)
            if cols != ["tags"]:
                sets += "local_updated_at = clock_timestamp(), "
            cur.execute(
                f"""
                UPDATE anime a SET {sets}updated_at = clock_timestamp()
                FROM jsonb_populate_record(NULL::anime, %(p)s::jsonb) p WHERE a.id = %(id)s
                RETURNING a.mal_id
                """,
                {"id": anime_id, "p": json.dumps({c: before[c] for c in cols})},
            )
            mal_id = cur.fetchone()[0]

    # Import aqui dentro porque só é preciso depois de gravar: MyAnimeList, nota do Caderno e calendário.
    from agents.marin.tools import _push_best_effort, _push_note, _push_state, _touch_calendar
    if "score" in cols:
        # Para o MyAnimeList, 0 quer dizer "sem nota".
        _push_best_effort(mal_id, score=before["score"] or 0.0)
    if gone and gone[1]:
        # O push só escreve, nunca apaga. Sem tirar este dia da nota, o texto desfeito voltaria ao anime quando a nota
        # fosse salva. O push seguinte repõe o texto de outra sessão do mesmo dia, se houver.
        from agents.kurisu.notes import entities
        entities.drop_session("marin", "anime", anime_id, gone[0])
    if progress:
        _push_state(anime_id)
        _push_note(anime_id)
        _touch_calendar()
    return {"status": "ok", "id": anime_id, "message": "Mudança desfeita."}


def list_photo(list_id: str) -> dict[str, Any] | None:
    """Guardar uma lista inteira antes de excluí-la

    Args:
        list_id: ID da lista.

    Returns:
        `list` (a linha da lista) e `items` (os vínculos com a posição, inclusive de animes removidos), ou None.
    """
    rows = run_select(
        """
        SELECT to_jsonb(l) AS list,
               COALESCE((SELECT jsonb_agg(to_jsonb(i)) FROM anime_list_items i WHERE i.list_id = l.id), '[]'::jsonb) AS items
        FROM anime_lists l WHERE l.id = %(id)s
        """,
        {"id": list_id},
    )
    return rows[0] if rows else None


def restore_list(previous: dict[str, Any]) -> dict:
    """Devolver uma lista excluída com o mesmo ID, a cor, a data de criação e a posição de cada anime

    Args:
        previous: O que `list_photo` devolveu antes da exclusão.

    Returns:
        `{"status": "ok"}`, ou `error` com `conflict: True` se a lista já está de volta.
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO anime_lists SELECT * FROM jsonb_populate_record(NULL::anime_lists, %(l)s::jsonb) "
                "ON CONFLICT (id) DO NOTHING",
                {"l": json.dumps(previous["list"])},
            )
            if cur.rowcount == 0:
                return {"status": "error", "conflict": True, "message": "Essa lista já está de volta."}
            cur.execute(
                "INSERT INTO anime_list_items SELECT * FROM jsonb_populate_recordset(NULL::anime_list_items, %(i)s::jsonb)",
                {"i": json.dumps(previous["items"])},
            )
    return {"status": "ok", "id": previous["list"]["id"], "message": "Lista restaurada."}
