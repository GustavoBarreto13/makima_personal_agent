"""Testes do sync offline dos flashcards (spec 089 T050) com PostgreSQL descartável."""

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from tests.agents.test_kurisu_cards_tools import NOW, _banco, _nota, t  # noqa: F401 (fixtures reaproveitadas)

pytestmark = pytest.mark.skipif(
    not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado"
)


@pytest.fixture
def s(t):  # noqa: F811
    """Módulo ``sync`` com o banco limpo."""
    from agents.kurisu.cards import sync

    return sync


def _rev(card_id, rating, quando, rev_id=None):
    """Uma revisão feita offline, no formato que o cliente envia."""
    return {"client_rev_id": rev_id or str(uuid.uuid4()), "card_id": card_id, "rating": rating,
            "reviewed_at": quando, "duration_ms": 1000}


def _card(t, card_id):  # noqa: F811
    """Estado atual do card."""
    return t.get_card(card_id)["card"]


def _par(t):  # noqa: F811
    """Dois cards iguais em baralhos diferentes (um para o caminho de referência, outro para o sync)."""
    deck = t.create_deck("Sync")["deck"]["id"]
    return _nota(t, deck, "a")[1]["id"], _nota(t, deck, "b")[1]["id"]


def test_push_aplica_em_ordem_e_reenvio_nao_duplica(t, s):  # noqa: F811
    """O lote chega fora de ordem, é aplicado por ``reviewed_at`` e reenviar devolve ``duplicate``."""
    _, card = _par(t)
    lote = [_rev(card, 3, NOW + timedelta(minutes=11)), _rev(card, 3, NOW)]
    r = s.push(lote, now=NOW + timedelta(hours=1))
    assert [x["status"] for x in r["results"]] == ["applied", "applied"], r
    assert _card(t, card)["reps"] == 2 and _card(t, card)["queue"] == "review"
    again = s.push(lote, now=NOW + timedelta(hours=2))
    assert [x["status"] for x in again["results"]] == ["duplicate", "duplicate"]
    assert _card(t, card)["reps"] == 2


def test_revisao_concorrente_mais_antiga_refaz_o_replay_na_ordem(t, s):  # noqa: F811
    """Offline às 10h chega depois de uma online às 3 dias: o estado final é o da ordem cronológica."""
    ref, card = _par(t)
    t2 = NOW + timedelta(days=3)
    for quando, nota in ((NOW, 1), (t2, 3)):
        assert t.record_review(ref, rating=nota, now=quando)["status"] == "ok"
    online = t.record_review(card, rating=3, now=t2)
    r = s.push([_rev(card, 1, NOW)], now=t2 + timedelta(hours=1))
    assert r["results"][0]["status"] == "applied", r
    a, b = _card(t, ref), _card(t, card)
    assert b["reps"] == 2 and b["queue"] == a["queue"]
    assert b["stability"] == pytest.approx(a["stability"]) and b["difficulty"] == pytest.approx(a["difficulty"])
    # O Desfazer continua valendo depois do replay: volta ao estado só com a revisão offline.
    undo = t.undo_last_review(client_rev_id=online["client_rev_id"])
    assert undo["status"] == "ok", undo
    assert _card(t, card)["reps"] == 1
    undo2 = t.undo_last_review(client_rev_id=r["results"][0]["client_rev_id"])
    assert undo2["status"] == "ok", undo2
    assert _card(t, card)["reps"] == 0 and _card(t, card)["queue"] == "new"


def test_card_suspenso_continua_suspenso_e_a_revisao_nao_se_perde(t, s):  # noqa: F811
    """Suspensão feita online não descarta a revisão offline."""
    _, card = _par(t)
    t.suspend_card(card, True)
    r = s.push([_rev(card, 3, NOW)], now=NOW + timedelta(hours=1))
    assert r["results"][0]["status"] == "applied", r
    atual = _card(t, card)
    assert atual["queue"] == "suspended" and atual["prev_queue"] in ("learn", "review") and atual["reps"] == 1


