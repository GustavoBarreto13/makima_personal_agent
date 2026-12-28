"""Histórico do registro rápido (spec 097): gravar uma vez, editar, desfazer e refazer por 30 dias.

A tabela `quick_captures` guarda só a referência ao item e um retrato dos campos. O item em si continua no agente
dono (Nami, Kaguya ou Kurisu), sempre pelas funções dele.

Como evita duplicar: a linha nasce `pending` ANTES de criar o item. Se o servidor cair no meio, o reenvio (com o
mesmo id) encontra a linha, procura um item igual criado desde então e o adota em vez de criar outro.

Usage:
    from webapp.backend import capture_store

    capture_store.create(email, key, "task", {"title": "Comprar arroz"}, None)
    capture_store.undo(email, key)
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from agents.db import get_conn, run_dml, run_select

_RETENTION_DAYS = 30
_READY = False
_DDL = """
CREATE TABLE IF NOT EXISTS quick_captures (
    -- Igual ao Idempotency-Key do aparelho: um reenvio encontra a mesma linha.
    id         TEXT        PRIMARY KEY,
    email      TEXT        NOT NULL,
    kind       TEXT        NOT NULL CHECK (kind IN ('expense', 'income', 'task', 'note')),
    -- Id do item criado no agente. NULL = a gravação ainda não terminou (ou caiu no meio).
    ref_id     TEXT,
    -- Retrato do item como o painel o deixou: serve para editar e para notar mudança feita depois. Nota: só título e hash.
    fields     JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status     TEXT        NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'saved', 'undone')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    undone_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_quick_captures_email ON quick_captures (email, created_at DESC);
