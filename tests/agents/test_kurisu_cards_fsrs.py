"""Valida o motor FSRS-6 (``agents/kurisu/cards/fsrs.py``) contra os vetores golden compartilhados.

A mesma fixture (``tests/fixtures/fsrs6_golden.json``) será executada pelo Vitest no frontend,
garantindo que Python e TypeScript produzam exatamente os mesmos números.
"""

import json
import math
from datetime import date
from pathlib import Path

import pytest

from agents.kurisu.cards import fsrs
from agents.kurisu.cards.fsrs import MemoryState

# Carrega a fixture uma única vez para o módulo inteiro.
GOLDEN = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "fsrs6_golden.json").read_text("utf-8"))
# Tolerância do critério SC-001 da spec: diferença menor que 1e-6 em S e D.
TOL = GOLDEN_TOL = 1e-6  # abs_tol; rel_tol=0 (documentado em GOLDEN['reference'])


def test_pesos_padrao_batem_com_a_fixture():
    """Os 21 pesos padrão do código são idênticos aos da fixture oficial."""
    assert list(fsrs.DEFAULT_FSRS6_WEIGHTS) == GOLDEN["default_weights"]
    assert len(fsrs.DEFAULT_FSRS6_WEIGHTS) == 21


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: c["name"])
def test_casos_golden(case):
    """Cada caso da fixture (1ª revisão, same-day, acerto, atraso, lapse, fuzz) bate com o esperado."""
    state = None if case["state"] is None else MemoryState(case["state"]["stability"], case["state"]["difficulty"])
    kwargs = {"desired_retention": case["desired_retention"], "max_interval": case["max_interval"]}
    if "fuzz_seed" in case:
        kwargs.update(
            study_day=date.fromisoformat(case["study_day"]),
            easy_days=case["easy_days"],
            fuzz_seed=case["fuzz_seed"],
        )
    out = fsrs.step_memory(state, case["elapsed_days"], case["rating"], **kwargs)
    exp = case["expected"]
    assert math.isclose(out.stability, exp["stability"], rel_tol=0, abs_tol=TOL)
    assert math.isclose(out.difficulty, exp["difficulty"], rel_tol=0, abs_tol=TOL)
    assert math.isclose(out.retrievability_before, exp["retrievability_before"], rel_tol=0, abs_tol=TOL)
    assert math.isclose(out.raw_interval_days, exp["raw_interval_days"], rel_tol=0, abs_tol=TOL)
    assert out.interval_days == exp["interval_days"]
    if "base_interval_days" in exp:
        # Intervalo-base SEM fuzz/Easy Days: é o valor validado contra o oráculo py-fsrs 6.3.4.
        # O interval_days acima é a adaptação determinística (fuzz/Easy Days) compartilhada com o TS.
        base = fsrs.next_interval(out.stability, case["desired_retention"], case["max_interval"], fsrs.DEFAULT_FSRS6_WEIGHTS)
        assert base == exp["base_interval_days"]


def test_sequencia_golden_encadeada():
    """Uma sequência de revisões encadeadas reproduz S, D e intervalos da fixture passo a passo."""
    state = None
    for step in GOLDEN["sequence"]:
        out = fsrs.step_memory(state, step["elapsed_days"], step["rating"])
        assert math.isclose(out.stability, step["stability"], rel_tol=0, abs_tol=TOL)
        assert math.isclose(out.difficulty, step["difficulty"], rel_tol=0, abs_tol=TOL)
        assert out.interval_days == step["interval_days"]
        state = MemoryState(out.stability, out.difficulty)


@pytest.mark.parametrize("check", GOLDEN["fuzz_bounds_checks"], ids=lambda c: str(c["interval"]))
def test_faixas_de_fuzzing(check):
    """As faixas de fuzzing por intervalo coincidem com a tabela da fixture."""
    assert list(fsrs.fuzz_bounds(check["interval"])) == check["bounds"]


