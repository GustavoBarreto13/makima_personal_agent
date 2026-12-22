"""Pontes da spec 089: hábito automático na Kaguya (T056) e flashcards no RAG local (T059).

Usa o mesmo banco descartável dos demais testes de cards (``KURISU_CARDS_TEST_DATABASE_URL``).
"""

import logging
import os
import uuid
from datetime import datetime, timezone

import pytest

from agents.kaguya import habit_source_providers as fontes
from agents.kurisu.rag_local import exporters, indexer
from tests.agents.test_kurisu_cards_tools import _banco, _nota, t  # noqa: F401 (fixtures reaproveitadas)

pytestmark = pytest.mark.skipif(
    not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado"
)


def _revlog(card_id, deck_id, quando, tipo="review", desfeita=False):
    """Grava uma linha de histórico direto na tabela, com o instante escolhido."""
    from agents.db import run_dml

    run_dml(
        "INSERT INTO anki_revlog (client_rev_id, card_id, deck_id, reviewed_at, rating, review_type, undone_at)"
        " VALUES (%s, %s, %s, %s, 3, %s, %s)",
        (str(uuid.uuid4()), card_id, deck_id, quando, tipo, quando if desfeita else None),
    )


def _utc(dia, hora, minuto=0):
    return datetime(2026, 12, dia, hora, minuto, tzinfo=timezone.utc)


def _deck(t, nome="Japonês"):  # noqa: F811
    return t.create_deck(nome)["deck"]["id"]


def _card_de(t, nota):  # noqa: F811
    from agents.db import run_select

    return run_select("SELECT id FROM anki_cards WHERE note_id = %s", (nota,))[0]["id"]


def _criar(t, deck, frente="犬", verso="cachorro", **kw):  # noqa: F811
    return _nota(t, deck, frente, verso, **kw)[0]["id"]


def _docs():
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        return exporters.GRUPOS["flashcards"][1](cur)


# ── T056: hábito automático ──────────────────────────────────────────────────

def test_habito_conta_respostas_por_dia_civil_de_sao_paulo(t):  # noqa: F811
    deck = _deck(t)
    card = _card_de(t, _criar(t, deck))
    _revlog(card, deck, _utc(21, 2, 30))                    # 20/12 23:30 em SP
    _revlog(card, deck, _utc(21, 3, 30))                    # 21/12 00:30 em SP (antes da virada das 04:00)
    _revlog(card, deck, _utc(21, 15))
    _revlog(card, deck, _utc(21, 16), desfeita=True)
    _revlog(card, deck, _utc(21, 17), tipo="manual")
    assert fontes.get_activity("kurisu_cards", "2026-12-20", "2026-12-21") == {"2026-12-20": 1.0, "2026-12-21": 2.0}
    assert fontes.get_activity("kurisu_cards", "2026-12-21", "2026-12-21") == {"2026-12-21": 2.0}


def test_habito_registrado_e_degrada_em_silencio(t, monkeypatch, caplog):  # noqa: F811
    assert {"id": "kurisu_cards", "name": "Flashcards (Kurisu)"} in fontes.list_providers()
    from agents.kurisu.cards import habit_provider

    def quebra(*_a, **_k):
        raise RuntimeError("banco fora")

    monkeypatch.setattr(habit_provider, "run_select", quebra)
    with caplog.at_level(logging.ERROR):
        assert fontes.get_activity("kurisu_cards", "2026-12-20", "2026-12-21") == {}
    assert "kurisu_cards" in caplog.text                    # não some sem deixar rastro no log


# ── T059: RAG local ──────────────────────────────────────────────────────────

def test_rag_exporta_texto_limpo_so_de_decks_marcados(t):  # noqa: F811
    deck, fora = _deck(t), _deck(t, "Particular")
    t.update_deck(fora, rag_indexed=False)
    nota = _criar(t, deck, "<b>犬</b>[sound:a.mp3]", "cachorro<script>x()</script>")
    _criar(t, fora, "segredo", "não indexar")
    docs = _docs()
    assert [d.source_ref for d in docs] == [f"anki-note:{nota}"]
    doc = docs[0]
    texto = " ".join(f"{p.header}\n{p.texto}" for p in doc.pedacos)
    assert texto.index("Frente:") < texto.index("Verso:")   # ordem do tipo de nota, não a do jsonb
    assert (doc.corpus, doc.domain, doc.grupo) == ("operacional", "flashcards", "flashcards")
    assert "犬" in texto and "cachorro" in texto and "Japonês" in texto
    assert "<b>" not in texto and "sound:" not in texto and "x()" not in texto


