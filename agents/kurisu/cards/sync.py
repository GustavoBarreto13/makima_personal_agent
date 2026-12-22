"""Sincronização offline dos flashcards (spec 089 T050): envio de revisões e download do que mudou.

O aparelho guarda cada resposta dada sem internet com um ``client_rev_id`` (UUID). No envio:

* UUID já gravado → ``duplicate`` (reenviar o lote é sempre seguro);
* revisão mais nova que tudo no servidor → aplicada como uma resposta normal;
* revisão concorrente (outro aparelho respondeu depois, ou o card foi suspenso/enterrado) → o
  histórico do card é refeito na ordem de ``reviewed_at`` (*replay*);
* card apagado, ou resposta anterior ao último Esquecer/Reagendar (``anki_cards.manual_at``) → só entra
  no histórico (``logged``) e nunca mais participa de um replay.

Usage:
    from agents.kurisu.cards import sync
    sync.push([{"client_rev_id": "...", "card_id": 1, "rating": 3, "reviewed_at": "2026-12-21T10:00:00-03:00"}])
    sync.pull(since=None)
"""

import uuid
from datetime import datetime
from typing import Any, Mapping, Sequence

import psycopg2.extras

from agents.kurisu.cards import schema as cards_schema
from agents.kurisu.cards import scheduler as sch
from agents.kurisu.cards import tools

MAX_BATCH = 500
MAX_PAGE = 2000
_STATE = ("queue", "step_index", "due_at", "interval_days", "stability", "difficulty", "last_review_at", "reps",
          "lapses")


# ── envio ────────────────────────────────────────────────────────────────────────────────────────────────────


def _moment(value: Any) -> datetime:
    """Converter texto ISO (ou ``datetime``) num instante com fuso; sem fuso é recusado."""
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(moment, datetime) or moment.tzinfo is None:
        raise ValueError("A data precisa ter fuso (ex.: 2026-12-21T10:00:00-03:00).")
    return moment


def _result(item: Mapping[str, Any], status: str, revlog_id: int | None = None, message: str | None = None) -> dict:
    """Linha da resposta para uma revisão enviada."""
    return {"client_rev_id": item["client_rev_id"], "card_id": item["card_id"], "status": status,
            "revlog_id": revlog_id, "message": message}


def push(reviews: Sequence[Mapping[str, Any]], now: datetime | None = None) -> dict:
    """Gravar as revisões feitas offline, sem duplicar e sem perder nenhuma.

    Cada card é uma transação: um item com problema não derruba os outros.

    Args:
        reviews: Itens com ``client_rev_id``, ``card_id``, ``rating`` (1–4), ``reviewed_at`` (com fuso)
            e ``duration_ms`` opcional.
        now: Instante do servidor; respostas "no futuro" (relógio adiantado) são trazidas para ele.

    Returns:
        ``{"status": "ok", "results": [...], "cards": [...]}`` na ordem enviada; ``results[].status`` é
        ``applied``, ``logged``, ``duplicate``, ``conflict``, ``rejected`` ou ``retry`` (enviar de novo).
    """
    if len(reviews) > MAX_BATCH:
        return tools._err(f"Envie no máximo {MAX_BATCH} revisões por vez.")  # noqa: SLF001
    server_now = tools._now(now)  # noqa: SLF001
    items = []
    try:
        for raw in reviews:
            if raw["rating"] not in (1, 2, 3, 4):
                raise ValueError("A nota precisa ser 1, 2, 3 ou 4.")
            items.append({
                "client_rev_id": str(uuid.UUID(str(raw["client_rev_id"]))), "card_id": int(raw["card_id"]),
                "rating": int(raw["rating"]), "reviewed_at": min(_moment(raw["reviewed_at"]), server_now),
                "duration_ms": max(0, min(int(raw.get("duration_ms") or 0), tools.MAX_ANSWER_MS)),
            })
    except (KeyError, ValueError, TypeError) as exc:
        return tools._err(f"Revisão inválida: {exc}")  # noqa: SLF001

    results: list[dict | None] = [None] * len(items)
    by_card: dict[int, list[int]] = {}
    for index, item in enumerate(items):
        by_card.setdefault(item["card_id"], []).append(index)
    cards = []
    try:
        tools._ensure_schema()  # noqa: SLF001
        for card_id, indexes in by_card.items():
            try:
                with tools._cursor() as cur:  # noqa: SLF001
                    done, card = _push_card(cur, card_id, [items[i] for i in indexes])
            except tools._Fail as fail:  # noqa: SLF001
                status = fail.status if fail.status in ("conflict", "retry") else "rejected"
                done = [_result(items[i], status, message=fail.message) for i in indexes]
                card = None
            for index, outcome in zip(indexes, done):
                results[index] = outcome
            if card:
                cards.append(tools._ser(card))  # noqa: SLF001
    except cards_schema.SchemaLockTimeout as exc:
        return {"status": "unavailable", "message": str(exc), "retry_after": exc.retry_after}
    return {"status": "ok", "results": results, "cards": cards}


