"""Desfazer das ações de modelos (NoteTypes), presets e baralhos (spec 089, T033/T034).

Mesmo padrão do Desfazer de nota: cada ação grava uma linha em ``anki_note_revisions``; desfazer só age
se o item ainda está como a ação o deixou (senão ``conflict``), e repetir responde ``duplicate=True``.

Usage:
    >>> from agents.kurisu.cards import structure_undo
    >>> structure_undo.undo_preset_action(42)  # doctest: +SKIP
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

import psycopg2.extras
from psycopg2 import sql

from agents.kurisu.cards import filtered, tools

_CHANGED = "Isso mudou depois dessa ação; não é seguro desfazer."

# Junção "a nota ``n`` tem uma exclusão ``r`` que ainda dá para desfazer". Há dois jeitos de apagar nota: pelo
# editor (``note_delete``, uma linha por nota, com ``note_id``) e em massa (``bulk_delete``, uma linha só, sem
# ``note_id``, com os ids das notas dentro de ``before_json``). Toda guarda precisa enxergar os dois.
_NOTE_DELETED = ("r.status = 'applied' AND ((r.reason = 'note_delete' AND r.note_id = n.id)"
                 " OR (r.reason = 'bulk_delete' AND jsonb_exists(r.before_json->'notes', n.id::text)))")


def _conflict(message: str = _CHANGED) -> Exception:
    """Erro de conflito (vira HTTP 409)."""
    return tools._Fail(message, "conflict")  # noqa: SLF001


def _orphans(cur: Any) -> set[tuple[str, int]]:
    """Cards vivos em baralho apagado (atual ou de origem) e baralhos vivos sob pai apagado.

    Nenhum Desfazer pode criar um deles.
    """
    cur.execute(
        "SELECT 'card' AS kind, c.id FROM anki_cards c JOIN anki_decks d ON d.id IN (c.deck_id, c.orig_deck_id)"
        "  WHERE c.deleted_at IS NULL AND d.deleted_at IS NOT NULL"
        " UNION ALL SELECT 'deck', d.id FROM anki_decks d JOIN anki_decks p ON p.id = d.parent_id"
        "  WHERE d.deleted_at IS NULL AND p.deleted_at IS NOT NULL")
    return {(r["kind"], r["id"]) for r in cur.fetchall()}


def _refuse_if_deletion_pending(cur: Any, card_ids: list[int]) -> None:
    """Recusar se algum desses cards foi apagado por uma exclusão que ainda dá para desfazer.

    Mexer nele agora deixaria o Desfazer daquela exclusão em conflito para sempre.
    """
    cur.execute(
        """
        SELECT 1 FROM anki_cards c
          JOIN anki_note_revisions r ON r.status = 'applied' AND (
               (r.reason = 'deck_delete' AND r.before_json->'cards' @> to_jsonb(c.id))
            OR (r.reason = 'note_delete' AND r.note_id = c.note_id AND EXISTS (
                    SELECT 1 FROM jsonb_array_elements(r.before_json->'cards') e
                     WHERE (e->>'id')::bigint = c.id AND NOT (e->>'deleted')::boolean))
            OR (r.reason = 'bulk_delete' AND jsonb_exists(r.before_json->'cards', c.id::text))
            OR (r.reason = 'notetype_update' AND r.applied_at = c.deleted_at
                AND r.after_json->'removed' @> to_jsonb(c.id)))
         WHERE c.id = ANY(%s) AND c.deleted_at IS NOT NULL LIMIT 1
        """,
        (card_ids,))
    if cur.fetchone():
        raise _conflict("Um card foi apagado depois (com a nota, o baralho ou um template); "
                        "desfaça essa exclusão antes.")


def _undo(revision_id: int, prefix: str, revert: Callable[[Any, Mapping[str, Any]], dict]) -> dict:
    """Travar a ação, reconhecer a repetição, conferir se há ação mais nova e reverter.

    Args:
        revision_id: Ação a desfazer.
        prefix: Início do ``reason`` aceito (``notetype_``, ``preset_`` ou ``deck_``).
        revert: Função que confere e devolve o estado anterior; retorna o que vai na resposta.

    Returns:
        ``{"status": "ok", "duplicate", "revision_id", "action", ...}``, ``conflict`` ou erro.
    """
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            cur.execute("SELECT * FROM anki_note_revisions WHERE id = %s AND starts_with(reason, %s) FOR UPDATE",
                        (revision_id, prefix))
            log = cur.fetchone()
            if not log:
                raise tools._Fail("Ação não encontrada.")  # noqa: SLF001
            duplicate = log["status"] == "reverted"
            if not duplicate:
                cur.execute(
                    "SELECT 1 FROM anki_note_revisions WHERE id > %s AND status = 'applied' AND starts_with(reason, %s)"
                    " AND COALESCE(before_json->>'id', notetype_id::text) = %s LIMIT 1",
                    (revision_id, prefix, str(log["before_json"].get("id", log["notetype_id"]))))
                if cur.fetchone():
                    raise _conflict("Há uma ação mais nova sobre isso; desfaça a mais nova primeiro.")
            before = _orphans(cur)
            extra = revert(cur, {**log, "duplicate": duplicate})
            if _orphans(cur) - before:  # a exceção desfaz a transação inteira
                raise _conflict("Há um baralho apagado no caminho; desfaça a exclusão dele antes.")
            if not duplicate:
                cur.execute("UPDATE anki_note_revisions SET status = 'reverted', reverted_at = NOW() WHERE id = %s",
                            (revision_id,))
            return {"status": "ok", "duplicate": duplicate, "revision_id": revision_id,
                    "action": log["reason"].split("_", 1)[1], **extra}
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    except psycopg2.errors.UniqueViolation:
        return tools._err("O nome antigo já está em uso; não é seguro desfazer.", "conflict")  # noqa: SLF001


# ── modelos ──────────────────────────────────────────────────────────────────────────────────────────────────

def undo_notetype_action(revision_id: int) -> dict:
    """Desfazer a criação, edição ou exclusão de um tipo de nota.

    Args:
        revision_id: O ``revision_id`` devolvido pela ação.

    Returns:
        ``{"status": "ok", "duplicate", "revision_id", "action", "notetype_id", "notetype" (None = apagado)}``,
        ``conflict`` ou erro.
    """
    return _undo(revision_id, "notetype_", _revert_notetype)


def _revert_notetype(cur: Any, log: Mapping[str, Any]) -> dict:
    """Conferir e devolver o tipo de nota (e os cards dele) ao estado anterior."""
    notetype_id, before, after = log["notetype_id"], log["before_json"], log["after_json"]
    if not log["duplicate"]:
        cur.execute("SELECT * FROM anki_notetypes WHERE id = %s FOR UPDATE", (notetype_id,))
        current = cur.fetchone()
        state = tools._notetype_state(current)  # noqa: SLF001
        if tools._comparable(state) != tools._comparable(after["state"]):  # noqa: SLF001
            raise _conflict()
        if log["reason"] == "notetype_create":
            cur.execute("SELECT 1 FROM anki_notes WHERE notetype_id = %s AND deleted_at IS NULL LIMIT 1", (notetype_id,))
            if cur.fetchone():
                raise _conflict("Já existem notas usando esse tipo; não dá mais para desfazer a criação dele.")
            # Desfazer a criação não tem volta: uma nota apagada ainda recuperável ficaria presa.
            cur.execute("SELECT 1 FROM anki_note_revisions r JOIN anki_notes n ON " + _NOTE_DELETED +
                        " WHERE n.notetype_id = %s LIMIT 1",
                        (notetype_id,))
            if cur.fetchone():
                raise _conflict("Há notas apagadas desse tipo que ainda podem voltar; use Apagar no tipo de nota (tem Desfazer).")
            cur.execute("UPDATE anki_notetypes SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (notetype_id,))
        elif log["reason"] == "notetype_delete":
            cur.execute("UPDATE anki_notetypes SET deleted_at = NULL, updated_at = NOW() WHERE id = %s", (notetype_id,))
        else:
            _revert_notetype_update(cur, log, current)
    return {"notetype_id": notetype_id, "notetype": tools._notetype_out(cur, notetype_id)}  # noqa: SLF001


def _revert_notetype_update(cur: Any, log: Mapping[str, Any], current: Mapping[str, Any]) -> None:
    """Voltar campos/templates/CSS, migrar as notas de volta e desfazer os cards criados ou removidos."""
    notetype_id, before, after = log["notetype_id"], log["before_json"], log["after_json"]
    old = before["state"]
    live = tools._live_notes(cur, notetype_id)  # noqa: SLF001
    created, removed = after.get("created") or [], after.get("removed") or []
    freed = after.get("freed") or {}
    _refuse_if_deletion_pending(cur, created + [int(i) for i in freed])
    if len(old["templates"]) < len(after["state"]["templates"]) or created:
        cur.execute(
            "SELECT c.id, c.template_ord, c.reps, c.queue, c.flag, EXISTS (SELECT 1 FROM anki_revlog r"
            " WHERE r.card_id = c.id AND r.undone_at IS NULL AND r.id > %s) AS studied FROM anki_cards c"
            " WHERE c.note_id = ANY(%s) AND c.deleted_at IS NULL",
            (after.get("revlog_mark", 0), [n["id"] for n in live]))
        for card in cur.fetchall():
            mine = card["id"] in created
            if not mine and card["template_ord"] >= len(old["templates"]):
                raise _conflict("Há notas mais novas usando o template; não é seguro desfazer.")
            if mine and (card["studied"] or card["reps"] or card["flag"] or card["queue"] != "new"):
                raise _conflict("Um card criado por essa mudança já foi usado; não é seguro desfazer.")
        # ``reverted_at`` recebe o mesmo NOW(): é assim que ``_new_ords`` sabe que esses cards podem voltar.
        cur.execute("UPDATE anki_cards SET deleted_at = NOW(), updated_at = NOW() WHERE id = ANY(%s)"
                    " AND deleted_at IS NULL", (created,))
    # A linha reaproveitada volta a ser o card antigo, apagado, com o agendamento que tinha.
    for card_id, state in freed.items():
        tools._update_row(cur, "anki_cards", int(card_id), state)  # noqa: SLF001
    if removed:
        cur.execute("SELECT 1 FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id"
                    " JOIN anki_note_revisions r ON " + _NOTE_DELETED + " WHERE c.id = ANY(%s) LIMIT 1", (removed,))
        if cur.fetchone():
            raise _conflict("Uma nota foi apagada depois; desfaça a exclusão dela antes.")
        # Nota apagada sem exclusão a desfazer (criação desfeita): o card dela continua apagado.
        cur.execute("UPDATE anki_cards c SET deleted_at = NULL, updated_at = NOW() FROM anki_notes n"
                    " WHERE n.id = c.note_id AND n.deleted_at IS NULL AND c.id = ANY(%s) AND c.deleted_at = %s",
                    (removed, log["applied_at"]))
    sticky = {f["name"]: f.get("sticky", False) for f in current["fields"]}
    renames = {new: old_name for old_name, new in (before.get("renames") or {}).items()}
    fields = [{**f, "sticky": sticky.get(before.get("renames", {}).get(f["name"], f["name"]), f.get("sticky", False))}
              for f in old["fields"]]
    row = tools._update_row(cur, "anki_notetypes", notetype_id, {  # noqa: SLF001
        "name": old["name"], "css": old["css"], "lang": old["lang"], "sort_field_idx": old["sort_field_idx"],
        "fields": psycopg2.extras.Json(fields), "templates": psycopg2.extras.Json(old["templates"])})
    if old["fields"] != after["state"]["fields"] or old["sort_field_idx"] != after["state"]["sort_field_idx"]:
        tools._rewrite_notes(cur, row, renames)  # noqa: SLF001


# ── presets ──────────────────────────────────────────────────────────────────────────────────────────────────

def undo_preset_action(revision_id: int) -> dict:
    """Desfazer a edição ou exclusão de um preset.

    Args:
        revision_id: O ``revision_id`` devolvido pela ação.

    Returns:
        ``{"status": "ok", "duplicate", "revision_id", "action", "preset"}``, ``conflict`` ou erro.
    """
    return _undo(revision_id, "preset_", _revert_preset)


def _adapt(column: str, value: Any) -> Any:
    """``easy_days`` é JSONB; as demais colunas o psycopg2 converte sozinho."""
    return psycopg2.extras.Json(value) if column == "easy_days" else value


def _revert_preset(cur: Any, log: Mapping[str, Any]) -> dict:
    """Conferir e devolver o preset ao estado anterior."""
    preset_id, before = log["before_json"]["id"], log["before_json"]
    cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s FOR UPDATE", (preset_id,))
    current = cur.fetchone()
    if not log["duplicate"]:
        if log["reason"] == "preset_update":
            done = log["after_json"]["values"]
            if not current or any(tools._ser(current[c]) != v for c, v in done.items()):  # noqa: SLF001
                raise _conflict()
            tools._update_row(cur, "anki_deck_presets", preset_id,  # noqa: SLF001
                              {c: _adapt(c, v) for c, v in before["values"].items()})
        else:
            row = before["row"]
            query = sql.SQL("INSERT INTO anki_deck_presets ({}) VALUES ({})").format(
                sql.SQL(", ").join(sql.Identifier(c) for c in row),
                sql.SQL(", ").join(sql.Placeholder() for _ in row))
            cur.execute(query, [_adapt(c, v) for c, v in row.items()])
            cur.execute("UPDATE anki_decks SET preset_id = %s WHERE id = ANY(%s) AND preset_id = %s",
                        (preset_id, before["decks"], tools._default_preset_id(cur)))  # noqa: SLF001
    cur.execute("SELECT * FROM anki_deck_presets WHERE id = %s", (preset_id,))
    return {"preset": tools._ser(cur.fetchone())}  # noqa: SLF001


# ── baralhos ─────────────────────────────────────────────────────────────────────────────────────────────────

def undo_deck_action(revision_id: int) -> dict:
    """Desfazer a edição (nome, preset, "só hoje"...) ou a exclusão de um baralho.

    Args:
        revision_id: O ``revision_id`` devolvido pela ação.

    Returns:
        ``{"status": "ok", "duplicate", "revision_id", "action", "deck"}``, ``conflict`` ou erro.
    """
    return _undo(revision_id, "deck_", _revert_deck)


def _revert_deck(cur: Any, log: Mapping[str, Any]) -> dict:
    """Conferir e devolver os baralhos ao estado anterior."""
    if not log["duplicate"]:
        if log["reason"].startswith("deck_filtered_"):
            filtered.revert(cur, log)
        else:
            (_revert_deck_delete if log["reason"] == "deck_delete" else _revert_deck_update)(cur, log)
    cur.execute("SELECT * FROM anki_decks WHERE id = %s AND deleted_at IS NULL", (log["before_json"]["id"],))
    return {"deck": tools._ser(cur.fetchone())}  # noqa: SLF001


def _revert_deck_update(cur: Any, log: Mapping[str, Any]) -> None:
    """Voltar as colunas mudadas e apagar os baralhos criados pela ação que continuam vazios."""
    before, after = log["before_json"], log["after_json"]
    cur.execute("SELECT id FROM anki_decks ORDER BY id FOR NO KEY UPDATE")
    current = tools._deck_snapshot(cur)  # noqa: SLF001
    ids = [int(i) for i in after["decks"]]
    for item, done in after["decks"].items():
        if current[int(item)]["deleted_at"] is not None and "deleted_at" not in done:
            raise _conflict("Esse baralho foi apagado depois; desfaça a exclusão dele antes.")
        if any(current[int(item)][c] != v for c, v in done.items()):
            raise _conflict()
        new_name = done.get("name")
        # Um subbaralho criado depois ficaria órfão no nome antigo.
        if new_name and any(r["deleted_at"] is None and r["name"].startswith(new_name + "::")
                            and i not in ids and i not in before["created"] for i, r in current.items()):
            raise _conflict("Há subbaralhos criados depois; mova ou apague antes de desfazer.")
    for item, values in before["decks"].items():
        tools._update_row(cur, "anki_decks", int(item), values)  # noqa: SLF001
    for deck_id in sorted(before["created"], reverse=True):  # filhos primeiro
        # Só sai o que nada cita: um card ou subbaralho apagado ainda pode voltar, e precisaria do pai vivo.
        cur.execute(
            "UPDATE anki_decks d SET deleted_at = NOW(), updated_at = NOW() WHERE d.id = %s"
            " AND NOT EXISTS (SELECT 1 FROM anki_cards c WHERE d.id IN (c.deck_id, c.orig_deck_id))"
            " AND NOT EXISTS (SELECT 1 FROM anki_decks f WHERE f.parent_id = d.id"
            "                 AND NOT (f.id = ANY(%s) AND f.deleted_at IS NOT NULL))",
            (deck_id, before["created"]))


def _revert_deck_delete(cur: Any, log: Mapping[str, Any]) -> None:
    """Trazer de volta só o que aquela exclusão apagou."""
    before, stamp = log["before_json"], log["applied_at"]
    decks, cards = before["decks"], before["cards"]
    cur.execute("SELECT id, parent_id, deleted_at FROM anki_decks WHERE id = ANY(%s) ORDER BY id FOR NO KEY UPDATE",
                (decks,))
    rows = cur.fetchall()
    if len(rows) != len(decks) or any(r["deleted_at"] not in (None, stamp) for r in rows):
        raise _conflict()
    parents = [r["parent_id"] for r in rows if r["parent_id"] is not None and r["parent_id"] not in decks]
    cur.execute("SELECT 1 FROM anki_decks WHERE id = ANY(%s) AND deleted_at IS NOT NULL LIMIT 1", (parents,))
    if cur.fetchone():
        raise _conflict("O baralho pai foi apagado depois; desfaça a exclusão dele antes.")
    cur.execute("SELECT 1 FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id"
                " JOIN anki_note_revisions r ON " + _NOTE_DELETED + " AND r.applied_at >= %s"
                " WHERE c.id = ANY(%s) LIMIT 1", (stamp, cards))
    if cur.fetchone():
        raise _conflict("Uma nota desse baralho foi apagada depois; desfaça a exclusão dela antes.")
    cur.execute("SELECT 1 FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id"
                " JOIN anki_notetypes t ON t.id = n.notetype_id WHERE c.id = ANY(%s) AND t.kind = 'standard'"
                " AND c.template_ord >= jsonb_array_length(t.templates) LIMIT 1", (cards,))
    if cur.fetchone():
        raise _conflict("Um tipo de nota perdeu um template depois; desfaça essa mudança antes.")
    cur.execute("UPDATE anki_decks SET deleted_at = NULL, updated_at = NOW() WHERE id = ANY(%s)", (decks,))
    cur.execute("UPDATE anki_cards c SET deleted_at = NULL, updated_at = NOW() FROM anki_notes n"
                " WHERE n.id = c.note_id AND n.deleted_at IS NULL AND c.id = ANY(%s) AND c.deleted_at = %s",
                (cards, stamp))