def test_rag_retira_nota_apagada_deck_apagado_e_deck_desmarcado(t):  # noqa: F811
    a, b, c = _deck(t, "A"), _deck(t, "B"), _deck(t, "C")
    na, nb, nc = _criar(t, a, "um"), _criar(t, b, "dois"), _criar(t, c, "tres")
    assert len(_docs()) == 3
    t.delete_note(na)
    assert {d.source_ref for d in _docs()} == {f"anki-note:{nb}", f"anki-note:{nc}"}
    t.delete_deck(b)
    assert [d.source_ref for d in _docs()] == [f"anki-note:{nc}"]
    t.update_deck(c, rag_indexed=False)
    assert _docs() == []


def test_rag_card_emprestado_a_filtrado_segue_o_deck_de_origem(t):  # noqa: F811
    from agents.db import run_dml

    casa, outro = _deck(t, "Casa"), _deck(t, "Filtrado")
    nota = _criar(t, casa)
    t.update_deck(outro, rag_indexed=False)
    run_dml("UPDATE anki_cards SET orig_deck_id = deck_id, deck_id = %s WHERE note_id = %s", (outro, nota))
    assert [d.source_ref for d in _docs()] == [f"anki-note:{nota}"]


def test_rag_exporta_nota_curta_com_menos_de_20_caracteres(t):  # noqa: F811
    """Flashcard curto (< 20 chars) não pode sumir do índice; só nota sem nenhum texto limpo fica de fora."""
    deck = _deck(t, "Kanji")
    curta_1 = _criar(t, deck, "犬", "")                    # "Frente: 犬" (9 caracteres)
    curta_2 = _criar(t, deck, "a", "b")                    # "Frente: a\nVerso: b" (18 caracteres)
    so_midia = _criar(t, deck, '<img src="x.png">[sound:a.mp3]', "")
    docs = _docs()
    assert {d.source_ref for d in docs} == {f"anki-note:{curta_1}", f"anki-note:{curta_2}"}
    assert f"anki-note:{so_midia}" not in {d.source_ref for d in docs}
    assert all(len(d.pedacos) == 1 for d in docs)


def test_trava_de_50_por_cento_nao_segura_retirada_de_flashcards():
    existentes = {f"anki-note:{i}": "flashcards" for i in range(10)}
    remover, avisos = indexer.decidir_remocoes(existentes, set(), {"flashcards"}, exporters.DOMINIOS_SEM_TRAVA)
    assert len(remover) == 10 and avisos == []
    assert indexer.decidir_remocoes(existentes, set(), set(), exporters.DOMINIOS_SEM_TRAVA) == ([], [])


def test_sync_retira_do_indice_ao_desmarcar_o_deck(t, monkeypatch):  # noqa: F811
    """Ponta a ponta: precisa de pgvector; sem a extensão no servidor de teste, o caso é pulado."""
    from pathlib import Path

    from agents.db import get_conn, run_select
    from tests.agents import rag_fakes

    if not run_select("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'"):
        pytest.skip("Servidor de teste sem pgvector")
    with get_conn() as conn, conn.cursor() as cur:   # sem parâmetros: o arquivo tem "%" em comentários
        cur.execute(Path("agents/kurisu/rag_local/schema_pg.sql").read_text(encoding="utf-8"))
    rag_fakes.instalar(monkeypatch)
    deck = _deck(t)
    for i in range(5):
        _criar(t, deck, f"palavra {i}", "significado bem explicado para formar um pedaço")
    contar = lambda: run_select("SELECT COUNT(DISTINCT source_ref) AS n FROM rag_chunks WHERE domain = 'flashcards'")[0]["n"]
    assert indexer.sync(trigger="cli", grupos=["flashcards"])["status"] == "ok" and contar() == 5
    t.update_deck(deck, rag_indexed=False)
    assert indexer.sync(trigger="cli", grupos=["flashcards"])["status"] == "ok" and contar() == 0
