"""Check Database e Check Media dos cards (spec 089, T046).

Os dois ``check_*`` só leem. Corrigir e limpar exigem ``approved=True``, nunca apagam de verdade (nota e card
ganham ``deleted_at``; mídia só sai do catálogo, o arquivo continua no bucket) e são desfeitos por
:func:`undo_maintenance`.

Usage:
    >>> from agents.kurisu.cards import maintenance
    >>> maintenance.check_database()["issues"]  # doctest: +SKIP
    >>> maintenance.fix_database(approved=True)  # doctest: +SKIP
"""

from __future__ import annotations

from datetime import timedelta
import html
import json
from typing import Any
from urllib.parse import quote

import psycopg2
from psycopg2 import sql

from agents.kurisu.cards import templates, tools

RECOVERY_DECK = "Recuperados"
#: Carência antes de uma mídia sem nota salva contar como órfã (protege uploads/TTS de rascunhos abertos).
ORPHAN_GRACE = timedelta(hours=24)
_SCHEDULED = ("learn", "review", "day_learn")
_MESSAGES = {
    "card_in_deleted_deck": "Cards em um baralho apagado (voltam para a origem ou vão para «Recuperados»).",
    "lent_inconsistent": "Cards com o empréstimo de baralho filtrado quebrado.",
    "card_of_deleted_note": "Cards de notas já apagadas (serão apagados também).",
    "card_without_due": "Cards agendados sem data (passam a vencer agora).",
    "note_without_cards": "Notas sem nenhum card (serão apagadas).",
    "stale_search": "Notas com o texto de busca desatualizado.",
}


# ── banco ─────────────────────────────────────────────────────────────────────────────────────────────────────

def _diagnose(cur: Any) -> list[tuple[str, str, int, dict]]:
    """Problemas como ``(código, "cards"|"notes", id, colunas_corrigidas)``. Valores ``...`` são decididos ao corrigir."""
    found: list[tuple[str, str, int, dict]] = []
    cur.execute(
        "SELECT c.id, c.queue, c.due_at, c.orig_deck_id, n.deleted_at AS note_deleted, d.deleted_at AS deck_deleted,"
        " d.is_filtered, o.deleted_at AS orig_deleted, o.is_filtered AS orig_filtered FROM anki_cards c"
        " JOIN anki_notes n ON n.id = c.note_id JOIN anki_decks d ON d.id = c.deck_id"
        " LEFT JOIN anki_decks o ON o.id = c.orig_deck_id WHERE c.deleted_at IS NULL ORDER BY c.id")
    for row in cur.fetchall():
        if row["note_deleted"]:
            found.append(("card_of_deleted_note", "cards", row["id"], {"deleted_at": ...}))
            continue
        lent = row["orig_deck_id"] is not None
        orig_ok = lent and not row["orig_deleted"] and not row["orig_filtered"]
        dead = bool(row["deck_deleted"] or (lent and row["orig_deleted"]))
        broken = lent != bool(row["is_filtered"]) or (lent and row["orig_filtered"])
        if dead or broken:
            code = "card_in_deleted_deck" if dead else "lent_inconsistent"
            if not row["deck_deleted"] and not row["is_filtered"]:  # o lugar atual é bom: só esquece a origem
                change: dict = {"orig_deck_id": None}
            elif row["is_filtered"] and not row["deck_deleted"] and orig_ok:
                change = {}  # empréstimo correto
            else:
                change = {"deck_id": row["orig_deck_id"] if orig_ok else ..., "orig_deck_id": None}
            if change:
                found.append((code, "cards", row["id"], change))
        if row["queue"] in _SCHEDULED and row["due_at"] is None:
            found.append(("card_without_due", "cards", row["id"], {"due_at": ...}))
    cur.execute("SELECT id FROM anki_notes n WHERE n.deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM anki_cards c"
                " WHERE c.note_id = n.id AND c.deleted_at IS NULL) ORDER BY id")
    found += [("note_without_cards", "notes", r["id"], {"deleted_at": ...}) for r in cur.fetchall()]
    cur.execute("SELECT n.id, n.fields, n.kurisu_notes, n.sort_field, n.checksum, n.search_text, t.fields AS spec,"
                " t.sort_field_idx FROM anki_notes n JOIN anki_notetypes t ON t.id = n.notetype_id"
                " WHERE n.deleted_at IS NULL ORDER BY n.id")
    for row in cur.fetchall():
        derived = tools._derive({"fields": row["spec"], "sort_field_idx": row["sort_field_idx"]},  # noqa: SLF001
                                row["fields"], row["kurisu_notes"])
        if any(row[k] != v for k, v in derived.items()):
            found.append(("stale_search", "notes", row["id"], derived))
    return found


