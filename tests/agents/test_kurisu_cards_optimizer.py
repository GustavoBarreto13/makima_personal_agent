"""Testes do otimizador FSRS-6 e do simulador de carga (spec 089 T053).

A parte do motor puro roda sempre; a parte de banco só com ``KURISU_CARDS_TEST_DATABASE_URL``
apontando para um PostgreSQL descartável.
"""

import os
import random
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from agents.kurisu.cards import fsrs, optimizer

precisa_banco = pytest.mark.skipif(not os.environ.get("KURISU_CARDS_TEST_DATABASE_URL"), reason="Banco descartável não configurado")
BASE = "/api/kurisu/cards"
PESOS = fsrs.DEFAULT_FSRS6_WEIGHTS
# "Aluno" que esquece bem mais rápido do que os pesos padrão preveem.
ALUNO = (0.05, 0.2, 0.5, 2.0) + PESOS[4:8] + (0.8,) + PESOS[9:]


def _historias(cards=150, revisoes=6, pesos=ALUNO, seed=1):
    """Históricos sintéticos ``[(nota, dias_desde_a_anterior), ...]`` gerados por um aluno conhecido."""
    rng = random.Random(seed)
    saida = []
    for _ in range(cards):
        nota = rng.choice((1, 3, 3, 3))
        estado = fsrs.step_memory(None, 0, nota, weights=pesos)
        historia = [(nota, 0.0)]
        for _ in range(revisoes - 1):
            dias = float(rng.randint(1, 30))
            r = fsrs.retrievability(dias, estado.stability, pesos)
            nota = 3 if rng.random() < r else 1
            estado = fsrs.step_memory(fsrs.MemoryState(estado.stability, estado.difficulty), dias, nota, weights=pesos)
            historia.append((nota, dias))
        saida.append(historia)
    return saida


def _perda_oraculo(pesos, historias):
    """Log-loss calculada com o motor oficial do app (``fsrs.step_memory``)."""
    import math

    soma, n = 0.0, 0
    for historia in historias:
        estado = None
        for nota, dias in historia:
            saida = fsrs.step_memory(estado, dias, nota, weights=pesos)
            if estado is not None and dias >= 1:
                p = min(max(saida.retrievability_before, 1e-6), 1 - 1e-6)
                soma -= math.log(p if nota > 1 else 1 - p)
                n += 1
            estado = fsrs.MemoryState(saida.stability, saida.difficulty)
    return soma / n


# ── motor puro ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("pesos", [PESOS, ALUNO])
def test_perda_bate_com_o_motor_do_app(pesos):
    """O laço rápido do otimizador não pode divergir do ``fsrs.py``."""
    historias = _historias(cards=40)
    historias.append([(3, 0.0), (1, 0.3), (2, 0.5), (4, 9.0), (1, 40.0), (3, 2.0)])
    assert optimizer.log_loss(pesos, historias) == pytest.approx(_perda_oraculo(pesos, historias), abs=1e-9)


def test_otimizar_melhora_a_perda_e_respeita_os_limites():
    historias = _historias()
    saida = optimizer.fit(historias, PESOS, time_budget=20)
    fsrs.validate_weights(saida["weights"])
    assert saida["loss_after"] < saida["loss_before"] - 0.02
    assert saida["loss_after"] == pytest.approx(optimizer.log_loss(saida["weights"], historias), abs=1e-4)


def test_otimizar_para_no_limite_de_tempo():
    import time

    historias = _historias(cards=600, revisoes=10)
    inicio = time.monotonic()
    saida = optimizer.fit(historias, PESOS, time_budget=0.5)
    assert time.monotonic() - inicio < 3
    assert saida["loss_after"] <= saida["loss_before"]


def _cartas(n=300):
    rng = random.Random(7)
    return [{"stability": rng.uniform(1, 60), "difficulty": rng.uniform(3, 8),
             "elapsed": rng.randint(0, 20), "due_in": rng.randint(0, 30)} for _ in range(n)]


