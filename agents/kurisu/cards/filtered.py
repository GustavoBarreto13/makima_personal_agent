"""Baralhos filtrados e estudo personalizado (spec 089, T044).

Um baralho filtrado **pega cards emprestados**: ``deck_id`` passa a ser o filtrado e ``orig_deck_id`` guarda
de onde o card veio. Esvaziar, reconstruir ou apagar o filtrado devolve cada card para casa; nenhum card é
apagado e o agendamento e o histórico não são tocados. Cada ação grava o lugar de antes e de depois em
``anki_note_revisions`` (``reason`` = ``deck_filtered_*``) e é desfeita pelo mesmo Desfazer dos baralhos.

Usage:
    >>> from agents.kurisu.cards import filtered
    >>> filtered.create_filtered("Foco", shortcut="forgotten", days=7)  # doctest: +SKIP
    >>> filtered.empty_filtered(3)  # doctest: +SKIP
"""

from __future__ import annotations

from typing import Any, Mapping

import psycopg2
from psycopg2 import sql

from agents.kurisu.cards import browser, tools

MAX_FILTERED = 9999
SHORTCUTS = ("forgotten", "tag", "extra_new")


def _literal(text: str) -> str:
    """Escapar um texto para a busca: coringas e aspas valem como texto comum."""
    for char in ('\\', '"', '*', '_'):
        text = text.replace(char, "\\" + char)
    return text


def _shortcut_query(cur: Any, shortcut: str, deck_id: int | None, tag: str | None, days: int) -> str:
    """Traduzir um atalho de estudo personalizado para a busca do navegador."""
    if shortcut not in SHORTCUTS:
        raise tools._Fail("Atalho desconhecido.")  # noqa: SLF001
    if shortcut == "forgotten":
        parts = [f"rated:{tools._int_between(days, 1, 365, 'Os dias vão de 1 a 365.')}:1"]  # noqa: SLF001
    elif shortcut == "tag":
        if not tag or not tag.strip():
            raise tools._Fail("Informe a etiqueta.")  # noqa: SLF001
        parts = [f'tag:"{_literal(tag.strip())}"']
    else:
        parts = ["is:new"]
    if deck_id is not None:
        cur.execute("SELECT name FROM anki_decks WHERE id = %s AND deleted_at IS NULL AND NOT is_filtered", (deck_id,))
        row = cur.fetchone()
        if not row:
            raise tools._Fail("Baralho não encontrado.")  # noqa: SLF001
        parts.append(f'deck:"{_literal(row["name"])}"')
    return " ".join(parts)


def _place(cur: Any, card_ids: list[int]) -> dict[str, list]:
    """``{card: [deck_id, orig_deck_id]}`` dos cards pedidos (chaves em texto, vão para JSON)."""
    cur.execute("SELECT id, deck_id, orig_deck_id FROM anki_cards WHERE id = ANY(%s)", (card_ids,))
    return {str(r["id"]): [r["deck_id"], r["orig_deck_id"]] for r in cur.fetchall()}


def _lent(cur: Any, deck_id: int) -> list[dict]:
    """Cards que estão no filtrado agora (inclusive apagados: eles também voltam para casa)."""
    cur.execute("SELECT id, note_id FROM anki_cards WHERE deck_id = %s AND orig_deck_id IS NOT NULL", (deck_id,))
    return cur.fetchall()


def send_home(cur: Any, deck_id: int) -> int:
    """Devolver ao baralho de origem tudo que está no filtrado, sem mexer no agendamento."""
    cur.execute("UPDATE anki_cards SET deck_id = orig_deck_id, orig_deck_id = NULL, updated_at = NOW()"
                " WHERE deck_id = %s AND orig_deck_id IS NOT NULL", (deck_id,))
    return cur.rowcount


def _candidates(cur: Any, query: str, limit: int, deck_id: int | None) -> list[dict]:
    """Cards que a busca pode pegar: vivos, ativos e ainda não emprestados a outro filtrado."""
    where, params = browser._filter(cur, query, None)  # noqa: SLF001
    cur.execute(
        sql.SQL("SELECT c.id, c.note_id") + browser._FROM + where  # noqa: SLF001
        + sql.SQL(" AND c.queue NOT IN ('suspended', 'user_buried', 'sched_buried')"
                  " AND (c.deck_id = %s OR (c.orig_deck_id IS NULL AND NOT d.is_filtered))"
                  " ORDER BY c.due_at NULLS LAST, c.due_order, c.id LIMIT %s"),
        [*params, deck_id, limit])
    return cur.fetchall()