def _report(found: list[tuple[str, str, int, dict]]) -> list[dict]:
    """Agrupar os problemas por tipo, com contagem, explicação e até 100 ids."""
    groups: dict[str, list[int]] = {}
    for code, _, item_id, _ in found:
        groups.setdefault(code, []).append(item_id)
    return [{"code": c, "message": _MESSAGES[c], "count": len(ids), "ids": ids[:100]} for c, ids in groups.items()]


def check_database() -> dict:
    """Procurar inconsistências sem mudar nada.

    Returns:
        ``{"status": "ok", "issues": [{"code", "message", "count", "ids"}]}``.
    """
    with tools._cursor() as cur:  # noqa: SLF001
        return {"status": "ok", "issues": _report(_diagnose(cur))}


def _recovery_deck(cur: Any) -> tuple[int, bool]:
    """Id de um baralho comum e vivo para receber cards sem casa; ``True`` se foi criado agora."""
    name, number = RECOVERY_DECK, 1
    while True:
        cur.execute("SELECT id, deleted_at, is_filtered FROM anki_decks WHERE name = %s", (name,))
        row = cur.fetchone()
        if not row:
            return tools._ensure_deck_path(cur, name, None, None), True  # noqa: SLF001
        if row["deleted_at"] is None and not row["is_filtered"]:
            return row["id"], False
        number += 1  # nome preso por um baralho apagado ou filtrado: não reaproveita
        name = f"{RECOVERY_DECK} {number}"


def _current(cur: Any, table: str, item_id: int, columns: list[str]) -> dict | None:
    """Valores atuais das colunas, já no formato gravado no histórico."""
    cur.execute(sql.SQL("SELECT {} FROM {} WHERE id = %s FOR UPDATE").format(
        sql.SQL(", ").join(map(sql.Identifier, columns)), sql.Identifier(f"anki_{table}")), (item_id,))
    row = cur.fetchone()
    return tools._ser(dict(row)) if row else None  # noqa: SLF001


def _replay(cur: Any, op_id: str | None, request: str) -> dict | None:
    """Resposta já gravada para este ``client_op_id`` (``None`` se é um pedido novo).

    Vale mesmo depois do Desfazer ou quando a ação não mudou nada: reenviar o pedido antigo não
    reaplica sobre problemas ou órfãs que apareceram depois.
    """
    log = tools._find_op(cur, op_id, request) if op_id is not None else None  # noqa: SLF001
    if not log:
        return None
    after = log["after_json"]
    revision_id = None if after.get("noop") else log["id"]
    return {"status": "ok", "duplicate": True, **after["result"], "revision_id": revision_id}


