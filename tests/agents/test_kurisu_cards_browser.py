"""Navegador de cards (spec 089, T041/T042): busca estilo Anki, ações em massa e Desfazer.

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

import os
import uuid

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"),
                                reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards/browser"


@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_browser_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def t(_banco):
    """Módulo ``tools`` com o conteúdo zerado."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema, tools

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_note_revisions, anki_cards, anki_notes, anki_decks"
            " RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_notetypes WHERE anki_mid IS NULL")
    yield tools
    # Invariante de todo teste: card vivo nunca aponta (lugar atual ou de origem) para baralho apagado.
    assert not _rows("SELECT c.id, d.id AS deck FROM anki_cards c JOIN anki_decks d"
                     " ON d.id IN (c.deck_id, c.orig_deck_id)"
                     " WHERE c.deleted_at IS NULL AND d.deleted_at IS NOT NULL")


@pytest.fixture
def b(t):
    """Módulo do navegador."""
    from agents.kurisu.cards import browser

    return browser


def _basic(t):
    return next(n for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")["id"]


def _cloze(t):
    return next(n for n in t.list_notetypes()["notetypes"] if n["kind"] == "cloze")["id"]


def _deck(t, name):
    found = {d["name"]: d["id"] for d in t.list_decks()["decks"]}
    return found.get(name) or t.create_deck(name)["deck"]["id"]


def _note(t, front="dog", back="cachorro", deck="D", tags=None, notetype=None):
    nt = notetype or _basic(t)
    fields = {"Frente": front, "Verso": back}
    if notetype == _cloze(t):
        fields = {"Texto": front, "Verso extra": back}
    result = t.create_note(nt, fields, _deck(t, deck), tags=tags or [])
    assert result["status"] == "ok", result
    return result["note"]


def _set(card_id, clause):
    """Força um estado de agendamento (só em teste)."""
    from agents.db import run_dml

    run_dml(f"UPDATE anki_cards SET {clause} WHERE id = %s", (card_id,))


def _row(table, row_id):
    from agents.db import run_select

    return dict(run_select(f"SELECT * FROM {table} WHERE id = %s", (row_id,))[0])


def _found(b, q):
    result = b.search(q, limit=500)
    assert result["status"] == "ok", result
    return {r["card_id"] for r in result["rows"]}


def _cid(note, i=0):
    return note["cards"][i]["id"]


def _rows(query, *params):
    """Ler direto do banco do teste."""
    from agents.db import run_select

    return run_select(query, params)


# ── busca ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_text_deck_tag_negation_or_and_parentheses(t, b):
    a = _cid(_note(t, "dog", deck="Kaishi::One", tags=["animal::pet"]))
    c = _cid(_note(t, "cat", back="gato", deck="Kaishi", tags=["x"]))
    d = _cid(_note(t, "house", back="casa", deck="Other"))
    assert _found(b, "") == {a, c, d}
    assert _found(b, "dog") == {a}
    assert _found(b, 'deck:"Kaishi*"') == {a, c}
    assert _found(b, "deck:kaishi") == {a, c}  # inclui subbaralhos
    assert _found(b, "tag:animal") == {a}  # etiquetas hierárquicas
    assert _found(b, "tag:none") == {d}
    assert _found(b, "-deck:Other") == {a, c}
    assert _found(b, "dog or casa") == {a, d}
    assert _found(b, "(dog OR cat) -tag:x") == {a}
    assert _found(b, "-(dog or cat)") == {d}
    assert _found(b, "Frente:cat") == {c}
    assert _found(b, "Frente:ca") == set()
    assert _found(b, "Frente:ca*") == {c}
    assert _found(b, r"100\%") == set()


def test_state_flag_prop_added_rated(t, b):
    new, rev, sus, bur = (_cid(_note(t, f"w{i}")) for i in range(4))
    _set(rev, "queue='review', due_at=NOW() - INTERVAL '2 days', interval_days=30, stability=10, difficulty=8.2,"
              " lapses=4, reps=9, last_review_at=NOW() - INTERVAL '10 days', flag=3")
    _set(sus, "queue='suspended', prev_queue='review', due_at=NOW() - INTERVAL '2 days'")
    _set(bur, "queue='user_buried', prev_queue='new'")
    assert _found(b, "is:new") == {new, bur}
    assert _found(b, "is:review") == {rev, sus}
    assert _found(b, "is:due") == {rev}
    assert _found(b, "is:suspended") == {sus}
    assert _found(b, "is:buried") == {bur}
    assert _found(b, "flag:3") == {rev}
    assert _found(b, "prop:ivl>=30") == {rev}
    assert _found(b, "prop:lapses>=3 -is:suspended") == {rev}
    assert _found(b, "prop:s=10") == {rev}
    assert _found(b, "prop:d>0.7") == {rev}
    assert _found(b, "prop:r<0.95") == {rev}
    assert _found(b, "prop:r>0.5") == {rev}
    assert _found(b, "-prop:ivl>=30") == {new, sus, bur}
    assert _found(b, "added:1") == {new, rev, sus, bur}
    assert _found(b, "rated:1") == set()
    assert t.record_review(new, rating=3)["status"] == "ok"
    assert _found(b, "rated:1") == {new}
    assert _found(b, "rated:1:3") == {new}
    assert _found(b, "rated:1:1") == set()


@pytest.mark.parametrize("q", ["is:banana", "flag:9", "prop:ivl>=x", "prop:zz=1", "added:0", "rated:1:7",
                               "foo(", '"aberta', "a or", "or a", "()", "-", "x" * 1001, "( " * 60])
def test_invalid_queries_are_friendly_errors(t, b, q):
    assert b.search(q)["status"] == "error"


@pytest.mark.parametrize("q", ["'; DROP TABLE anki_cards; --", 'deck:"x\'; DELETE FROM anki_notes; --"',
                               "tag:%s", "Frente:%(x)s", "a%' OR 1=1 --", "{} {0}"])
def test_hostile_text_is_only_data(t, b, q):
    card = _cid(_note(t))
    result = b.search(q)
    assert result["status"] in ("ok", "error")
    assert result.get("rows", []) == []
    assert _found(b, "") == {card}


def test_user_text_never_reaches_the_sql(t, b):
    from agents.db import get_conn

    clause, params = b.compile_query('deck:zzz1 tag:zzz2 zzz3 Frente:zzz4 -prop:ivl>=5', _now_for_test(), 4)
    with get_conn() as conn:
        text = clause.as_string(conn)
    assert "zzz" not in text and any("zzz3" in str(p) for p in params)


def _now_for_test():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)


