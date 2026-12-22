"""Testes de ``agents/kurisu/cards/tools.py`` com PostgreSQL descartável.

Rodam só quando ``KURISU_CARDS_TEST_DATABASE_URL`` aponta para um servidor PostgreSQL de teste
(cada execução cria e apaga um banco temporário próprio; o banco principal nunca é tocado).
"""

import os
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

pytestmark = pytest.mark.skipif(
    not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado"
)

SP = ZoneInfo("America/Sao_Paulo")
# 21/12/2026 10:00 em São Paulo — bem depois da virada das 04:00.
NOW = datetime(2026, 12, 21, 13, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def _banco():
    """Cria o banco temporário uma vez por módulo e aponta ``DATABASE_URL`` para ele."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@pytest.fixture
def t(_banco):
    """Módulo ``tools`` com o conteúdo do usuário zerado (os seeds de NoteTypes/preset ficam)."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema, tools

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_note_revisions, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_deck_presets WHERE name <> 'Padrão'")
    run_dml("UPDATE anki_config SET rollover_hour = 4, learn_ahead_min = 20, two_button_mode = FALSE, low_energy_batch_size = 5")
    return tools


def _basico(t):
    """ID do tipo de nota seed 'Básico'."""
    return next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico")


def _nota(t, deck_id, frente="犬", verso="cachorro", **kw):
    """Cria uma nota Básico e devolve (nota, primeiro card)."""
    r = t.create_note(_basico(t), {"Frente": frente, "Verso": verso}, deck_id, **kw)
    assert r["status"] == "ok", r
    return r["note"], r["note"]["cards"][0]


# ── presets / config ─────────────────────────────────────────────────────────────────────────────────────────


def test_config_padrao_e_atualizacao_validada(t):
    """A virada padrão é 04:00; valores fora da faixa e campos desconhecidos são recusados."""
    assert t.get_config()["config"]["rollover_hour"] == 4
    assert t.update_config(rollover_hour=5)["config"]["rollover_hour"] == 5
    assert t.update_config(rollover_hour=24)["status"] == "error"
    assert t.update_config(streak_dias=3)["status"] == "error"


def test_crud_de_preset_com_validacao(t):
    """Cria, edita, recusa valores inválidos e protege o preset Padrão e os presets em uso."""
    p = t.create_preset("Japonês", new_per_day=20, desired_retention=0.92)["preset"]
    assert p["new_per_day"] == 20 and p["desired_retention"] == 0.92 and len(p["fsrs_weights"]) == 21
    assert t.create_preset("Japonês")["status"] == "error"                       # nome repetido
    assert t.create_preset("X", desired_retention=0.5)["status"] == "error"      # fora de 0,70..0,99
    assert t.create_preset("Y", fsrs_weights=[1.0] * 3)["status"] == "error"
    assert t.create_preset("Z", review_sort_order="aleatorio")["status"] == "error"
    assert t.update_preset(p["id"], easy_days=[1, 1, 1, 1, 1, 0.5, 0], name="JP")["preset"]["name"] == "JP"
    assert t.update_preset(p["id"], easy_days=[1, 2])["status"] == "error"
    deck = t.create_deck("JP", preset_id=p["id"])["deck"]
    assert t.delete_preset(p["id"])["status"] == "error"                         # em uso
    t.delete_deck(deck["id"])
    assert t.delete_preset(p["id"])["status"] == "ok"
    padrao = next(x for x in t.list_presets()["presets"] if x["name"] == "Padrão")
    assert t.delete_preset(padrao["id"])["status"] == "error"


# ── baralhos ─────────────────────────────────────────────────────────────────────────────────────────────────


def test_hierarquia_de_baralhos_renomear_e_apagar(t):
    """``A::B::C`` cria os ancestrais; renomear o pai move os filhos; apagar leva a subárvore e os cards."""
    c = t.create_deck("Japonês::Kaishi::Verbos", lang="ja")["deck"]
    nomes = {d["name"]: d for d in t.list_decks()["decks"]}
    assert set(nomes) == {"Japonês", "Japonês::Kaishi", "Japonês::Kaishi::Verbos"}
    assert nomes["Japonês::Kaishi"]["parent_id"] == nomes["Japonês"]["id"] and c["parent_id"] == nomes["Japonês::Kaishi"]["id"]
    assert t.create_deck("Japonês::Kaishi")["status"] == "error"
    assert t.create_deck("A::::B")["status"] == "error"
    _nota(t, c["id"])
    r = t.update_deck(nomes["Japonês"]["id"], name="Idiomas::JP")
    assert r["status"] == "ok"
    assert {d["name"] for d in t.list_decks()["decks"]} == {"Idiomas", "Idiomas::JP", "Idiomas::JP::Kaishi", "Idiomas::JP::Kaishi::Verbos"}
    assert t.update_deck(nomes["Japonês"]["id"], name="Idiomas::JP::Dentro")["status"] == "error"   # dentro de si mesmo
    out = t.delete_deck(r["deck"]["id"])
    assert out["status"] == "ok" and out["decks"] == 3 and out["cards"] == 1
    assert all(not d["name"].startswith("Idiomas::JP") for d in t.list_decks()["decks"])


def test_contagens_do_baralho(t):
    """list_decks conta cards totais e novos."""
    d = t.create_deck("Geral")["deck"]
    for i in range(3):
        _nota(t, d["id"], frente=f"f{i}")
    deck = next(x for x in t.list_decks()["decks"] if x["id"] == d["id"])
    assert deck["card_count"] == 3 and deck["new_count"] == 3 and deck["review_due_count"] == 0


# ── notetypes / notas / cards ────────────────────────────────────────────────────────────────────────────────


def test_notetypes_seed_e_crud(t):
    """Os 5 NoteTypes nativos existem; criar/renomear/apagar respeita as regras."""
    nomes = {n["name"] for n in t.list_notetypes()["notetypes"]}
    assert {"Básico", "Omissão de palavras (Cloze)", "Oclusão de imagem (Image Occlusion)"} <= nomes
    nt = t.create_notetype("Vocab", ["Palavra", "Leitura"], [{"name": "Reconhecer", "qfmt": "{{Palavra}}", "afmt": "{{Leitura}}"}], lang="ja")["notetype"]
    assert nt["fields"][1]["name"] == "Leitura"
    assert t.create_notetype("Ruim", ["A", "A"], [{"qfmt": "{{A}}"}])["status"] == "error"
    assert t.update_notetype(nt["id"], fields=["Palavra"])["status"] == "error"      # remover campo exige proposta
    assert t.update_notetype(nt["id"], fields=["Palavra", "Leitura", "Áudio"])["status"] == "ok"
    d = t.create_deck("V")["deck"]
    assert t.create_note(nt["id"], {"Palavra": "猫"}, d["id"])["status"] == "ok"
    assert t.delete_notetype(nt["id"])["status"] == "error"                           # há nota usando


def test_criacao_de_nota_basica_invertida_e_cloze(t):
    """Básico → 1 card; Invertido → 2; Cloze → um card por número de lacuna; sem lacuna é erro."""
    d = t.create_deck("Geral")["deck"]
    por_nome = {n["name"]: n["id"] for n in t.list_notetypes()["notetypes"]}
    basica = t.create_note(por_nome["Básico"], {"Frente": "a", "Verso": "b"}, d["id"], tags=["x y", "x_y", "z"])["note"]
    assert len(basica["cards"]) == 1 and basica["tags"] == ["x_y", "z"] and basica["sort_field"] == "a"
    inv = t.create_note(por_nome["Básico (e cartão invertido)"], {"Frente": "a", "Verso": "b"}, d["id"])["note"]
    assert sorted(c["template_ord"] for c in inv["cards"]) == [0, 1]
    so_frente = t.create_note(por_nome["Básico (e cartão invertido)"], {"Frente": "só frente"}, d["id"])["note"]
    assert [c["template_ord"] for c in so_frente["cards"]] == [0]                     # verso vazio: sem card reverso
    cloze = t.create_note(por_nome["Omissão de palavras (Cloze)"], {"Texto": "{{c1::Tóquio}} fica no {{c2::Japão}} e {{c1::é grande}}"}, d["id"])["note"]
    assert sorted(c["template_ord"] for c in cloze["cards"]) == [0, 1]
    assert t.create_note(por_nome["Omissão de palavras (Cloze)"], {"Texto": "sem lacuna"}, d["id"])["status"] == "error"
    assert t.create_note(por_nome["Básico"], {"Inexistente": "x"}, d["id"])["status"] == "error"
    assert t.create_note(por_nome["Básico"], {"Frente": ""}, d["id"])["status"] == "error"


def test_guid_unico_e_busca_de_notas(t):
    """guid repetido é recusado; list_notes filtra por baralho (com filhos), etiqueta e texto (com % literal)."""
    pai = t.create_deck("Pai")["deck"]
    filho = t.create_deck("Pai::Filho")["deck"]
    outro = t.create_deck("Outro")["deck"]
    _nota(t, filho["id"], frente="<b>gato</b>", tags=["animal"], guid="g-1")
    _nota(t, outro["id"], frente="100% puro", verso="x")
    assert t.create_note(_basico(t), {"Frente": "z"}, outro["id"], guid="g-1")["status"] == "error"
    assert t.list_notes(deck_id=pai["id"])["total"] == 1
    assert t.list_notes(tag="animal")["total"] == 1
    assert t.list_notes(q="gato")["total"] == 1
    assert t.list_notes(q="100%")["total"] == 1 and t.list_notes(q="%")["total"] == 1 and t.list_notes(q="'; DROP TABLE anki_notes; --")["total"] == 0
    assert t.list_notes(q="_")["total"] == 0                                            # _ não é curinga


def test_atualizar_nota_cria_cards_novos_e_apagar(t):
    """Editar o verso de uma nota invertida cria o card reverso; apagar leva nota e cards."""
    d = t.create_deck("G")["deck"]
    por_nome = {n["name"]: n["id"] for n in t.list_notetypes()["notetypes"]}
    nota = t.create_note(por_nome["Básico (e cartão invertido)"], {"Frente": "a"}, d["id"])["note"]
    assert len(nota["cards"]) == 1
    up = t.update_note(nota["id"], fields={"Verso": "b"}, tags=["t"], kurisu_notes="Mnemônico em PT-BR")["note"]
    assert len(up["cards"]) == 2 and up["tags"] == ["t"] and up["kurisu_notes"] == "Mnemônico em PT-BR"
    assert "Mnemônico" in t.list_notes(q="mnemônico")["notes"][0]["search_text"]
    assert t.delete_note(nota["id"])["cards"] == 2
    assert t.get_note(nota["id"])["status"] == "error"


def test_suspender_enterrar_bandeira_e_mover(t):
    """Operações diretas de card voltam ao estado original quando revertidas."""
    a = t.create_deck("A")["deck"]
    b = t.create_deck("B")["deck"]
    _, card = _nota(t, a["id"])
    assert t.suspend_card(card["id"])["card"]["queue"] == "suspended"
    assert t.suspend_card(card["id"], False)["card"]["queue"] == "new"
    assert t.bury_card(card["id"])["card"]["queue"] == "user_buried"
    assert t.bury_card(card["id"], False)["card"]["queue"] == "new"
    assert t.set_card_flag(card["id"], 3)["card"]["flag"] == 3 and t.set_card_flag(card["id"], 9)["status"] == "error"
    assert t.move_card(card["id"], b["id"])["card"]["deck_id"] == b["id"]
    assert t.list_cards(deck_id=b["id"], queue="new")["total"] == 1 and t.list_cards(queue="xyz")["status"] == "error"


# ── fila ─────────────────────────────────────────────────────────────────────────────────────────────────────


def test_fila_respeita_limite_de_novos_e_hierarquia(t):
    """O limite de novos do pai governa os filhos e o que foi estudado hoje é descontado."""
    p = t.create_preset("Pouco", new_per_day=2)["preset"]
    pai = t.create_deck("Pai", preset_id=p["id"])["deck"]
    f1 = t.create_deck("Pai::F1")["deck"]
    f2 = t.create_deck("Pai::F2")["deck"]
    for i in range(3):
        _nota(t, f1["id"], frente=f"a{i}")
        _nota(t, f2["id"], frente=f"b{i}")
    fila = t.get_queue(deck_id=pai["id"], now=NOW)
    assert fila["status"] == "ok" and fila["counts"]["new"] == 2 and len(fila["items"]) == 2
    t.record_review(fila["items"][0]["card_id"], rating=3, now=NOW)
    assert t.get_queue(deck_id=pai["id"], now=NOW)["counts"]["new"] == 1               # 1 já introduzido hoje
    assert t.get_queue(deck_id=f1["id"], now=NOW)["counts"]["new"] <= 1                  # limite do pai também vale no filho
    assert t.get_queue(mode="invalido")["status"] == "error"


def test_fila_traz_campos_e_botoes(t):
    """Cada item traz os campos da nota e a previsão dos 4 botões (2 no modo simples)."""
    d = t.create_deck("G")["deck"]
    _nota(t, d["id"])
    item = t.get_queue(now=NOW)["items"][0]
    assert item["fields"]["Frente"] == "犬" and set(item["buttons"]) == {"1", "2", "3", "4"}
    t.update_config(two_button_mode=True)
    assert set(t.get_queue(now=NOW)["items"][0]["buttons"]) == {"1", "3"}


def test_dia_de_estudo_vira_as_4h(t):
    """Cards agendados para 'amanhã' só aparecem depois da virada das 04:00."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    r = t.record_review(card["id"], rating=4, now=NOW)                                  # Easy: gradua em vários dias
    due = datetime.fromisoformat(r["card"]["due_at"])
    assert due.astimezone(SP).hour == 4 and due > NOW + timedelta(days=1)
    antes = due - timedelta(minutes=1)
    depois = due + timedelta(minutes=1)
    assert t.get_queue(now=antes)["counts"]["review"] == 0
    assert t.get_queue(now=depois)["counts"]["review"] == 1


# ── revisão ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_revisao_grava_card_e_historico_na_mesma_transacao(t):
    """Responder atualiza o card (FSRS) e cria 1 linha de revlog com estado anterior."""
    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    r = t.record_review(card["id"], rating=3, duration_ms=1500, now=NOW)
    assert r["status"] == "ok" and r["duplicate"] is False
    assert r["card"]["queue"] == "learn" and r["card"]["reps"] == 1 and r["card"]["stability"] is not None
    log = run_select("SELECT * FROM anki_revlog WHERE card_id = %(c)s", {"c": card["id"]})
    assert len(log) == 1 and log[0]["rating"] == 3 and log[0]["review_type"] == "learn" and log[0]["duration_ms"] == 1500
    assert log[0]["state_before_json"]["card"]["queue"] == "new" and log[0]["undone_at"] is None


def test_client_rev_id_deixa_a_revisao_idempotente(t):
    """Reenviar o mesmo UUID não duplica revlog nem muda o card de novo."""
    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    rev = str(uuid.uuid4())
    a = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW)
    b = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW + timedelta(minutes=1))
    assert b["duplicate"] is True and b["revlog_id"] == a["revlog_id"] and b["card"]["reps"] == 1
    assert run_select("SELECT COUNT(*) AS n FROM anki_revlog")[0]["n"] == 1
    assert t.record_review(card["id"], rating=3, client_rev_id="nao-e-uuid")["status"] == "error"


def test_validacoes_da_revisao(t):
    """Nota inválida, card inexistente, card suspenso e uso conjunto de rating+answer são recusados."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    assert t.record_review(card["id"], rating=7)["status"] == "error"
    assert t.record_review(card["id"])["status"] == "error"
    assert t.record_review(card["id"], rating=3, answer="lembrei")["status"] == "error"
    assert t.record_review(card["id"], answer="talvez")["status"] == "error"
    assert t.record_review(999999, rating=3)["status"] == "error"
    t.suspend_card(card["id"])
    assert t.record_review(card["id"], rating=3)["status"] == "error"


def test_modo_dois_botoes(t):
    """'errei' vira Again e 'lembrei' vira Good no revlog."""
    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    _, c1 = _nota(t, d["id"], frente="a")
    _, c2 = _nota(t, d["id"], frente="b")
    t.record_review(c1["id"], answer="errei", now=NOW)
    t.record_review(c2["id"], answer="lembrei", now=NOW)
    ratings = {r["card_id"]: r["rating"] for r in run_select("SELECT card_id, rating FROM anki_revlog")}
    assert ratings == {c1["id"]: 1, c2["id"]: 3}


def test_irmaos_sao_enterrados_e_voltam_na_virada(t):
    """Responder um card enterra o irmão até o próximo dia de estudo; o Undo desenterra."""
    d = t.create_deck("G")["deck"]
    por_nome = {n["name"]: n["id"] for n in t.list_notetypes()["notetypes"]}
    nota = t.create_note(por_nome["Básico (e cartão invertido)"], {"Frente": "a", "Verso": "b"}, d["id"])["note"]
    c0, c1 = nota["cards"]
    r = t.record_review(c0["id"], rating=3, now=NOW)
    assert r["buried_sibling_ids"] == [c1["id"]]
    assert t.get_card(c1["id"])["card"]["queue"] == "sched_buried"
    assert t.get_queue(now=NOW)["counts"]["new"] == 0      # irmão enterrado não aparece como novo
    assert t.undo_last_review(now=NOW)["status"] == "ok"
    assert t.get_card(c1["id"])["card"]["queue"] == "new"
    # Sem Undo, na virada do dia seguinte o irmão volta sozinho.
    t.record_review(c0["id"], rating=3, now=NOW)
    amanha = NOW + timedelta(days=1)
    # O enterro termina na virada (o card volta a 'new'), mas enquanto o irmão c0 ainda está na
    # fila, o preset manda manter c1 de fora (igual ao Anki v3): só c0 aparece.
    fila = t.get_queue(now=amanha)
    assert t.get_card(c1["id"])["card"]["queue"] == "new"
    assert [i["card_id"] for i in fila["items"]] == [c0["id"]]


def _gradua(t, card_id, when):
    """Responde Easy (gradua direto) e devolve o card."""
    return t.record_review(card_id, rating=4, now=when)["card"]


def test_lapso_leech_etiqueta_e_suspende(t):
    """No limite de lapsos a nota ganha a etiqueta leech; com ação 'suspend' o card também é suspenso."""
    p = t.create_preset("Leech", leech_threshold=2, leech_action="suspend", relearning_steps_sec=[600])["preset"]
    d = t.create_deck("L", preset_id=p["id"])["deck"]
    nota, card = _nota(t, d["id"])
    quando = NOW
    c = _gradua(t, card["id"], quando)
    for lapso in (1, 2):
        quando = datetime.fromisoformat(c["due_at"]) + timedelta(hours=1)
        r = t.record_review(card["id"], rating=1, now=quando)
        c = r["card"]
        if lapso == 1:
            assert r["leech"] is False and c["queue"] == "learn"
            # reaprende (Good no único passo) e volta à revisão
            quando += timedelta(minutes=11)
            c = t.record_review(card["id"], rating=3, now=quando)["card"]
            assert c["queue"] == "review" and c["lapses"] == 1
    assert r["leech"] is True and c["queue"] == "suspended" and c["lapses"] == 2
    assert "leech" in t.get_note(nota["id"])["note"]["tags"]
    # Undo remove a etiqueta e devolve o card à fila de aprendizado.
    u = t.undo_last_review(now=quando)
    assert u["status"] == "ok" and u["card"]["queue"] == "review" and u["card"]["lapses"] == 1
    assert "leech" not in t.get_note(nota["id"])["note"]["tags"]


def test_undo_reverte_card_e_marca_revlog_sem_apagar(t):
    """O Undo restaura o card exato, mantém a linha do revlog (com undone_at) e não conta mais no dia."""
    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    before = t.get_card(card["id"])["card"]
    t.record_review(card["id"], rating=3, now=NOW)
    assert t.get_queue(now=NOW, deck_id=d["id"])["counts"]["new"] == 0              # o card já foi introduzido hoje
    u = t.undo_last_review(now=NOW + timedelta(seconds=5))
    assert u["status"] == "ok"
    after = t.get_card(card["id"])["card"]
    for col in ("queue", "step_index", "due_at", "interval_days", "stability", "difficulty", "last_review_at", "reps", "lapses"):
        assert after[col] == before[col], col
    log = run_select("SELECT undone_at FROM anki_revlog")
    assert len(log) == 1 and log[0]["undone_at"] is not None
    assert t.get_queue(now=NOW)["counts"]["new"] == 1                               # voltou a ser novo
    assert t.undo_last_review()["status"] == "error"                                 # nada mais para desfazer


def test_undo_desfaz_so_a_ultima_revisao_em_ordem(t):
    """Duas revisões: o primeiro Undo reverte a mais recente, o segundo a anterior."""
    d = t.create_deck("G")["deck"]
    _, a = _nota(t, d["id"], frente="a")
    _, b = _nota(t, d["id"], frente="b")
    t.record_review(a["id"], rating=3, now=NOW)
    t.record_review(b["id"], rating=3, now=NOW + timedelta(seconds=10))
    assert t.undo_last_review()["card"]["id"] == b["id"]
    assert t.undo_last_review()["card"]["id"] == a["id"]


def test_undo_em_conflito_nao_mexe_no_card(t):
    """Se o card foi respondido de novo depois, desfazer a revisão antiga é recusado (conflict)."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    t.record_review(card["id"], rating=3, now=NOW)
    t.record_review(card["id"], rating=3, now=NOW + timedelta(minutes=11))
    from agents.db import run_dml
    # Simula outra revisão (de outro aparelho) já aplicada ao card: o estado atual não é o da revisão a desfazer.
    run_dml("UPDATE anki_cards SET reps = reps + 1 WHERE id = %(i)s", {"i": card["id"]})
    r = t.undo_last_review(card_id=card["id"])
    assert r["status"] == "conflict"
    assert t.get_card(card["id"])["card"]["reps"] == 3


def test_limite_de_revisoes_do_dia_conta_so_revisoes_validas(t):
    """reviews_per_day desconta revisões do dia; Undo devolve a vaga."""
    p = t.create_preset("Duas", reviews_per_day=2, new_per_day=0)["preset"]
    d = t.create_deck("R", preset_id=p["id"])["deck"]
    cards = []
    for i in range(4):
        _, c = _nota(t, d["id"], frente=f"r{i}")
        cards.append(c["id"])
    passado = NOW - timedelta(days=30)
    for cid in cards:                                                              # gradua todos no passado
        r = t.record_review(cid, rating=4, now=passado)["card"]
    from agents.db import run_dml
    run_dml("UPDATE anki_cards SET due_at = %(d)s WHERE queue = 'review'", {"d": NOW - timedelta(days=1)})
    assert t.get_queue(now=NOW)["counts"]["review"] == 2
    t.record_review(cards[0], rating=3, now=NOW)
    assert t.get_queue(now=NOW)["counts"]["review"] == 1
    t.undo_last_review(now=NOW)
    assert t.get_queue(now=NOW)["counts"]["review"] == 2


# ── backlog / baixa energia / retomada ───────────────────────────────────────────────────────────────────────


def _backlog(t, n=6):
    """Cria ``n`` cards em revisão que venceram há dias (cenário de volta depois de uma pausa)."""
    from agents.db import run_dml

    d = t.create_deck("B")["deck"]
    ids = []
    for i in range(n):
        _, c = _nota(t, d["id"], frente=f"b{i}")
        t.record_review(c["id"], rating=4, now=NOW - timedelta(days=60))
        ids.append(c["id"])
    run_dml("UPDATE anki_cards SET due_at = %(d)s WHERE queue = 'review'", {"d": NOW - timedelta(days=10)})
    return d, ids


def test_baixa_energia_e_retomada_devolvem_so_um_bloco(t):
    """Os modos leves limitam ao tamanho do bloco; a retomada oferece 3 opções sem contar dias."""
    d, _ = _backlog(t, 8)
    assert len(t.get_queue(mode="low_energy", now=NOW)["items"]) == 5
    assert len(t.get_queue(mode="recovery", now=NOW)["items"]) == 5
    assert len(t.get_queue(mode="normal", now=NOW)["items"]) == 8
    r = t.get_recovery_options(now=NOW)
    assert r["has_backlog"] is True and [o["id"] for o in r["options"]] == ["resume_light", "spread_backlog", "normal_queue"]
    assert "dias" not in " ".join(map(str, r.keys()))


def test_espalhar_backlog_so_aplica_com_aprovacao(t):
    """Sem approved=True nada muda; com aprovação os vencimentos são redistribuídos respeitando o teto diário."""
    from agents.db import run_select

    d, ids = _backlog(t, 6)
    antes = {r["id"]: r["due_at"] for r in run_select("SELECT id, due_at FROM anki_cards WHERE queue = 'review'")}
    plano = t.smooth_backlog(deck_id=d["id"], horizon_days=3, daily_cap=2, now=NOW)
    assert plano["applied"] is False and plano["total"] == 6 and plano["per_day"] == {"0": 2, "1": 2, "2": 2}
    assert {r["id"]: r["due_at"] for r in run_select("SELECT id, due_at FROM anki_cards WHERE queue = 'review'")} == antes
    feito = t.smooth_backlog(deck_id=d["id"], horizon_days=3, daily_cap=2, approved=True, now=NOW)
    assert feito["applied"] is True
    assert t.get_queue(now=NOW)["counts"]["review"] == 2                              # só 2 hoje
    assert t.get_queue(now=NOW + timedelta(days=2))["counts"]["review"] == 6          # acumulado até o 3º dia
    assert t.smooth_backlog(horizon_days=0)["status"] == "error"


def test_sql_parametrizado_resiste_a_texto_malicioso(t):
    """Texto com aspas/SQL em nomes, campos e buscas é tratado como dado."""
    from agents.db import run_select

    sujo = "x'); DROP TABLE anki_cards; --"
    d = t.create_deck(sujo)["deck"]
    _nota(t, d["id"], frente=sujo, tags=[sujo])
    assert t.list_notes(q=sujo)["total"] == 1 and t.list_notes(tag=sujo.replace(" ", "_"))["total"] == 1
    assert run_select("SELECT COUNT(*) AS n FROM anki_cards")[0]["n"] == 1


# ── regressões do veredito de revisão (Fase 0) ───────────────────────────────────────────────────────────────


def _dupla(t):
    """Nota 'invertida' (2 cards irmãos) num baralho novo; devolve (deck, c0, c1)."""
    d = t.create_deck("Dupla")["deck"]
    por_nome = {n["name"]: n["id"] for n in t.list_notetypes()["notetypes"]}
    nota = t.create_note(por_nome["Básico (e cartão invertido)"], {"Frente": "a", "Verso": "b"}, d["id"])["note"]
    return d, nota["cards"][0], nota["cards"][1]


def test_client_rev_id_em_outro_card_ou_outra_nota_e_conflito(t):
    """O mesmo UUID só vale para a MESMA operação: outro card ou outra nota nunca vira ok/duplicate."""
    d = t.create_deck("G")["deck"]
    _, a = _nota(t, d["id"], frente="a")
    _, b = _nota(t, d["id"], frente="b")
    rev = str(uuid.uuid4())
    original = t.record_review(a["id"], rating=3, client_rev_id=rev, now=NOW)
    outro_card = t.record_review(b["id"], rating=3, client_rev_id=rev, now=NOW)
    assert outro_card["status"] == "conflict" and t.get_card(b["id"])["card"]["reps"] == 0
    outra_nota = t.record_review(a["id"], rating=1, client_rev_id=rev, now=NOW)
    assert outra_nota["status"] == "conflict" and t.get_card(a["id"])["card"]["reps"] == 1
    replay = t.record_review(a["id"], rating=3, client_rev_id=rev, now=NOW + timedelta(hours=1))
    assert replay["status"] == "ok" and replay["duplicate"] is True and replay["revlog_id"] == original["revlog_id"]
    assert replay["original"]["rating"] == 3 and replay["original"]["review_type"] == "learn"


def test_replay_devolve_leech_e_irmaos_originais(t):
    """O replay de uma revisão que enterrou irmãos devolve os MESMOS ids enterrados (não uma lista vazia)."""
    _, c0, c1 = _dupla(t)
    rev = str(uuid.uuid4())
    first = t.record_review(c0["id"], rating=3, client_rev_id=rev, now=NOW)
    again = t.record_review(c0["id"], rating=3, client_rev_id=rev, now=NOW)
    assert first["buried_sibling_ids"] == again["buried_sibling_ids"] == [c1["id"]]
    assert again["leech"] is False and again["duplicate"] is True


def test_mesmo_uuid_no_mesmo_card_em_paralelo_aplica_so_uma_vez(t):
    """Duas threads com o mesmo client_rev_id: uma aplica, a outra é replay; o card avança 1 única vez."""
    from concurrent.futures import ThreadPoolExecutor

    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    rev = str(uuid.uuid4())
    with ThreadPoolExecutor(4) as pool:
        rs = list(pool.map(lambda _: t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW), range(4)))
    assert all(r["status"] == "ok" for r in rs)
    assert sorted(r["duplicate"] for r in rs) == [False, True, True, True]
    assert t.get_card(card["id"])["card"]["reps"] == 1


def test_mesmo_uuid_em_cards_diferentes_em_paralelo_so_um_vence(t):
    """UUID disputado por dois cards em paralelo: um vence, o outro recebe conflict e não é alterado."""
    from concurrent.futures import ThreadPoolExecutor

    d = t.create_deck("G")["deck"]
    _, a = _nota(t, d["id"], frente="a")
    _, b = _nota(t, d["id"], frente="b")
    rev = str(uuid.uuid4())
    with ThreadPoolExecutor(2) as pool:
        rs = list(pool.map(lambda c: t.record_review(c, rating=3, client_rev_id=rev, now=NOW), [a["id"], b["id"]]))
    assert sorted(r["status"] for r in rs) == ["conflict", "ok"]
    assert sorted(t.get_card(c)["card"]["reps"] for c in (a["id"], b["id"])) == [0, 1]


@pytest.mark.parametrize("em_paralelo", [False, True], ids=["em_sequencia", "em_threads"])
def test_duas_abas_com_uuids_diferentes_gravam_uma_vez_so(t, em_paralelo):
    """Duas abas viram o card com o mesmo ``reps`` e respondem: só a primeira vale, a outra é conflito."""
    from concurrent.futures import ThreadPoolExecutor

    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    # Cada aba gera o próprio UUID, mas as duas viram o mesmo número de repetições na fila.
    revs = [str(uuid.uuid4()), str(uuid.uuid4())]

    def responde(rev):
        return t.record_review(card["id"], rating=3, client_rev_id=rev, expected_reps=card["reps"], now=NOW)

    if em_paralelo:
        with ThreadPoolExecutor(2) as pool:
            rs = list(pool.map(responde, revs))
    else:
        rs = [responde(rev) for rev in revs]

    assert sorted(r["status"] for r in rs) == ["conflict", "ok"]
    assert run_select("SELECT COUNT(*) AS n FROM anki_revlog")[0]["n"] == 1
    assert t.get_card(card["id"])["card"]["reps"] == 1
    # Reenviar o pedido que venceu (mesmo UUID, ``reps`` já antigo) continua sendo um replay aceito.
    vencedor = revs[[r["status"] for r in rs].index("ok")]
    replay = responde(vencedor)
    assert replay["status"] == "ok" and replay["duplicate"] is True


def _enterro(t, card_id):
    """Colunas que descrevem o enterro/suspensão de um card, direto do banco."""
    from agents.db import run_select

    return run_select(
        "SELECT queue, prev_queue, buried_until_day, buried_by_revlog_id FROM anki_cards WHERE id = %s", (card_id,))[0]


@pytest.mark.parametrize("por_nota", [True, False], ids=["nota", "card"])
def test_desfazer_suspensao_devolve_o_irmao_enterrado_e_o_undo_da_revisao_ainda_vale(t, por_nota):
    """Suspender e reativar recoloca o enterro como era; o Undo da revisão ainda desenterra o irmão."""
    _, c0, c1 = _dupla(t)
    t.record_review(c0["id"], rating=3, now=NOW)
    antes = _enterro(t, c1["id"])
    assert antes["queue"] == "sched_buried"
    suspende = (lambda s: t.suspend_note(c0["note_id"], s)) if por_nota else (lambda s: t.suspend_card(c1["id"], s))
    suspende(True)
    assert _enterro(t, c1["id"])["queue"] == "suspended"
    suspende(False)
    assert _enterro(t, c1["id"]) == antes
    assert t.undo_last_review(card_id=c0["id"])["status"] == "ok"
    assert _enterro(t, c1["id"])["queue"] == "new"


def test_undo_da_revisao_com_irmao_suspenso_nao_deixa_enterro_para_tras(t):
    """Revisão desfeita enquanto o irmão está suspenso: reativar depois o devolve à fila, não ao enterro."""
    _, c0, c1 = _dupla(t)
    t.record_review(c0["id"], rating=3, now=NOW)
    t.suspend_card(c1["id"])
    assert t.undo_last_review(card_id=c0["id"])["status"] == "ok"
    assert _enterro(t, c1["id"])["queue"] == "suspended"  # o Undo não reativa o que você suspendeu
    t.suspend_card(c1["id"], False)
    assert _enterro(t, c1["id"]) == {"queue": "new", "prev_queue": None, "buried_until_day": None,
                                     "buried_by_revlog_id": None}


def test_desfazer_suspensao_devolve_o_enterro_manual(t):
    """O enterro manual (``user_buried``) também volta como era depois de suspender e reativar."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    t.bury_card(card["id"], now=NOW)
    antes = _enterro(t, card["id"])
    t.suspend_note(card["note_id"])
    t.suspend_note(card["note_id"], False)
    assert _enterro(t, card["id"]) == antes


def test_suspenso_por_leech_em_outra_aba_e_conflito_e_nao_erro(t):
    """A outra aba suspendeu o card por leech: resposta antiga vira ``conflict`` (o front atualiza a fila)."""
    p = t.create_preset("Leech", leech_threshold=1, leech_action="suspend")["preset"]
    d = t.create_deck("L", preset_id=p["id"])["deck"]
    _, card = _nota(t, d["id"])
    na_tela = _gradua(t, card["id"], NOW)  # o que as duas abas estão mostrando
    quando = datetime.fromisoformat(na_tela["due_at"]) + timedelta(hours=1)
    assert t.record_review(card["id"], rating=1, now=quando)["card"]["queue"] == "suspended"

    atrasada = t.record_review(card["id"], rating=3, expected_reps=na_tela["reps"], now=quando)
    assert atrasada["status"] == "conflict"
    # Com o ``reps`` em dia não há nada de outra aba: continua o erro de card suspenso.
    atual = t.get_card(card["id"])["card"]["reps"]
    assert t.record_review(card["id"], rating=3, expected_reps=atual, now=quando)["status"] == "error"


def _respondido_duas_vezes(t):
    """Um card respondido duas vezes (ex.: aqui e depois em outro aparelho); devolve (card_id, r1, r2)."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    r1 = t.record_review(card["id"], rating=3, now=NOW)
    r2 = t.record_review(card["id"], rating=3, now=NOW + timedelta(minutes=11))
    return card["id"], r1, r2


def _desfeitas(t):
    """IDs das revisões marcadas como desfeitas, direto do banco."""
    from agents.db import run_select

    return [r["id"] for r in run_select("SELECT id FROM anki_revlog WHERE undone_at IS NOT NULL ORDER BY id")]


@pytest.mark.parametrize("chave", ["revlog_id", "client_rev_id"])
def test_desfazer_identificado_nunca_apaga_a_resposta_de_outro_aparelho(t, chave):
    """Pedir para desfazer uma revisão que já não é a última dá ``conflict`` e não muda nada."""
    card_id, r1, r2 = _respondido_duas_vezes(t)
    antes = t.get_card(card_id)["card"]
    r = t.undo_last_review(card_id=card_id, **{chave: r1[chave]})
    assert r["status"] == "conflict", r
    assert t.get_card(card_id)["card"] == antes and _desfeitas(t) == []
    # A última, identificada, é desfeita normalmente (com ou sem ``card_id``).
    ok = t.undo_last_review(**{chave: r2[chave]})
    assert ok["status"] == "ok" and ok["duplicate"] is False
    assert ok["revlog_id"] == r2["revlog_id"] and ok["client_rev_id"] == r2["client_rev_id"]
    assert ok["card"]["reps"] == 1 and _desfeitas(t) == [r2["revlog_id"]]


@pytest.mark.parametrize("chave", ["revlog_id", "client_rev_id"])
def test_repetir_o_mesmo_desfazer_nao_desfaz_a_revisao_anterior(t, chave):
    """A rede caiu e o pedido foi reenviado: 200 como repetição, sem tocar na revisão anterior."""
    card_id, _, r2 = _respondido_duas_vezes(t)
    assert t.undo_last_review(card_id=card_id, **{chave: r2[chave]})["status"] == "ok"
    antes = t.get_card(card_id)["card"]
    de_novo = t.undo_last_review(card_id=card_id, **{chave: r2[chave]})
    assert de_novo["status"] == "ok" and de_novo["duplicate"] is True
    assert de_novo["revlog_id"] == r2["revlog_id"]
    assert t.get_card(card_id)["card"] == antes and _desfeitas(t) == [r2["revlog_id"]]


def test_repetir_desfazer_depois_de_nova_resposta_e_conflito(t):
    """Desfeita aqui e respondida de novo em outro lugar: a repetição não pode devolver ``ok``."""
    card_id, _, r2 = _respondido_duas_vezes(t)
    t.undo_last_review(revlog_id=r2["revlog_id"])
    t.record_review(card_id, rating=4, now=NOW + timedelta(minutes=30))
    antes = t.get_card(card_id)["card"]
    r = t.undo_last_review(revlog_id=r2["revlog_id"])
    assert r["status"] == "conflict", r
    assert t.get_card(card_id)["card"] == antes and _desfeitas(t) == [r2["revlog_id"]]


def test_desfazer_identificado_recusa_pedido_incoerente_ou_desconhecido(t):
    """Identificador inexistente/inválido é erro; de outro card ou de duas revisões é ``conflict``."""
    card_id, r1, r2 = _respondido_duas_vezes(t)
    assert t.undo_last_review(revlog_id=999_999)["status"] == "error"
    assert t.undo_last_review(client_rev_id=str(uuid.uuid4()))["status"] == "error"
    assert t.undo_last_review(client_rev_id="nao-e-uuid")["status"] == "error"
    assert t.undo_last_review(card_id=card_id + 1, revlog_id=r2["revlog_id"])["status"] == "conflict"
    misto = t.undo_last_review(revlog_id=r2["revlog_id"], client_rev_id=r1["client_rev_id"])
    assert misto["status"] == "conflict"
    assert _desfeitas(t) == []


@pytest.mark.parametrize("mesma_revisao", [True, False], ids=["mesma_revisao", "revisoes_diferentes"])
def test_dois_desfazer_concorrentes_desfazem_no_maximo_o_que_foi_pedido(t, monkeypatch, mesma_revisao):
    """Os dois pedidos chegam ao lock juntos: a checagem feita com o lock impede desfazer a mais."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    card_id, r1, r2 = _respondido_duas_vezes(t)
    # A barreira segura cada thread imediatamente antes do lock, garantindo a disputa de verdade.
    barreira = threading.Barrier(2)
    travar = t._lock_note_cards

    def travar_junto(cur, note_id):
        barreira.wait(timeout=10)
        return travar(cur, note_id)

    monkeypatch.setattr(t, "_lock_note_cards", travar_junto)
    pedidos = [r2, r2] if mesma_revisao else [r2, r1]
    with ThreadPoolExecutor(2) as pool:
        rs = list(pool.map(lambda p: t.undo_last_review(card_id=card_id, revlog_id=p["revlog_id"]), pedidos))

    if mesma_revisao:
        assert [r["status"] for r in rs] == ["ok", "ok"]
        assert sorted(r["duplicate"] for r in rs) == [False, True]
        assert _desfeitas(t) == [r2["revlog_id"]]
    else:
        # A mais antiga só vale se chegar depois que a mais nova já foi desfeita; nunca no lugar dela.
        assert rs[0]["status"] == "ok"
        assert rs[1]["status"] in ("ok", "conflict")
        esperado = [r2["revlog_id"]] + ([r1["revlog_id"]] if rs[1]["status"] == "ok" else [])
        assert _desfeitas(t) == sorted(esperado)
    assert t.get_card(card_id)["card"]["reps"] == 2 - len(_desfeitas(t))


def test_irmaos_em_paralelo_nao_geram_deadlock(t):
    """Responder/desfazer irmãos em threads cruzadas usa a mesma ordem de locks (nota → cards por id)."""
    from concurrent.futures import ThreadPoolExecutor

    _, c0, c1 = _dupla(t)

    def trabalho(card_id):
        for _ in range(12):
            t.record_review(card_id, rating=3, now=NOW)
            t.undo_last_review(card_id=card_id)
        return True

    with ThreadPoolExecutor(2) as pool:
        assert all(f.result() for f in [pool.submit(trabalho, c0["id"]), pool.submit(trabalho, c1["id"])])


def test_undo_depois_de_suspensao_e_conflito_e_nao_sobrescreve(t):
    """Suspender o card depois da revisão impede o Undo (conflict) e preserva a suspensão."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    t.record_review(card["id"], rating=3, now=NOW)
    t.suspend_card(card["id"])
    r = t.undo_last_review(card_id=card["id"])
    assert r["status"] == "conflict"
    assert t.get_card(card["id"])["card"]["queue"] == "suspended" and t.get_card(card["id"])["card"]["reps"] == 1


def test_undo_depois_de_bandeira_ou_mudanca_de_baralho_e_conflito(t):
    """Edição manual posterior (bandeira ou mover de baralho) também bloqueia o Undo."""
    d = t.create_deck("G")["deck"]
    outro = t.create_deck("H")["deck"]
    _, a = _nota(t, d["id"], frente="a")
    _, b = _nota(t, d["id"], frente="b")
    t.record_review(a["id"], rating=3, now=NOW)
    t.set_card_flag(a["id"], 2)
    assert t.undo_last_review(card_id=a["id"])["status"] == "conflict"
    t.record_review(b["id"], rating=3, now=NOW + timedelta(seconds=5))
    t.move_card(b["id"], outro["id"])
    assert t.undo_last_review(card_id=b["id"])["status"] == "conflict"


def test_undo_so_desenterra_irmaos_ainda_enterrados_por_aquela_revisao(t):
    """Irmão que passou a ter outro enterro (outro buried_until_day) não é mexido pelo Undo."""
    from agents.db import run_dml

    _, c0, c1 = _dupla(t)
    t.record_review(c0["id"], rating=3, now=NOW)
    run_dml("UPDATE anki_cards SET buried_until_day = buried_until_day + 5 WHERE id = %(i)s", {"i": c1["id"]})
    assert t.undo_last_review()["status"] == "ok"
    sib = t.get_card(c1["id"])["card"]
    assert sib["queue"] == "sched_buried"                       # continua do jeito que está agora
    assert t.get_card(c0["id"])["card"]["reps"] == 0            # mas o card respondido foi restaurado


def test_pesos_fsrs_invalidos_sao_rejeitados_na_api_e_no_banco(t):
    """w20=0, NaN, Inf e w0<=0 falham na validação do preset E no CHECK do banco."""
    import psycopg2
    from agents.db import run_dml
    from agents.kurisu.cards.fsrs import DEFAULT_FSRS6_WEIGHTS

    ruins = []
    for idx, valor in ((20, 0.0), (20, -1.0), (0, 0.0), (3, -2.0), (5, float("nan")), (8, float("inf"))):
        w = list(DEFAULT_FSRS6_WEIGHTS)
        w[idx] = valor
        ruins.append(w)
    for i, w in enumerate(ruins):
        assert t.create_preset(f"Ruim{i}", fsrs_weights=w)["status"] == "error"
        with pytest.raises(psycopg2.errors.CheckViolation):
            run_dml("INSERT INTO anki_deck_presets (name, fsrs_weights) VALUES (%(n)s, %(w)s::double precision[])",
                    {"n": f"db{i}", "w": w})
    ok = list(DEFAULT_FSRS6_WEIGHTS)
    assert t.create_preset("Bom", fsrs_weights=ok)["status"] == "ok"
    assert t.update_preset(t.list_presets()["presets"][0]["id"], fsrs_weights=ruins[0])["status"] == "error"


def test_virada_0355_para_0405_no_banco_guarda_tempo_real(t):
    """Duas respostas atravessando a virada: o FSRS trata como outro dia, o revlog guarda os ~10 min reais."""
    from agents.db import run_select

    sp = ZoneInfo("America/Sao_Paulo")
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    p = t.create_preset("SemPassos", learning_steps_sec=[], relearning_steps_sec=[])["preset"]
    t.update_deck(d["id"], preset_id=p["id"])
    t.record_review(card["id"], rating=3, now=datetime(2026, 12, 21, 3, 55, tzinfo=sp))     # gradua (revisão)
    due = datetime.fromisoformat(t.get_card(card["id"])["card"]["due_at"])
    assert due.astimezone(sp).date() >= datetime(2026, 12, 21).date()
    t.record_review(card["id"], rating=3, now=datetime(2026, 12, 21, 4, 5, tzinfo=sp))
    log = run_select("SELECT review_type, elapsed_days FROM anki_revlog ORDER BY id")
    assert log[1]["review_type"] == "review" and log[1]["elapsed_days"] == pytest.approx(10 / 1440, abs=1e-6)


def test_duration_ms_e_limitado_a_60_segundos(t):
    """duration_ms acima do teto é gravado como MAX_ANSWER_MS; negativo é erro."""
    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    _, a = _nota(t, d["id"], frente="a")
    _, b = _nota(t, d["id"], frente="b")
    assert t.record_review(a["id"], rating=3, duration_ms=3_600_000, now=NOW)["status"] == "ok"
    assert t.record_review(b["id"], rating=3, duration_ms=1234, now=NOW)["status"] == "ok"
    assert [r["duration_ms"] for r in run_select("SELECT duration_ms FROM anki_revlog ORDER BY id")] == [t.MAX_ANSWER_MS, 1234]
    assert t.MAX_ANSWER_MS == 60_000
    assert t.record_review(a["id"], rating=3, duration_ms=-5)["status"] == "error"


def test_fila_nao_esconde_novos_de_outro_baralho_nem_por_volume(t):
    """Um baralho enorme não consome o espaço de leitura dos novos do outro; cada um respeita o próprio orçamento."""
    from agents.db import run_dml

    grande = t.create_deck("Grande")["deck"]
    pequeno = t.create_deck("Pequeno")["deck"]
    run_dml("INSERT INTO anki_notes (guid, notetype_id, fields, sort_field) SELECT 'g' || i, %(nt)s, '{\"Frente\":\"x\",\"Verso\":\"y\"}'::jsonb, 'x' FROM generate_series(1, 400) i",
            {"nt": _basico(t)})
    run_dml("INSERT INTO anki_cards (note_id, deck_id, queue, due_order) SELECT id, %(d)s, 'new', id FROM anki_notes", {"d": grande["id"]})
    _nota(t, pequeno["id"], frente="único do pequeno")
    run_dml("UPDATE anki_cards SET due_order = 10000 WHERE deck_id = %(d)s", {"d": pequeno["id"]})
    fila = t.get_queue(limit=200, now=NOW)
    por_baralho = {}
    for item in fila["items"]:
        por_baralho[item["deck_id"]] = por_baralho.get(item["deck_id"], 0) + 1
    assert por_baralho == {grande["id"]: 15, pequeno["id"]: 1}


# ── ajustes finais do Lupa ───────────────────────────────────────────────────────────────────────────────────


def test_w20_minusculo_e_null_no_vetor_sao_rejeitados(t):
    """w20=1e-6 estouraria 0.9**(1/w20): é recusado na API e no CHECK; NULL dentro do vetor também."""
    import psycopg2
    from agents.db import run_dml
    from agents.kurisu.cards import fsrs
    from agents.kurisu.cards.fsrs import DEFAULT_FSRS6_WEIGHTS

    pequeno = list(DEFAULT_FSRS6_WEIGHTS)
    pequeno[20] = 1e-6
    assert t.create_preset("W20Pequeno", fsrs_weights=pequeno)["status"] == "error"
    with pytest.raises(psycopg2.errors.CheckViolation):
        run_dml("INSERT INTO anki_deck_presets (name, fsrs_weights) VALUES ('db-w20', %(w)s::double precision[])", {"w": pequeno})
    com_null = list(DEFAULT_FSRS6_WEIGHTS)
    com_null[7] = None
    with pytest.raises(psycopg2.errors.CheckViolation):
        run_dml("INSERT INTO anki_deck_presets (name, fsrs_weights) VALUES ('db-null', %(w)s::double precision[])", {"w": com_null})
    # No limite inferior permitido (0.01) as contas continuam finitas, sem OverflowError.
    limite = list(DEFAULT_FSRS6_WEIGHTS)
    limite[20] = 0.01
    assert t.create_preset("W20Limite", fsrs_weights=limite)["status"] == "ok"
    for r in (1, 2, 3, 4):
        out = fsrs.step_memory(fsrs.MemoryState(30.0, 5.0), 30.0, r, weights=limite)
        assert out.interval_days >= 1
    assert fsrs.preview_ratings(None, 0.0, weights=limite)


def test_undo_depois_de_excluir_a_nota_e_conflito(t):
    """Excluir a nota/card depois da revisão: Undo vira conflict, sem tocar no card nem marcar undone_at."""
    from agents.db import run_select

    d = t.create_deck("G")["deck"]
    nota, card = _nota(t, d["id"])
    t.record_review(card["id"], rating=3, now=NOW)
    t.delete_note(nota["id"])
    r = t.undo_last_review(card_id=card["id"])
    assert r["status"] == "conflict"
    row = run_select("SELECT deleted_at, reps FROM anki_cards WHERE id = %(i)s", {"i": card["id"]})[0]
    assert row["deleted_at"] is not None and row["reps"] == 1
    assert run_select("SELECT undone_at FROM anki_revlog")[0]["undone_at"] is None


def test_replay_devolve_o_card_da_epoca_mesmo_apos_segunda_revisao(t):
    """Replay do UUID depois de outra revisão do card devolve o snapshot original (reps=1), não o atual."""
    d = t.create_deck("G")["deck"]
    _, card = _nota(t, d["id"])
    rev = str(uuid.uuid4())
    primeira = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW)
    t.record_review(card["id"], rating=3, now=NOW + timedelta(minutes=11))
    assert t.get_card(card["id"])["card"]["reps"] == 2
    replay = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW + timedelta(hours=2))
    assert replay["duplicate"] is True and replay["card"]["reps"] == 1
    assert replay["card"]["due_at"] == primeira["card"]["due_at"] and replay["card"]["stability"] == primeira["card"]["stability"]


def test_54_irmaos_bloqueados_nao_escondem_o_55o_novo(t):
    """54 revisões + 54 irmãos novos bloqueados à frente: o 55º novo elegível ainda aparece na fila."""
    from agents.db import run_dml

    p = t.create_preset("UmNovo", new_per_day=1)["preset"]
    d = t.create_deck("Irmaos", preset_id=p["id"])["deck"]
    invertido = next(n["id"] for n in t.list_notetypes()["notetypes"] if n["name"] == "Básico (e cartão invertido)")
    for i in range(54):
        assert t.create_note(invertido, {"Frente": f"f{i}", "Verso": f"v{i}"}, d["id"])["status"] == "ok"
    unico, unico_card = _nota(t, d["id"], frente="o 55o")
    run_dml(
        """
        UPDATE anki_cards SET queue = 'review', due_at = %(due)s, stability = 5, difficulty = 5, interval_days = 5,
                              last_review_at = %(last)s, reps = 1
         WHERE template_ord = 0 AND note_id <> %(unico)s
        """,
        {"due": NOW - timedelta(days=1), "last": NOW - timedelta(days=6), "unico": unico["id"]},
    )
    fila = t.get_queue(deck_id=d["id"], limit=200, now=NOW)
    assert fila["counts"]["review"] == 54
    assert fila["counts"]["new"] == 1
    assert [i["card_id"] for i in fila["items"] if i["kind"] == "new"] == [unico_card["id"]]


# ── 5 ajustes finais do Lupa (Fase 0, rodada 3) ──────────────────────────────────────────────────────────────


def _insere_preset_com_pesos(pesos_sql: str) -> None:
    """Tenta inserir um preset com o literal de array informado (testa o CHECK direto no banco)."""
    from agents.db import run_dml

    run_dml(
        "INSERT INTO anki_deck_presets (name, fsrs_weights) VALUES (%(n)s, %(w)s::double precision[])",
        {"n": f"chk-{uuid.uuid4()}", "w": pesos_sql},
    )


def _literal(pesos: list) -> str:
    """Converte uma lista Python no literal de array do Postgres (None vira NULL)."""
    return "{" + ",".join("NULL" if p is None else repr(p) for p in pesos) + "}"


def test_check_dos_pesos_exige_forma_canonica_no_banco(t):
    """Vazio, índices deslocados, NULL e pesos fora do limite são recusados pelo CHECK; o padrão passa."""
    import psycopg2
    from agents.kurisu.cards.fsrs import DEFAULT_FSRS6_WEIGHTS

    padrao = list(DEFAULT_FSRS6_WEIGHTS)
    _insere_preset_com_pesos(_literal(padrao))  # forma canônica e dentro dos limites: aceita

    ruins = {
        "vazio": "{}",
        "indices_22_42": "[22:42]=" + _literal(padrao),
        "tamanho_20": _literal(padrao[:20]),
        "tamanho_22": _literal(padrao + [0.5]),
        "null": _literal([None if i == 7 else v for i, v in enumerate(padrao)]),
        "multidimensional": "{{" + ",".join(repr(v) for v in padrao[:20]) + "},{" + ",".join(repr(v) for v in padrao[:20]) + "}}",
    }
    for nome, literal in ruins.items():
        with pytest.raises(psycopg2.errors.CheckViolation, match=r"chk_anki_presets_fsrs_weights"):
            _insere_preset_com_pesos(literal)
        assert nome  # o nome só serve para identificar a falha no relatório do pytest


def test_check_dos_pesos_cobre_os_21_limites_do_fsrs_py(t):
    """Para cada peso w0..w20, um valor logo abaixo do mínimo e logo acima do máximo viola o CHECK."""
    import psycopg2
    from agents.kurisu.cards.fsrs import DEFAULT_FSRS6_WEIGHTS, WEIGHT_BOUNDS

    assert len(WEIGHT_BOUNDS) == 21
    for idx, (low, high) in enumerate(WEIGHT_BOUNDS):
        for fora in (low - 0.5, high + 1000.0 if idx == 4 else high + 0.5):
            w = list(DEFAULT_FSRS6_WEIGHTS)
            w[idx] = fora
            with pytest.raises(psycopg2.errors.CheckViolation):
                _insere_preset_com_pesos(_literal(w))
        # Os próprios limites (inclusive) são aceitos pelo banco, como em validate_weights.
        for borda in (low, high):
            w = list(DEFAULT_FSRS6_WEIGHTS)
            w[idx] = borda
            _insere_preset_com_pesos(_literal(w))


def test_undo_preserva_irmao_excluido_em_outro_baralho(t):
    """Irmão enterrado, em outro baralho que foi excluído: Undo devolve ok e o irmão excluído fica intacto."""
    from agents.db import run_select

    d, c0, c1 = _dupla(t)
    outro = t.create_deck("Outro")["deck"]
    assert t.move_card(c1["id"], outro["id"])["status"] == "ok"
    r = t.record_review(c0["id"], rating=3, now=NOW)
    assert r["buried_sibling_ids"] == [c1["id"]]
    assert t.delete_deck(outro["id"])["status"] == "ok"
    antes = run_select("SELECT queue, prev_queue, buried_until_day, buried_by_revlog_id, deleted_at, updated_at FROM anki_cards WHERE id = %(i)s",
                       {"i": c1["id"]})[0]
    assert antes["deleted_at"] is not None and antes["queue"] == "sched_buried"
    assert t.undo_last_review()["status"] == "ok"
    depois = run_select("SELECT queue, prev_queue, buried_until_day, buried_by_revlog_id, deleted_at, updated_at FROM anki_cards WHERE id = %(i)s",
                        {"i": c1["id"]})[0]
    assert depois == antes  # nem fila, nem token, nem updated_at mudaram
    assert t.get_card(c0["id"])["card"]["reps"] == 0  # o card respondido foi restaurado


def test_undo_nao_desenterra_irmao_re_enterrado_por_outra_operacao(t):
    """Mesmo dia de fim do enterro, mas o irmão pertence a OUTRA operação de enterro: o Undo não o desenterra."""
    from agents.db import run_dml, run_select

    _, c0, c1 = _dupla(t)
    r = t.record_review(c0["id"], rating=3, now=NOW)
    assert r["buried_sibling_ids"] == [c1["id"]]
    token = run_select("SELECT buried_by_revlog_id FROM anki_cards WHERE id = %(i)s", {"i": c1["id"]})[0]["buried_by_revlog_id"]
    assert token == r["revlog_id"]  # o enterro ficou ligado à revisão que o causou
    # Outra operação re-enterrou o irmão para o mesmo dia: o token passa a ser de outra revisão.
    run_dml("UPDATE anki_cards SET buried_by_revlog_id = %(o)s WHERE id = %(i)s", {"o": r["revlog_id"] + 999, "i": c1["id"]})
    assert t.undo_last_review()["status"] == "ok"
    sib = run_select("SELECT queue, buried_by_revlog_id FROM anki_cards WHERE id = %(i)s", {"i": c1["id"]})[0]
    assert sib["queue"] == "sched_buried" and sib["buried_by_revlog_id"] == r["revlog_id"] + 999
    assert t.get_card(c0["id"])["card"]["reps"] == 0


def test_replay_idempotente_mesmo_depois_de_excluir_a_nota(t):
    """Nota excluída: repetir client_rev_id+card+rating devolve o original; outro rating/card é conflict."""
    d = t.create_deck("G")["deck"]
    nota, card = _nota(t, d["id"])
    _, outro = _nota(t, d["id"], frente="outra")
    rev = str(uuid.uuid4())
    original = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW)
    assert original["status"] == "ok" and original["duplicate"] is False
    t.delete_note(nota["id"])
    replay = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW + timedelta(hours=1))
    assert replay["status"] == "ok" and replay["idempotent_replay"] is True and replay["duplicate"] is True
    assert replay["revlog_id"] == original["revlog_id"]
    assert replay["card"]["reps"] == original["card"]["reps"] == 1
    outro_rating = t.record_review(card["id"], rating=1, client_rev_id=rev, now=NOW + timedelta(hours=1))
    assert outro_rating["status"] == "conflict"
    outro_card = t.record_review(outro["id"], rating=3, client_rev_id=rev, now=NOW + timedelta(hours=1))
    assert outro_card["status"] == "conflict"
    # UUID novo num card excluído continua sendo "Card não encontrado" (só o replay foi liberado).
    novo = t.record_review(card["id"], rating=3, client_rev_id=str(uuid.uuid4()), now=NOW)
    assert novo["status"] == "error" and "não encontrado" in novo["message"].lower()


@pytest.mark.parametrize("modo", ["normal", "low_energy", "recovery"])
def test_modos_nao_truncam_novos_atras_de_irmaos_bloqueados(t, modo):
    """Orçamento de 2 novos, 58 novos da mesma nota e depois 1 de outra nota, zero vencidos: nos 3 modos vêm 2."""
    from agents.db import run_dml

    p = t.create_preset("DoisNovos", new_per_day=2)["preset"]
    d = t.create_deck("Volume", preset_id=p["id"])["deck"]
    nt = _basico(t)
    run_dml("INSERT INTO anki_notes (guid, notetype_id, fields, sort_field) VALUES ('grande', %(nt)s, '{\"Frente\":\"g\",\"Verso\":\"g\"}'::jsonb, 'g'), ('final', %(nt)s, '{\"Frente\":\"f\",\"Verso\":\"f\"}'::jsonb, 'f')",
            {"nt": nt})
    run_dml("INSERT INTO anki_cards (note_id, template_ord, deck_id, queue, due_order) SELECT (SELECT id FROM anki_notes WHERE guid = 'grande'), i, %(d)s, 'new', i FROM generate_series(0, 57) i",
            {"d": d["id"]})
    run_dml("INSERT INTO anki_cards (note_id, template_ord, deck_id, queue, due_order) SELECT id, 0, %(d)s, 'new', 1000 FROM anki_notes WHERE guid = 'final'",
            {"d": d["id"]})
    fila = t.get_queue(deck_id=d["id"], mode=modo, limit=50, now=NOW)
    assert fila["status"] == "ok"
    assert fila["counts"]["new"] == 2, fila["counts"]
    notas = {i["note_id"] for i in fila["items"] if i["kind"] == "new"}
    assert len(notas) == 2  # um card da nota grande + o da outra nota


def _intercala_gravacao_e_exclusao(t, monkeypatch, card_id: int, note_id: int, rev: str) -> None:
    """Faz, UMA vez e logo antes do lock da nota, o que outra transação faria: gravar o UUID e excluir a nota."""
    original = t._lock_note_cards
    feito = {"ja": False}

    def lock_com_intruso(cur, nid):
        if not feito["ja"]:
            feito["ja"] = True
            # Outra conexão (commit próprio) grava a revisão com o UUID e depois exclui a nota.
            assert t.record_review(card_id, rating=3, client_rev_id=rev, now=NOW)["status"] == "ok"
            assert t.delete_note(note_id)["status"] == "ok"
        return original(cur, nid)

    monkeypatch.setattr(t, "_lock_note_cards", lock_com_intruso)


def test_corrida_uuid_gravado_e_nota_excluida_entre_leitura_e_lock_vira_replay(t, monkeypatch):
    """UUID gravado + nota excluída depois da leitura inicial e antes do lock: mesmo card+rating é replay."""
    d = t.create_deck("G")["deck"]
    nota, card = _nota(t, d["id"])
    rev = str(uuid.uuid4())
    _intercala_gravacao_e_exclusao(t, monkeypatch, card["id"], nota["id"], rev)
    r = t.record_review(card["id"], rating=3, client_rev_id=rev, now=NOW + timedelta(minutes=1))
    assert r["status"] == "ok" and r["idempotent_replay"] is True and r["duplicate"] is True
    assert r["card"]["reps"] == 1  # snapshot original, não "Card não encontrado"


def test_corrida_uuid_gravado_e_nota_excluida_com_outro_rating_e_conflito(t, monkeypatch):
    """Mesma intercalação, mas com rating diferente: conflict (nunca 'Card não encontrado')."""
    d = t.create_deck("G")["deck"]
    nota, card = _nota(t, d["id"])
    rev = str(uuid.uuid4())
    _intercala_gravacao_e_exclusao(t, monkeypatch, card["id"], nota["id"], rev)
    r = t.record_review(card["id"], rating=1, client_rev_id=rev, now=NOW + timedelta(minutes=1))
    assert r["status"] == "conflict"


def test_fila_enriquecida_para_a_tela_de_revisao(t):
    """Cada item traz baralho, autoplay, notetype com o template do card, estado do card e os botões 4 e 2."""
    pai = t.create_deck("Jp")["deck"]
    d = t.create_deck("Jp::Kaishi")["deck"]
    _nota(t, d["id"])
    fila = t.get_queue(now=NOW)
    assert fila["sound_fx_enabled"] is True and fila["low_energy_batch_size"] == 5
    item = fila["items"][0]
    assert item["deck_name"] == "Jp::Kaishi" and item["autoplay_audio"] is True and pai["id"] != d["id"]
    nt = item["notetype"]
    assert nt["name"] == "Básico" and nt["kind"] == "standard" and nt["id"] == item["notetype_id"]
    assert "{{Frente}}" in nt["qfmt"] and "{{FrontSide}}" in nt["afmt"] and isinstance(nt["css"], str)
    assert item["card"]["queue"] == "new" and item["card"]["reps"] == 0 and item["card"]["flag"] == 0
    assert set(item["card"]) == {"queue", "stability", "difficulty", "interval_days", "reps", "lapses", "flag", "due_at", "last_review_at"}
    assert set(item["buttons_4"]) == {"1", "2", "3", "4"} and set(item["buttons_2"]) == {"1", "3"}
    assert item["buttons"] == item["buttons_4"]
    t.update_config(two_button_mode=True, sound_fx_enabled=False, low_energy_batch_size=7)
    outra = t.get_queue(now=NOW)
    assert outra["items"][0]["buttons"] == outra["items"][0]["buttons_2"] and outra["sound_fx_enabled"] is False
    assert outra["low_energy_batch_size"] == 7


def test_fila_notetype_cloze_usa_o_primeiro_template(t):
    """Cloze: o card ``c2`` (template_ord 1) ainda recebe o template 0 do tipo."""
    d = t.create_deck("C")["deck"]
    cloze = next(n for n in t.list_notetypes()["notetypes"] if n["kind"] == "cloze")
    nota = t.create_note(cloze["id"], {"Texto": "{{c1::a}} e {{c2::b}}"}, d["id"])["note"]
    assert sorted(c["template_ord"] for c in nota["cards"]) == [0, 1]
    for item in t.get_queue(now=NOW)["items"]:
        assert item["notetype"]["qfmt"] == cloze["templates"][0]["qfmt"] and item["notetype"]["kind"] == "cloze"


def test_suspender_e_enterrar_nota_inteira_preserva_prev_queue(t):
    """A nota inteira (2 cards) suspende/enterra e volta à fila de origem; só os cards que mudaram são devolvidos."""
    from agents.db import run_select

    d = t.create_deck("N")["deck"]
    cloze = next(n for n in t.list_notetypes()["notetypes"] if n["kind"] == "cloze")
    nota = t.create_note(cloze["id"], {"Texto": "{{c1::a}} e {{c2::b}}"}, d["id"])["note"]
    ids = sorted(c["id"] for c in nota["cards"])
    t.suspend_card(ids[0])  # um irmão já suspenso: suspender a nota só muda o outro
    r = t.suspend_note(nota["id"])
    assert r["status"] == "ok" and r["affected_card_ids"] == [ids[1]]
    rows = {x["id"]: x for x in run_select("SELECT id, queue, prev_queue FROM anki_cards WHERE note_id = %(n)s", {"n": nota["id"]})}
    assert all(x["queue"] == "suspended" and x["prev_queue"] == "new" for x in rows.values())
    assert t.suspend_note(nota["id"], False)["affected_card_ids"] == ids
    assert all(x["queue"] == "new" and x["prev_queue"] is None for x in run_select("SELECT queue, prev_queue FROM anki_cards WHERE note_id = %(n)s", {"n": nota["id"]}))
    assert t.bury_note(nota["id"])["affected_card_ids"] == ids
    assert {x["queue"] for x in run_select("SELECT queue FROM anki_cards WHERE note_id = %(n)s", {"n": nota["id"]})} == {"user_buried"}
    assert t.suspend_note(nota["id"], False)["affected_card_ids"] == []            # enterrado não é suspenso
    assert t.bury_note(nota["id"], False)["affected_card_ids"] == ids
    assert t.bury_note(999999)["status"] == "error" and t.suspend_note(999999)["status"] == "error"


def test_backlog_aceita_ate_90_dias(t):
    """O prazo do plano vai até 90 dias; 91 é recusado."""
    assert t.smooth_backlog(horizon_days=90, now=NOW)["status"] == "ok"
    assert t.smooth_backlog(horizon_days=91, now=NOW)["status"] == "error"


# ── parecer do Lupa: enterro manual expira na virada, suspender preserva a fila original, card coerente ───────────

AMANHA_03H = datetime(2026, 12, 22, 6, 30, tzinfo=timezone.utc)   # 03:30 em SP: ainda é o dia de estudo de hoje
AMANHA_05H = datetime(2026, 12, 22, 8, 30, tzinfo=timezone.utc)   # 05:30 em SP: já virou (rollover 4h)


def test_enterro_manual_de_card_expira_na_virada(t):
    """``user_buried`` fica fora da fila até a virada configurada (4h) e então volta à fila de origem."""
    from agents.db import run_select

    d = t.create_deck("V")["deck"]
    _, card = _nota(t, d["id"])
    assert t.bury_card(card["id"], now=NOW)["card"]["buried_until_day"] == "2026-12-21"
    assert t.get_queue(now=NOW)["counts"]["new"] == 0
    assert t.get_queue(now=AMANHA_03H)["counts"]["new"] == 0           # antes da virada continua enterrado
    assert t.get_queue(now=AMANHA_05H)["counts"]["new"] == 1           # depois da virada volta
    row = run_select("SELECT queue, prev_queue, buried_until_day FROM anki_cards WHERE id = %(i)s", {"i": card["id"]})[0]
    assert row == {"queue": "new", "prev_queue": None, "buried_until_day": None}


def test_enterro_manual_de_nota_expira_na_virada(t):
    """Enterrar a nota inteira vale até a virada; os 2 cards voltam juntos."""
    d = t.create_deck("VN")["deck"]
    cloze = next(n for n in t.list_notetypes()["notetypes"] if n["kind"] == "cloze")
    nota = t.create_note(cloze["id"], {"Texto": "{{c1::a}} e {{c2::b}}"}, d["id"])["note"]
    assert len(t.bury_note(nota["id"], now=NOW)["affected_card_ids"]) == 2
    assert t.get_queue(now=AMANHA_03H)["counts"]["new"] == 0
    assert t.get_queue(now=AMANHA_05H)["counts"]["new"] == 1       # irmãos novos: a fila mostra um por nota
    from agents.db import run_select
    assert {r["queue"] for r in run_select("SELECT queue FROM anki_cards WHERE note_id = %(n)s", {"n": nota["id"]})} == {"new"}


def _em_revisao(t, nome):
    """Nota com 1 card já em ``review`` (vence amanhã) e o baralho."""
    d = t.create_deck(nome)["deck"]
    nota, card = _nota(t, d["id"])
    c = t.record_review(card["id"], rating=4, now=NOW)["card"]
    assert c["queue"] == "review"
    return d, nota, card


def test_enterrar_suspender_reativar_volta_enterrado_no_card(t):
    """review → user_buried → suspended → reativar devolve o enterro; vencido o prazo, volta para ``review``."""
    _, _, card = _em_revisao(t, "S1")
    assert t.bury_card(card["id"], now=NOW)["card"]["queue"] == "user_buried"
    suspenso = t.suspend_card(card["id"])["card"]
    assert suspenso["queue"] == "suspended" and suspenso["prev_queue"] == "user_buried:review"
    reativado = t.suspend_card(card["id"], False)["card"]
    assert reativado["queue"] == "user_buried" and reativado["prev_queue"] == "review"
    # Enterro vencido não fica preso: a fila de dois dias depois solta o card.
    t.get_queue(now=NOW + timedelta(days=2))
    assert t.get_card(card["id"])["card"]["queue"] == "review"


def test_enterrar_suspender_reativar_volta_enterrado_na_nota(t):
    """O mesmo vale para a nota inteira (enterro de irmão agendado sem revisão de origem, como o importado)."""
    from agents.db import run_dml, run_select

    _, nota, card = _em_revisao(t, "S2")
    run_dml("UPDATE anki_cards SET queue = 'sched_buried', prev_queue = 'review', buried_until_day = '2026-12-22' WHERE id = %(i)s", {"i": card["id"]})
    assert t.suspend_note(nota["id"])["affected_card_ids"] == [card["id"]]
    assert t.suspend_note(nota["id"], False)["affected_card_ids"] == [card["id"]]
    linha = run_select("SELECT queue, prev_queue FROM anki_cards WHERE id = %(i)s", {"i": card["id"]})[0]
    assert (linha["queue"], linha["prev_queue"]) == ("sched_buried", "review")


def test_card_da_fila_vem_das_linhas_lidas_para_o_scheduler(t):
    """O dicionário ``card`` de cada item reflete o estado real do card (mesma leitura do CardState)."""
    d, _, card = _em_revisao(t, "S3")
    depois = datetime.fromisoformat(t.get_card(card["id"])["card"]["due_at"]) + timedelta(hours=1)
    item = t.get_queue(now=depois)["items"][0]
    real = t.get_card(card["id"])["card"]
    assert item["card_id"] == card["id"]
    for k in ("queue", "stability", "difficulty", "interval_days", "reps", "lapses", "flag", "due_at", "last_review_at"):
        assert item["card"][k] == real[k], k


def test_deck_name_e_autoplay_vem_do_mesmo_snapshot_da_fila(t, monkeypatch):
    """Um movimento de baralho DEPOIS da leitura inicial não mistura dados: deck_id, deck_name, autoplay e botões coerentes."""
    from agents.kurisu.cards import tools as T

    p = t.create_preset("Sem som", autoplay_audio=False)["preset"]
    a = t.create_deck("Origem")["deck"]
    b = t.create_deck("Destino", preset_id=p["id"])["deck"]
    _, card = _nota(t, a["id"])
    real = T.sch.build_queue
    movido = []

    def move_no_meio(*args, **kwargs):
        """1ª montagem da fila (cards já lidos): outra sessão move o card de baralho antes do enriquecimento."""
        if not movido:
            movido.append(True)
            T.move_card(card["id"], b["id"])
        return real(*args, **kwargs)

    monkeypatch.setattr(T.sch, "build_queue", move_no_meio)
    item = t.get_queue(now=NOW)["items"][0]
    assert item["deck_id"] == a["id"] and item["deck_name"] == "Origem" and item["autoplay_audio"] is True
    assert set(item["buttons_4"]) == {"1", "2", "3", "4"}
    monkeypatch.undo()
    depois = t.get_queue(now=NOW)["items"][0]
    assert depois["deck_id"] == b["id"] and depois["deck_name"] == "Destino" and depois["autoplay_audio"] is False


def test_baralhos_dizem_quantos_cards_ha_para_hoje_como_a_fila(t):
    """O total de hoje bate com a fila de verdade: limite de novos, suspensos fora e enterro vencido de volta."""
    from agents.db import run_dml

    pai = t.create_deck("Pai")["deck"]["id"]
    filho = t.create_deck("Pai::Filho")["deck"]["id"]
    cards = [_nota(t, filho, frente=f"palavra {i}")[1]["id"] for i in range(20)]
    run_dml("UPDATE anki_cards SET queue = 'review', due_at = %s WHERE id = ANY(%s)", (NOW, cards[:3]))
    run_dml("UPDATE anki_cards SET queue = 'suspended', prev_queue = 'review', due_at = %s WHERE id = %s", (NOW, cards[0]))
    run_dml("UPDATE anki_cards SET queue = 'user_buried', prev_queue = 'review', buried_until_day = '2026-12-20'"
            " WHERE id = %s", (cards[1],))
    lista = t.list_decks(now=NOW)
    por_nome = {d["name"]: d["today_count"] for d in lista["decks"]}
    fila = t.get_queue(now=NOW)["total_available"]
    assert fila == 17  # 15 novos (limite do dia) e 2 revisões
    assert por_nome == {"Pai": fila, "Pai::Filho": fila}
    assert lista["today_count"] == fila
    assert t.get_queue(deck_id=pai, now=NOW)["total_available"] == fila