def fix_database(approved: bool = False, client_op_id: str | None = None) -> dict:
    """Corrigir o que :func:`check_database` achou.

    Args:
        approved: ``False`` só devolve o relatório, sem escrever.
        client_op_id: UUID do pedido. Repeti-lo devolve o mesmo ``revision_id`` sem gravar de novo.

    Returns:
        ``{"status": "ok", "fixed", "issues", "revision_id"}`` (aplicada: também ``duplicate``); sem aprovação,
        ``approval_required``. ``status="conflict"`` se o UUID já foi usado em outro pedido.
    """
    try:
        return _fix_database(approved, client_op_id)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def _fix_database(approved: bool, client_op_id: str | None) -> dict:
    """Corpo de :func:`fix_database`, numa transação só."""
    op_id = tools._valid_op_id(client_op_id)  # noqa: SLF001
    request = tools._fingerprint("maint_db")  # noqa: SLF001
    with tools._cursor() as cur:  # noqa: SLF001
        if approved is not True:
            return {"status": "ok", "approval_required": True, "fixed": 0, "revision_id": None,
                    "issues": _report(_diagnose(cur))}
        if (done := _replay(cur, op_id, request)) is not None:
            return done
        # Ordem de travas do módulo: baralhos → notas → cards; depois o diagnóstico é refeito já travado.
        cur.execute("SELECT id FROM anki_decks ORDER BY id FOR NO KEY UPDATE")
        found = _diagnose(cur)
        cards = [i for _, table, i, _ in found if table == "cards"]
        notes = [i for _, table, i, _ in found if table == "notes"]
        cur.execute("SELECT id FROM anki_notes WHERE id = ANY(%s) OR id IN (SELECT note_id FROM anki_cards"
                    " WHERE id = ANY(%s)) ORDER BY id FOR UPDATE", (notes, cards))
        cur.execute("SELECT id FROM anki_cards WHERE id = ANY(%s) ORDER BY id FOR UPDATE", (cards,))
        found = _diagnose(cur)
        if not found:
            result = {"fixed": 0, "issues": []}
            # Registra o client_op_id mesmo sem mudanças: um reenvio futuro não pode corrigir problemas novos.
            if op_id is not None:
                tools._log_action(cur, "maint_db", {"changes": []},  # noqa: SLF001
                                  {"created_deck": None, "request": request, "result": result, "noop": True},
                                  op_id=op_id)
            return {"status": "ok", "duplicate": False, **result, "revision_id": None}
        cur.execute("SELECT NOW() AS now")
        now = cur.fetchone()["now"]
        recovery, created = None, False
        changes: list[dict] = []
        for _, table, item_id, change in found:
            values = dict(change)
            if values.get("deck_id") is ...:
                if recovery is None:
                    recovery, created = _recovery_deck(cur)
                values["deck_id"] = recovery
            values = {k: now if v is ... else v for k, v in values.items()}
            before = _current(cur, table, item_id, list(values))
            tools._update_row(cur, f"anki_{table}", item_id, values)  # noqa: SLF001
            changes.append({"table": table, "id": item_id, "before": before,
                            "after": _current(cur, table, item_id, list(values))})
        result = {"fixed": len(changes), "issues": _report(found)}
        revision_id = tools._log_action(cur, "maint_db", {"changes": changes},  # noqa: SLF001
                                        {"created_deck": recovery if created else None, "request": request,
                                         "result": result}, op_id=op_id)
        return {"status": "ok", "duplicate": False, **result, "revision_id": revision_id}


# ── mídia ─────────────────────────────────────────────────────────────────────────────────────────────────────

def _media_state(cur: Any) -> tuple[list[dict], list[dict]]:
    """``(órfãs, faltantes)``. Na dúvida o arquivo é considerado em uso.

    Órfã é a mídia já fora da carência (``ORPHAN_GRACE``) cujo nome não aparece em nota (mesmo apagada),
    modelo, descrição de baralho ou histórico de Desfazer. Arquivos ``_*`` (fontes e afins do Anki) nunca
    são órfãos.
    """
    cur.execute("SELECT fields, kurisu_notes, deleted_at FROM anki_notes")
    notes = cur.fetchall()
    cur.execute("SELECT templates, css, deleted_at FROM anki_notetypes")
    types = cur.fetchall()
    cur.execute("SELECT description_md FROM anki_decks")
    decks = cur.fetchall()
    cur.execute("SELECT before_json, after_json FROM anki_note_revisions WHERE NOT starts_with(reason, 'maint_')")
    history = cur.fetchall()
    # Texto único onde procurar os nomes (aspas do HTML sem o escape do JSON).
    blob = json.dumps(tools._ser([list(map(dict, rows)) for rows in (notes, types, decks, history)]),  # noqa: SLF001
                      ensure_ascii=False).replace('\\"', '"')
    # Compara created_at com o relógio do próprio banco para evitar diferença de fuso/relógio com a carência.
    cur.execute("SELECT m.*, (m.created_at <= NOW() - %s) AS aged,"
                " EXISTS (SELECT 1 FROM anki_note_media l JOIN anki_notes n ON n.id = l.note_id"
                " WHERE l.media_id = m.id AND n.deleted_at IS NULL) AS linked FROM anki_media m ORDER BY m.id",
                (ORPHAN_GRACE,))
    catalog = cur.fetchall()
    orphans = [{"filename": m["filename"], "size_bytes": m["size_bytes"], "kind": m["kind"]} for m in catalog
               if m["aged"] and not m["filename"].startswith("_") and not m["linked"]
               and not any(v in blob for v in (m["filename"], quote(m["filename"]), html.escape(m["filename"])))]
    wanted: set[str] = set()
    texts = [str(v) for n in notes if not n["deleted_at"] for v in n["fields"].values()]
    texts += [t[k] for row in types if not row["deleted_at"] for t in row["templates"] for k in ("qfmt", "afmt")]
    for text in texts:
        refs = templates.list_media(text)
        wanted.update(n for n in refs["audio"] + refs["images"] if "{{" not in n)
    missing = [{"filename": n} for n in sorted(wanted - {m["filename"] for m in catalog})]
    return orphans, missing