def _push_card(cur: Any, card_id: int, items: list[dict]) -> tuple[list[dict], dict]:
    """Aplicar, dentro de uma transação, as revisões de um card; devolve os resultados e o card final."""
    cur.execute("SELECT note_id FROM anki_cards WHERE id = %s", (card_id,))
    owner = cur.fetchone()
    if not owner:
        raise tools._Fail("Card não encontrado.")  # noqa: SLF001
    tools._lock_decks(cur, owner["note_id"], [])  # noqa: SLF001
    tools._lock_note_cards(cur, owner["note_id"])  # noqa: SLF001
    rollover = tools._config(cur)["rollover_hour"]  # noqa: SLF001
    outcomes: dict[int, dict] = {}
    seen: dict[str, int] = {}
    pending: list[int] = []
    for index, item in enumerate(items):
        cur.execute("SELECT id, card_id, rating FROM anki_revlog WHERE client_rev_id = %s", (item["client_rev_id"],))
        earlier = cur.fetchone()
        previous = items[seen[item["client_rev_id"]]] if item["client_rev_id"] in seen else earlier
        if previous:
            same = previous["card_id"] == card_id and previous["rating"] == item["rating"]
            outcomes[index] = _result(item, "duplicate" if same else "conflict", earlier["id"] if earlier else None,
                                      None if same else "Esse client_rev_id já foi usado em outra revisão.")
        else:
            seen[item["client_rev_id"]] = index
            pending.append(index)
    pending.sort(key=lambda i: items[i]["reviewed_at"])

    while pending:
        item = items[pending[0]]
        # O enterro de um dia anterior ao da resposta já tinha acabado quando ela foi dada.
        tools._unbury(cur, sch.study_day(item["reviewed_at"], rollover))  # noqa: SLF001
        card, logs = _card_and_logs(cur, card_id)
        # A ação manual é um piso: o que foi respondido antes dela não desfaz a decisão da pessoa.
        by_hand = card["manual_at"] is not None and item["reviewed_at"] <= card["manual_at"]
        if card["deleted_at"] is not None or by_hand:
            outcomes[pending[0]] = _result(item, "logged", _insert_log(cur, card, item)["id"],
                                           "Guardada no histórico; o agendamento atual foi mantido.")
        elif card["queue"] in tools._ANSWERABLE and (not logs or item["reviewed_at"] > logs[-1]["reviewed_at"]):  # noqa: SLF001
            done = tools._apply_review(cur, card_id, item["rating"], item["client_rev_id"], item["duration_ms"],  # noqa: SLF001
                                       item["reviewed_at"])
            outcomes[pending[0]] = _result(item, "applied", done["revlog_id"])
        else:
            rows = _replay(cur, card, logs, [items[i] for i in pending], rollover)
            for index in pending:
                outcomes[index] = _result(items[index], "applied", rows[items[index]["client_rev_id"]])
            break
        pending.pop(0)

    cur.execute("SELECT * FROM anki_cards WHERE id = %s", (card_id,))
    return [outcomes[i] for i in range(len(items))], cur.fetchone()


