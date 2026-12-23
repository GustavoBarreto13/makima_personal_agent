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


# ── tabela de cards no modelo do Anki: colunas, ordem, card:/note:, contagens e novo subbaralho ──────────────

def _kana(t, name="Kana"):
    """Tipo com dois cards por nota, como no baralho de kana: um mostra o hiragana e o outro, o katakana."""
    made = t.create_notetype(name, ["Ordem", "Hira", "Kata", "Romaji"], [
        {"name": "Hiragana", "qfmt": "{{Hira}}", "afmt": "{{FrontSide}}<hr>{{Romaji}}{{Kata}}"},
        {"name": "Katakana", "qfmt": "{{Kata}}", "afmt": "{{FrontSide}}<hr>{{Romaji}}{{Hira}}"}])
    assert made["status"] == "ok", made
    return made["notetype"]["id"]


def _kana_note(t, kind, ordem, hira="あ", kata="ア", romaji="a", deck="J", tags=None):
    fields = {"Ordem": ordem, "Hira": hira, "Kata": kata, "Romaji": romaji}
    made = t.create_note(kind, fields, _deck(t, deck), tags=tags or [])
    assert made["status"] == "ok", made
    return made["note"]


def _lines(b, q="", **kw):
    result = b.search(q, **kw)
    assert result["status"] == "ok", result
    return result["rows"]


def test_rows_show_front_back_and_card_type(t, b):
    _kana_note(t, _kana(t), "1")
    rows = _lines(b)
    assert [(r["front"], r["back"], r["card_type"], r["notetype_name"]) for r in rows] == [
        ("あ", "a · ア", "Hiragana", "Kana"), ("ア", "a · あ", "Katakana", "Kana")]


def test_rows_of_media_cloze_typed_and_long_fields(t, b):
    typed = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico (digitar resposta)")
    _note(t, '<img src="a.png">', "[sound:b.mp3]")
    _note(t, "[sound:b.mp3]", "<b>um</b><br>dois")
    _note(t, "{{c1::Paris::cidade}} fica na {{c2::França}}", "extra", notetype=_cloze(t))
    _note(t, "dog", "cachorro", notetype=typed)
    _note(t, "x" * 1000, "y")
    rows = _lines(b)
    assert [(r["front"], r["back"]) for r in rows[:5]] == [
        ("(imagem)", "(áudio)"), ("(áudio)", "um dois"),
        ("[cidade] fica na França", "Paris · extra"), ("Paris fica na [...]", "França · extra"),
        ("dog", "cachorro")]  # a frente não entrega a resposta de ``type:``
    assert [r["card_type"] for r in rows[2:4]] == ["Cloze 1", "Cloze 2"]
    assert len(rows[5]["front"]) <= 300 and rows[5]["front"].endswith("…")


def test_rows_of_image_occlusion_and_broken_template_never_leave_the_front_blank(t, b):
    from agents.db import run_dml

    kind = next(n for n in t.list_notetypes()["notetypes"] if n["kind"] == "image_occlusion")["id"]
    mask = "{{c1::image-occlusion:rect:left=.1:top=.1:width=.2:height=.2}}"
    made = t.create_note(kind, {"Oclusão": mask, "Imagem": '<img src="m.png">', "Verso extra": "osso"}, _deck(t, "D"))
    assert made["status"] == "ok", made
    row = _lines(b)[0]
    assert (row["front"], row["back"]) == ("(imagem)", "osso")
    broken = _kana(t, "Quebrado")
    _kana_note(t, broken, "7")
    run_dml("UPDATE anki_notetypes SET templates = jsonb_set(templates, '{0,qfmt}', '\"{{#Hira}}\"') WHERE id = %s",
            (broken,))
    assert _lines(b, "Ordem:7")[0]["front"] == "7"  # cai no campo de ordenação