def check_media() -> dict:
    """Listar mídias órfãs e referências sem arquivo, sem mudar nada.

    Returns:
        ``{"status": "ok", "orphans": [{"filename", "size_bytes", "kind"}], "missing": [{"filename"}]}``.
    """
    with tools._cursor() as cur:  # noqa: SLF001
        orphans, missing = _media_state(cur)
    return {"status": "ok", "orphans": orphans, "missing": missing}


@tools._reject_nul  # noqa: SLF001
def cleanup_media(filenames: list[str] | None = None, approved: bool = False,
                  client_op_id: str | None = None) -> dict:
    """Tirar mídias órfãs do catálogo (o arquivo continua no bucket, para o Desfazer).

    Args:
        filenames: Quais órfãs remover; ``None`` = todas.
        approved: ``False`` só devolve o que seria removido.
        client_op_id: UUID do pedido. Repeti-lo devolve o mesmo ``revision_id`` sem remover de novo.

    Returns:
        ``{"status": "ok", "removed", "orphans", "revision_id"}`` (aplicada: também ``duplicate``), erro se algum
        nome não é órfão ou ``status="conflict"`` se o UUID já foi usado em outro pedido.
    """
    try:
        op_id = tools._valid_op_id(client_op_id)  # noqa: SLF001
        request = tools._fingerprint("maint_media", None if filenames is None else sorted(filenames))  # noqa: SLF001
        with tools._cursor() as cur:  # noqa: SLF001
            if approved is True and (done := _replay(cur, op_id, request)) is not None:
                return done
            if approved is True:  # travar o catálogo impede que uma nota nova se ligue a um arquivo saindo
                cur.execute("SELECT id FROM anki_media ORDER BY id FOR UPDATE")
            orphans = _media_state(cur)[0]
            if filenames is not None:
                if set(filenames) - {o["filename"] for o in orphans}:
                    raise tools._Fail("Só dá para remover mídias que não estão em uso.")  # noqa: SLF001
                orphans = [o for o in orphans if o["filename"] in set(filenames)]
            if approved is not True:
                return {"status": "ok", "approval_required": True, "removed": 0, "orphans": orphans,
                        "revision_id": None}
            if not orphans:
                result = {"removed": 0, "orphans": []}
                # Registra o client_op_id mesmo sem órfãs: reenvio futuro não limpa arquivos que envelheceram depois.
                if op_id is not None:
                    tools._log_action(cur, "maint_media", {"media": [], "links": []},  # noqa: SLF001
                                      {"request": request, "result": result, "noop": True}, op_id=op_id)
                return {"status": "ok", "duplicate": False, **result, "revision_id": None}
            names = [o["filename"] for o in orphans]
            cur.execute("SELECT l.* FROM anki_note_media l JOIN anki_media m ON m.id = l.media_id"
                        " WHERE m.filename = ANY(%s)", (names,))
            links = [dict(r) for r in cur.fetchall()]
            cur.execute("DELETE FROM anki_media WHERE filename = ANY(%s) RETURNING *", (names,))
            rows = tools._ser([dict(r) for r in cur.fetchall()])  # noqa: SLF001
            result = {"removed": len(rows), "orphans": orphans}
            revision_id = tools._log_action(cur, "maint_media", {"media": rows, "links": links},  # noqa: SLF001
                                            {"request": request, "result": result}, op_id=op_id)
            return {"status": "ok", "duplicate": False, **result, "revision_id": revision_id}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