def test_deleted_cards_never_show_and_notes_mode_and_paging(t, b):
    one = _note(t, "a1", deck="D", tags=["k"])
    two = _note(t, "{{c1::x}} {{c2::y}}", notetype=_cloze(t))
    gone = _note(t, "a2")
    t.delete_note(gone["id"])
    assert b.search("")["total"] == 3
    notes = b.search("", mode="notes")
    assert notes["total"] == 2
    assert [r["card_count"] for r in notes["rows"]] == [1, 2]
    page = b.search("", limit=1, offset=1, sort="created")
    assert page["total"] == 3 and len(page["rows"]) == 1
    assert b.search("", ids_only=True)["ids"] == [_cid(one), _cid(two), _cid(two, 1)]
    assert b.search("", mode="notes", ids_only=True)["ids"] == [one["id"], two["id"]]
    assert b.search("", sort="drop table")["status"] == "error"


# ── ações em massa ───────────────────────────────────────────────────────────────────────────────────────────

def _do(b, action, **kw):
    result = b.bulk(action, approved=True, **kw)
    assert result["status"] == "ok", result
    return result


def _undo(b, result):
    undone = b.undo_bulk(result["revision_id"])
    assert undone["status"] == "ok", undone
    return undone


def test_without_approval_only_previews(t, b):
    card = _cid(_note(t))
    result = b.bulk("suspend", card_ids=[card])
    assert result == {"status": "ok", "preview": True, "action": "suspend", "cards": 1, "notes": 1, "ignored": 0}
    assert _row("anki_cards", card)["queue"] == "new"


