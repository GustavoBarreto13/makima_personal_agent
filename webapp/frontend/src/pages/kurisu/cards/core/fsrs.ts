/**
 * Motor puro FSRS-6 (Free Spaced Repetition Scheduler — 21 parâmetros).
 *
 * Espelho bit-a-bit de `agents/kurisu/cards/fsrs.py`. Zero dependência de React/DOM.
 * Validado contra o mesmo `tests/fixtures/fsrs6_golden.json` em pytest e Vitest.
 */

export const DEFAULT_FSRS6_WEIGHTS: readonly number[] = [
  0.212,    // w0:  S0(Again)
  1.2931,   // w1:  S0(Hard)
  2.3065,   // w2:  S0(Good)
  8.2956,   // w3:  S0(Easy)
  6.4133,   // w4:  D0 base
  0.8334,   // w5:  D0 scale
  3.0194,   // w6:  delta D scale
  0.001,    // w7:  mean reversion weight
  1.8722,   // w8:  recall stability exp
  0.1666,   // w9:  recall stability S damping
  0.796,    // w10: recall stability R factor
  1.4835,   // w11: lapse stability factor
  0.0614,   // w12: lapse difficulty exp
  0.2629,   // w13: lapse stability exp
  1.6483,   // w14: lapse R factor
  0.6014,   // w15: hard penalty
  1.8729,   // w16: easy bonus
  0.5425,   // w17: same-day stability factor
  0.0912,   // w18: same-day rating offset
  0.0658,   // w19: same-day S damping
  0.1542,   // w20: forgetting curve decay exponent
] as const

export const MIN_DIFFICULTY = 1.0
export const MAX_DIFFICULTY = 10.0
export const MIN_STABILITY = 0.01
export const DEFAULT_DESIRED_RETENTION = 0.9
export const DEFAULT_MAX_INTERVAL = 36500

export type Rating = 1 | 2 | 3 | 4

export const RATING = {
  AGAIN: 1 as Rating,
  HARD: 2 as Rating,
  GOOD: 3 as Rating,
  EASY: 4 as Rating,
} as const

export interface MemoryState {
  stability: number
  difficulty: number
}

export interface ReviewOutcome {
  rating: Rating
  stability: number
  difficulty: number
  retrievabilityBefore: number
  intervalDays: number
  rawIntervalDays: number
}

export interface StepOptions {
  weights?: readonly number[]
  desiredRetention?: number
  maxInterval?: number
  /** Dia de estudo YYYY-MM-DD (usado para Easy Days). */
  studyDayISO?: string
  /** Multiplicadores Seg(0)..Dom(6), ex.: [1,1,1,1,1,0.5,0]. */
  easyDays?: readonly number[]
  /** Semente determinística para fuzzing; omitido = sem fuzzing. */
  fuzzSeed?: number
}

const FUZZ_RANGES: readonly [number, number, number][] = [
  [2.5, 7.0, 0.15],
  [7.0, 20.0, 0.10],
  [20.0, Number.POSITIVE_INFINITY, 0.05],
]

export function clamp(value: number, lo: number, hi: number): number {
  if (value < lo) return lo
  if (value > hi) return hi
  return value
}

/** Limites inclusivos dos parâmetros w0 a w20, na mesma ordem de fsrs.py. */
export const WEIGHT_BOUNDS = [
  [0.01, 100], [0.01, 100], [0.01, 100], [0.01, 100],
  [1, 10], [0.001, 4], [0.001, 4], [0.001, 0.75],
  [0, 4.5], [0, 0.8], [0.001, 3.5], [0.001, 5],
  [0.001, 0.25], [0.001, 0.9], [0, 4], [0, 1],
  [1, 6], [0, 2], [0, 2], [0, 0.8],
  [0.01, 0.8],
] as const

function validateWeights(weights: readonly number[]): readonly number[] {
  if (weights.length !== WEIGHT_BOUNDS.length) {
    throw new Error(`FSRS-6 exige exatamente 21 parâmetros, recebeu ${weights.length}.`)
  }
  for (let i = 0; i < weights.length; i++) {
    const [low, high] = WEIGHT_BOUNDS[i]
    if (!Number.isFinite(weights[i]) || weights[i] < low || weights[i] > high) {
      throw new RangeError(`Peso FSRS-6 inválido em w[${i}].`)
    }
  }
  return weights
}

export function forgettingCurveConstants(
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): [number, number] {
  const w = validateWeights(weights)
  const decay = -w[20]
  const factor = Math.pow(0.9, 1.0 / decay) - 1.0
  return [decay, factor]
}

export function retrievability(
  elapsedDays: number,
  stability: number,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  if (stability <= 0) return 0
  const t = Math.max(0, elapsedDays)
  if (t === 0) return 1
  const [decay, factor] = forgettingCurveConstants(weights)
  return Math.pow(1.0 + factor * (t / stability), decay)
}