# ── Desfazer ──────────────────────────────────────────────────────────────────────────────────────────────────

def _undo_database(cur: Any, log: dict) -> int:
    """Devolver os valores de antes só onde nada mudou depois; retorna quantos itens ficaram como estão."""
    cur.execute("SELECT id FROM anki_decks ORDER BY id FOR NO KEY UPDATE")
    changes = log["before_json"]["changes"]
    for table in ("notes", "cards"):
        cur.execute(sql.SQL("SELECT id FROM {} WHERE id = ANY(%s) ORDER BY id FOR UPDATE").format(
            sql.Identifier(f"anki_{table}")), ([c["id"] for c in changes if c["table"] == table],))
    kept = 0
    for change in reversed(changes):
        if _current(cur, change["table"], change["id"], list(change["after"])) != change["after"]:
            kept += 1
            continue
        tools._update_row(cur, f"anki_{change['table']}", change["id"], change["before"])  # noqa: SLF001
    created = log["after_json"]["created_deck"]
    if created:  # o «Recuperados» criado pela correção sai junto, se ficou vazio
        cur.execute("UPDATE anki_decks SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s AND NOT EXISTS"
                    " (SELECT 1 FROM anki_cards WHERE deleted_at IS NULL AND (deck_id = %s OR orig_deck_id = %s))",
                    (created, created, created))
    return kept


def _undo_media(cur: Any, log: dict) -> None:
    """Recolocar as linhas do catálogo e os vínculos; recusa se o nome já é de outro arquivo."""
    for row in log["before_json"]["media"]:
        columns = list(row)
        try:
            cur.execute(sql.SQL("INSERT INTO anki_media ({}) VALUES ({})").format(
                sql.SQL(", ").join(map(sql.Identifier, columns)), sql.SQL(", ").join(sql.Placeholder() * len(columns))),
                [row[c] for c in columns])
        except psycopg2.errors.UniqueViolation:
            raise tools._Fail("Já existe outra mídia com esse nome; nada foi alterado.", "conflict") from None  # noqa: SLF001
    for link in log["before_json"]["links"]:
        cur.execute("INSERT INTO anki_note_media (note_id, media_id, field_name) SELECT %s, %s, %s WHERE EXISTS"
                    " (SELECT 1 FROM anki_notes WHERE id = %s) ON CONFLICT DO NOTHING",
                    (link["note_id"], link["media_id"], link["field_name"], link["note_id"]))


def undo_maintenance(revision_id: int) -> dict:
    """Desfazer uma correção do banco ou uma limpeza de mídia.

    Args:
        revision_id: Devolvido por :func:`fix_database` ou :func:`cleanup_media`.

    Returns:
        ``{"status": "ok", "duplicate", "kept"}`` (``kept`` = itens alterados depois, deixados como estão) ou erro.
    """
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            cur.execute("SELECT * FROM anki_note_revisions WHERE id = %s AND starts_with(reason, 'maint_') FOR UPDATE",
                        (revision_id,))
            log = cur.fetchone()
            if not log:
                raise tools._Fail("Ação não encontrada.", "not_found")  # noqa: SLF001
            if log["status"] == "reverted":
                return {"status": "ok", "duplicate": True, "kept": 0}
            kept = 0
            if log["reason"] == "maint_db":
                kept = _undo_database(cur, log)
            else:
                _undo_media(cur, log)
            cur.execute("UPDATE anki_note_revisions SET status = 'reverted', reverted_at = NOW() WHERE id = %s",
                        (revision_id,))
            return {"status": "ok", "duplicate": False, "kept": kept}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