def test_move_deck_and_undo(t, b):
    card = _cid(_note(t))
    target = _deck(t, "T")
    home = _row("anki_cards", card)["deck_id"]
    result = _do(b, "move_deck", card_ids=[card], deck_id=target)
    assert result["changed_cards"] == 1 and _row("anki_cards", card)["deck_id"] == target
    _undo(b, result)
    assert _row("anki_cards", card)["deck_id"] == home
    assert b.undo_bulk(result["revision_id"])["duplicate"] is True


def test_move_undo_refuses_deleted_source_deck(t, b):
    card = _cid(_note(t, deck="Src"))
    source, target = _deck(t, "Src"), _deck(t, "T")
    result = _do(b, "move_deck", card_ids=[card], deck_id=target)
    t.delete_deck(source)
    assert b.undo_bulk(result["revision_id"])["status"] == "conflict"
    assert _row("anki_cards", card)["deck_id"] == target


def test_tags_add_remove_and_undo(t, b):
    note = _note(t, tags=["old", "keep"])
    result = _do(b, "tags", note_ids=[note["id"]], add=["new one"], remove=["OLD"])
    assert _row("anki_notes", note["id"])["tags"] == ["keep", "new_one"]
    _undo(b, result)
    assert _row("anki_notes", note["id"])["tags"] == ["old", "keep"]


def test_suspend_keeps_bury_and_undo(t, b):
    card = _cid(_note(t))
    _set(card, "queue='user_buried', prev_queue='review'")
    result = _do(b, "suspend", card_ids=[card])
    assert _row("anki_cards", card)["prev_queue"] == "user_buried:review"
    _undo(b, result)
    after = _row("anki_cards", card)
    assert (after["queue"], after["prev_queue"]) == ("user_buried", "review")


def test_forget_keeps_revlog_and_undo(t, b):
    card = _cid(_note(t))
    assert t.record_review(card, rating=4)["status"] == "ok"
    before = _row("anki_cards", card)
    result = _do(b, "forget", card_ids=[card])
    after = _row("anki_cards", card)
    assert (after["queue"], after["reps"], after["stability"], after["due_at"]) == ("new", 0, None, None)
    from agents.db import run_select
    assert run_select("SELECT COUNT(*) AS n FROM anki_revlog WHERE undone_at IS NULL")[0]["n"] == 1
    _undo(b, result)
    restored = _row("anki_cards", card)
    for column in ("queue", "reps", "stability", "due_at", "interval_days", "due_order", "last_review_at"):
        assert restored[column] == before[column], column


def test_undo_refuses_after_new_study(t, b):
    card = _cid(_note(t))
    result = _do(b, "forget", card_ids=[card]) if t.record_review(card, rating=4) else None
    t.record_review(card, rating=3)
    assert b.undo_bulk(result["revision_id"])["status"] == "conflict"
    assert _row("anki_cards", card)["reps"] == 1


def test_reschedule_and_undo(t, b):
    card = _cid(_note(t))
    result = _do(b, "reschedule", card_ids=[card], days=5)
    row = _row("anki_cards", card)
    assert row["queue"] == "review" and row["interval_days"] == 5
    assert _found(b, "is:due") == set()
    _undo(b, result)
    assert _row("anki_cards", card)["queue"] == "new"
    _do(b, "reschedule", card_ids=[card], days=0)
    assert _found(b, "is:due") == {card}
    assert b.bulk("reschedule", card_ids=[card], days=-1, approved=True)["status"] == "error"


def test_find_replace_and_undo(t, b):
    note = _note(t, "Casa casa", back="casa")
    result = _do(b, "find_replace", note_ids=[note["id"]], find="casa", replace="lar", field="Frente")
    row = _row("anki_notes", note["id"])
    assert row["fields"] == {"Frente": "lar lar", "Verso": "casa"} and "lar" in row["search_text"]
    _undo(b, result)
    row = _row("anki_notes", note["id"])
    assert row["fields"]["Frente"] == "Casa casa" and "Casa" in row["search_text"]


def test_find_replace_refuses_emptying_a_card(t, b):
    note = _note(t, "solo")
    result = b.bulk("find_replace", note_ids=[note["id"]], find="solo", replace="", approved=True)
    assert result["status"] == "error"
    assert _row("anki_notes", note["id"])["fields"]["Frente"] == "solo"