export function initialStability(
  rating: Rating,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const w = validateWeights(weights)
  return Math.max(MIN_STABILITY, w[rating - 1])
}

export function initialDifficulty(
  rating: Rating,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const w = validateWeights(weights)
  const raw = w[4] - Math.exp(w[5] * (rating - 1)) + 1.0
  return clamp(raw, MIN_DIFFICULTY, MAX_DIFFICULTY)
}

export function nextDifficulty(
  difficulty: number,
  rating: Rating,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const w = validateWeights(weights)
  const deltaD = -w[6] * (rating - 3)
  const damped = difficulty + deltaD * ((10.0 - difficulty) / 9.0)
  // A reversão usa D0(Easy) antes de limitar a dificuldade ao intervalo [1, 10].
  const target = w[4] - Math.exp(w[5] * 3) + 1.0
  const reverted = w[7] * target + (1.0 - w[7]) * damped
  return clamp(reverted, MIN_DIFFICULTY, MAX_DIFFICULTY)
}

export function sameDayStability(
  stability: number,
  rating: Rating,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const w = validateWeights(weights)
  const s = Math.max(MIN_STABILITY, stability)
  let sInc = Math.exp(w[17] * (rating - 3 + w[18])) * Math.pow(s, -w[19])
  if (rating >= RATING.HARD) {
    sInc = Math.max(1.0, sInc)
  }
  return Math.max(MIN_STABILITY, s * sInc)
}

export function nextRecallStability(
  difficulty: number,
  stability: number,
  rNow: number,
  rating: Rating,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const w = validateWeights(weights)
  const s = Math.max(MIN_STABILITY, stability)
  const hardPenalty = rating === RATING.HARD ? w[15] : 1.0
  const easyBonus = rating === RATING.EASY ? w[16] : 1.0
  const gain =
    Math.exp(w[8]) *
    (11.0 - difficulty) *
    Math.pow(s, -w[9]) *
    (Math.exp(w[10] * (1.0 - rNow)) - 1.0) *
    hardPenalty *
    easyBonus
  return Math.max(MIN_STABILITY, s * (gain + 1.0))
}

export function nextForgetStability(
  difficulty: number,
  stability: number,
  rNow: number,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const w = validateWeights(weights)
  const s = Math.max(MIN_STABILITY, stability)
  const sMin = s / Math.exp(w[17] * w[18])
  const sF =
    w[11] *
    Math.pow(difficulty, -w[12]) *
    (Math.pow(s + 1.0, w[13]) - 1.0) *
    Math.exp(w[14] * (1.0 - rNow))
  return Math.max(MIN_STABILITY, Math.min(sF, sMin, s))
}

export function rawInterval(
  stability: number,
  desiredRetention: number = DEFAULT_DESIRED_RETENTION,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const rd = clamp(desiredRetention, 0.7, 0.99)
  const [decay, factor] = forgettingCurveConstants(weights)
  return (Math.max(MIN_STABILITY, stability) / factor) * (Math.pow(rd, 1.0 / decay) - 1.0)
}

export function nextInterval(
  stability: number,
  desiredRetention: number = DEFAULT_DESIRED_RETENTION,
  maxInterval: number = DEFAULT_MAX_INTERVAL,
  weights: readonly number[] = DEFAULT_FSRS6_WEIGHTS,
): number {
  const raw = rawInterval(stability, desiredRetention, weights)
  const rounded = Math.floor(raw + 0.5)
  return Math.trunc(clamp(rounded, 1, Math.max(1, Math.trunc(maxInterval))))
}

export function fuzzBounds(
  intervalDays: number,
  maxInterval: number = DEFAULT_MAX_INTERVAL,
): [number, number] {
  const ivl = intervalDays
  if (ivl < 2.5) {
    const clamped = Math.trunc(clamp(intervalDays, 1, maxInterval))
    return [clamped, clamped]
  }
  let delta = 1.0
  for (const [start, end, factor] of FUZZ_RANGES) {
    const span = Math.max(0.0, Math.min(ivl, end) - start)
    delta += factor * span
  }
  let minIvl = Math.floor(ivl - delta + 0.5)
  let maxIvl = Math.floor(ivl + delta + 0.5)
  minIvl = Math.max(2, minIvl)
  maxIvl = Math.min(maxIvl, Math.trunc(maxInterval))
  minIvl = Math.min(minIvl, maxIvl)
  return [minIvl, maxIvl]
}

/** PRNG determinístico 32-bit idêntico ao Python `_mulberry32_unit`. */
function mulberry32Unit(seed: number): number {
  const a = (Math.trunc(seed) + 0x6d2b79f5) >>> 0
  let t = Math.imul(a ^ (a >>> 15), a | 1) >>> 0
  t = (t ^ ((t + Math.imul(t ^ (t >>> 7), t | 61)) >>> 0)) >>> 0
  const out = (t ^ (t >>> 14)) >>> 0
  return out / 4294967296.0
}