def test_simulador_reter_mais_custa_mais_revisoes():
    saida = optimizer.simulate_load(_cartas(), new_cards=200, weights=PESOS, retentions=[0.80, 0.90, 0.95],
                                    days=90, new_per_day=10, reviews_per_day=9999, max_interval=36500,
                                    seconds_per_review=10)
    r80, r90, r95 = saida["results"]
    assert r80["total_reviews"] < r90["total_reviews"] < r95["total_reviews"]
    assert r80["memorized"] < r95["memorized"]
    assert len(r90["daily"]) == 90 and sum(r90["daily"]) == r90["total_reviews"]
    assert saida["recommended_retention"] in (0.80, 0.90, 0.95)


def test_simulador_respeita_limite_diario_e_e_deterministico():
    args = dict(new_cards=0, weights=PESOS, retentions=[0.9], days=30, new_per_day=0, reviews_per_day=5,
                max_interval=36500, seconds_per_review=10)
    um = optimizer.simulate_load(_cartas(), **args)
    assert max(um["results"][0]["daily"]) <= 5
    assert optimizer.simulate_load(_cartas(), **args) == um


def test_simulador_sem_cards_devolve_zero():
    saida = optimizer.simulate_load([], new_cards=0, weights=PESOS, retentions=[0.9], days=30, new_per_day=10,
                                    reviews_per_day=100, max_interval=36500, seconds_per_review=10)
    assert saida["results"][0]["total_reviews"] == 0 and saida["recommended_retention"] is None


def test_simulador_corta_amostra_quando_o_volume_explode():
    """Intervalo máximo de 1 dia: todo card volta todo dia; a amostra encolhe e a resposta sai a tempo."""
    import time

    inicio = time.monotonic()
    saida = optimizer.simulate_load(_cartas(5000), new_cards=0, weights=PESOS,
                                    retentions=[0.7, 0.75, 0.8, 0.85, 0.9, 0.93, 0.95, 0.99], days=365,
                                    new_per_day=0, reviews_per_day=9999, max_interval=1, seconds_per_review=10)
    assert time.monotonic() - inicio < optimizer.SIM_TIME_BUDGET
    assert saida["results"][0]["avg_reviews_per_day"] == pytest.approx(4800, rel=0.03)  # vencem ao longo do 1º mês


def test_simulador_estourando_o_tempo_avisa(monkeypatch):
    monkeypatch.setattr(optimizer, "SIM_TIME_BUDGET", 0.0)
    with pytest.raises(optimizer.SimulationTooSlow, match="menos retenções"):
        optimizer.simulate_load(_cartas(), new_cards=0, weights=PESOS, retentions=[0.9], days=30, new_per_day=0,
                                reviews_per_day=50, max_interval=36500, seconds_per_review=10)


# ── banco e rotas ────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def _banco():
    """Banco temporário do módulo."""
    from tests.agents.db_testing import banco_temporario

    original = {k: os.environ.get(k) for k in ("DATABASE_URL", "DB_POOL_ENABLED")}
    os.environ["DATABASE_URL"] = os.environ["KURISU_CARDS_TEST_DATABASE_URL"]
    os.environ["DB_POOL_ENABLED"] = "false"
    try:
        with banco_temporario("kurisu_cards_optimizer_pytest", ["agents/kurisu/cards/schema_pg.sql"]):
            yield
    finally:
        for k, v in original.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@pytest.fixture
def client(_banco):
    """Banco zerado e cliente logado (login falso)."""
    from agents.db import run_dml
    from agents.kurisu.cards import schema
    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    assert schema.ensure_schema(force=True)
    run_dml("TRUNCATE anki_revlog, anki_note_media, anki_note_revisions, anki_cards, anki_notes, anki_decks RESTART IDENTITY CASCADE")
    run_dml("DELETE FROM anki_deck_presets WHERE name <> 'Padrão'")
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "t@example.com", "name": "T"}
    yield TestClient(app, raise_server_exceptions=True)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