"""

# Agente dono e endereço de cada tipo (o endereço abre o item para ver ou corrigir).
_AGENT = {"expense": "nami", "income": "nami", "task": "kaguya", "note": "kurisu"}
_HREF = {"expense": "/nami/corrigir/{id}", "income": "/nami/corrigir/{id}", "task": "/kaguya/tarefa/{id}", "note": "/kurisu/nota/{id}"}


class CaptureError(Exception):
    """Recusa com mensagem para a pessoa.

    Attributes:
        status: Código HTTP que o router deve devolver.
        detail: Mensagem em português, ou um dicionário no caso de conflito.
    """

    def __init__(self, detail: Any, status: int = 400) -> None:
        super().__init__(str(detail))
        self.detail, self.status = detail, status


def ensure_table() -> None:
    """Criar a tabela uma vez por processo (o primeiro deploy não depende do setup de schemas)"""
    global _READY
    if _READY:
        return
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_DDL)
    _READY = True


# ── ponte com os agentes ─────────────────────────────────────────────────────

def _checked(result: dict) -> dict:
    """Transformar o erro devolvido por um agente em exceção"""
    if isinstance(result, dict) and result.get("status") == "error":
        raise CaptureError(result.get("message") or "Não foi possível concluir.")
    return result


def _account(fields: dict) -> dict[str, str]:
    """Conferir a conta ou o cartão escolhido e devolver os parâmetros que a Nami espera.

    Raises:
        CaptureError: O id não existe entre as contas e cartões ativos.
    """
    from agents.nami.tools import _load_accounts, _load_cards  # noqa: PLC0415

    for key, load in (("card_id", _load_cards), ("account_id", _load_accounts)):
        if wanted := fields.get(key):
            found = next((a for a in load() if a["id"] == wanted), None)
            if not found:
                raise CaptureError("Essa conta não está mais disponível. Escolha outra.")
            return {"conta": found["name"], **({"card_id": wanted} if key == "card_id" else {})}
    return {}


def _amount(fields: dict) -> float:
    """Ler o valor em reais; precisa ser maior que zero"""
    try:
        valor = float(fields.get("valor"))
    except (TypeError, ValueError):
        raise CaptureError("Valor inválido.") from None
    # `not >` também barra NaN, que passaria por uma comparação `<=`.
    if not valor > 0 or valor == float("inf"):
        raise CaptureError("O valor precisa ser maior que zero.")
    return valor


def _day(value: Any) -> str:
    """Validar a data AAAA-MM-DD; vazio continua vazio"""
    if not value:
        return ""
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise CaptureError("Data inválida.") from None


def _title(fields: dict, key: str, message: str) -> str:
    """Ler um texto obrigatório"""
    text = str(fields.get(key) or "").strip()
    if not text:
        raise CaptureError(message)
    return text


def _create_item(kind: str, fields: dict, person_ids: list[str] | None) -> str:
    """Criar o item no agente dono e devolver o id dele"""
    if kind in ("expense", "income"):
        from agents.nami.tools import create_transaction  # noqa: PLC0415

        tipo = "Despesa" if kind == "expense" else "Receita"
        r = create_transaction(
            name=str(fields.get("name") or "").strip() or tipo, valor=_amount(fields), tipo=tipo,
            categoria=str(fields.get("categoria") or "Inbox"), data=_day(fields.get("data")), person_ids=person_ids, **_account(fields),
        )
        # A mensagem da Nami para conta que falta é escrita para o agente, não para quem usa a tela.
        if str(r.get("message") or "").startswith("Conta inválida"):
            raise CaptureError("Falta a conta. Escolha uma, ou crie a primeira na Nami.")
        return str(_checked(r)["id"])
    if kind == "note":
        from agents.kurisu.notes.tools import create_note  # noqa: PLC0415

        body = _title(fields, "body", "Escreva o texto da nota.")
        return str(_checked(create_note(title=str(fields.get("title") or "").strip() or None, body=body))["note"]["id"])
    from agents.kaguya.tools_tasks import create_task  # noqa: PLC0415

    title = _title(fields, "title", "Escreva o que precisa ser feito.")
    return str(_checked(create_task(
        title=title, due_date=_day(fields.get("due_date")) or None, due_time=fields.get("due_time") or None,
        project_id=fields.get("project_id") or None, person_ids=person_ids))["id"])


def _update_item(kind: str, ref: str, fields: dict) -> None:
    """Aplicar a edição no agente dono (nota é editada no Caderno, não aqui)"""
    if kind == "task":
        from agents.kaguya.tools_tasks import update_task  # noqa: PLC0415

        _checked(update_task(int(ref), title=_title(fields, "title", "Escreva o que precisa ser feito."),
                             due_date=_day(fields.get("due_date")) or None))
        return
    from agents.nami.tools import update_transaction  # noqa: PLC0415

    _checked(update_transaction(
        ref, name=_title(fields, "name", "Escreva uma descrição."), valor=_amount(fields),
        categoria=str(fields.get("categoria") or ""), data=_day(fields.get("data")), **_account(fields),
    ))


def _remove_item(kind: str, ref: str) -> None:
    """Mandar o item para a lixeira do agente dono"""
    if kind == "task":
        from agents.kaguya.tools_tasks import delete_task  # noqa: PLC0415

        _checked(delete_task(int(ref)))
    elif kind == "note":
        from agents.kurisu.notes.tools import delete_note  # noqa: PLC0415

        _checked(delete_note(ref))
    else:
        from agents.nami.tools import delete_transaction  # noqa: PLC0415

        _checked(delete_transaction(ref))


def _restore_item(kind: str, ref: str) -> None:
    """Tirar o item da lixeira do agente dono"""
    if kind == "task":
        from agents.kaguya.tools_tasks import restore_task  # noqa: PLC0415

        _checked(restore_task(int(ref)))
    elif kind == "note":
        from agents.kurisu.notes.tools import restore_note  # noqa: PLC0415

        _checked(restore_note(ref))
    else:
        from agents.nami.tools import restore_transaction  # noqa: PLC0415

        _checked(restore_transaction(ref))


# Retrato de cada tipo: os campos que, se mudarem depois, pedem revisão antes de desfazer.
_SNAPSHOT = {
    "task": "SELECT title, due_date::text AS due_date, due_time::text AS due_time, COALESCE(description, '') AS description, "
            "project_id, completed_at IS NOT NULL AS done FROM tasks WHERE id = %(id)s::bigint AND deleted_at IS NULL",
    "note": "SELECT title, content_hash AS hash FROM kurisu_notes WHERE id = %(id)s AND deleted_at IS NULL",
    "money": "SELECT name, valor::float8 AS valor, categoria, conta, account_id, card_id, data::text AS data, COALESCE(notes, '') AS notes "
             "FROM transactions WHERE id = %(id)s AND deleted = FALSE",
}


def _snapshot(kind: str, ref: str) -> dict | None:
    """Ler o item como está agora; `None` se foi apagado"""
    rows = run_select(_SNAPSHOT.get(kind, _SNAPSHOT["money"]), {"id": ref})
    return dict(rows[0]) if rows else None


def _find_same(kind: str, fields: dict, since: Any) -> str | None:
    """Achar o item criado por uma gravação interrompida: mesmo conteúdo, criado depois da reserva e sem outro registro dono"""
    if kind == "task":
        sql = "SELECT id::text AS id FROM tasks t WHERE deleted_at IS NULL AND title = %(title)s AND created_at >= %(since)s"
        params: dict = {"title": str(fields.get("title") or "").strip()}
    elif kind == "note":
        sql = "SELECT id::text AS id FROM kurisu_notes t WHERE deleted_at IS NULL AND body_md = %(body)s AND created_at >= %(since)s"
        params = {"body": str(fields.get("body") or "").strip()}
    else:
        tipo = "Despesa" if kind == "expense" else "Receita"
        sql = ("SELECT id::text AS id FROM transactions t WHERE deleted = FALSE AND name = %(name)s AND valor = %(valor)s "
               "AND tipo = %(tipo)s AND created_at >= %(since)s")
        params = {"name": str(fields.get("name") or "").strip() or tipo, "valor": _amount(fields), "tipo": tipo}
    rows = run_select(sql + " AND NOT EXISTS (SELECT 1 FROM quick_captures q WHERE q.kind = %(kind)s AND q.ref_id = t.id::text)"
                      " ORDER BY created_at LIMIT 1", {**params, "since": since, "kind": kind})
    return rows[0]["id"] if rows else None


# ── a tabela ─────────────────────────────────────────────────────────────────

def _row(email: str, capture_id: str) -> dict | None:
    """Buscar o registro desta pessoa (o de outra conta é como se não existisse)"""
    ensure_table()
    rows = run_select("SELECT * FROM quick_captures WHERE id = %(id)s AND email = %(email)s", {"id": capture_id, "email": email})
    return rows[0] if rows else None


def _mark(capture_id: str, status: str, ref: str | None, fields: dict | None) -> None:
    """Gravar a nova situação; `fields=None` mantém o retrato que já existe"""
    run_dml(
        "UPDATE quick_captures SET status = %(status)s, ref_id = COALESCE(%(ref)s, ref_id), "
        "fields = COALESCE(%(fields)s::jsonb, fields), undone_at = CASE WHEN %(status)s = 'undone' THEN NOW() END WHERE id = %(id)s",
        {"id": capture_id, "status": status, "ref": ref, "fields": None if fields is None else json.dumps(fields)},
    )


def _brl(valor: float) -> str:
    """Formatar em reais, sem os centavos quando são ,00"""
    return "R$ " + f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").removesuffix(",00")


def _item(row: dict) -> dict:
    """Registro no formato da tela: `amount` vem separado para o modo discreto poder escondê-lo"""
    kind, f = row["kind"], row["fields"] or {}
    money = kind in ("expense", "income")
    day = f.get("data") if money else f.get("due_date")
    return {
        "id": row["id"], "kind": kind, "agent": _AGENT[kind], "label": f.get("name") or f.get("title") or "",
        "amount": _brl(f["valor"]) if money and f.get("valor") is not None else None, "day": day, "status": row["status"],
        "created_at": row["created_at"] if isinstance(row["created_at"], str) else row["created_at"].isoformat(),
        "href": _HREF[kind].format(id=row["ref_id"]), "editable": kind != "note",
        "fields": {k: v for k, v in f.items() if k not in ("hash", "done", "description", "notes")},
    }


def create(email: str, capture_id: str, kind: str, fields: dict, person_ids: list[str] | None) -> dict:
    """Gravar um registro uma única vez.

    Args:
        email: Dono do registro.
        capture_id: `Idempotency-Key` do aparelho.
        kind: `expense`, `income`, `task` ou `note`.
        fields: Campos da prévia.
        person_ids: Pessoas da Komi a vincular (nota não vincula).

    Returns:
        O registro no formato da tela, com `ref_id`.

    Raises:
        CaptureError: Campo inválido, recusa do agente ou id já usado por outra conta.
    """
    ensure_table()
    run_dml("DELETE FROM quick_captures WHERE created_at < NOW() - make_interval(days => %(d)s)", {"d": _RETENTION_DAYS})
    novo = run_dml("INSERT INTO quick_captures (id, email, kind) VALUES (%(id)s, %(email)s, %(kind)s) ON CONFLICT (id) DO NOTHING",
                   {"id": capture_id, "email": email, "kind": kind})
    row = _row(email, capture_id)
    if not row:
        raise CaptureError("Este registro já foi usado. Tente salvar de novo.", 409)
    if row["status"] == "pending":
        ref = None if novo else _find_same(row["kind"], fields, row["created_at"])
        if ref is None:
            try:
                ref = _create_item(row["kind"], fields, person_ids)
            except CaptureError:
                # O agente recusou: nada foi criado, então a reserva sai para a pessoa corrigir e tentar de novo.
                run_dml("DELETE FROM quick_captures WHERE id = %(id)s AND status = 'pending'", {"id": capture_id})
                raise
        _mark(capture_id, "saved", ref, _snapshot(row["kind"], ref) or {})
        row = _row(email, capture_id)
    return {**_item(row), "ref_id": row["ref_id"]}


def history(email: str, limit: int = 20, before: str | None = None, hide: set[str] | None = None) -> dict:
    """Listar os registros dos últimos 30 dias, do mais novo para o mais antigo.

    Args:
        email: Dono dos registros.
        limit: Quantos devolver (1 a 100).
        before: `created_at` do último já mostrado, para buscar os anteriores.
        hide: Agentes trancados neste aparelho (spec 100): os registros deles nem são lidos.
    """
    ensure_table()
    limit = max(1, min(limit, 100))
    rows = run_select(
        "SELECT * FROM quick_captures WHERE email = %(email)s AND status <> 'pending' AND kind <> ALL(%(hidden)s) "
        "AND created_at >= NOW() - make_interval(days => %(d)s) "
        "AND (%(before)s::timestamptz IS NULL OR created_at < %(before)s::timestamptz) ORDER BY created_at DESC LIMIT %(n)s",
        {"email": email, "d": _RETENTION_DAYS, "before": before, "n": limit + 1,
         "hidden": [kind for kind, agent in _AGENT.items() if agent in (hide or ())]},
    )
    return {"items": [_item(r) for r in rows[:limit]], "has_more": len(rows) > limit}


def get(email: str, capture_id: str) -> dict | None:
    """Buscar um registro concluído (serve para conferir uma resposta que se perdeu)"""
    row = _row(email, capture_id)
    return _item(row) if row and row["status"] != "pending" else None


def _check_unchanged(row: dict, now: dict, force: bool) -> None:
    """Recusar com 409 se o item mudou depois do registro, a não ser que a pessoa já tenha revisado"""
    saved = row["fields"] or {}
    if force or now == saved:
        return
    changed = [k for k in now if now[k] != saved.get(k)]
    raise CaptureError({"message": "Este item mudou depois do registro.", "changed": changed,
                        "current": _item({**row, "fields": now}), "saved": _item(row)}, 409)


def edit(email: str, capture_id: str, fields: dict, force: bool = False) -> dict:
    """Corrigir um registro salvo.

    Returns:
        O registro atualizado com `previous` (campos de antes), que o Desfazer da edição reenvia.

    Raises:
        CaptureError: 404 se não existe mais, 409 se mudou por fora, 400 se não dá para editar aqui.
    """
    row = _row(email, capture_id)
    if not row or row["status"] != "saved":
        raise CaptureError("Este registro não está mais disponível para editar.", 404)
    if row["kind"] == "note":
        raise CaptureError("Notas são editadas no Caderno.")
    now = _snapshot(row["kind"], row["ref_id"])
    if now is None:
        raise CaptureError("Este item foi apagado no agente.", 404)
    _check_unchanged(row, now, force)
    _update_item(row["kind"], row["ref_id"], {**now, **fields})
    _mark(capture_id, "saved", None, _snapshot(row["kind"], row["ref_id"]))
    return {**_item(_row(email, capture_id)), "previous": _item({**row, "fields": now})["fields"]}


def undo(email: str, capture_id: str, force: bool = False) -> bool:
    """Desfazer: manda o item para a lixeira do agente. Repetir não muda nada.

    Returns:
        `False` se o registro não existe (foi cancelado antes de chegar ao servidor).

    Raises:
        CaptureError: 409 se o item mudou depois do registro.
    """
    row = _row(email, capture_id)
    if not row or row["status"] == "pending":
        return False
    if row["status"] == "undone":
        return True
    now = _snapshot(row["kind"], row["ref_id"])
    # Já apagado no próprio agente: o objetivo está cumprido, só falta marcar.
    if now is not None:
        _check_unchanged(row, now, force)
        _remove_item(row["kind"], row["ref_id"])
    # Guarda o retrato de agora: depois de uma revisão, é ele que o Refazer traz de volta.
    _mark(capture_id, "undone", None, now)
    return True


def redo(email: str, capture_id: str) -> bool:
    """Refazer: traz o item de volta da lixeira. Repetir não muda nada.

    Returns:
        `False` se o registro não existe.

    Raises:
        CaptureError: O item não está mais na lixeira do agente.
    """
    row = _row(email, capture_id)
    if not row or row["status"] == "pending":
        return False
    if row["status"] == "undone":
        # Se alguém já o restaurou pelo agente, só falta marcar.
        if _snapshot(row["kind"], row["ref_id"]) is None:
            _restore_item(row["kind"], row["ref_id"])
        _mark(capture_id, "saved", None, _snapshot(row["kind"], row["ref_id"]))
    return True