def test_rows_bring_the_data_of_every_column(t, b):
    new, rev, sus = (_cid(_note(t, f"w{i}")) for i in range(3))
    _set(rev, "queue='review', due_at=NOW(), interval_days=10, stability=10, difficulty=5, lapses=1, reps=4,"
              " last_review_at=NOW() - INTERVAL '10 days'")
    _set(sus, "queue='suspended', prev_queue='new', due_order=72")
    rows = {r["card_id"]: r for r in _lines(b)}
    for column in ("sort_field", "front", "back", "card_type", "notetype_name", "deck_name", "tags", "kind",
                   "due_order", "due_at", "interval_days", "stability", "difficulty", "retrievability", "reps",
                   "lapses", "created_at", "updated_at"):
        assert column in rows[new], column
    # Passados "stability" dias, a chance de lembrar é 90% por definição do FSRS.
    assert rows[rev]["retrievability"] == pytest.approx(0.9, abs=1e-3)
    assert rows[new]["retrievability"] is None
    # Suspenso continua mostrando "Novo #72": o tipo real não se perde.
    assert (rows[sus]["queue"], rows[sus]["kind"], rows[sus]["due_order"]) == ("suspended", "new", 72)
    assert rows[rev]["kind"] == "review"


def test_notes_mode_keeps_its_columns_and_text_order(t, b):
    for value in ("10", "2", "1"):
        _note(t, value)
    rows = _lines(b, mode="notes", sort="sort_field")
    assert [r["sort_field"] for r in rows] == ["1", "2", "10"]
    assert set(rows[0]) == {"note_id", "sort_field", "tags", "notetype_id", "notetype_name", "created_at",
                            "card_count", "card_ids", "deck_names"}
    assert b.search("", mode="notes", sort="card_type")["status"] == "error"


@pytest.mark.parametrize("mode", ["cards", "notes"])
def test_sort_field_is_numeric_and_reverses(t, b, mode):
    for value in ("10", "b", "2", "a", "1", "1.5", "-3"):
        _note(t, value)
    up = ["-3", "1", "1.5", "2", "10", "a", "b"]
    for order, expected in (("asc", up), ("desc", up[::-1])):
        whole = _lines(b, mode=mode, sort="sort_field", order=order)
        assert [r["sort_field"] for r in whole] == expected
        pages = [r for start in (0, 3, 6)
                 for r in _lines(b, mode=mode, sort="sort_field", order=order, limit=3, offset=start)]
        assert [r["sort_field"] for r in pages] == expected


def test_sort_by_card_type_notetype_and_due(t, b):
    kind = _kana(t)
    _kana_note(t, kind, "1")
    _kana_note(t, kind, "2")
    many = "".join("{{c%d::x}}" % i for i in range(1, 12))
    _note(t, many, notetype=_cloze(t))
    types = [r["card_type"] for r in _lines(b, sort="card_type")]
    assert types == [f"Cloze {i}" for i in range(1, 12)] + ["Hiragana"] * 2 + ["Katakana"] * 2
    assert [r["card_type"] for r in _lines(b, sort="card_type", order="desc")][:4] == ["Katakana"] * 2 + ["Hiragana"] * 2
    names = [r["notetype_name"] for r in _lines(b, sort="notetype")]
    assert names == ["Kana"] * 4 + ["Omissão de palavras (Cloze)"] * 11
    ids = b.search("Ordem:*", sort="created", ids_only=True)["ids"]
    for card, position in zip(ids, (5, 100, 7, 20)):  # novos seguem a posição na fila, não o texto dela
        _set(card, f"due_order={position}")
    assert [r["due_order"] for r in _lines(b, "Ordem:*", sort="due")] == [5, 7, 20, 100]
    assert [r["due_order"] for r in _lines(b, "Ordem:*", sort="due", order="desc")] == [100, 20, 7, 5]


def test_sort_by_retrievability_pages_and_ids_agree(t, b):
    cards = [_cid(_note(t, f"w{i}")) for i in range(4)]
    for card, days in zip(cards[:3], (5, 50, 1)):
        _set(card, f"queue='review', stability=10, last_review_at=NOW() - INTERVAL '{days} days'")
    expected = [cards[1], cards[0], cards[2], cards[3]]  # sem revisão, sem chance: fica no fim
    assert [r["card_id"] for r in _lines(b, "dog or w*", sort="retrievability")] == expected
    assert b.search("w*", sort="retrievability", ids_only=True)["ids"] == expected
    assert _lines(b, "w*", sort="retrievability", limit=1, offset=1)[0]["card_id"] == cards[0]