/** Dia da semana Seg=0..Dom=6 para YYYY-MM-DD + deltaDays (sem fuso). */
function isoWeekdayPlus(isoDate: string, deltaDays: number): number {
  const [y, m, d] = isoDate.split('-').map(Number)
  const utc = Date.UTC(y, m - 1, d + deltaDays)
  const jsDay = new Date(utc).getUTCDay() // 0=Dom..6=Sáb
  return (jsDay + 6) % 7 // 0=Seg..6=Dom
}

export function applyFuzzAndEasyDays(
  intervalDays: number,
  opts: {
    studyDayISO?: string
    easyDays?: readonly number[]
    maxInterval?: number
    fuzzSeed?: number
  } = {},
): number {
  const maxInterval = opts.maxInterval ?? DEFAULT_MAX_INTERVAL
  if (opts.fuzzSeed === undefined) {
    return Math.trunc(clamp(intervalDays, 1, maxInterval))
  }
  const [lo, hi] = fuzzBounds(intervalDays, maxInterval)
  if (lo === hi) return lo

  const candidates: number[] = []
  for (let d = lo; d <= hi; d++) candidates.push(d)

  let dayWeights: number[]
  if (opts.studyDayISO && opts.easyDays && opts.easyDays.length === 7) {
    dayWeights = candidates.map((d) => Math.max(0, opts.easyDays![isoWeekdayPlus(opts.studyDayISO!, d)]))
  } else {
    dayWeights = candidates.map(() => 1.0)
  }

  let total = dayWeights.reduce((acc, v) => acc + v, 0)
  if (total <= 0) {
    dayWeights = candidates.map(() => 1.0)
    total = candidates.length
  }

  const pick = mulberry32Unit(opts.fuzzSeed) * total
  let acc = 0
  for (let i = 0; i < candidates.length; i++) {
    acc += dayWeights[i]
    if (pick < acc) return candidates[i]
  }
  return candidates[candidates.length - 1]
}

export function stepMemory(
  state: MemoryState | null,
  elapsedDays: number,
  rating: Rating,
  opts: StepOptions = {},
): ReviewOutcome {
  const weights = validateWeights(opts.weights ?? DEFAULT_FSRS6_WEIGHTS)
  const desiredRetention = opts.desiredRetention ?? DEFAULT_DESIRED_RETENTION
  const maxInterval = opts.maxInterval ?? DEFAULT_MAX_INTERVAL

  let sNew: number
  let dNew: number
  let rBefore: number

  if (state === null) {
    sNew = initialStability(rating, weights)
    dNew = initialDifficulty(rating, weights)
    rBefore = 1.0
  } else {
    const t = Math.max(0, elapsedDays)
    rBefore = retrievability(t, state.stability, weights)
    if (t < 1.0) {
      sNew = sameDayStability(state.stability, rating, weights)
      dNew = nextDifficulty(state.difficulty, rating, weights)
    } else {
      dNew = nextDifficulty(state.difficulty, rating, weights)
      if (rating === RATING.AGAIN) {
        sNew = nextForgetStability(state.difficulty, state.stability, rBefore, weights)
      } else {
        sNew = nextRecallStability(state.difficulty, state.stability, rBefore, rating, weights)
      }
    }
  }

  sNew = Math.max(MIN_STABILITY, sNew)
  const rawIvl = rawInterval(sNew, desiredRetention, weights)
  const baseIvl = nextInterval(sNew, desiredRetention, maxInterval, weights)
  const finalIvl = applyFuzzAndEasyDays(baseIvl, {
    studyDayISO: opts.studyDayISO,
    easyDays: opts.easyDays,
    maxInterval,
    fuzzSeed: opts.fuzzSeed,
  })

  return {
    rating,
    stability: sNew,
    difficulty: dNew,
    retrievabilityBefore: rBefore,
    intervalDays: finalIvl,
    rawIntervalDays: rawIvl,
  }
}

export function previewRatings(
  state: MemoryState | null,
  elapsedDays: number,
  opts: Omit<StepOptions, 'fuzzSeed' | 'studyDayISO' | 'easyDays'> & { twoButtonMode?: boolean } = {},
): Partial<Record<Rating, ReviewOutcome>> {
  const ratings: Rating[] = opts.twoButtonMode
    ? [RATING.AGAIN, RATING.GOOD]
    : [RATING.AGAIN, RATING.HARD, RATING.GOOD, RATING.EASY]
  const out: Partial<Record<Rating, ReviewOutcome>> = {}
  for (const r of ratings) {
    out[r] = stepMemory(state, elapsedDays, r, opts)
  }
  return out
}