def _fill(cur: Any, deck_id: int, query: str, limit: int) -> list[int]:
    """Esvaziar o filtrado e enchê-lo de novo; devolve os ids de todos os cards que podem ter mudado.

    Trava na ordem do módulo (baralhos → tipos → notas → cards) e escolhe de novo depois de travar.
    """
    old = _lent(cur, deck_id)
    found = _candidates(cur, query, limit, deck_id)
    browser._lock(cur, sorted({r["note_id"] for r in old + found}), [deck_id])  # noqa: SLF001
    touched = [r["id"] for r in old + found]
    before = _place(cur, touched)
    send_home(cur, deck_id)
    chosen = [r["id"] for r in _candidates(cur, query, limit, deck_id) if str(r["id"]) in before]
    cur.execute("UPDATE anki_cards SET orig_deck_id = deck_id, deck_id = %s, updated_at = NOW() WHERE id = ANY(%s)",
                (deck_id, chosen))
    return touched


def _settings(deck: Mapping[str, Any]) -> dict:
    """As colunas do filtrado que o Desfazer devolve."""
    return {c: deck[c] for c in ("filter_query", "filter_limit", "filter_reschedule")}


def _log(cur: Any, action: str, deck_id: int, before: dict, cards_before: dict, cards_after: dict,
         request: str, summary: dict, op_id: str | None = None) -> dict:
    """Gravar só o que mudou; repetir um pedido sem efeito devolve o ``revision_id`` anterior."""
    moved = [i for i, v in cards_after.items() if cards_before.get(i) != v]
    cur.execute("SELECT * FROM anki_decks WHERE id = %s", (deck_id,))
    deck = cur.fetchone()
    if not moved and before.get("deck") == _settings(deck):
        previous = tools._repeated_change(cur, "deck_", deck_id, request)  # noqa: SLF001
        return {"revision_id": previous, "duplicate": previous is not None}
    revision_id = tools._log_action(  # noqa: SLF001
        cur, f"deck_filtered_{action}", {"id": deck_id, **before, "cards": {i: cards_before[i] for i in moved}},
        {"id": deck_id, "cards": {i: cards_after[i] for i in moved}, "request": request, "summary": summary},
        op_id=op_id)
    return {"revision_id": revision_id, "duplicate": False}


def _result(cur: Any, deck_id: int, **extra: Any) -> dict:
    """Resposta padrão: o baralho como ficou e o que a ação fez."""
    cur.execute("SELECT * FROM anki_decks WHERE id = %s", (deck_id,))
    return {"status": "ok", "deck": tools._ser(cur.fetchone()), **extra}  # noqa: SLF001


def _lock_all_decks(cur: Any) -> None:
    """Travar todos os baralhos numa passada só, por id (são poucos).

    Travar primeiro o filtrado e depois as origens quebraria a ordem por id e permitiria deadlock.
    """
    cur.execute("SELECT id FROM anki_decks ORDER BY id FOR NO KEY UPDATE")


def _find_filtered(cur: Any, deck_id: int) -> dict | None:
    """Travar os baralhos e devolver o filtrado vivo, ou ``None``."""
    _lock_all_decks(cur)
    cur.execute("SELECT * FROM anki_decks WHERE id = %s AND deleted_at IS NULL AND is_filtered", (deck_id,))
    return cur.fetchone()


def _lock_filtered(cur: Any, deck_id: int) -> dict:
    """Como :func:`_find_filtered`, recusando quando o filtrado não existe."""
    deck = _find_filtered(cur, deck_id)
    if not deck:
        raise tools._Fail("Baralho filtrado não encontrado.")  # noqa: SLF001
    return deck