def _card_and_logs(cur: Any, card_id: int) -> tuple[dict, list[dict]]:
    """Card atual e histórico ativo dele, do mais antigo para o mais novo."""
    cur.execute("SELECT * FROM anki_cards WHERE id = %s", (card_id,))
    card = cur.fetchone()
    cur.execute("SELECT * FROM anki_revlog WHERE card_id = %s AND undone_at IS NULL ORDER BY reviewed_at, id", (card_id,))
    return card, cur.fetchall()


def _insert_log(cur: Any, card: Mapping[str, Any], item: Mapping[str, Any]) -> dict:
    """Inserir a linha do histórico sem mexer no card (o Desfazer dela só a marca como desfeita)."""
    saved = {"card": tools._snapshot(card), "after": tools._after_snapshot(card)}  # noqa: SLF001
    # O card pode já ter sido esquecido; quem diz se a resposta foi uma revisão é o histórico anterior a ela
    # (intervalo de 1 dia ou mais). A estatística de retenção usa essa marca.
    cur.execute("SELECT interval_days FROM anki_revlog WHERE card_id = %s AND undone_at IS NULL"
                " AND review_type <> 'manual' AND reviewed_at < %s ORDER BY reviewed_at DESC, id DESC LIMIT 1",
                (card["id"], item["reviewed_at"]))
    earlier = cur.fetchone()
    last_interval = earlier["interval_days"] if earlier else 0
    saved["logged_review"] = last_interval >= 1
    cur.execute(
        """INSERT INTO anki_revlog (client_rev_id, card_id, deck_id, reviewed_at, rating, review_type, duration_ms,
                                    state_before_json, last_interval_days)
           VALUES (%s, %s, %s, %s, %s, 'manual', %s, %s, %s) ON CONFLICT (client_rev_id) DO NOTHING RETURNING *""",
        (item["client_rev_id"], card["id"], card["deck_id"], item["reviewed_at"], item["rating"], item["duration_ms"],
         psycopg2.extras.Json(saved), last_interval),
    )
    row = cur.fetchone()
    if not row:
        raise tools._Fail("Esse client_rev_id está sendo gravado agora. Envie de novo.", "retry")  # noqa: SLF001
    return row