def test_card_and_note_terms(t, b):
    from agents.kurisu.cards import filtered

    hira, kata = (c["id"] for c in _kana_note(t, _kana(t), "1")["cards"])
    basic = _cid(_note(t, "dog"))
    gaps = [c["id"] for c in _note(t, "{{c1::a}} {{c2::b}}", notetype=_cloze(t))["cards"]]
    assert _found(b, "card:Katakana") == {kata} == _found(b, "card:kata*")
    assert _found(b, "card:2") == {kata, gaps[1]}  # número = posição, como no Anki
    assert _found(b, "card:Cloze") == set(gaps)
    assert _found(b, "note:kana") == {hira, kata}
    assert _found(b, "note:Kana -card:Hiragana") == {kata}
    assert _found(b, 'note:"Básico"') == {basic}
    for bad in ("card:0", "card:99999999999999999999"):
        assert b.search(bad)["status"] == "error", bad
    made = filtered.create_filtered("Foco", query="card:Katakana note:Kana")
    assert made["status"] == "ok" and made["cards"] == 1, made
    assert _found(b, "card:Katakana") == {kata}  # emprestado ao filtrado, continua achado


def _walk(facets):
    """Todos os itens da árvore de filtros, num nível só."""
    for section in ("today", "flags", "states", "decks", "notetypes", "tags"):
        for item in facets[section]:
            yield item
            yield from item.get("cards", [])
    if facets["untagged"]:
        yield facets["untagged"]


def test_facets_count_the_whole_scope(t, b):
    kind = _kana(t)
    first = _kana_note(t, kind, "1", deck="J::Kana", tags=["JLPT::N5", "jlpt::n4", "x"])
    _kana_note(t, kind, "2", deck="J")
    outside = _cid(_note(t, "dog", deck="Fora"))
    _set(_cid(first), "flag=3")
    _set(_cid(first, 1), "queue='suspended', prev_queue='new'")
    assert t.record_review(outside, rating=1)["status"] == "ok"
    whole = b.facets("")
    assert whole["status"] == "ok" and whole["total"] == 5
    assert {i["key"]: i["count"] for i in whole["today"]} == {"added": 5, "studied": 1, "again": 1}
    scope = b.facets(f"did:{_deck(t, 'J')}")
    assert scope["total"] == 4
    assert [(i["flag"], i["count"]) for i in scope["flags"]] == [(3, 1)]
    assert {i["key"]: i["count"] for i in scope["states"]} == {"new": 4, "suspended": 1}
    assert [(i["name"], i["count"]) for i in scope["decks"]] == [("J", 4), ("J::Kana", 2)]
    assert scope["decks"][1]["parent_id"] == scope["decks"][0]["id"]
    assert [(i["name"], i["count"], [(c["name"], c["count"]) for c in i["cards"]]) for i in scope["notetypes"]] == [
        ("Kana", 4, [("Hiragana", 2), ("Katakana", 2)])]
    # A etiqueta-mãe conta cada card uma vez, sem diferenciar maiúsculas.
    assert [(i["name"], i["count"]) for i in scope["tags"]] == [
        ("JLPT", 2), ("JLPT::n4", 2), ("JLPT::N5", 2), ("x", 2)]
    assert scope["untagged"] == {"query": "tag:none", "count": 2}
    empty = b.facets("Ordem:nada")
    assert empty["total"] == 0 and list(_walk(empty)) == [] and empty["untagged"] is None
    assert b.facets("is:banana")["status"] == "error"


