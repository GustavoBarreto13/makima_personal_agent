"""Round-trip dos cards (spec 089, T047): importar, exportar e reimportar sem perder nada; busca hostil.

Rodam só com ``KURISU_CARDS_TEST_DATABASE_URL`` apontando para um PostgreSQL descartável.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tests.agents import _apkg_builder as B
from tests.agents.test_kurisu_cards_browser import (  # noqa: F401 (fixtures compartilhadas)
    _banco, _cid, _cloze, _deck, _note, _rows, b, pytestmark, t,
)
from tests.agents.test_kurisu_cards_exporter import PNG, _export, _reimport, _store, _wipe, env  # noqa: F401

SP = ZoneInfo("America/Sao_Paulo")


def _state():
    """Tudo que precisa sobreviver: notas, cards com agendamento e bandeira, histórico e mídias."""
    notes = _rows("SELECT n.guid, n.fields, n.kurisu_notes, n.tags, t.name AS type FROM anki_notes n"
                  " JOIN anki_notetypes t ON t.id = n.notetype_id WHERE n.deleted_at IS NULL ORDER BY n.guid")
    cards = _rows("SELECT n.guid, c.template_ord, d.name AS deck, c.queue, c.prev_queue, c.reps, c.lapses, c.flag,"
                  " c.step_index, c.stability, c.difficulty, c.interval_days, c.legacy_ease, c.due_at, c.last_review_at"
                  " FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id JOIN anki_decks d ON d.id = c.deck_id"
                  " WHERE c.deleted_at IS NULL ORDER BY n.guid, c.template_ord")
    for card in cards:
        queue = (card["prev_queue"] or card["queue"]).split(":")[-1]
        due, last = card.pop("due_at"), card.pop("last_review_at")
        # O formato do Anki guarda revisão em dias e o resto em segundos: é essa a precisão que se cobra.
        if due is None or queue == "new":
            card["due"] = None
        elif queue in ("review", "day_learn"):
            card["due"] = str((_instant(due) - timedelta(hours=4)).date())
        else:
            card["due"] = int(_instant(due).timestamp())
        card["last"] = int(_instant(last).timestamp()) if last else None
        for key in ("stability", "difficulty", "interval_days", "legacy_ease"):
            card[key] = None if card[key] is None else round(float(card[key]), 2)
    revlog = _rows("SELECT n.guid, c.template_ord, r.rating, r.review_type, r.duration_ms, r.reviewed_at"
                   " FROM anki_revlog r JOIN anki_cards c ON c.id = r.card_id JOIN anki_notes n ON n.id = c.note_id"
                   " WHERE r.undone_at IS NULL ORDER BY n.guid, c.template_ord, r.reviewed_at, r.id")
    for row in revlog:
        row["reviewed_at"] = int(_instant(row["reviewed_at"]).timestamp())
    media = _rows("SELECT filename, sha256 FROM anki_media ORDER BY filename")
    order = _rows("SELECT n.guid, c.template_ord FROM anki_cards c JOIN anki_notes n ON n.id = c.note_id"
                  " WHERE c.queue = 'new' AND c.deleted_at IS NULL ORDER BY c.deck_id, c.due_order")
    return {"notes": notes, "cards": cards, "revlog": revlog, "media": media, "new_order": order}


def _instant(value):
    """Data vinda do banco (texto ISO ou ``datetime``) em São Paulo."""
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    return moment.astimezone(SP)


def _fresh_storage():
    """Bucket vazio: prova que os bytes da mídia vieram de dentro do pacote."""
    from agents.kurisu.cards import media

    storage = media.MemoryStorage()
    media.set_storage(storage)
    return storage


def _compare(before, after):
    for key in before:
        assert after[key] == before[key], key


def _build_everything(t):
    """Um card em cada situação que o agendador conhece, com mídia, bandeiras e anotações."""
    from agents.db import run_dml

    image, audio = _store("gato.png"), _store("_fonte.png", PNG + b" ")
    now = datetime.now(timezone.utc)

    def card(front, **kwargs):
        return _cid(_note(t, front, "verso", deck="R::Sub", **kwargs))

    mature = card(f'maduro <img src="{image}">', tags=["animal", "n5::kanji"])
    for days, rating in ((30, 3), (20, 3), (2, 4)):
        assert t.record_review(mature, rating=rating, now=now - timedelta(days=days), duration_ms=4321)["status"] == "ok"
    t.set_card_flag(mature, 7)
    learning = card("aprendendo")
    assert t.record_review(learning, rating=3)["status"] == "ok"
    lapsed = card("esquecido")
    for days, rating in ((40, 4), (10, 1)):
        assert t.record_review(lapsed, rating=rating, now=now - timedelta(days=days))["status"] == "ok"
    suspended = card("suspenso")
    assert t.record_review(suspended, rating=4)["status"] == "ok"
    t.suspend_card(suspended)
    t.set_card_flag(suspended, 1)
    fresh_suspended = card("novo suspenso")
    t.suspend_card(fresh_suspended)
    first, second = card("novo um"), card("novo dois")
    run_dml("UPDATE anki_cards SET due_order = 900 WHERE id = %s", (first,))
    run_dml("UPDATE anki_cards SET due_order = 800 WHERE id = %s", (second,))
    buried = card("enterrado")
    assert t.record_review(buried, rating=4)["status"] == "ok"
    run_dml("UPDATE anki_cards SET prev_queue = queue, queue = 'user_buried' WHERE id = %s", (buried,))
    cloze = _note(t, "{{c1::um}} {{c2::dois}} [sound:som.mp3]", "extra", deck="R", notetype=_cloze(t))
    run_dml("UPDATE anki_notes SET kurisu_notes = %s WHERE id = %s", ('lembrete <b>&\nsegunda "linha"', cloze["id"]))
    assert audio


@pytest.mark.parametrize("scope", ["deck", "collection"])
def test_export_reimport_keeps_everything(t, env, scope):
    from agents.db import run_dml
    from agents.kurisu.cards import exporter

    _build_everything(t)
    if scope == "deck":  # sem ligação com nota, a mídia solta não entra no pacote de um baralho
        run_dml("DELETE FROM anki_media WHERE filename = '_fonte.png'")
    else:
        run_dml("UPDATE anki_notetypes SET css = css || ' @font-face{src:url(_fonte.png)}' WHERE anki_mid = -1")
    try:
        before = _state()
        path = _export(exporter.export_package, _deck(t, "R") if scope == "deck" else None)
        _wipe()
        _fresh_storage()
        _reimport(path, reset_scheduling=False)
        _compare(before, _state())
    finally:
        run_dml("UPDATE anki_notetypes SET css = split_part(css, ' @font-face', 1) WHERE anki_mid = -1")


@pytest.mark.parametrize("build", [B.build_v11, B.build_v18], ids=["schema11", "schema18"])
def test_import_export_reimport_of_external_package(t, env, build):
    from agents.kurisu.cards import exporter

    tmp, _ = env
    base = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp() * 1000)
    notes = B.kaishi_notes(3)
    notes[0].update(type=2, queue=2, due=2000, ivl=21, factor=2500, reps=3, lapses=0)
    revlog = [(base, 10000, 3, 1, 0), (base + 86_400_000, 10000, 3, 3, 1), (base + 2 * 86_400_000, 10000, 3, 5, 3)]
    _reimport(Path(build(tmp / "externo.apkg", notes, revlog)), reset_scheduling=False)
    before = _state()
    assert before["notes"] and before["cards"] and before["revlog"]
    path = _export(exporter.export_package, None)
    _wipe()
    _fresh_storage()
    _reimport(path, reset_scheduling=False)
    _compare(before, _state())
    # Reimportar por cima do que já existe não duplica nem altera nada.
    path = _export(exporter.export_package, None)
    _reimport(path, reset_scheduling=False)
    _compare(before, _state())


# ── busca hostil ──────────────────────────────────────────────────────────────────────────────────────────────

_HOSTILE = [
    "'", "''", "\\", "a\\", '\\"', "%", "_", "--", ";", "/*", "$$ x $$", "deck:'", "tag:\\", "flag:1'--",
    "prop:ivl>=1;DROP", "prop:ivl>=1)) OR ((1=1", "is:new' OR '1'='1", "added:1;--", "rated:1:1 OR 1=1",
    "Frente:' UNION SELECT null--", "nome'); DROP TABLE anki_notes;--:x", ":", "::", "a:", ":a", "-:-",
    '"' * 999, "(" * 999, ")" * 999, "-" * 999, "or " * 300, "a " * 500, "*" * 999, "\\" * 999,
    "x" * 1_000_000, "a\x00b", "a\ud800b", "added:²", "rated:²", "added:" + "9" * 900, "flag:①", "prop:ivl>=²",
    "deck:\U0001f600", "\u202e", "%(a)s", "{0.__class__}",
]


@pytest.mark.parametrize("q", _HOSTILE, ids=range(len(_HOSTILE)))
def test_hostile_search_never_raises_nor_writes(t, b, q):
    card = _cid(_note(t))
    result = b.search(q)
    assert result["status"] in ("ok", "error"), result
    if result["status"] == "error":  # mensagem nossa, em português, sem texto interno do Python ou do banco
        assert not any(word in result["message"] for word in ("invalid literal", "Traceback", "psycopg", "syntax"))
    assert b.search("", ids_only=True)["ids"] == [card]


@pytest.mark.parametrize("q", ["added:²", "rated:²", "added:١"])
def test_non_ascii_digits_get_our_message(t, b, q):
    result = b.search(q)
    assert result["status"] == "error" and result["message"] == "Use um número de dias de 1 a 36500."
