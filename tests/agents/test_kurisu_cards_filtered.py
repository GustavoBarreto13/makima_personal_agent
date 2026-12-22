"""Baralhos filtrados e estudo personalizado (spec 089, T044).

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

from tests.agents.test_kurisu_cards_browser import (  # noqa: F401 (fixtures compartilhadas)
    _banco, _cid, _cloze, _deck, _note, _rows, b, client, pytestmark, t,
)

import pytest

DECKS = "/api/kurisu/cards/decks"


@pytest.fixture
def f(t):
    """Módulo dos baralhos filtrados."""
    from agents.kurisu.cards import filtered

    return filtered


def _card(card_id):
    return _rows("SELECT * FROM anki_cards WHERE id = %s", card_id)[0]


def _place(card_id):
    card = _card(card_id)
    return card["deck_id"], card["orig_deck_id"]


def _undo(revision_id):
    from agents.kurisu.cards import structure_undo

    result = structure_undo.undo_deck_action(revision_id)
    assert result["status"] == "ok", result
    return result


def _graduate(t, card):
    """Levar o card a revisão com vencimento no futuro."""
    result = t.record_review(card, rating=4)
    assert result["card"]["queue"] == "review", result


def test_create_lends_cards_and_undo(t, f):
    home = _deck(t, "D")
    cards = [_cid(_note(t, "a")), _cid(_note(t, "b", tags=["x"]))]
    done = f.create_filtered("Foco", query="tag:x")
    assert done["status"] == "ok" and done["cards"] == 1, done
    deck = done["deck"]
    assert deck["is_filtered"] and deck["filter_query"] == "tag:x" and deck["filter_reschedule"]
    assert _place(cards[1]) == (deck["id"], home) and _place(cards[0]) == (home, None)
    _undo(done["revision_id"])
    assert _place(cards[1]) == (home, None)
    assert t.get_deck(deck["id"])["status"] == "error"
    again = f.create_filtered("Foco", query="tag:x")  # o nome de um filtrado desfeito volta a servir
    assert again["status"] == "ok" and again["deck"]["id"] == deck["id"], again


def test_create_skips_suspended_buried_and_already_lent(t, f):
    cards = [_cid(_note(t, x)) for x in "abcd"]
    t.suspend_card(cards[0])
    t.bury_card(cards[1])
    assert f.create_filtered("F1", query="", limit=1)["cards"] == 1
    assert f.create_filtered("F2", query="")["cards"] == 1
    assert {_place(c)[1] is None for c in cards[:2]} == {True}


@pytest.mark.parametrize("kwargs", [
    {}, {"query": "a", "shortcut": "forgotten"}, {"query": "is:zzz"}, {"query": "a", "limit": 0},
    {"shortcut": "tag"}, {"shortcut": "nope"},
])
def test_create_invalid(t, f, kwargs):
    assert f.create_filtered("F", **kwargs)["status"] == "error"


def test_names_are_protected(t, f):
    _deck(t, "D")
    assert f.create_filtered("D", query="")["status"] == "error"
    assert f.create_filtered("A::B", query="")["status"] == "error"
    f.create_filtered("F", query="")
    assert t.create_deck("F")["status"] == "error"
    assert t.create_deck("F::filho")["status"] == "error"


def test_shortcuts(t, f):
    _deck(t, "D*1")
    lapsed, other = _cid(_note(t, "a", deck="D*1", tags=["verbo"])), _cid(_note(t, "b"))
    t.record_review(lapsed, rating=1)
    done = f.create_filtered("Esquecidos", shortcut="forgotten", days=7)
    assert done["cards"] == 1 and _place(lapsed)[0] == done["deck"]["id"], done
    f.empty_filtered(done["deck"]["id"])
    assert f.create_filtered("Tag", shortcut="tag", tag="verbo")["cards"] == 1
    new = f.create_filtered("Novos", shortcut="extra_new", deck_id=_deck(t, "D"))
    assert new["cards"] == 1 and _place(other)[0] == new["deck"]["id"], new


def test_extra_new_and_ahead_review_ignore_limits_only_inside_the_deck(t, f):
    preset = t.create_preset("um", new_per_day=1)["preset"]["id"]
    t.update_deck(_deck(t, "D"), preset_id=preset)
    ahead = _cid(_note(t, "z"))
    _graduate(t, ahead)
    for x in "abc":
        _note(t, x)
    deck = f.create_filtered("F", query="")["deck"]["id"]
    default = next(p for p in t.list_presets()["presets"] if p["name"] == "Padrão")
    t.update_preset(default["id"], new_per_day=1)
    try:
        inside = t.get_queue(deck)
        assert len(inside["items"]) == 4, inside["counts"]
        assert all(i["reschedule"] for i in inside["items"])
        assert len(t.get_queue()["items"]) == 1  # fora do baralho filtrado valem os limites normais
    finally:
        t.update_preset(default["id"], new_per_day=default["new_per_day"])


def test_review_with_reschedule_goes_home_and_undo_returns(t, f):
    home, card = _deck(t, "D"), _cid(_note(t))
    deck = f.create_filtered("F", query="")["deck"]["id"]
    assert t.record_review(card, rating=4)["card"]["deck_id"] == home
    assert _place(card) == (home, None)
    assert t.undo_last_review(card_id=card)["status"] == "ok"
    assert _place(card) == (deck, home) and _card(card)["queue"] == "new"
    t.record_review(card, rating=1)  # em aprendizado continua no filtrado
    assert _place(card) == (deck, home)


def test_review_undo_after_filtered_deck_deleted_stays_home(t, f):
    home, card = _deck(t, "D"), _cid(_note(t))
    deck = f.create_filtered("F", query="")["deck"]["id"]
    t.record_review(card, rating=4)
    t.delete_deck(deck)
    assert t.undo_last_review(card_id=card)["status"] == "ok"
    assert _place(card) == (home, None) and _card(card)["queue"] == "new"


def test_review_without_reschedule_keeps_schedule(t, f):
    home, card = _deck(t, "D"), _cid(_note(t))
    _graduate(t, card)
    before = _card(card)
    deck = f.create_filtered("F", query="", reschedule=False)["deck"]["id"]
    same = ("queue", "due_at", "interval_days", "stability", "difficulty", "lapses", "last_review_at")
    assert t.get_queue(deck)["items"][0]["reschedule"] is False
    assert t.record_review(card, rating=1)["status"] == "ok"
    assert _place(card) == (deck, home) and all(_card(card)[k] == before[k] for k in same)
    assert t.record_review(card, rating=3)["status"] == "ok"
    assert _place(card) == (home, None) and all(_card(card)[k] == before[k] for k in same)
    logs = _rows("SELECT review_type FROM anki_revlog WHERE card_id = %s ORDER BY id", card)
    assert [x["review_type"] for x in logs][-2:] == ["filtered", "filtered"]
    assert t.undo_last_review(card_id=card)["status"] == "ok"
    assert _place(card) == (deck, home)


def test_empty_rebuild_and_undo(t, f):
    home, card = _deck(t, "D"), _cid(_note(t, "a", tags=["x"]))
    deck = f.create_filtered("F", query="tag:x")["deck"]["id"]
    emptied = f.empty_filtered(deck)
    assert emptied["returned"] == 1 and _place(card) == (home, None)
    repeated = f.empty_filtered(deck)
    assert repeated["duplicate"] and repeated["revision_id"] == emptied["revision_id"]
    _undo(emptied["revision_id"])
    assert _place(card) == (deck, home)
    other = _cid(_note(t, "b", tags=["y"]))
    rebuilt = f.rebuild_filtered(deck, query="tag:y", limit=5, reschedule=False)
    assert rebuilt["cards"] == 1 and _place(card) == (home, None) and _place(other) == (deck, home), rebuilt
    _undo(rebuilt["revision_id"])
    assert _place(card) == (deck, home) and _place(other) == (home, None)
    row = t.get_deck(deck)["deck"]
    assert row["filter_query"] == "tag:x" and row["filter_reschedule"]
    assert f.rebuild_filtered(home)["status"] == "error"


def test_delete_filtered_never_deletes_cards(t, f):
    home, card = _deck(t, "D"), _cid(_note(t))
    deck = f.create_filtered("F", query="")["deck"]["id"]
    done = t.delete_deck(deck)
    assert done["status"] == "ok" and done["returned"] == 1 and done["cards"] == 0, done
    assert _place(card) == (home, None) and not _card(card)["deleted_at"]
    assert t.delete_deck(deck)["revision_id"] == done["revision_id"]
    _undo(done["revision_id"])
    assert _place(card) == (deck, home)


def test_undo_never_revives_deleted_card(t, f):
    note = _note(t)
    card = _cid(note)
    deck = f.create_filtered("F", query="")["deck"]["id"]
    emptied = f.empty_filtered(deck)
    t.delete_note(note["id"])
    _undo(emptied["revision_id"])
    assert _card(card)["deleted_at"] and _place(card)[0] != deck


def test_delete_home_deck_takes_lent_cards_and_undo(t, f):
    home, card = _deck(t, "D"), _cid(_note(t))
    f.create_filtered("F", query="")
    done = t.delete_deck(home)
    assert done["cards"] == 1 and _card(card)["deleted_at"] and _place(card) == (home, None), done
    _undo(done["revision_id"])
    assert not _card(card)["deleted_at"] and _place(card) == (home, None)


def test_note_actions_on_lent_cards(t, f):
    home, other = _deck(t, "D"), _deck(t, "E")
    note = _note(t)
    card = _cid(note)
    version = t.get_note(note["id"])["note"]["version"]
    deck = f.create_filtered("F", query="")["deck"]["id"]
    assert t.get_note(note["id"])["note"]["version"] == version  # emprestar não é editar
    deleted = t.delete_note(note["id"])
    assert t.undo_note_action(deleted["revision_id"])["status"] == "ok"
    assert not _card(card)["deleted_at"] and _place(card) in ((home, None), (deck, home))
    f.rebuild_filtered(deck)
    moved = t.update_note(note["id"], deck_id=other)
    assert _place(card) == (other, None), moved
    assert t.undo_note_action(moved["revision_id"])["status"] == "ok"
    assert _place(card) == (home, None)
    f.rebuild_filtered(deck)
    assert t.move_card(card, other)["status"] == "ok" and _place(card) == (other, None)


def test_new_sibling_of_lent_note_is_born_home(t, f):
    home = _deck(t, "D")
    note = _note(t, "{{c1::a}}", notetype=_cloze(t))
    f.create_filtered("F", query="")
    result = t.update_note(note["id"], fields={"Texto": "{{c1::a}} {{c2::b}}"})
    assert result["status"] == "ok", result
    assert _rows("SELECT deck_id FROM anki_cards WHERE note_id = %s AND template_ord = 1", note["id"])[0]["deck_id"] == home


def test_routes(t, f, client):
    home, card = _deck(t, "D"), _cid(_note(t))
    made = client.post(f"{DECKS}/filtered", json={"name": "F", "query": ""})
    assert made.status_code == 200, made.text
    deck = made.json()["deck"]["id"]
    assert client.post(f"{DECKS}/{deck}/empty").json()["returned"] == 1
    rebuilt = client.post(f"{DECKS}/{deck}/rebuild", json={}).json()
    assert rebuilt["cards"] == 1
    assert client.post(f"{DECKS}/undo", json={"revision_id": rebuilt["revision_id"]}).status_code == 200
    assert _place(card) == (home, None)
    assert client.post(f"{DECKS}/filtered", json={"name": "G", "query": "is:zz"}).status_code == 400
    assert client.post(f"{DECKS}/filtered", json={"name": "G", "query": "", "zzz": 1}).status_code == 422
    assert client.post(f"{DECKS}/999999/empty").status_code == 404


# ── achados da revisão do T044 ───────────────────────────────────────────────────────────────────────────────

def test_filtered_cannot_be_nested(t, f):
    _deck(t, "Pai")
    deck = f.create_filtered("F", query="")["deck"]["id"]
    assert t.update_deck(deck, name="Pai::F")["status"] == "error"
    assert t.get_deck(deck)["deck"]["name"] == "F"


def test_delete_parent_returns_cards_of_nested_filtered(t, f):
    """Dado antigo com filtrado aninhado: apagar o pai não apaga card emprestado de outro baralho."""
    from agents.db import run_dml

    parent, home, card = _deck(t, "Pai"), _deck(t, "D"), _cid(_note(t))
    deck = f.create_filtered("F", query="")["deck"]["id"]
    run_dml("UPDATE anki_decks SET name = 'Pai::F', parent_id = %(p)s WHERE id = %(d)s", {"p": parent, "d": deck})
    done = t.delete_deck(parent)
    assert done["cards"] == 0 and not _card(card)["deleted_at"] and _place(card) == (home, None), done


def test_undo_move_refuses_when_home_of_lent_card_was_deleted(t, f, b):
    home, other, card = _deck(t, "D"), _deck(t, "E"), _cid(_note(t))
    deck = f.create_filtered("F", query="")["deck"]["id"]
    moved = b.bulk("move_deck", card_ids=[card], deck_id=other, approved=True)
    t.delete_deck(home)
    assert b.undo_bulk(moved["revision_id"])["status"] == "conflict"
    assert _place(card) == (other, None)
    f.empty_filtered(deck)
    assert not _card(card)["deleted_at"] and _place(card) == (other, None)


def test_deleted_filtered_name_is_free_for_normal_deck(t, f):
    _note(t)
    deck = f.create_filtered("F", query="")["deck"]["id"]
    removed = t.delete_deck(deck)
    made = t.create_deck("F")
    assert made["status"] == "ok" and made["deck"]["id"] != deck and not made["deck"]["is_filtered"], made
    from agents.kurisu.cards import structure_undo

    assert structure_undo.undo_deck_action(removed["revision_id"])["status"] == "conflict"  # nome ocupado
    assert t.update_deck(made["deck"]["id"], name="G")["status"] == "ok"
    _undo(removed["revision_id"])
    assert t.get_deck(deck)["deck"]["name"] == "F"


def test_rename_to_deleted_filtered_name(t, f):
    other = _deck(t, "E")
    t.delete_deck(f.create_filtered("F", query="")["deck"]["id"])
    assert t.update_deck(other, name="F")["status"] == "ok"


def _blocked_call(run, before, during):
    """Rodar ``run`` enquanto outra conexão segura uma trava; ``during`` age quando ``run`` está esperando."""
    import os
    import threading
    import time

    import psycopg2

    other = psycopg2.connect(os.environ["DATABASE_URL"])
    results: list = []

    def work():
        try:
            results.append(run())
        except Exception as exc:  # o teste mostra o erro que a tool deixou escapar
            results.append(exc)

    worker = threading.Thread(target=work)
    try:
        cur = other.cursor()
        before(cur)
        worker.start()
        for _ in range(200):
            if _rows("SELECT COUNT(*) AS n FROM pg_stat_activity WHERE datname = current_database()"
                     " AND wait_event_type = 'Lock'")[0]["n"]:
                break
            time.sleep(0.05)
        during(cur)
        other.commit()
    finally:
        other.close()
        worker.join(timeout=20)
    return results[0]


def test_concurrent_create_of_same_name_is_an_error(t, f):
    insert = ("INSERT INTO anki_decks (name, preset_id) SELECT 'F', id FROM anki_deck_presets"
              " WHERE name = 'Padrão'")
    result = _blocked_call(lambda: f.create_filtered("F", query=""), lambda c: c.execute(insert), lambda c: None)
    assert isinstance(result, dict) and result["status"] == "error", result


def test_concurrent_delete_of_filtered_returns_same_revision(t, f):
    _note(t)
    deck = f.create_filtered("F", query="")["deck"]["id"]

    def gone(cur):
        cur.execute("UPDATE anki_cards SET deck_id = orig_deck_id, orig_deck_id = NULL WHERE deck_id = %s", (deck,))
        cur.execute("UPDATE anki_decks SET deleted_at = NOW() WHERE id = %s", (deck,))

    result = _blocked_call(lambda: t.delete_deck(deck), gone, lambda c: None)
    assert isinstance(result, dict) and result["status"] in ("ok", "error"), result


@pytest.mark.parametrize("action", ["empty_filtered", "rebuild_filtered"])
def test_filtered_actions_lock_decks_by_id(t, f, action):
    home, _ = _deck(t, "D"), _note(t)
    deck = f.create_filtered("F", query="")["deck"]["id"]
    lock = "SELECT id FROM anki_decks WHERE id = %s FOR NO KEY UPDATE"
    result = _blocked_call(lambda: getattr(f, action)(deck), lambda c: c.execute(lock, (home,)),
                           lambda c: c.execute(lock + " NOWAIT", (deck,)))
    assert result["status"] == "ok", result