def _replay(cur: Any, card: dict, logs: list[dict], items: list[dict], rollover: int) -> dict[str, int]:
    """Refazer o agendamento do card aplicando as revisões antigas e novas na ordem em que aconteceram.

    A base é o estado guardado antes da primeira revisão do servidor posterior à mais antiga das novas.
    Se não há nenhuma (card só suspenso ou enterrado), a base é o estado atual. Suspensão e enterro
    feitos à mão continuam valendo: só a fila "de volta" (``prev_queue``) muda.

    Returns:
        ``{client_rev_id: revlog_id}`` das revisões novas.
    """
    prev = (card["prev_queue"] or "new").split(":")
    held = card["queue"] == "suspended" or card["queue"].endswith("_buried")
    first = min(i["reviewed_at"] for i in items)
    # Linha "manual" só conta a história: não serve de base nem volta a agendar.
    scheduled = [log for log in logs if log["review_type"] != "manual"]
    later = next((log for log in scheduled
                  if log["reviewed_at"] > first and "card" in (log["state_before_json"] or {})), None)
    state = dict(card)
    if later:
        base = later["state_before_json"]["card"]
        state.update({k: base[k] for k in _STATE})
        for key in ("due_at", "last_review_at"):
            state[key] = datetime.fromisoformat(state[key]) if state[key] else None
    elif held:
        state["queue"] = prev[-1]

    new_rows = {i["client_rev_id"]: _insert_log(cur, card, i) for i in items}
    new_ids = {r["id"] for r in new_rows.values()}
    cur.execute("SELECT 1 FROM anki_decks WHERE id = %s AND is_filtered AND NOT filter_reschedule", (card["deck_id"],))
    preview = cur.fetchone() is not None
    # Em baralho de treino as respostas novas entram como "filtered", que o laço abaixo não reagenda.
    fresh = [{**r, "review_type": "filtered", "interval_days": card["interval_days"]} if preview else r
             for r in new_rows.values()]
    old = scheduled[scheduled.index(later):] if later else []
    chain = sorted([*old, *fresh], key=lambda r: (r["reviewed_at"], r["id"]))

    cur.execute("SELECT p.* FROM anki_decks d JOIN anki_deck_presets p ON p.id = d.preset_id WHERE d.id = %s",
                (tools._home(card),))  # noqa: SLF001
    preset = sch.PresetConfig.from_row(cur.fetchone())
    suspend_leech, leeched = False, False
    for log in chain:
        saved = {} if log["id"] in new_ids else dict(log["state_before_json"] or {})
        before = dict(state)
        # Resposta de treino (baralho filtrado sem reagendar) entra no histórico e não mexe no card.
        if log["review_type"] == "filtered":
            review_type, elapsed, interval = "filtered", log["elapsed_days"], log["interval_days"]
            leech = False
        else:
            out = sch.answer_card(sch.CardState.from_row(state), log["rating"], log["reviewed_at"], preset,
                                  rollover_hour=rollover)
            state.update({k: getattr(out, k) for k in _STATE})
            review_type, elapsed, leech = out.review_type, out.elapsed_days, out.leech
            interval = out.interval_days if out.queue == "review" else out.delay_seconds / sch.DAY_SECONDS
            if leech and preset.leech_action == "suspend":
                suspend_leech = True
        leeched = leeched or leech
        # Acertou no treino: o card emprestado volta para casa, como na resposta feita online.
        if (preview and log["id"] in new_ids and log["rating"] > 1 and state["orig_deck_id"] is not None):
            saved["lent"] = {"deck_id": state["deck_id"], "orig_deck_id": state["orig_deck_id"]}
            state["deck_id"], state["orig_deck_id"] = state["orig_deck_id"], None
        saved.update({"card": tools._snapshot(before), "after": tools._after_snapshot(state),  # noqa: SLF001
                      "after_card": tools._ser(state), "leech": leech})  # noqa: SLF001
        cur.execute(
            """UPDATE anki_revlog SET review_type = %s, interval_days = %s, last_interval_days = %s,
                      stability_before = %s, stability_after = %s, difficulty_before = %s, difficulty_after = %s,
                      elapsed_days = %s, state_before_json = %s WHERE id = %s""",
            (review_type, interval, before["interval_days"], before["stability"], state["stability"],
             before["difficulty"], state["difficulty"], elapsed, psycopg2.extras.Json(saved), log["id"]),
        )

    final = dict(state)
    if card["queue"] == "suspended":
        final["queue"], final["prev_queue"] = "suspended", ":".join([*prev[:-1], state["queue"]])
    elif held:
        final["queue"], final["prev_queue"] = card["queue"], state["queue"]
    elif suspend_leech:
        final["queue"], final["prev_queue"] = "suspended", state["queue"]
        cur.execute("UPDATE anki_revlog SET state_before_json = jsonb_set(state_before_json, '{after}', %s) WHERE id = %s",
                    (psycopg2.extras.Json(tools._after_snapshot(final)), chain[-1]["id"]))  # noqa: SLF001
    columns = (*_STATE, "prev_queue", "deck_id", "orig_deck_id")
    tools._update_row(cur, "anki_cards", card["id"], {k: final[k] for k in columns})  # noqa: SLF001
    if leeched:
        cur.execute("UPDATE anki_notes SET tags = array_append(tags, %s), updated_at = NOW()"
                    " WHERE id = %s AND NOT %s = ANY(tags)", (tools.LEECH_TAG, card["note_id"], tools.LEECH_TAG))
        if cur.rowcount:
            cur.execute("UPDATE anki_revlog SET state_before_json = state_before_json || '{\"leech_tag_added\": true}'"
                        " WHERE id = %s", (chain[-1]["id"],))
    return {rev_id: row["id"] for rev_id, row in new_rows.items()}