def test_card_esquecido_depois_guarda_historico_sem_reagendar(t, s):  # noqa: F811
    """"Esquecer" feito depois da revisão offline vence: ela entra no histórico e o card continua novo."""
    from agents.kurisu.cards import browser

    _, card = _par(t)
    t.record_review(card, rating=4, now=NOW)
    assert browser.bulk(action="forget", card_ids=[card], approved=True)["status"] == "ok"
    r = s.push([_rev(card, 3, NOW + timedelta(hours=1))], now=NOW + timedelta(hours=2))
    assert r["results"][0]["status"] == "logged", r
    assert _card(t, card)["queue"] == "new" and _card(t, card)["reps"] == 0


def test_erros_por_item_nao_derrubam_o_lote(t, s):  # noqa: F811
    """Card inexistente e UUID reaproveitado são recusados; o resto entra."""
    a, b = _par(t)
    rid = str(uuid.uuid4())
    r = s.push([_rev(a, 3, NOW, rid), _rev(999999, 3, NOW), _rev(b, 3, NOW, rid)], now=NOW + timedelta(hours=1))
    assert [x["status"] for x in r["results"]] == ["applied", "rejected", "conflict"], r


def test_data_no_futuro_vira_agora(t, s):  # noqa: F811
    """Relógio adiantado do aparelho não cria revisão no futuro."""
    _, card = _par(t)
    s.push([_rev(card, 3, NOW + timedelta(days=30))], now=NOW)
    assert _card(t, card)["last_review_at"].startswith("2026-12-21T13:00")


def test_pull_completo_delta_paginado_e_exclusoes(t, s):  # noqa: F811
    """Primeiro pull traz tudo (em páginas); o seguinte, só o que mudou, incluindo apagados."""
    deck = t.create_deck("Pull")["deck"]["id"]
    notas = [_nota(t, deck, f)[0] for f in "abc"]
    ids, page, watermark = [], None, None
    while True:
        r = s.pull(page=page, limit=2)
        assert r["status"] == "ok", r
        ids += [n["id"] for n in r["notes"]]
        watermark = watermark or r["server_time"]
        page = r["next_page"]
        if not page:
            break
    assert ids == sorted(n["id"] for n in notas)
    assert r["server_time"] == watermark
    full = s.pull()
    assert full["decks"] and full["presets"] and full["notetypes"] and full["config"] and len(full["cards"]) == 3
    assert s.pull(since=full["server_time"])["notes"] == []
    t.delete_note(notas[0]["id"])
    delta = s.pull(since=full["server_time"])
    assert [n["id"] for n in delta["notes"]] == [notas[0]["id"]] and delta["notes"][0]["deleted_at"]
    assert delta["cards"][0]["deleted_at"]
    assert s.pull(since="ontem")["status"] == "error"


def _foto(t, card_id):  # noqa: F811
    """Só o agendamento do card, para comparar antes e depois de um envio."""
    card = _card(t, card_id)
    return {k: card[k] for k in ("queue", "due_at", "reps", "lapses", "interval_days", "stability", "difficulty")}


def _manual(card_id, action="forget", **params):
    """Esquecer ou reagendar um card, como a tela faz."""
    from agents.kurisu.cards import browser

    r = browser.bulk(action=action, card_ids=[card_id], approved=True, **params)
    assert r["status"] == "ok", r
    return r


def test_resposta_anterior_ao_esquecer_nao_vence_revisao_posterior(t, s):  # noqa: F811
    """Com revisão depois do "Esquecer", a resposta antiga não pode refazer o estado de antes dele."""
    _, card = _par(t)
    t.record_review(card, rating=4, now=NOW + timedelta(minutes=30))
    _manual(card)
    depois = datetime.now(timezone.utc) + timedelta(minutes=1)
    assert t.record_review(card, rating=3, now=depois)["status"] == "ok"
    antes = _foto(t, card)
    r = s.push([_rev(card, 4, NOW)], now=depois + timedelta(hours=1))
    assert r["results"][0]["status"] == "logged", r
    assert _foto(t, card) == antes


