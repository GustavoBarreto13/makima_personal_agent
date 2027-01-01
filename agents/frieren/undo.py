"""Desfazer da Frieren: devolve o livro exatamente ao estado de antes de uma gravação.

Registrar leitura, terminar, trocar a situação ou editar mexe em vários campos do livro ao mesmo tempo (situação,
datas, nota, releitura, título…) e pode criar ou corrigir uma sessão. Em vez de adivinhar o inverso de cada ação,
este módulo tira uma "foto" do livro antes e outra depois. O app recebe as duas no campo ``undo`` da resposta e as
manda de volta se a pessoa tocar em Desfazer. Nada fica guardado no servidor.

Nada é desfeito se o livro mudou de novo nesse meio-tempo: desfazer apagaria a mudança mais nova.

Usage:
    from agents.frieren.undo import undo_changes, with_undo
    feito = with_undo(book_id, lambda: {"status": "ok", "message": finish_book_by_id(book_id)})
    undo_changes(book_id, [feito["undo"]])
"""

import json
from typing import Any, Callable

from agents.db import get_conn, run_select

# Estado da leitura: um muda junto com o outro, então estes campos vão em toda foto.
_FIELDS = (
    "status", "date_started", "date_finished", "date_abandoned", "rating",
    "is_rereading", "current_cycle", "reread_count", "reread_dates",
)
# Dados do livro ("Editar livro", link da loja). Só entram na foto os que a gravação mudou: assim, corrigir o título
# depois de registrar uma leitura não impede desfazer a leitura.
_DATA_FIELDS = (
    "title", "author", "cover_url", "total_pages", "genre", "published_year", "isbn", "language", "description",
    "notes", "store_url", "price", "format", "progress_unit", "first_unit",
)
_ALL_FIELDS = _FIELDS + _DATA_FIELDS
# Campos de uma sessão que a edição dela pode mudar (o id só diz qual sessão é).
_LOG_FIELDS = ("id", "date", "page_end", "pages_read", "session_notes")

# Lê os campos acima já em formato JSON (datas viram texto), para a foto ir e voltar do app sem conversão.
_BOOK_SQL = f"SELECT to_jsonb(t) AS fields FROM (SELECT {', '.join(_ALL_FIELDS)} FROM books WHERE id = %(id)s AND deleted = FALSE) t"
# Sessões do livro, da mais antiga para a mais nova (o id desempata sessões do mesmo instante).
_LOGS_SQL = f"""
    SELECT COALESCE(jsonb_agg(to_jsonb(t) - 'created_at' ORDER BY created_at, id), '[]') AS logs
      FROM (SELECT created_at, {', '.join(_LOG_FIELDS)} FROM reading_logs WHERE book_id = %(id)s) t
"""


def _photo(book_id: str) -> dict | None:
    """Tirar a foto do livro: os campos de `_ALL_FIELDS` e as sessões. None se o livro não existe."""
    rows = run_select(_BOOK_SQL, {"id": book_id})
    if not rows:
        return None
    return {"fields": rows[0]["fields"], "logs": run_select(_LOGS_SQL, {"id": book_id})[0]["logs"]}


def with_undo(book_id: str, action: Callable[[], dict]) -> dict:
    """Rodar uma gravação e anotar na resposta como desfazê-la

    Args:
        book_id: Livro que vai mudar.
        action: A gravação. Pode levantar exceção (ex.: HTTP 400); nesse caso nada é anotado.

    Returns:
        A resposta da gravação com ``undo``: ``before`` e ``after`` (estado da leitura e os dados do livro que
        mudaram), ``created`` (ids das sessões criadas), ``edited`` (sessões corrigidas, antes e depois) e
        ``last_log`` (id da sessão mais nova depois da gravação). Sem ``undo`` se não há livro.
    """
    before = _photo(book_id)
    result = action()
    after = _photo(book_id) if before else None
    if before is None or after is None:
        return result
    old, new = before["fields"], after["fields"]
    keys = [k for k in _ALL_FIELDS if k in _FIELDS or old[k] != new[k]]
    old_logs = {log["id"]: log for log in before["logs"]}
    return {**result, "undo": {
        "before": {k: old[k] for k in keys},
        "after": {k: new[k] for k in keys},
        "created": [log["id"] for log in after["logs"] if log["id"] not in old_logs],
        # Sessão que já existia e ficou diferente.
        "edited": [{"before": old_logs[log["id"]], "after": log} for log in after["logs"] if old_logs.get(log["id"], log) != log],
        "last_log": after["logs"][-1]["id"] if after["logs"] else None,
    }}