# ── download ─────────────────────────────────────────────────────────────────────────────────────────────────


def pull(since: str | None = None, page: Mapping[str, Any] | None = None, limit: int = 500) -> dict:
    """Baixar o que mudou desde o último sync (ou tudo, na primeira vez).

    Args:
        since: ``server_time`` devolvido pelo pull anterior; ``None`` baixa a coleção inteira.
        page: ``next_page`` da resposta anterior, para continuar o mesmo pull.
        limit: Máximo de notas e de cards por página (1 a 2000).

    Returns:
        ``server_time`` (guardar para o próximo ``since``), ``next_page`` (``None`` no fim), ``config``,
        ``presets``, ``decks``, ``notetypes`` (essas quatro só na primeira página, sempre completas),
        ``notes`` (com ``media``) e ``cards``. Itens apagados vêm com ``deleted_at``.
    """
    limit = max(1, min(int(limit), MAX_PAGE))
    try:
        if page:
            since, until = page["since"], page["until"]
            after_note, after_card = int(page["note_id"]), int(page["card_id"])
            _moment(until)
        else:
            after_note = after_card = 0
        start = _moment(since) if since else None
    except (KeyError, ValueError, TypeError):
        return tools._err("Marcador de sincronização inválido.")  # noqa: SLF001
    try:
        with tools._cursor() as cur:  # noqa: SLF001
            if not page:
                # ``updated_at`` é o início da transação: uma gravação ainda aberta apareceria depois com data
                # antiga. Por isso o marcador recua até a transação aberta mais velha (repetir item é inofensivo).
                cur.execute("SELECT LEAST(NOW(), MIN(xact_start)) AS t FROM pg_stat_activity"
                            " WHERE datname = current_database()")
                until = cur.fetchone()["t"].isoformat()
            head = {"config": None, "presets": [], "decks": [], "notetypes": []}
            if not page:
                head["config"] = tools._config(cur)  # noqa: SLF001
                for key, table in (("presets", "anki_deck_presets"), ("decks", "anki_decks"),
                                   ("notetypes", "anki_notetypes")):
                    cur.execute(f"SELECT * FROM {table} ORDER BY id")  # noqa: S608 - nomes fixos acima
                    head[key] = cur.fetchall()
            where = "updated_at >= %(since)s" if start else "deleted_at IS NULL"
            rows = {}
            for key, table, after in (("notes", "anki_notes", after_note), ("cards", "anki_cards", after_card)):
                cur.execute(f"SELECT * FROM {table} WHERE {where} AND id > %(after)s ORDER BY id LIMIT %(n)s",  # noqa: S608
                            {"since": start, "after": after, "n": limit + 1})
                rows[key] = cur.fetchall()
            more = any(len(v) > limit for v in rows.values())
            notes, cards = rows["notes"][:limit], rows["cards"][:limit]
            cur.execute("SELECT nm.note_id, m.filename FROM anki_note_media nm JOIN anki_media m ON m.id = nm.media_id"
                        " WHERE nm.note_id = ANY(%s) ORDER BY m.filename", ([n["id"] for n in notes],))
            media: dict[int, list[str]] = {}
            for row in cur.fetchall():
                media.setdefault(row["note_id"], []).append(row["filename"])
    except cards_schema.SchemaLockTimeout as exc:
        return {"status": "unavailable", "message": str(exc), "retry_after": exc.retry_after}
    next_page = {"since": since, "until": until, "note_id": notes[-1]["id"] if notes else after_note,
                 "card_id": cards[-1]["id"] if cards else after_card} if more else None
    return tools._ser({"status": "ok", "server_time": until, "next_page": next_page, **head,  # noqa: SLF001
                       "notes": [{**n, "media": media.get(n["id"], [])} for n in notes], "cards": cards})