def test_every_facet_query_finds_exactly_its_count(t, b):
    """O número ao lado do filtro é o mesmo que a tabela mostra ao clicar, mesmo com nomes hostis."""
    from agents.kurisu.cards import filtered

    odd = [{"name": n, "qfmt": q, "afmt": "x"} for n, q in (("2", "{{Frente}}"), ('a"b*_%\\', "{{Verso}}"))]
    for name in ("Same", "same", "Com : dois (pontos)"):
        made = t.create_notetype(name, ["Frente", "Verso"], odd)
        _note(t, name, "v", deck="A::B", tags=["none", "a_b", "aXb::c", "p%q", 'as"pas', "-menos"],
              notetype=made["notetype"]["id"])
    _note(t, "{{c1::a}} {{c2::b}}", notetype=_cloze(t), deck="A")
    _note(t, "solto", deck="a")
    assert filtered.create_filtered("Foco", query="card:Cloze")["cards"] == 2
    for scope in ("", f"did:{_deck(t, 'A')}", "solto or Same or card:Cloze"):
        facets = b.facets(scope)
        items = list(_walk(facets))
        assert len(items) > 15
        for item in items:
            assert item["count"] > 0
            assert b.search(f"({scope}) {item['query']}" if scope else item["query"], ids_only=True)["total"] == item["count"], item
        for kind in facets["notetypes"]:
            for card in kind["cards"]:
                assert kind["query"] in card["query"]  # o item do card já vem com o tipo de nota junto


# ── mover para um subbaralho novo ────────────────────────────────────────────────────────────────────────────

def _parent(t, name="J"):
    """Baralho pai com preset, idioma e indexação diferentes do padrão, para provar a cópia."""
    preset = t.create_preset(f"P{uuid.uuid4().hex[:8]}")["preset"]["id"]
    deck = t.create_deck(name, preset_id=preset, lang="ja")["deck"]["id"]
    assert t.update_deck(deck, rag_indexed=False)["status"] == "ok"
    return deck


def _split(b, cards, parent, name="Katakana", **kw):
    return _do(b, "move_deck", card_ids=cards, new_deck_name=name, parent_id=parent, **kw)


def test_new_subdeck_copies_the_parent_and_one_undo_removes_it(t, b):
    parent = _parent(t)
    cards = [_cid(_note(t, f"w{i}", deck="J")) for i in range(2)]
    result = _split(b, cards, parent)
    deck = _row("anki_decks", result["created_deck"]["id"])
    origin = _row("anki_decks", parent)
    assert result["created_deck"]["name"] == deck["name"] == "J::Katakana" and deck["parent_id"] == parent
    for column in ("preset_id", "lang", "rag_indexed"):
        assert deck[column] == origin[column], column
    assert (deck["lang"], deck["rag_indexed"]) == ("ja", False)
    assert {_row("anki_cards", c)["deck_id"] for c in cards} == {deck["id"]}
    undone = _undo(b, result)
    assert undone["deck_removed"] is True
    assert _row("anki_decks", deck["id"])["deleted_at"] is not None
    assert {_row("anki_cards", c)["deck_id"] for c in cards} == {parent}
    again = b.undo_bulk(result["revision_id"])
    assert again["duplicate"] is True and again["deck_removed"] is True
    # O nome fica livre: dá para refazer, e desfazer de novo.
    redo = _split(b, cards, parent)
    assert _undo(b, redo)["deck_removed"] is True


def test_new_subdeck_preview_and_refusals_create_nothing(t, b):
    from agents.kurisu.cards import filtered

    parent = _parent(t)
    card = _cid(_note(t, deck="J"))
    _deck(t, "J::Existe")
    lent = filtered.create_filtered("Foco", query="zzz")["deck"]["id"]
    before = _rows("SELECT id, name, deleted_at FROM anki_decks ORDER BY id")
    preview = b.bulk("move_deck", card_ids=[card], new_deck_name="Novo", parent_id=parent)
    assert preview["preview"] is True and preview["cards"] == 1
    for bad in ({"new_deck_name": "Existe", "parent_id": parent}, {"new_deck_name": "  ", "parent_id": parent},
                {"new_deck_name": "a::b", "parent_id": parent}, {"new_deck_name": "Novo"}, {"parent_id": parent},
                {"new_deck_name": "Novo", "parent_id": 999}, {"new_deck_name": "Novo", "parent_id": lent},
                {"new_deck_name": "Novo", "parent_id": parent, "deck_id": parent}, {"deck_id": parent, "parent_id": parent},
                {"new_deck_name": 7, "parent_id": parent}, {}):
        for approved in (False, True):
            assert b.bulk("move_deck", card_ids=[card], approved=approved, **bad)["status"] == "error", bad
    # Seleção que não existe mais: não sobra um baralho vazio.
    assert b.bulk("move_deck", card_ids=[9999], new_deck_name="Novo", parent_id=parent, approved=True)["status"] == "error"
    assert _rows("SELECT id, name, deleted_at FROM anki_decks ORDER BY id") == before