def test_reagendar_sem_historico_nao_e_sobrescrito(t, s):  # noqa: F811
    """Card sem nenhuma revisão no servidor: o reagendamento vale mesmo assim."""
    _, card = _par(t)
    _manual(card, "reschedule", days=30)
    antes = _foto(t, card)
    r = s.push([_rev(card, 3, NOW)], now=datetime.now(timezone.utc) + timedelta(hours=1))
    assert r["results"][0]["status"] == "logged", r
    assert _foto(t, card) == antes and antes["queue"] == "review"


def test_linha_so_de_historico_nunca_volta_a_reagendar(t, s):  # noqa: F811
    """Um replay posterior preserva a resposta ``logged``, que também fica fora da retenção."""
    ref, card = _par(t)
    _manual(ref)
    _manual(card)
    base = datetime.now(timezone.utc)
    t1, t2 = base + timedelta(days=1), base + timedelta(days=4)
    assert s.push([_rev(card, 1, NOW)], now=base)["results"][0]["status"] == "logged"
    for quando in (t1, t2):
        t.record_review(ref, rating=3, now=quando)
    t.record_review(card, rating=3, now=t2)
    r = s.push([_rev(card, 3, t1)], now=t2 + timedelta(hours=1))
    assert r["results"][0]["status"] == "applied", r
    a, b = _foto(t, ref), _foto(t, card)
    assert b["reps"] == a["reps"] == 2 and b["stability"] == pytest.approx(a["stability"])
    from agents.db import run_select

    tipos = run_select("SELECT review_type FROM anki_revlog WHERE card_id = %s AND reviewed_at = %s", (card, NOW))
    assert [x["review_type"] for x in tipos] == ["manual"]


def test_desfazer_o_esquecer_retira_o_piso(t, s):  # noqa: F811
    """Desfeita a ação manual, a resposta offline volta a valer."""
    from agents.kurisu.cards import browser

    _, card = _par(t)
    feito = _manual(card)
    assert browser.undo_bulk(feito["revision_id"])["status"] == "ok"
    r = s.push([_rev(card, 3, NOW)], now=NOW + timedelta(hours=1))
    assert r["results"][0]["status"] == "applied", r


def test_replay_em_filtrado_sem_reagendar_nao_mexe_no_agendamento(t, s):  # noqa: F811
    """Resposta concorrente dada em baralho de treino só entra no histórico e devolve o card se acertar."""
    from agents.kurisu.cards import filtered

    deck = t.create_deck("Casa")["deck"]["id"]
    card = _nota(t, deck, "a")[1]["id"]
    criado = filtered.create_filtered("Treino", query="deck:Casa", reschedule=False)
    assert criado["status"] == "ok", criado
    t.suspend_card(card, True)  # card segurado força o caminho do replay
    antes = _card(t, card)
    r = s.push([_rev(card, 3, NOW)], now=NOW + timedelta(hours=1))
    assert r["results"][0]["status"] == "applied", r
    atual = _card(t, card)
    assert (atual["reps"], atual["stability"], atual["due_at"]) == (antes["reps"], antes["stability"], antes["due_at"])
    assert antes["orig_deck_id"] == deck and atual["orig_deck_id"] is None and atual["deck_id"] == deck


def test_uuid_sendo_gravado_pede_nova_tentativa(t, s, monkeypatch):  # noqa: F811
    """Corrida pelo mesmo UUID não pode virar ``rejected``: o cliente descartaria a resposta."""
    def corrida(cur, card, item):
        raise t._Fail("Esse client_rev_id está sendo gravado agora. Envie de novo.", "retry")  # noqa: SLF001

    _, card = _par(t)
    _manual(card)
    monkeypatch.setattr(s, "_insert_log", corrida)
    r = s.push([_rev(card, 3, NOW)], now=datetime.now(timezone.utc))
    assert r["results"][0]["status"] == "retry", r


def test_insercao_perdida_levanta_retry(t, s):  # noqa: F811
    """O ``ON CONFLICT`` sem linha devolvida é a corrida, marcada como ``retry``."""
    _, card = _par(t)
    rid = str(uuid.uuid4())
    s.push([_rev(card, 3, NOW, rid)], now=NOW)
    with pytest.raises(t._Fail) as erro, t._cursor() as cur:  # noqa: SLF001
        s._insert_log(cur, s._card_and_logs(cur, card)[0], _rev(card, 3, NOW, rid))  # noqa: SLF001
    assert erro.value.status == "retry"