@tools._reject_nul  # noqa: SLF001
def create_filtered(name: str, query: str | None = None, shortcut: str | None = None, deck_id: int | None = None,
                    tag: str | None = None, days: int = 7, limit: int = 100, reschedule: bool = True,
                    client_op_id: str | None = None) -> dict:
    """Criar um baralho filtrado e encher com os cards da busca (ou de um atalho).

    Args:
        name: Nome do baralho (sem ``::``).
        query: Busca no formato do navegador (``""`` pega tudo). Use ``query`` **ou** ``shortcut``.
        shortcut: ``forgotten`` (errados nos últimos ``days`` dias), ``tag`` (por etiqueta) ou ``extra_new``.
        deck_id: Com atalho, restringe a um baralho (e filhos).
        tag: Etiqueta do atalho ``tag``.
        days: Janela do atalho ``forgotten``.
        limit: Máximo de cards (1 a 9999).
        reschedule: ``False`` é só treino: responder não muda o agendamento.
        client_op_id: UUID do pedido; repeti-lo não cria duas vezes.

    Returns:
        ``{"status": "ok", "duplicate", "deck", "cards", "revision_id"}`` ou erro.
    """
    try:
        clean = tools._valid_deck_name(name)  # noqa: SLF001
        if "::" in clean:
            raise tools._Fail("Um baralho filtrado não fica dentro de outro.")  # noqa: SLF001
        if (query is None) == (shortcut is None):
            raise tools._Fail("Informe a busca ou um atalho (um dos dois).")  # noqa: SLF001
        limit = tools._int_between(limit, 1, MAX_FILTERED, f"O limite vai de 1 a {MAX_FILTERED}.")  # noqa: SLF001
        request = tools._fingerprint("filtered", clean, query, shortcut, deck_id, tag, days, limit, reschedule)  # noqa: SLF001
        op_id = tools._valid_op_id(client_op_id)  # noqa: SLF001
        with tools._cursor() as cur:  # noqa: SLF001
            if op_id is not None:
                log = tools._find_op(cur, op_id, request)  # noqa: SLF001
                if log:
                    return _result(cur, log["after_json"]["id"], duplicate=True, revision_id=log["id"],
                                   **log["after_json"]["summary"])
            if query is None:
                query = _shortcut_query(cur, shortcut, deck_id, tag, days)
            _lock_all_decks(cur)
            cur.execute("SELECT * FROM anki_decks WHERE name = %s", (clean,))
            old = cur.fetchone()
            if old and not (old["is_filtered"] and old["deleted_at"]):
                raise tools._Fail("Já existe um baralho com esse nome.")  # noqa: SLF001
            if old:  # filtrado apagado: o nome é único, então ele é reaproveitado
                new_id = old["id"]
                cur.execute("UPDATE anki_decks SET deleted_at = NULL, filter_query = %s, filter_limit = %s,"
                            " filter_reschedule = %s, updated_at = NOW() WHERE id = %s",
                            (query, limit, bool(reschedule), new_id))
            else:
                cur.execute("INSERT INTO anki_decks (name, preset_id, is_filtered, filter_query, filter_limit,"
                            " filter_reschedule, rag_indexed) VALUES (%s, %s, TRUE, %s, %s, %s, FALSE) RETURNING id",
                            (clean, tools._default_preset_id(cur), query, limit, bool(reschedule)))  # noqa: SLF001
                new_id = cur.fetchone()["id"]
            touched = _fill(cur, new_id, query, limit)
            cards_after = _place(cur, touched)
            count = len(_lent(cur, new_id))
            # "Antes" de um card recém-emprestado é a casa dele.
            before_cards = {i: [v[1] or v[0], None] for i, v in cards_after.items()}
            logged = _log(cur, "create", new_id, {}, before_cards, cards_after, request, {"cards": count}, op_id)
            return _result(cur, new_id, cards=count, **logged)
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    except psycopg2.errors.UniqueViolation:  # outro pedido criou o mesmo nome agora há pouco
        return tools._err("Já existe um baralho com esse nome.")  # noqa: SLF001
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001


@tools._reject_nul  # noqa: SLF001
def rebuild_filtered(deck_id: int, query: str | None = None, limit: int | None = None,
                     reschedule: bool | None = None) -> dict:
    """Reconstruir: devolver tudo e buscar de novo (opcionalmente com outra busca, limite ou modo).

    Args:
        deck_id: Baralho filtrado.
        query: Nova busca (``None`` mantém).
        limit: Novo limite (``None`` mantém).
        reschedule: Novo modo (``None`` mantém).

    Returns:
        ``{"status": "ok", "duplicate", "deck", "cards", "returned", "revision_id"}`` ou erro.
    """
    try:
        if limit is not None:
            limit = tools._int_between(limit, 1, MAX_FILTERED, f"O limite vai de 1 a {MAX_FILTERED}.")  # noqa: SLF001
        with tools._cursor() as cur:  # noqa: SLF001
            deck = _lock_filtered(cur, deck_id)
            before = {"deck": _settings(deck)}
            new = {"filter_query": deck["filter_query"] if query is None else query,
                   "filter_limit": limit or deck["filter_limit"] or 100,
                   "filter_reschedule": deck["filter_reschedule"] if reschedule is None else bool(reschedule)}
            was = {r["id"] for r in _lent(cur, deck_id)}
            old_places = _place(cur, list(was))
            tools._update_row(cur, "anki_decks", deck_id, new)  # noqa: SLF001
            touched = _fill(cur, deck_id, new["filter_query"] or "", new["filter_limit"])
            after = _place(cur, touched)
            before_cards = {i: old_places.get(i, [v[1] or v[0], None]) for i, v in after.items()}
            count = len(_lent(cur, deck_id))
            returned = sum(after[i][0] != deck_id for i in old_places)
            request = tools._fingerprint("rebuild", deck_id, new)  # noqa: SLF001
            summary = {"cards": count, "returned": returned}
            return _result(cur, deck_id, **summary,
                           **_log(cur, "rebuild", deck_id, before, before_cards, after, request, summary))
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001
    except ValueError as exc:
        return tools._err(str(exc))  # noqa: SLF001