def test_find_replace_new_cloze_card_is_undone_and_can_return(t, b):
    note = _note(t, "{{c1::a}} b", notetype=_cloze(t))
    params = {"note_ids": [note["id"]], "find": " b", "replace": " {{c2::b}}"}
    result = _do(b, "find_replace", **params)
    assert len(t.get_note(note["id"])["note"]["cards"]) == 2
    _undo(b, result)
    assert len(t.get_note(note["id"])["note"]["cards"]) == 1
    _do(b, "find_replace", **params)
    assert len(t.get_note(note["id"])["note"]["cards"]) == 2


def test_change_notetype_and_undo(t, b):
    note = _note(t, "frente", back="verso")
    two = next(n for n in t.list_notetypes()["notetypes"] if n["name"].startswith("Básico (e cartão"))["id"]
    first = _cid(note)
    params = {"note_ids": [note["id"]], "notetype_id": two, "field_map": {"Frente": "Frente", "Verso": "Verso"}}
    result = _do(b, "change_notetype", **params)
    changed = t.get_note(note["id"])["note"]
    assert changed["notetype_id"] == two and len(changed["cards"]) == 2 and changed["cards"][0]["id"] == first
    _undo(b, result)
    back = t.get_note(note["id"])["note"]
    assert back["notetype_id"] == _basic(t) and [c["id"] for c in back["cards"]] == [first]
    _do(b, "change_notetype", **params)  # refazer traz os cards criados de volta
    assert len(t.get_note(note["id"])["note"]["cards"]) == 2


def test_change_notetype_removed_card_keeps_history_and_returns_on_undo(t, b):
    two = next(n for n in t.list_notetypes()["notetypes"] if n["name"].startswith("Básico (e cartão"))["id"]
    note = _note(t, notetype=two)
    second = _cid(note, 1)
    t.record_review(second, rating=3)
    result = _do(b, "change_notetype", note_ids=[note["id"]], notetype_id=_basic(t),
                 field_map={"Frente": "Frente", "Verso": "Verso"})
    assert result["removed_cards"] == 1 and _row("anki_cards", second)["deleted_at"] is not None
    _undo(b, result)
    row = _row("anki_cards", second)
    assert row["deleted_at"] is None and row["reps"] == 1


def test_change_notetype_never_revives_a_deleted_card(t, b):
    two = next(n for n in t.list_notetypes()["notetypes"] if n["name"].startswith("Básico (e cartão"))["id"]
    note = _note(t, notetype=two)
    _set(_cid(note, 1), "deleted_at = NOW()")
    mapping = {"Frente": "Frente", "Verso": "Verso"}
    _do(b, "change_notetype", note_ids=[note["id"]], notetype_id=_basic(t), field_map=mapping)
    result = _do(b, "change_notetype", note_ids=[note["id"]], notetype_id=two, field_map=mapping)
    assert result["avisos"] and len(t.get_note(note["id"])["note"]["cards"]) == 1


def test_undo_never_revives_a_deleted_card_and_deleted_ids_are_ignored(t, b):
    note = _note(t, tags=["a"])
    card = _cid(note)
    result = _do(b, "suspend", card_ids=[card])
    t.delete_note(note["id"])
    assert b.undo_bulk(result["revision_id"])["status"] == "conflict"
    assert _row("anki_cards", card)["deleted_at"] is not None
    again = b.bulk("suspend", card_ids=[card], suspended=False, approved=True)
    assert again["ignored"] == 1 and again["revision_id"] is None


def test_client_op_id_makes_retry_safe(t, b):
    card = _cid(_note(t))
    op = str(uuid.uuid4())
    first = _do(b, "suspend", card_ids=[card], client_op_id=op)
    second = _do(b, "suspend", card_ids=[card], client_op_id=op)
    assert second["duplicate"] is True and second["revision_id"] == first["revision_id"]
    assert b.bulk("forget", card_ids=[card], client_op_id=op, approved=True)["status"] == "conflict"