def _semear(client, historias):
    """Cria um baralho com um card por histórico e grava o revlog; devolve o ``preset_id``."""
    from agents.db import run_dml, run_select
    from agents.kurisu.cards import tools

    assert tools.create_deck("Jp")["status"] == "ok"
    modelo = tools.create_notetype("V", ["Frente", "Verso"],
                                   [{"name": "Ida", "qfmt": "{{Frente}}", "afmt": "{{Verso}}"}])
    nt = modelo["notetype"]["id"]
    deck = run_select("SELECT id, preset_id FROM anki_decks WHERE name = 'Jp'")[0]
    inicio = datetime(2026, 1, 1, 15, tzinfo=timezone.utc)
    for i, historia in enumerate(historias):
        nota = tools.create_note(nt, {"Frente": f"f{i}", "Verso": "v"}, deck["id"])
        assert nota["status"] == "ok", nota
        card = run_select("SELECT id FROM anki_cards ORDER BY id DESC LIMIT 1")[0]["id"]
        quando, linhas = inicio, []
        for ordem, (rating, dias) in enumerate(historia):
            quando += timedelta(days=dias)
            linhas.append((card, deck["id"], quando, rating, "learn" if ordem == 0 else "review", dias))
        valores = ",".join(["(%s, %s, %s, %s, %s, %s)"] * len(linhas))
        run_dml("INSERT INTO anki_revlog (card_id, deck_id, reviewed_at, rating, review_type, elapsed_days)"
                f" VALUES {valores}", tuple(v for linha in linhas for v in linha))
    return deck["preset_id"]


def _preset(preset_id):
    from agents.kurisu.cards import tools

    return tools.get_preset(preset_id)["preset"]


@precisa_banco
def test_menos_de_400_revisoes_nao_calibra(client):
    preset = _semear(client, _historias(cards=10))
    corpo = client.post(f"{BASE}/presets/{preset}/optimize").json()
    assert corpo["ready"] is False and corpo["reviews"] == 60 and corpo["required"] == 400
    assert "weights" not in corpo


@precisa_banco
def test_calibrar_so_propoe_aplicar_pede_aprovacao_e_desfaz(client):
    preset = _semear(client, _historias(cards=80))
    antes = _preset(preset)
    proposta = client.post(f"{BASE}/presets/{preset}/optimize").json()
    assert proposta["ready"] and proposta["improved"] and proposta["reviews"] == 480
    assert len(proposta["weights"]) == 21 and proposta["loss_after"] < proposta["loss_before"]
    assert _preset(preset) == antes  # propor não grava nada

    url = f"{BASE}/presets/{preset}/optimize/apply"
    assert client.post(url, json={"weights": proposta["weights"], "aprovado": False}).status_code == 400
    assert client.post(url, json={"weights": proposta["weights"]}).status_code == 422
    assert client.post(url, json={"weights": [1.0] * 5, "aprovado": True}).status_code == 400
    assert _preset(preset) == antes

    pedido = {"weights": proposta["weights"], "aprovado": True}
    feito = client.post(url, json=pedido).json()
    assert feito["preset"]["fsrs_weights"] == proposta["weights"] and feito["preset"]["fsrs_optimized_at"]
    repetido = client.post(url, json=pedido).json()
    assert repetido["duplicate"] and repetido["revision_id"] == feito["revision_id"]

    desfeito = client.post(f"{BASE}/presets/undo", json={"revision_id": feito["revision_id"]})
    assert desfeito.status_code == 200, desfeito.text
    depois = _preset(preset)
    assert depois["fsrs_weights"] == antes["fsrs_weights"] and depois["fsrs_optimized_at"] is None


@precisa_banco
def test_revisoes_desfeitas_e_manuais_ficam_de_fora(client):
    from agents.db import run_dml

    preset = _semear(client, _historias(cards=70))
    run_dml("UPDATE anki_revlog SET undone_at = NOW() WHERE card_id <= 3")
    run_dml("UPDATE anki_revlog SET review_type = 'manual' WHERE card_id = 4 AND review_type = 'review'")
    corpo = client.post(f"{BASE}/presets/{preset}/optimize").json()
    assert corpo["reviews"] == 70 * 6 - 18 - 5


