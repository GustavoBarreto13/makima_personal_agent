"""Motor puro FSRS-6 (Free Spaced Repetition Scheduler — 21 parâmetros).

Zero dependência de banco de dados ou I/O. Espelhado bit-a-bit em
``webapp/frontend/src/pages/kurisu/cards/core/fsrs.ts`` e validado pela fixture
compartilhada ``tests/fixtures/fsrs6_golden.json``.

Equações oficiais FSRS-6 (open-spaced-repetition / Anki 25.07+):
- Curva em lei de potência: R(t, S) = (1 + factor * t / S) ** (-w20),
  onde factor = 0.9 ** (-1 / w20) - 1, garantindo R(S, S) = 0.90.
- Intervalo alvo: I(S, R_d) = (S / factor) * (R_d ** (-1 / w20) - 1).
- Same-day review (t < 1 dia): S' = S * exp(w17 * (G - 3 + w18)) * S ** (-w19).
- Linear damping + Mean reversion em D (elimina Ease Hell).
- Post-lapse stability com preservação da memória de fundo.
- Fuzzing determinístico opcional + ponderação de Easy Days (Seg..Dom).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta
from enum import IntEnum
from typing import Sequence

# Pesos padrão oficiais FSRS-6 (21 parâmetros w0..w20)
DEFAULT_FSRS6_WEIGHTS: tuple[float, ...] = (
    0.212,    # w0:  S0(Again)
    1.2931,   # w1:  S0(Hard)
    2.3065,   # w2:  S0(Good)
    8.2956,   # w3:  S0(Easy)
    6.4133,   # w4:  D0 base
    0.8334,   # w5:  D0 scale
    3.0194,   # w6:  delta D scale
    0.001,    # w7:  mean reversion weight
    1.8722,   # w8:  recall stability exp
    0.1666,   # w9:  recall stability S damping
    0.796,    # w10: recall stability R factor
    1.4835,   # w11: lapse stability factor
    0.0614,   # w12: lapse difficulty exp
    0.2629,   # w13: lapse stability exp
    1.6483,   # w14: lapse R factor
    0.6014,   # w15: hard penalty
    1.8729,   # w16: easy bonus
    0.5425,   # w17: same-day stability factor
    0.0912,   # w18: same-day rating offset
    0.0658,   # w19: same-day S damping
    0.1542,   # w20: forgetting curve decay exponent
)

MIN_DIFFICULTY = 1.0
MAX_DIFFICULTY = 10.0
MIN_STABILITY = 0.01
DEFAULT_DESIRED_RETENTION = 0.90
DEFAULT_MAX_INTERVAL = 36500

# Faixas oficiais de fuzzing (mesmo formato piecewise do Anki / fsrs-rs)
_FUZZ_RANGES: tuple[tuple[float, float, float], ...] = (
    (2.5, 7.0, 0.15),
    (7.0, 20.0, 0.10),
    (20.0, math.inf, 0.05),
)


class Rating(IntEnum):
    """Avaliação do usuário na revisão (1..4)."""

    AGAIN = 1
    HARD = 2
    GOOD = 3
    EASY = 4


@dataclass(frozen=True)
class MemoryState:
    """Estado de memória DSR de um card."""

    stability: float
    difficulty: float


@dataclass(frozen=True)
class ReviewOutcome:
    """Resultado calculado para uma avaliação FSRS-6."""

    rating: Rating
    stability: float
    difficulty: float
    retrievability_before: float
    interval_days: int
    raw_interval_days: float


def clamp(value: float, lo: float, hi: float) -> float:
    """Limita ``value`` ao intervalo fechado ``[lo, hi]``."""
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


# Domínio seguro de cada peso (mín, máx): w0..w3 em [0.01, 100], w4 em [1, 10], w20 em [0.01, 0.8] e os
# demais nos limites oficiais do fsrs-rs. Fora disso as potências da curva estouram (OverflowError).
WEIGHT_BOUNDS: tuple[tuple[float, float], ...] = (
    (0.01, 100.0), (0.01, 100.0), (0.01, 100.0), (0.01, 100.0),  # w0..w3
    (1.0, 10.0), (0.001, 4.0), (0.001, 4.0), (0.001, 0.75),       # w4..w7
    (0.0, 4.5), (0.0, 0.8), (0.001, 3.5), (0.001, 5.0),           # w8..w11
    (0.001, 0.25), (0.001, 0.9), (0.0, 4.0), (0.0, 1.0),          # w12..w15
    (1.0, 6.0), (0.0, 2.0), (0.0, 2.0), (0.0, 0.8),               # w16..w19
    (0.01, 0.8),                                                  # w20
)


def validate_weights(weights: Sequence[float]) -> Sequence[float]:
    """Valida os 21 pesos do FSRS-6 antes de qualquer conta.

    Regras: exatamente 21 números finitos (sem NaN/Inf), cada um dentro de ``WEIGHT_BOUNDS``.
    Com ``w20`` muito pequeno (ex.: 1e-6) ``0.9 ** (1 / w20)`` estoura; os limites impedem isso.

    Args:
        weights: Pesos candidatos.

    Returns:
        Os mesmos pesos, se válidos.

    Raises:
        ValueError: Se algum critério falhar.
    """
    if len(weights) != 21:
        raise ValueError(f"FSRS-6 exige exatamente 21 parâmetros, recebeu {len(weights)}.")
    try:
        numbers = [float(x) for x in weights]
    except (TypeError, ValueError):
        raise ValueError("Os pesos do FSRS-6 precisam ser números.") from None
    if any(not math.isfinite(x) for x in numbers):
        raise ValueError("Os pesos do FSRS-6 não podem ser NaN nem infinitos.")
    for index, (low, high) in enumerate(WEIGHT_BOUNDS):
        if not low <= numbers[index] <= high:
            raise ValueError(f"O peso w{index} precisa estar entre {low} e {high} (recebeu {numbers[index]}).")
    return weights


# Nome interno mantido porque todas as funções do módulo já o usam.
_validate_weights = validate_weights


def forgetting_curve_constants(weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS) -> tuple[float, float]:
    """Retorna ``(decay, factor)`` da curva em lei de potência FSRS-6."""
    w = _validate_weights(weights)
    decay = -float(w[20])
    factor = (0.9 ** (1.0 / decay)) - 1.0
    return decay, factor


def retrievability(
    elapsed_days: float,
    stability: float,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Calcula a probabilidade de lembrar ``R(t, S)`` em ``[0, 1]``."""
    if stability <= 0.0:
        return 0.0
    t = max(0.0, float(elapsed_days))
    if t == 0.0:
        return 1.0
    decay, factor = forgetting_curve_constants(weights)
    return (1.0 + factor * (t / stability)) ** decay