def test_bulk_validation(t, b):
    card = _cid(_note(t))
    for kw in ({"action": "nope", "card_ids": [card]}, {"action": "suspend"},
               {"action": "suspend", "card_ids": [card], "note_ids": [1]},
               {"action": "move_deck", "card_ids": [card], "deck_id": 999},
               {"action": "tags", "card_ids": [card]},
               {"action": "find_replace", "card_ids": [card], "find": "", "replace": "x"},
               {"action": "suspend", "card_ids": [card], "extra": 1}):
        assert b.bulk(approved=True, **kw)["status"] == "error", kw


def test_set_flag_and_undo(t, b):
    one, two = _cid(_note(t, "a")), _cid(_note(t, "b"))
    _set(two, "flag=3")
    result = _do(b, "set_flag", card_ids=[one, two], flag=3)
    assert result["changed_cards"] == 1 and _found(b, "flag:3") == {one, two}
    _undo(b, result)
    assert (_row("anki_cards", one)["flag"], _row("anki_cards", two)["flag"]) == (0, 3)
    for flag in (-1, 8, True, "1", None):
        assert b.bulk("set_flag", card_ids=[one], flag=flag, approved=True)["status"] == "error", flag
    assert b.bulk("set_flag", card_ids=[one], approved=True)["status"] == "error"


@pytest.mark.parametrize("by", ["card_ids", "note_ids"])
def test_delete_takes_whole_notes_and_undo(t, b, by):
    note = _note(t, "{{c1::a}} {{c2::b}}", notetype=_cloze(t))
    first, second = _cid(note), _cid(note, 1)
    other = _cid(_note(t, "fica"))
    target = [first] if by == "card_ids" else [note["id"]]
    preview = b.bulk("delete", **{by: target})
    assert (preview["cards"], preview["notes"]) == (2, 1)
    result = _do(b, "delete", **{by: target})
    assert (result["removed_cards"], result["changed_notes"]) == (2, 1)
    assert _row("anki_notes", note["id"])["deleted_at"] and _row("anki_cards", second)["deleted_at"]
    assert _row("anki_cards", other)["deleted_at"] is None
    again = b.bulk("delete", note_ids=[note["id"]], approved=True)
    assert again["ignored"] == 1 and again["revision_id"] is None
    _undo(b, result)
    assert _found(b, "") == {first, second, other}


def test_delete_undo_never_revives_card_deleted_before(t, b):
    note = _note(t, "{{c1::a}} {{c2::b}}", notetype=_cloze(t))
    gone = _cid(note, 1)
    _set(gone, "deleted_at=NOW()")
    _undo(b, _do(b, "delete", note_ids=[note["id"]]))
    assert _row("anki_cards", gone)["deleted_at"] is not None
    assert _row("anki_cards", _cid(note))["deleted_at"] is None


def test_delete_undo_refuses_without_the_deck(t, b):
    note = _note(t, deck="Some")
    result = _do(b, "delete", note_ids=[note["id"]])
    assert t.delete_deck(_deck(t, "Some"))["status"] == "ok"
    assert b.undo_bulk(result["revision_id"])["status"] == "conflict"
    assert _row("anki_cards", _cid(note))["deleted_at"] is not None


def test_delete_undo_refuses_without_the_notetype(t, b):
    made = t.create_notetype("Some", ["Frente", "Verso"], [{"name": "Ida", "qfmt": "{{Frente}}", "afmt": "x"}])
    note = _note(t, notetype=made["notetype"]["id"])
    result = _do(b, "delete", note_ids=[note["id"]])
    assert t.delete_notetype(made["notetype"]["id"])["status"] == "ok"
    assert b.undo_bulk(result["revision_id"])["status"] == "conflict"
    assert _row("anki_notes", note["id"])["deleted_at"] is not None


def test_new_actions_through_routes(t, client):
    card = _cid(_note(t))
    for body in ({"action": "set_flag", "flag": 2}, {"action": "delete"}):
        done = client.post(f"{BASE}/bulk", json={**body, "card_ids": [card], "approved": True})
        assert done.status_code == 200, done.text
        undone = client.post(f"{BASE}/bulk/undo", json={"revision_id": done.json()["revision_id"]})
        assert undone.status_code == 200, undone.text
    bad = client.post(f"{BASE}/bulk", json={"action": "set_flag", "flag": 9, "card_ids": [card]})
    assert bad.status_code == 422