def test_new_subdeck_retry_with_same_id_does_not_duplicate(t, b):
    parent, op = _parent(t), str(uuid.uuid4())
    card = _cid(_note(t, deck="J"))
    first = _split(b, [card], parent, client_op_id=op)
    second = _split(b, [card], parent, client_op_id=op)
    assert second["duplicate"] is True
    assert (second["revision_id"], second["created_deck"]) == (first["revision_id"], first["created_deck"])


def test_undo_keeps_the_subdeck_when_it_has_something_else(t, b):
    parent = _parent(t)
    result = _split(b, [_cid(_note(t, "a", deck="J"))], parent)
    _note(t, "b", deck="J::Katakana")
    assert _undo(b, result)["deck_removed"] is False
    assert _row("anki_decks", result["created_deck"]["id"])["deleted_at"] is None
    other = _split(b, [_cid(_note(t, "c", deck="J"))], parent, name="Com filho")
    _deck(t, "J::Com filho::Neto")
    assert _undo(b, other)["deck_removed"] is False


@pytest.mark.parametrize("later", ["note_delete", "move_out", "rename", "deck_delete_child"])
def test_undoing_the_subdeck_never_traps_a_later_undo(t, b, later):
    """Ordem cruzada: criar+mover → outra ação que cita o baralho → desfazer a primeira → a outra ainda desfaz."""
    from agents.kurisu.cards import structure_undo

    parent = _parent(t)
    result = _split(b, [_cid(_note(t, "a", deck="J"))], parent)
    made = result["created_deck"]["id"]
    if later == "note_delete":
        gone = _note(t, "b", deck="J::Katakana")
        action, undo = t.delete_note(gone["id"]), t.undo_note_action
    elif later == "move_out":
        extra = _cid(_note(t, "b", deck="J::Katakana"))
        action, undo = _do(b, "move_deck", card_ids=[extra], deck_id=parent), b.undo_bulk
    elif later == "rename":
        action, undo = t.update_deck(made, name="J::Outro"), structure_undo.undo_deck_action
    else:
        action, undo = t.delete_deck(_deck(t, "J::Katakana::Neto")), structure_undo.undo_deck_action
    assert action["status"] == "ok", action
    assert _undo(b, result)["deck_removed"] is False
    done = undo(action["revision_id"])
    assert done["status"] == "ok", done


def _decks():
    """Todas as colunas de todos os baralhos (menos o carimbo), para comparar o antes e o depois."""
    return [{k: v for k, v in r.items() if k != "updated_at"} for r in _rows("SELECT * FROM anki_decks ORDER BY id")]


def _refused(b, card, parent, name="Katakana"):
    """O nome é recusado já na prévia e também na hora de valer, sem gravar nada."""
    before = _decks()
    for approved in (False, True):
        result = b.bulk("move_deck", card_ids=[card], new_deck_name=name, parent_id=parent, approved=approved)
        assert result["status"] == "error" and "já foi usado por um baralho apagado" in result["message"], result
    assert _decks() == before


def test_name_of_a_deck_the_person_deleted_is_refused_even_without_its_preset(t, b):
    """Achado 1: reaproveitar esse baralho faria o Desfazer apontar para um preset que já foi apagado (500)."""
    from agents.kurisu.cards import structure_undo

    parent = _parent(t)
    card = _cid(_note(t, deck="J"))
    preset = t.create_preset(f"P{uuid.uuid4().hex[:8]}")["preset"]["id"]
    old = t.create_deck("J::Katakana", preset_id=preset)["deck"]["id"]
    deleted = t.delete_deck(old)
    _refused(b, card, parent)
    gone = t.delete_preset(preset)
    assert gone["status"] == "ok"
    _refused(b, card, parent)
    assert structure_undo.undo_preset_action(gone["revision_id"])["status"] == "ok"
    assert structure_undo.undo_deck_action(deleted["revision_id"])["status"] == "ok"