def _take_back(cur: Any, deck: Mapping[str, Any]) -> tuple[dict, dict]:
    """Travar e devolver os cards emprestados; retorna o lugar de antes e o de depois."""
    lent = _lent(cur, deck["id"])
    browser._lock(cur, sorted({r["note_id"] for r in lent}), [deck["id"]])  # noqa: SLF001
    ids = [r["id"] for r in _lent(cur, deck["id"])]
    before = _place(cur, ids)
    send_home(cur, deck["id"])
    return before, _place(cur, ids)


def empty_filtered(deck_id: int) -> dict:
    """Esvaziar: cada card volta para o baralho de origem; o filtrado continua existindo.

    Args:
        deck_id: Baralho filtrado.

    Returns:
        ``{"status": "ok", "duplicate", "deck", "returned", "revision_id"}`` ou erro.
    """
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            deck = _lock_filtered(cur, deck_id)
            before, after = _take_back(cur, deck)
            request = tools._fingerprint("empty", deck_id)  # noqa: SLF001
            summary = {"returned": len(after)}
            return _result(cur, deck_id, **summary, **_log(cur, "empty", deck_id, {"deck": _settings(deck)},
                                                           before, after, request, summary))
    except tools._Fail as fail:  # noqa: SLF001
        return tools._err(fail.message, fail.status)  # noqa: SLF001


def delete_in(cur: Any, deck_id: int) -> dict:
    """Apagar um filtrado (chamado por ``tools.delete_deck``): os cards voltam para casa, nenhum é apagado."""
    deck = _find_filtered(cur, deck_id)
    if not deck:  # outro pedido apagou primeiro: devolve o mesmo revision_id para o Desfazer
        return tools._repeated_delete(cur, "deck_filtered_delete", deck_id, "Baralho não encontrado.")  # noqa: SLF001
    before, after = _take_back(cur, deck)
    cur.execute("UPDATE anki_decks SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (deck_id,))
    revision_id = tools._log_action(  # noqa: SLF001
        cur, "deck_filtered_delete", {"id": deck_id, "name": deck["name"], "deck": _settings(deck), "cards": before},
        {"id": deck_id, "cards": after})
    return {"status": "ok", "duplicate": False, "decks": 1, "cards": 0, "returned": len(after),
            "revision_id": revision_id}


def revert(cur: Any, log: Mapping[str, Any]) -> None:
    """Desfazer uma ação de filtrado (chamado pelo Desfazer de baralhos, já com a ação travada).

    Só volta o card que continua onde a ação o deixou: quem já foi respondido, movido ou apagado depois
    fica como está, então nada é revivido nem sobrescrito.
    """
    action = log["reason"].removeprefix("deck_filtered_")
    before, after = log["before_json"], log["after_json"]
    deck_id = before["id"]
    _lock_all_decks(cur)
    cur.execute("SELECT * FROM anki_decks WHERE id = %s", (deck_id,))
    deck = cur.fetchone()
    if action != "delete" and deck["deleted_at"] is not None:
        raise tools._Fail("Esse baralho foi apagado depois; desfaça a exclusão dele antes.", "conflict")  # noqa: SLF001
    if action == "delete":
        # Nome ocupado por outro baralho: a restrição de unicidade vira ``conflict`` no Desfazer.
        cur.execute("UPDATE anki_decks SET name = %s, deleted_at = NULL, updated_at = NOW() WHERE id = %s",
                    (before["name"], deck_id))
    ids = [int(i) for i in after["cards"]] + [r["id"] for r in _lent(cur, deck_id)]
    cur.execute("SELECT DISTINCT note_id FROM anki_cards WHERE id = ANY(%s)", (ids,))
    browser._lock(cur, sorted(r["note_id"] for r in cur.fetchall()), [deck_id])  # noqa: SLF001
    if action == "create":
        send_home(cur, deck_id)
        cur.execute("UPDATE anki_decks SET deleted_at = NOW(), updated_at = NOW() WHERE id = %s", (deck_id,))
        return
    for item, done in after["cards"].items():
        target, origin = before["cards"][item]
        # O destino precisa estar vivo: o próprio filtrado, ou um baralho comum que não foi apagado.
        cur.execute(
            "UPDATE anki_cards c SET deck_id = %s, orig_deck_id = %s, updated_at = NOW() FROM anki_decks d"
            " WHERE c.id = %s AND c.deleted_at IS NULL AND c.deck_id = %s AND c.orig_deck_id IS NOT DISTINCT FROM %s"
            " AND d.id = %s AND d.deleted_at IS NULL",
            (target, origin, int(item), done[0], done[1], origin or target))
    if action == "rebuild":
        tools._update_row(cur, "anki_decks", deck_id, before["deck"])  # noqa: SLF001