def test_curva_de_esquecimento_vale_90_por_cento_quando_t_igual_s():
    """Propriedade invariante: R(S, S) = 0,90 para quaisquer pesos válidos."""
    for s in (0.5, 3.0, 40.0, 900.0):
        assert math.isclose(fsrs.retrievability(s, s), 0.9, abs_tol=1e-12)


def test_fixture_documenta_a_referencia_e_a_tolerancia():
    """A fixture declara o alvo (Anki 25.07 / fsrs-rs v5) e a tolerância usada pelos testes."""
    ref = GOLDEN["reference"]
    assert "fsrs-rs" in ref["target"] and ref["tolerance"] == {"abs": 1e-6, "rel": 0}


def _pesos(**troca):
    """Pesos padrão com alguns índices trocados (ex.: ``_pesos(w20=0)``)."""
    w = list(fsrs.DEFAULT_FSRS6_WEIGHTS)
    for k, v in troca.items():
        w[int(k[1:])] = v
    return w


@pytest.mark.parametrize("pesos", [
    [0.1] * 20,                       # tamanho errado
    _pesos(w20=0.0), _pesos(w20=-0.1),  # decaimento zero/negativo quebra a curva
    _pesos(w0=0.0), _pesos(w3=-1.0),    # estabilidades iniciais precisam ser > 0
    _pesos(w20=1e-6), _pesos(w20=0.81), _pesos(w0=101.0), _pesos(w4=0.5), _pesos(w4=11.0),
    _pesos(w5=float("nan")), _pesos(w8=float("inf")), _pesos(w9=float("-inf")),
])
def test_pesos_invalidos_levantam_erro(pesos):
    """Tamanho errado, NaN, Inf, w20 <= 0 e w0..w3 <= 0 são rejeitados antes de qualquer conta."""
    with pytest.raises(ValueError):
        fsrs.validate_weights(pesos)
    with pytest.raises(ValueError):
        fsrs.forgetting_curve_constants(pesos)


def test_pesos_padrao_sao_validos():
    """Os pesos padrão passam na validação estrita."""
    assert fsrs.validate_weights(fsrs.DEFAULT_FSRS6_WEIGHTS)


def test_fuzz_sem_semente_nao_perturba_e_com_semente_e_deterministico():
    """Sem semente o intervalo é intocado; com a mesma semente o resultado se repete e fica na faixa."""
    assert fsrs.apply_fuzz_and_easy_days(30) == 30
    a = fsrs.apply_fuzz_and_easy_days(30, fuzz_seed=7)
    b = fsrs.apply_fuzz_and_easy_days(30, fuzz_seed=7)
    assert a == b and 27 <= a <= 33


def test_easy_days_zero_evita_o_dia_de_folga():
    """Com domingo=0, o fuzz nunca escolhe uma data que cai no domingo se houver alternativa."""
    start = date(2026, 12, 21)  # segunda-feira
    easy = [1, 1, 1, 1, 1, 1, 0]
    for seed in range(200):
        ivl = fsrs.apply_fuzz_and_easy_days(30, study_day=start, easy_days=easy, fuzz_seed=seed)
        assert date.fromordinal(start.toordinal() + ivl).weekday() != 6


def test_preview_dois_botoes_so_tem_errei_e_lembrei():
    """No Modo 2 botões a previsão contém apenas Again e Good."""
    prev = fsrs.preview_ratings(None, 0.0, two_button_mode=True)
    assert set(prev) == {fsrs.Rating.AGAIN, fsrs.Rating.GOOD}


def test_nenhum_peso_valido_no_limite_gera_overflow():
    """Com os pesos nos extremos permitidos (w20 mínimo/máximo) as contas seguem finitas."""
    for w20 in (0.01, 0.8):
        w = _pesos(w20=w20)
        for r in (1, 2, 3, 4):
            out = fsrs.step_memory(fsrs.MemoryState(50.0, 5.0), 40.0, r, weights=w)
            assert math.isfinite(out.stability) and out.interval_days >= 1