def test_deleted_deck_keeps_every_column_after_a_refused_name(t, b):
    """Achado 2: preset, idioma, descrição e indexação voltam inteiros quando a exclusão é desfeita."""
    from agents.kurisu.cards import structure_undo

    parent = _parent(t)
    card = _cid(_note(t, deck="J"))
    preset = t.create_preset(f"P{uuid.uuid4().hex[:8]}")["preset"]["id"]
    old = t.create_deck("J::Katakana", preset_id=preset, lang="en", description_md="minha")["deck"]["id"]
    before = _decks()
    deleted = t.delete_deck(old)
    _refused(b, card, parent)
    assert structure_undo.undo_deck_action(deleted["revision_id"])["status"] == "ok"
    assert _decks() == before


def test_leftover_of_an_undo_cited_by_a_preset_deletion_is_not_reused(t, b):
    """Desfazer depois a exclusão do preset trocaria o preset do baralho recriado com o mesmo id."""
    from agents.kurisu.cards import structure_undo

    parent = _parent(t)
    card = _cid(_note(t, deck="J"))
    made = _split(b, [card], parent)
    assert _undo(b, made)["deck_removed"] is True
    preset = _row("anki_decks", parent)["preset_id"]
    other = t.create_preset(f"P{uuid.uuid4().hex[:8]}")["preset"]["id"]
    assert t.update_deck(parent, preset_id=other)["status"] == "ok"
    gone = t.delete_preset(preset)
    assert gone["status"] == "ok"
    _refused(b, card, parent)
    assert structure_undo.undo_preset_action(gone["revision_id"])["status"] == "ok"
    again = _split(b, [card], parent)  # sem referência pendente, o nome volta a valer
    assert again["created_deck"]["id"] == made["created_deck"]["id"]
    assert _row("anki_decks", again["created_deck"]["id"])["preset_id"] == other


def test_two_nested_splits_undone_in_reverse_leave_nothing(t, b):
    """Achado 3: separar em dois níveis e desfazer de trás para a frente volta ao começo, quantas vezes for."""
    parent = _parent(t)
    cards = [_cid(_note(t, f"w{i}", deck="J")) for i in range(2)]
    live = lambda: _rows("SELECT id, name FROM anki_decks WHERE deleted_at IS NULL ORDER BY id")  # noqa: E731
    before = live()
    for _ in range(2):
        outer = _split(b, cards, parent, name="K")
        inner = _split(b, cards[:1], outer["created_deck"]["id"], name="N")
        assert _undo(b, inner)["deck_removed"] is True
        assert _undo(b, outer)["deck_removed"] is True
        assert live() == before
        assert {_row("anki_cards", c)["deck_id"] for c in cards} == {parent}


def test_child_really_deleted_after_the_undo_still_holds_the_parent(t, b):
    """O mesmo filho, recriado e apagado pela pessoa, precisa do pai vivo para a exclusão poder ser desfeita."""
    from agents.kurisu.cards import structure_undo

    parent = _parent(t)
    cards = [_cid(_note(t, f"w{i}", deck="J")) for i in range(2)]
    outer = _split(b, cards, parent, name="K")
    inner = _split(b, cards[:1], outer["created_deck"]["id"], name="N")
    _undo(b, inner)
    child = _deck(t, "J::K::N")
    assert child == inner["created_deck"]["id"]
    deleted = t.delete_deck(child)
    assert _undo(b, outer)["deck_removed"] is False
    assert structure_undo.undo_deck_action(deleted["revision_id"])["status"] == "ok"


