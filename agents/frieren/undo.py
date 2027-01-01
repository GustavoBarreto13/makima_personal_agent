"""Desfazer da Frieren: devolve o livro exatamente ao estado de antes de uma gravação.

Registrar leitura, terminar ou trocar a situação mexe em vários campos do livro ao mesmo tempo (situação, datas,
nota, releitura) e pode criar uma sessão. Em vez de adivinhar o inverso de cada ação, este módulo tira uma "foto"
do livro antes e outra depois. O app recebe as duas no campo ``undo`` da resposta e as manda de volta se a pessoa
tocar em Desfazer. Nada fica guardado no servidor.

Nada é desfeito se o livro mudou de novo nesse meio-tempo: desfazer apagaria a mudança mais nova.

Usage:
    from agents.frieren.undo import undo_changes, with_undo
    feito = with_undo(book_id, lambda: {"status": "ok", "message": finish_book_by_id(book_id)})
    undo_changes(book_id, [feito["undo"]])
"""

import json
from typing import Any, Callable

from agents.db import get_conn, run_select

# Campos do livro que as ações mudam e o Desfazer devolve. Título, capa e afins ficam de fora: têm edição própria.
_FIELDS = (
    "status", "date_started", "date_finished", "date_abandoned", "rating",
    "is_rereading", "current_cycle", "reread_count", "reread_dates",
)

# Lê os campos acima já em formato JSON (datas viram texto), para a foto ir e voltar do app sem conversão.
_BOOK_SQL = f"SELECT to_jsonb(t) AS fields FROM (SELECT {', '.join(_FIELDS)} FROM books WHERE id = %(id)s AND deleted = FALSE) t"
# Ids das sessões do livro, da mais antiga para a mais nova (o id desempata sessões do mesmo instante).
_LOGS_SQL = "SELECT COALESCE(array_agg(id ORDER BY created_at, id), '{}') AS ids FROM reading_logs WHERE book_id = %(id)s"


def _photo(book_id: str) -> dict | None:
    """Tirar a foto do livro: os campos de `_FIELDS` e os ids das sessões. None se o livro não existe."""
    rows = run_select(_BOOK_SQL, {"id": book_id})
    if not rows:
        return None
    return {"fields": rows[0]["fields"], "logs": run_select(_LOGS_SQL, {"id": book_id})[0]["ids"]}


def with_undo(book_id: str, action: Callable[[], dict]) -> dict:
    """Rodar uma gravação e anotar na resposta como desfazê-la

    Args:
        book_id: Livro que vai mudar.
        action: A gravação. Pode levantar exceção (ex.: HTTP 400); nesse caso nada é anotado.

    Returns:
        A resposta da gravação com ``undo``: ``before`` e ``after`` (campos do livro), ``created`` (ids das
        sessões criadas) e ``last_log`` (id da sessão mais nova depois da gravação). Sem ``undo`` se não há livro.
    """
    before = _photo(book_id)
    result = action()
    after = _photo(book_id) if before else None
    if before is None or after is None:
        return result
    return {**result, "undo": {
        "before": before["fields"],
        "after": after["fields"],
        "created": [i for i in after["logs"] if i not in before["logs"]],
        "last_log": after["logs"][-1] if after["logs"] else None,
    }}


def undo_changes(book_id: str, steps: list[dict[str, Any]]) -> dict:
    """Devolver o livro ao estado anterior a uma ou mais gravações seguidas

    "Terminei" pelo formulário grava a sessão e depois a conclusão: são dois passos, desfeitos juntos.

    Args:
        book_id: Livro mudado.
        steps: Os ``undo`` que `with_undo` devolveu, na ordem em que as gravações aconteceram.

    Returns:
        ``{"status": "ok"}``, ou ``error`` com ``conflict: True`` se o livro mudou depois.
    """
    # Cada foto precisa ter todos os campos: um campo faltando seria gravado como vazio.
    if not steps or any(set(s["before"]) != set(_FIELDS) for s in steps):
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
            logs = cur.fetchone()[0]
            remove: list[str] = []
            # Do último passo para o primeiro. O livro precisa estar como aquele passo o deixou.
            # Até aqui nada foi gravado, então sair no meio por conflito não deixa nada pela metade.
            for step in reversed(steps):
                if fields != step["after"] or (logs[-1] if logs else None) != step["last_log"]:
                    return {"status": "error", "conflict": True, "message": "O livro mudou depois disso. Nada foi desfeito."}
                fields = step["before"]
                remove += step["created"]
                logs = [i for i in logs if i not in step["created"]]

            cur.execute("DELETE FROM reading_logs WHERE book_id = %(id)s AND id = ANY(%(ids)s)", {"id": book_id, "ids": remove})
            # Os nomes vêm de _FIELDS, nunca do pedido; jsonb_populate_record cuida dos tipos (data, lista, número).
            sets = ", ".join(f"{k} = p.{k}" for k in _FIELDS)
            cur.execute(f"UPDATE books b SET {sets}, updated_at = NOW() "
                        "FROM jsonb_populate_record(NULL::books, %(p)s::jsonb) p WHERE b.id = %(id)s",
                        {"id": book_id, "p": json.dumps(fields)})

    # Leva o estado devolvido à nota do Caderno, ao MyAnimeList e ao calendário, como toda gravação da Frieren.
    from agents.frieren.tools import _after_local_change
    _after_local_change(book_id, undo=True)
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("frieren")
    except Exception:
        pass
    return {"status": "ok"}