def test_estatisticas_de_baralho_filtrado_nao_vem_vazias(t, s):  # noqa: F811
    """O filtrado mostra os cards emprestados e o que foi respondido nele."""
    from agents.kurisu.cards import filtered

    deck = t.create_deck("Casa")["deck"]["id"]
    card = _nota(t, deck, "a")[1]["id"]
    treino = filtered.create_filtered("Treino", query="deck:Casa", reschedule=False)["deck"]["id"]
    assert sum(t.get_stats(treino, now=NOW)["maturity"].values()) == 1
    t.record_review(card, rating=3, now=NOW)  # acertou no treino: volta para casa
    assert t.get_stats(treino, now=NOW)["calendar"] == [{"date": "2026-12-21", "count": 1}]


def test_resposta_so_arquivada_de_revisao_conta_na_retencao(t, s):  # noqa: F811
    """A pessoa respondeu de verdade: ``logged`` sobre um card em revisão entra na retenção real."""
    _, card = _par(t)
    t.record_review(card, rating=4, now=NOW)  # "Fácil" leva direto para revisão
    _manual(card)
    quando = NOW + timedelta(hours=1)  # antes do "Esquecer", que usa o relógio real
    r = s.push([_rev(card, 3, quando)], now=quando)
    assert r["results"][0]["status"] == "logged", r
    hoje = t.get_stats(now=quando)["true_retention"]["today"]["all"]
    assert hoje["total"] == 1 and hoje["passed"] == 1


def test_stats_e_sync_respondem_503_com_retry_after_em_lock_timeout_do_schema(t, s, monkeypatch):  # noqa: F811
    """Se ``ensure_schema`` falhar por ``lock_timeout``, stats e sync devolvem 503 + ``Retry-After`` em vez de 500."""
    import psycopg2
    from fastapi.testclient import TestClient

    from agents.kurisu.cards import schema
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    _, card = _par(t)
    # Outra conexão segura o advisory lock do schema para disparar um lock_timeout real no Postgres.
    holder = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with holder.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (schema._ADVISORY_KEY,))  # noqa: SLF001
        monkeypatch.setattr(schema, "_applied", False)
        monkeypatch.setattr(schema, "_last_failure", 0.0)
        monkeypatch.setattr(schema, "LOCK_TIMEOUT", "50ms", raising=False)

        app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
        try:
            client = TestClient(app, raise_server_exceptions=False)
            rev_body = {"reviews": [{
                "client_rev_id": str(uuid.uuid4()), "card_id": card, "rating": 3,
                "reviewed_at": NOW.isoformat(), "duration_ms": 500,
            }]}
            for resp in (
                client.get("/api/kurisu/cards/stats"),
                client.post("/api/kurisu/cards/sync/push", json=rev_body),
                client.post("/api/kurisu/cards/sync/pull", json={}),
            ):
                assert resp.status_code == 503, resp.text
                assert "retry-after" in resp.headers and int(resp.headers["retry-after"]) >= 1, resp.headers
                assert "Traceback" not in resp.text
            for direct in (t.get_stats(), s.push([_rev(card, 3, NOW)]), s.pull()):
                assert direct["status"] == "unavailable" and direct["retry_after"] >= 1, direct
        finally:
            app.dependency_overrides.pop(require_user, None)
    finally:
        holder.rollback()
        holder.close()
        assert schema.ensure_schema(force=True)
    # Depois de soltar o lock e aplicar o schema, os três caminhos voltam a responder 200.
    app.dependency_overrides[require_user] = lambda: {"email": "teste@exemplo"}
    try:
        client = TestClient(app)
        assert client.get("/api/kurisu/cards/stats").status_code == 200
        assert client.post("/api/kurisu/cards/sync/push", json={"reviews": []}).status_code == 200
        assert client.post("/api/kurisu/cards/sync/pull", json={}).status_code == 200
    finally:
        app.dependency_overrides.pop(require_user, None)