@precisa_banco
def test_calculo_simultaneo_da_409(client):
    preset = _semear(client, _historias(cards=2))
    assert optimizer._BUSY.acquire(blocking=False)
    try:
        assert client.post(f"{BASE}/presets/{preset}/optimize").status_code == 409
    finally:
        optimizer._BUSY.release()


@precisa_banco
def test_rota_de_simulacao(client):
    from agents.db import run_dml

    preset = _semear(client, _historias(cards=20))
    run_dml("UPDATE anki_cards SET queue = 'review', stability = 10, difficulty = 5, last_review_at = NOW(),"
            " due_at = NOW() + INTERVAL '3 days' WHERE id <= 10")
    url = f"{BASE}/presets/{preset}/simulate"
    corpo = client.post(url, json={}).json()
    assert [r["retention"] for r in corpo["results"]] == [0.8, 0.85, 0.9, 0.95]
    assert corpo["days"] == 90 and corpo["cards"] == 10 and corpo["new_cards"] == 10
    assert corpo["current_retention"] == 0.9 and corpo["results"][0]["total_reviews"] > 0
    curto = client.post(url, json={"retentions": [0.9], "days": 30, "weights": list(ALUNO)})
    assert curto.status_code == 200 and len(curto.json()["results"][0]["daily"]) == 30
    assert client.post(url, json={"retentions": [0.5]}).status_code == 422
    assert client.post(url, json={"days": 5000}).status_code == 422
    assert client.post(url, json={"weights": [1.0]}).status_code == 400
    assert client.post(f"{BASE}/presets/999/simulate", json={}).status_code == 404
    assert client.post(f"{BASE}/presets/999/optimize").status_code == 404


@precisa_banco
@pytest.mark.parametrize("corpo", ['{"retentions": [NaN]}', '{"retentions": [Infinity]}', '{"days": NaN}',
                                   '{"weights": [NaN]}'])
def test_numero_nao_finito_da_422(client, corpo):
    preset = _semear(client, _historias(cards=2))
    resposta = client.post(f"{BASE}/presets/{preset}/simulate", content=corpo,
                           headers={"content-type": "application/json"})
    assert resposta.status_code == 422, resposta.text


@precisa_banco
def test_simulacao_lenta_vira_400(client, monkeypatch):
    preset = _semear(client, _historias(cards=2))
    monkeypatch.setattr(optimizer, "SIM_TIME_BUDGET", 0.0)
    resposta = client.post(f"{BASE}/presets/{preset}/simulate", json={})
    assert resposta.status_code == 400 and "limite" in resposta.json()["detail"]


@precisa_banco
def test_esquecer_e_estudar_de_novo_nao_emenda_o_historico(client):
    """Depois do "esquecer", a primeira resposta recomeça o histórico, mesmo dentro de 30 dias."""
    from agents.db import run_select
    from agents.kurisu.cards import browser, tools

    preset = _semear(client, [])
    assert tools.create_deck("Novo")["status"] == "ok"
    deck = run_select("SELECT id FROM anki_decks WHERE name = 'Novo'")[0]["id"]
    nt = run_select("SELECT id FROM anki_notetypes WHERE name = 'V'")[0]["id"]
    assert tools.create_note(nt, {"Frente": "f", "Verso": "v"}, deck)["status"] == "ok"
    card = run_select("SELECT id FROM anki_cards")[0]["id"]
    agora = datetime.now(timezone.utc)
    assert tools.record_review(card, 4, now=agora - timedelta(days=10))["status"] == "ok"
    assert tools.record_review(card, 3, now=agora - timedelta(days=5))["status"] == "ok"
    assert browser.bulk("forget", card_ids=[card], approved=True)["status"] == "ok"
    assert tools.record_review(card, 1, now=agora)["status"] == "ok"
    with tools._cursor() as cur:
        assert optimizer._histories(cur, preset, 4) == [[(1, 0.0)]]