def _is_complete(step: dict[str, Any]) -> bool:
    """Conferir se o passo traz todos os campos que precisa, e só campos conhecidos

    Um campo faltando seria gravado como vazio, e um nome estranho não pode chegar ao banco.
    """
    keys = set(step["before"])
    return (
        keys == set(step["after"])
        and set(_FIELDS) <= keys <= set(_ALL_FIELDS)
        and all(
            set(e["before"]) == set(e["after"]) == set(_LOG_FIELDS) and e["before"]["id"] == e["after"]["id"]
            for e in step["edited"]
        )
    )


def undo_changes(book_id: str, steps: list[dict[str, Any]]) -> dict:
    """Devolver o livro ao estado anterior a uma ou mais gravações seguidas

    "Terminei" pelo formulário grava a sessão e depois a conclusão: são dois passos, desfeitos juntos.

    Args:
        book_id: Livro mudado.
        steps: Os ``undo`` que `with_undo` devolveu, na ordem em que as gravações aconteceram.

    Returns:
        ``{"status": "ok"}``, ou ``error`` com ``conflict: True`` se o livro mudou depois.
    """
    if not steps or not all(_is_complete(s) for s in steps):
        return {"status": "error", "message": "Não há o que desfazer neste pedido."}
    with get_conn() as conn:
        with conn.cursor() as cur:
            # FOR UPDATE segura o livro até o fim, para dois toques em Desfazer não se misturarem.
            cur.execute("SELECT 1 FROM books WHERE id = %(id)s AND deleted = FALSE FOR UPDATE", {"id": book_id})
            if not cur.fetchone():
                return {"status": "error", "message": "Livro não encontrado."}
            cur.execute(_BOOK_SQL, {"id": book_id})
            fields = cur.fetchone()[0]
            cur.execute(_LOGS_SQL, {"id": book_id})
            logs = {log["id"]: log for log in cur.fetchone()[0]}
            remove: list[str] = []
            # Do último passo para o primeiro. O livro precisa estar como aquele passo o deixou.
            # Até aqui nada foi gravado, então sair no meio por conflito não deixa nada pela metade.
            for step in reversed(steps):
                changed = (
                    any(fields[k] != value for k, value in step["after"].items())
                    or (list(logs)[-1] if logs else None) != step["last_log"]
                    or any(logs.get(e["after"]["id"]) != e["after"] for e in step["edited"])
                )
                if changed:
                    return {"status": "error", "conflict": True, "message": "O livro mudou depois disso. Nada foi desfeito."}
                fields |= step["before"]
                logs |= {e["before"]["id"]: e["before"] for e in step["edited"]}
                remove += step["created"]
                logs = {i: log for i, log in logs.items() if i not in step["created"]}

            cur.execute("DELETE FROM reading_logs WHERE book_id = %(id)s AND id = ANY(%(ids)s) RETURNING date::text, session_notes",
                        {"id": book_id, "ids": remove})
            # Dias das sessões desfeitas que tinham texto: ele também precisa sair da nota do Caderno.
            gone = {day for day, text in cur.fetchall() if text}
            edited = [e for step in steps for e in step["edited"]]
            for log in (logs[e["before"]["id"]] for e in edited if e["before"]["id"] in logs):
                cur.execute("UPDATE reading_logs SET date = %(date)s, page_end = %(page_end)s, pages_read = %(pages_read)s, "
                            "session_notes = %(session_notes)s WHERE id = %(id)s AND book_id = %(book)s", {**log, "book": book_id})
            # Os nomes vêm de _ALL_FIELDS, nunca do pedido; jsonb_populate_record cuida dos tipos (data, lista, número).
            sets = ", ".join(f"{k} = p.{k}" for k in _ALL_FIELDS)
            cur.execute(f"UPDATE books b SET {sets}, updated_at = NOW() "
                        "FROM jsonb_populate_record(NULL::books, %(p)s::jsonb) p WHERE b.id = %(id)s",
                        {"id": book_id, "p": json.dumps(fields)})

    # A nota do Caderno recebe textos, mas nunca apaga sozinha: o que voltou a ficar vazio (ou a sessão que voltou para
    # outro dia) sai dela aqui. Sem isso, salvar a nota depois traria o texto desfeito de volta ao livro.
    from agents.frieren import notes_bridge
    if any("notes" in step["before"] for step in steps) and not fields["notes"]:
        notes_bridge.forget_review(book_id)
    gone |= {e["after"]["date"] for e in edited if e["before"]["date"] != e["after"]["date"] or not e["before"]["session_notes"]}
    for day in gone:
        notes_bridge.forget_session(book_id, day)
    # Leva o estado devolvido à nota do Caderno, ao MyAnimeList e ao calendário, como toda gravação da Frieren.
    from agents.frieren.tools import _after_local_change
    _after_local_change(book_id, undo=True)
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass
    return {"status": "ok"}