def test_find_duplicates(t, b):
    one, two = _note(t, "igual"), _note(t, "<b>igual</b>", back="z")
    _note(t, "outro")
    result = b.find_duplicates()
    assert [sorted(g["note_ids"]) for g in result["groups"]] == [[one["id"], two["id"]]]
    assert b.find_duplicates(field="Verso")["groups"][0]["value"] == "cachorro"
    assert b.find_duplicates(q="Verso:z")["groups"] == []


# ── rotas ────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def client(t):
    """Cliente logado (login falso)."""
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    before = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(before)


def test_routes(t, client):
    note = _note(t)
    card = _cid(note)
    assert client.get(BASE, params={"q": "dog"}).json()["rows"][0]["card_id"] == card
    assert client.get(BASE, params={"q": "is:x"}).status_code == 400
    assert client.get(BASE, params={"mode": "zzz"}).status_code == 422
    assert client.get(BASE, params={"q": "a\x00"}).status_code == 400
    assert client.get(f"{BASE}/duplicates").json() == {"status": "ok", "groups": [], "truncated": False}
    done = client.post(f"{BASE}/bulk", json={"action": "suspend", "card_ids": [card], "approved": True}).json()
    assert client.post(f"{BASE}/bulk/undo", json={"revision_id": done["revision_id"]}).status_code == 200
    assert client.post(f"{BASE}/bulk", json={"action": "suspend", "card_ids": [card], "bad": 1}).status_code == 422
    assert client.post(f"{BASE}/bulk/undo", json={"revision_id": 999999}).status_code == 404


def test_routes_require_login(t):
    from webapp.backend.main import app

    anonymous = TestClient(app, raise_server_exceptions=False)
    for method, path in (("get", BASE), ("get", f"{BASE}/duplicates"), ("post", f"{BASE}/bulk"),
                         ("post", f"{BASE}/bulk/undo")):
        assert getattr(anonymous, method)(path).status_code in (401, 403)


# ── correções de revisão ─────────────────────────────────────────────────────────────────────────────────────

def test_undo_bulk_after_review_of_created_card_was_undone(t, b):
    note = _note(t, "{{c1::a}} b", notetype=_cloze(t))
    done = b.bulk("find_replace", note_ids=[note["id"]], find=" b", replace=" {{c2::b}}", approved=True)
    assert done["created_cards"] == 1, done
    created = _rows("SELECT id FROM anki_cards WHERE note_id = %s AND template_ord = 1", note["id"])[0]["id"]
    assert t.record_review(created, rating=3)["status"] == "ok"
    assert b.undo_bulk(done["revision_id"])["status"] == "conflict"  # revisão ativa ainda bloqueia
    assert t.undo_last_review(card_id=created)["status"] == "ok"
    assert b.undo_bulk(done["revision_id"])["status"] == "ok"
    assert _rows("SELECT deleted_at FROM anki_cards WHERE id = %s", created)[0]["deleted_at"]
    assert _rows("SELECT COUNT(*) AS n FROM anki_revlog WHERE card_id = %s", created)[0]["n"] == 1