def test_deleting_the_parent_sees_a_subdeck_created_meanwhile(t, b):
    """Achado 5: quem apaga o pai espera a criação em andamento e leva o subbaralho junto."""
    import threading
    import time

    import psycopg2

    parent = _parent(t)
    creator = psycopg2.connect(os.environ["DATABASE_URL"])
    results: list = []
    worker = threading.Thread(target=lambda: results.append(t.delete_deck(parent)))
    try:
        cur = creator.cursor()  # os mesmos passos do bulk: trava todos os baralhos e cria o filho
        cur.execute("SELECT id FROM anki_decks ORDER BY id FOR NO KEY UPDATE")
        cur.execute("INSERT INTO anki_decks (name, parent_id, preset_id) SELECT 'J::K', id, preset_id"
                    " FROM anki_decks WHERE id = %s", (parent,))
        worker.start()
        for _ in range(200):
            if _rows("SELECT COUNT(*) AS n FROM pg_stat_activity WHERE datname = current_database()"
                     " AND wait_event_type = 'Lock'")[0]["n"]:
                break
            time.sleep(0.05)
        creator.commit()
    finally:
        creator.close()
        worker.join(timeout=20)
    assert results[0]["status"] == "ok" and results[0]["decks"] == 2, results
    assert _rows("SELECT id FROM anki_decks WHERE deleted_at IS NULL") == []


def test_simultaneous_new_subdecks_create_only_one(t, b):
    import concurrent.futures

    parent = _parent(t)
    cards = [_cid(_note(t, f"w{i}", deck="J")) for i in range(4)]
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        done = list(pool.map(lambda c: b.bulk("move_deck", card_ids=[c], new_deck_name="K", parent_id=parent,
                                              approved=True)["status"], cards))
    assert sorted(done) == ["error"] * 3 + ["ok"]
    assert len(_rows("SELECT id FROM anki_decks WHERE name = 'J::K'")) == 1


@pytest.mark.parametrize("operation", ["move", "undo"])
def test_new_subdeck_locks_decks_before_notes(t, b, operation):
    """Com um baralho preso por outra pessoa, a ação espera nele sem segurar a nota (senão haveria deadlock)."""
    import threading
    import time

    import psycopg2

    parent = _parent(t)
    note = _note(t, deck="J")
    run = lambda: b.bulk("move_deck", card_ids=[_cid(note)], new_deck_name="K", parent_id=parent, approved=True)  # noqa: E731
    if operation == "undo":
        moved = run()
        run = lambda: b.undo_bulk(moved["revision_id"])  # noqa: E731
    editor = psycopg2.connect(os.environ["DATABASE_URL"])
    results: list = []
    worker = threading.Thread(target=lambda: results.append(run()))
    try:
        cur = editor.cursor()
        cur.execute("SELECT id FROM anki_decks WHERE id = %s FOR UPDATE", (parent,))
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


def test_table_routes(t, client):
    parent = _parent(t)
    card = _cid(_note(t, deck="J"))
    facets = client.get(f"{BASE}/facets", params={"q": f"did:{parent}"})
    assert facets.status_code == 200 and facets.json()["total"] == 1
    assert client.get(f"{BASE}/facets", params={"q": "is:x"}).status_code == 400
    assert client.get(BASE, params={"sort": "card_type"}).json()["rows"][0]["front"] == "dog"
    body = {"action": "move_deck", "card_ids": [card], "new_deck_name": "K", "parent_id": parent, "approved": True}
    done = client.post(f"{BASE}/bulk", json=body)
    assert done.status_code == 200, done.text
    assert client.post(f"{BASE}/bulk", json={**body, "parent_id": 0}).status_code == 422
    undone = client.post(f"{BASE}/bulk/undo", json={"revision_id": done.json()["revision_id"]})
    assert undone.json()["deck_removed"] is True


def test_facets_route_requires_login(t):
    from webapp.backend.main import app

    assert TestClient(app, raise_server_exceptions=False).get(f"{BASE}/facets").status_code in (401, 403)


def test_simultaneous_undos_of_the_new_subdeck_agree(t, b):
    """Dois cliques em Desfazer (ou a resposta perdida): um desfaz, o outro repete a mesma resposta."""
    import concurrent.futures

    parent = _parent(t)
    result = _split(b, [_cid(_note(t, deck="J"))], parent)
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        done = list(pool.map(lambda _: b.undo_bulk(result["revision_id"]), range(3)))
    assert [d["status"] for d in done] == ["ok"] * 3, done
    assert sorted(d["duplicate"] for d in done) == [False, True, True]
    assert all(d["deck_removed"] is True for d in done)