def initial_stability(
    rating: int | Rating,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Estabilidade inicial ``S0(G)`` após a primeira revisão."""
    w = _validate_weights(weights)
    r = int(Rating(rating))
    return max(MIN_STABILITY, float(w[r - 1]))


def initial_difficulty(
    rating: int | Rating,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Dificuldade inicial ``D0(G)`` limitada em ``[1, 10]``."""
    w = _validate_weights(weights)
    r = int(Rating(rating))
    raw = float(w[4]) - math.exp(float(w[5]) * (r - 1)) + 1.0
    return clamp(raw, MIN_DIFFICULTY, MAX_DIFFICULTY)


def next_difficulty(
    difficulty: float,
    rating: int | Rating,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Atualiza ``D`` com linear damping e mean reversion (elimina Ease Hell)."""
    w = _validate_weights(weights)
    r = int(Rating(rating))
    delta_d = -float(w[6]) * (r - 3)
    damped = float(difficulty) + delta_d * ((10.0 - float(difficulty)) / 9.0)
    # A reversão à média usa D0(Easy) SEM o limite [1, 10] (igual ao fsrs-rs/py-fsrs oficiais).
    target = float(w[4]) - math.exp(float(w[5]) * (int(Rating.EASY) - 1)) + 1.0
    reverted = float(w[7]) * target + (1.0 - float(w[7])) * damped
    return clamp(reverted, MIN_DIFFICULTY, MAX_DIFFICULTY)


def same_day_stability(
    stability: float,
    rating: int | Rating,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Atualização de estabilidade para revisões no mesmo dia (``t < 1``)."""
    w = _validate_weights(weights)
    r = int(Rating(rating))
    s = max(MIN_STABILITY, float(stability))
    s_inc = math.exp(float(w[17]) * (r - 3 + float(w[18]))) * (s ** (-float(w[19])))
    if r >= int(Rating.HARD):  # oficial: Hard, Good e Easy nunca reduzem a estabilidade no mesmo dia
        s_inc = max(1.0, s_inc)
    return max(MIN_STABILITY, s * s_inc)


def next_recall_stability(
    difficulty: float,
    stability: float,
    r_now: float,
    rating: int | Rating,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Nova estabilidade após acerto (Hard/Good/Easy) em outro dia."""
    w = _validate_weights(weights)
    r = int(Rating(rating))
    s = max(MIN_STABILITY, float(stability))
    hard_penalty = float(w[15]) if r == int(Rating.HARD) else 1.0
    easy_bonus = float(w[16]) if r == int(Rating.EASY) else 1.0
    gain = (
        math.exp(float(w[8]))
        * (11.0 - float(difficulty))
        * (s ** (-float(w[9])))
        * (math.exp(float(w[10]) * (1.0 - float(r_now))) - 1.0)
        * hard_penalty
        * easy_bonus
    )
    return max(MIN_STABILITY, s * (gain + 1.0))


def next_forget_stability(
    difficulty: float,
    stability: float,
    r_now: float,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Nova estabilidade após erro (Again/lapse), preservando memória de fundo."""
    w = _validate_weights(weights)
    s = max(MIN_STABILITY, float(stability))
    s_min = s / math.exp(float(w[17]) * float(w[18]))
    s_f = (
        float(w[11])
        * (float(difficulty) ** (-float(w[12])))
        * (((s + 1.0) ** float(w[13])) - 1.0)
        * math.exp(float(w[14]) * (1.0 - float(r_now)))
    )
    return max(MIN_STABILITY, min(s_f, s_min, s))


def raw_interval(
    stability: float,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> float:
    """Inverte a curva de esquecimento para encontrar o intervalo exato (em dias)."""
    rd = clamp(float(desired_retention), 0.70, 0.99)
    decay, factor = forgetting_curve_constants(weights)
    return (max(MIN_STABILITY, float(stability)) / factor) * ((rd ** (1.0 / decay)) - 1.0)


def next_interval(
    stability: float,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    max_interval: int = DEFAULT_MAX_INTERVAL,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
) -> int:
    """Retorna o intervalo inteiro em dias limitado a ``[1, max_interval]``."""
    raw = raw_interval(stability, desired_retention, weights)
    rounded = int(math.floor(raw + 0.5))  # round half-up idêntico ao Math.round do JS
    return int(clamp(rounded, 1, max(1, int(max_interval))))


def fuzz_bounds(interval_days: int, max_interval: int = DEFAULT_MAX_INTERVAL) -> tuple[int, int]:
    """Calcula a faixa ``[min_ivl, max_ivl]`` de fuzzing (piecewise oficial Anki/FSRS)."""
    ivl = float(interval_days)
    if ivl < 2.5:
        clamped = int(clamp(interval_days, 1, max_interval))
        return clamped, clamped

    delta = 1.0
    for start, end, factor in _FUZZ_RANGES:
        span = max(0.0, min(ivl, end) - start)
        delta += factor * span

    min_ivl = int(math.floor(ivl - delta + 0.5))
    max_ivl = int(math.floor(ivl + delta + 0.5))
    min_ivl = max(2, min_ivl)
    max_ivl = min(max_ivl, int(max_interval))
    min_ivl = min(min_ivl, max_ivl)
    return min_ivl, max_ivl


def _mulberry32_unit(seed: int) -> float:
    """PRNG determinístico 32-bit idêntico em Python e TypeScript (retorna float em [0, 1))."""
    a = (int(seed) + 0x6D2B79F5) & 0xFFFFFFFF
    t = ((a ^ (a >> 15)) * (a | 1)) & 0xFFFFFFFF
    t = (t ^ ((t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF)) & 0xFFFFFFFF
    out = (t ^ (t >> 14)) & 0xFFFFFFFF
    return out / 4294967296.0


def apply_fuzz_and_easy_days(
    interval_days: int,
    *,
    study_day: date | None = None,
    easy_days: Sequence[float] | None = None,
    max_interval: int = DEFAULT_MAX_INTERVAL,
    fuzz_seed: int | None = None,
) -> int:
    """Aplica fuzzing e desloca suavemente para fora de Easy Days (Seg=0..Dom=6).

    Sem ``fuzz_seed``, retorna ``interval_days`` sem perturbação aleatória (útil para
    previsão nos botões). Com ``fuzz_seed``, escolhe de forma determinística na faixa
    ponderada por ``easy_days``.
    """
    if fuzz_seed is None:
        return int(clamp(interval_days, 1, max_interval))

    lo, hi = fuzz_bounds(interval_days, max_interval)
    if lo == hi:
        return lo

    candidates = list(range(lo, hi + 1))
    if study_day is not None and easy_days is not None and len(easy_days) == 7:
        day_weights = [
            max(0.0, float(easy_days[(study_day + timedelta(days=d)).weekday()]))
            for d in candidates
        ]
    else:
        day_weights = [1.0] * len(candidates)

    total = sum(day_weights)
    if total <= 0.0:
        # Todos os dias na faixa estão marcados como folga (0): fallback uniforme.
        day_weights = [1.0] * len(candidates)
        total = float(len(candidates))

    pick = _mulberry32_unit(fuzz_seed) * total
    acc = 0.0
    for d, w_d in zip(candidates, day_weights):
        acc += w_d
        if pick < acc:
            return d
    return candidates[-1]


def step_memory(
    state: MemoryState | None,
    elapsed_days: float,
    rating: int | Rating,
    *,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    max_interval: int = DEFAULT_MAX_INTERVAL,
    study_day: date | None = None,
    easy_days: Sequence[float] | None = None,
    fuzz_seed: int | None = None,
) -> ReviewOutcome:
    """Executa 1 passo completo do FSRS-6 e devolve novo estado DSR + intervalo."""
    w = _validate_weights(weights)
    r_enum = Rating(rating)

    if state is None:
        s_new = initial_stability(r_enum, w)
        d_new = initial_difficulty(r_enum, w)
        r_before = 1.0
    else:
        t = max(0.0, float(elapsed_days))
        r_before = retrievability(t, state.stability, w)
        if t < 1.0:
            s_new = same_day_stability(state.stability, r_enum, w)
            d_new = next_difficulty(state.difficulty, r_enum, w)
        else:
            d_new = next_difficulty(state.difficulty, r_enum, w)
            if r_enum == Rating.AGAIN:
                s_new = next_forget_stability(state.difficulty, state.stability, r_before, w)
            else:
                s_new = next_recall_stability(state.difficulty, state.stability, r_before, r_enum, w)

    # max_interval limita só o INTERVALO (em next_interval); a estabilidade S é estado de memória e só tem piso.
    s_new = max(MIN_STABILITY, s_new)
    raw_ivl = raw_interval(s_new, desired_retention, w)
    base_ivl = next_interval(s_new, desired_retention, max_interval, w)
    final_ivl = apply_fuzz_and_easy_days(
        base_ivl,
        study_day=study_day,
        easy_days=easy_days,
        max_interval=max_interval,
        fuzz_seed=fuzz_seed,
    )
    return ReviewOutcome(
        rating=r_enum,
        stability=s_new,
        difficulty=d_new,
        retrievability_before=r_before,
        interval_days=final_ivl,
        raw_interval_days=raw_ivl,
    )


def preview_ratings(
    state: MemoryState | None,
    elapsed_days: float,
    *,
    weights: Sequence[float] = DEFAULT_FSRS6_WEIGHTS,
    desired_retention: float = DEFAULT_DESIRED_RETENTION,
    max_interval: int = DEFAULT_MAX_INTERVAL,
    two_button_mode: bool = False,
) -> dict[Rating, ReviewOutcome]:
    """Calcula a previsão sem fuzzing para cada botão exibido na tela de revisão."""
    ratings = (Rating.AGAIN, Rating.GOOD) if two_button_mode else (
        Rating.AGAIN,
        Rating.HARD,
        Rating.GOOD,
        Rating.EASY,
    )
    return {
        r: step_memory(
            state,
            elapsed_days,
            r,
            weights=weights,
            desired_retention=desired_retention,
            max_interval=max_interval,
        )
        for r in ratings
    }