@pytest.mark.parametrize("operation", ["undo", "find_replace", "change_notetype"])
def test_bulk_locks_notetype_before_notes(t, b, operation):
    """Quem edita o tipo trava tipo → notas; a ação em massa tem de esperar no tipo sem segurar nota."""
    import threading
    import time

    import psycopg2

    note = _note(t)
    other = next(n for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico (digitar resposta)")["id"]
    if operation == "undo":
        done = b.bulk("find_replace", note_ids=[note["id"]], find="dog", replace="cat", approved=True)
        run = lambda: b.undo_bulk(done["revision_id"])  # noqa: E731
    elif operation == "find_replace":
        run = lambda: b.bulk("find_replace", note_ids=[note["id"]], find="dog", replace="cat", approved=True)  # noqa: E731
    else:
        run = lambda: b.bulk("change_notetype", note_ids=[note["id"]], notetype_id=other,  # noqa: E731
                             field_map={"Frente": "Frente", "Verso": "Verso"}, approved=True)
    editor = psycopg2.connect(os.environ["DATABASE_URL"])
    results: list = []
    worker = threading.Thread(target=lambda: results.append(run()))
    try:
        cur = editor.cursor()
        locked_type = other if operation == "change_notetype" else _basic(t)
        cur.execute("SELECT id FROM anki_notetypes WHERE id = %s FOR UPDATE", (locked_type,))
        worker.start()
        for _ in range(200):
            if _rows("SELECT COUNT(*) AS n FROM pg_stat_activity WHERE datname = current_database()"
                     " AND wait_event_type = 'Lock'")[0]["n"]:
                break
            time.sleep(0.05)
        cur.execute("SELECT id FROM anki_notes WHERE id = %s FOR UPDATE NOWAIT", (note["id"],))
    finally:
        editor.rollback()
        editor.close()
        worker.join(timeout=20)
    assert results[0]["status"] == "ok", results


@pytest.mark.parametrize("case", ["create", "add_template", "remove_template", "deck"])
def test_old_undo_waits_for_the_bulk_delete_to_be_undone(t, b, case):
    """Apagar em massa → desfazer ação estrutural antiga (recusa) → desfazer apagar → agora a antiga funciona."""
    from agents.kurisu.cards import structure_undo

    one = {"name": "Ida", "qfmt": "{{Frente}}", "afmt": "x"}
    two = {"name": "Volta", "qfmt": "{{Verso}}", "afmt": "y"}
    made = t.create_notetype("Some", ["Frente", "Verso"], [one, two] if case == "remove_template" else [one])
    kind = made["notetype"]["id"]
    note = _note(t, notetype=kind)
    action, undo_old = made, structure_undo.undo_notetype_action
    if case in ("add_template", "remove_template"):
        action = t.update_notetype(kind, templates=[one, two] if case == "add_template" else [one])
    elif case == "deck":
        # A nota tem um card em cada baralho; o baralho apagado leva só um deles.
        action = t.update_notetype(kind, templates=[one, two])
        second = _rows("SELECT id FROM anki_cards WHERE note_id = %s AND template_ord = 1", note["id"])[0]["id"]
        _set(second, f"deck_id={_deck(t, 'Outro')}")
        action, undo_old = t.delete_deck(_deck(t, "Outro")), structure_undo.undo_deck_action
    assert action["status"] == "ok", action
    before = _rows("SELECT id FROM anki_cards WHERE deleted_at IS NULL ORDER BY id")
    deleted = _do(b, "delete", note_ids=[note["id"]])
    refused = undo_old(action["revision_id"])
    assert refused["status"] == "conflict", refused
    _undo(b, deleted)
    assert _rows("SELECT id FROM anki_cards WHERE deleted_at IS NULL ORDER BY id") == before
    undone = undo_old(action["revision_id"])
    # Criação de tipo com nota viva continua recusada, por outro motivo.
    assert undone["status"] == ("conflict" if case == "create" else "ok"), undone


def test_busca_da_lista_do_baralho_usa_o_id_e_trata_o_texto_como_texto(t):
    """``did:`` pega o baralho e os filhos dele, nunca outro de nome parecido; palavras entre aspas são só texto."""
    from agents.kurisu.cards import browser

    tipo = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")
    baralhos, cards = {}, {}
    # Nomes que só mudam na caixa das letras, com filhos; e um que seria pego por um coringa.
    for nome in ("Inglês", "Inglês::Verbos", "Inglês::Verbos::A", "inglês", "inglês::Gírias", "Inglês2"):
        baralhos[nome] = t.create_deck(nome)["deck"]["id"]
        cards[nome] = t.create_note(tipo, {"Frente": f"{nome} is:new -b or", "Verso": "x"}, baralhos[nome])["note"]["cards"][0]["id"]
    achar = lambda q: browser.search(q, ids_only=True)["ids"]  # noqa: E731
    grande, pequeno = f"did:{baralhos['Inglês']}", f"did:{baralhos['inglês']}"
    assert achar(grande) == [cards["Inglês"], cards["Inglês::Verbos"], cards["Inglês::Verbos::A"]]
    assert achar(pequeno) == [cards["inglês"], cards["inglês::Gírias"]]
    assert achar(f'{pequeno} -is:suspended "is\\:new" "-b" "or"') == [cards["inglês"], cards["inglês::Gírias"]]
    assert achar(f'{pequeno} "is\\:due"') == []
    # Card emprestado a um baralho filtrado continua sendo do baralho de origem.
    from agents.kurisu.cards import filtered
    emprestado = filtered.create_filtered("Foco", query=grande, limit=1)["deck"]["id"]
    assert len(achar(grande)) == 3 and len(achar(f"did:{emprestado}")) == 1
    for ruim in ("did:abc", "did:", "did:99999999999999999999"):
        assert browser.search(ruim)["status"] == "error"


def test_desfazer_esquecer_e_suspender_devolve_cada_card_ao_estado_exato(t):
    """Seleção misturada (já suspenso, novo, enterrado, em revisão): o Desfazer volta coluna por coluna."""
    from agents.db import run_dml, run_select
    from agents.kurisu.cards import browser

    baralho = t.create_deck("Misto")["deck"]["id"]
    tipo = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")
    ids = [t.create_note(tipo, {"Frente": f"c{i}", "Verso": "x"}, baralho)["note"]["cards"][0]["id"] for i in range(4)]
    run_dml("UPDATE anki_cards SET queue = 'review', due_at = NOW(), stability = 9, difficulty = 4, reps = 3 WHERE id = ANY(%s)", (ids[1:],))
    run_dml("UPDATE anki_cards SET queue = 'suspended', prev_queue = 'review' WHERE id = %s", (ids[2],))
    run_dml("UPDATE anki_cards SET queue = 'user_buried', prev_queue = 'review', buried_until_day = '2026-12-22' WHERE id = %s", (ids[3],))
    colunas = ", ".join(browser._CARD_COLUMNS)
    estado = lambda: run_select(f"SELECT id, {colunas} FROM anki_cards ORDER BY id")  # noqa: E731
    antes = estado()
    for acao, extra in (("forget", {}), ("suspend", {"suspended": True}), ("suspend", {"suspended": False})):
        feito = browser.bulk(acao, card_ids=ids, approved=True, **extra)
        assert feito["revision_id"] and estado() != antes
        assert browser.undo_bulk(feito["revision_id"])["status"] == "ok"
        assert estado() == antes


@pytest.mark.parametrize("tipo_enterro", ["user_buried", "sched_buried"])
def test_reativar_em_lote_com_enterro_vencido_continua_desfazivel_depois_da_fila(t, tipo_enterro):
    """Enterro vencido volta direto à fila de origem: a fila não mexe mais no card, e o Desfazer ainda vale."""
    from agents.db import run_dml, run_select
    from agents.kurisu.cards import browser

    baralho = t.create_deck("Enterro")["deck"]["id"]
    tipo = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")
    vencido, valendo = [t.create_note(tipo, {"Frente": f"e{i}", "Verso": "x"}, baralho)["note"]["cards"][0]["id"] for i in range(2)]
    run_dml("UPDATE anki_cards SET queue = 'suspended', prev_queue = %s, due_at = NOW(), buried_until_day = '2020-01-01' WHERE id = %s",
            (f"{tipo_enterro}:review", vencido))
    run_dml("UPDATE anki_cards SET queue = 'suspended', prev_queue = %s, due_at = NOW(), buried_until_day = '2999-01-01' WHERE id = %s",
            (f"{tipo_enterro}:review", valendo))
    colunas = ", ".join(browser._CARD_COLUMNS)
    estado = lambda: run_select(f"SELECT id, {colunas} FROM anki_cards ORDER BY id")  # noqa: E731
    antes = estado()
    feito = browser.bulk("suspend", card_ids=[vencido, valendo], approved=True, suspended=False)
    assert [(c["queue"], c["prev_queue"]) for c in estado()] == [("review", None), (tipo_enterro, "review")]
    t.get_queue()  # abrir a fila solta os enterros vencidos
    assert browser.undo_bulk(feito["revision_id"])["status"] == "ok"
    assert estado() == antes
