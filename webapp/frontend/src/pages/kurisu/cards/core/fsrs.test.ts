import { expect, it } from 'vitest'
import golden from '../../../../../../../tests/fixtures/fsrs6_golden.json'
import { DEFAULT_FSRS6_WEIGHTS, WEIGHT_BOUNDS, fuzzBounds, stepMemory, type MemoryState, type Rating } from './fsrs'

function checkMemory(actual: MemoryState, expected: MemoryState) {
  expect(Math.abs(actual.stability - expected.stability)).toBeLessThan(1e-9)
  expect(Math.abs(actual.difficulty - expected.difficulty)).toBeLessThan(1e-9)
}

it('usa os pesos da referência FSRS-6', () => {
  expect(DEFAULT_FSRS6_WEIGHTS).toEqual(golden.default_weights)
})

it.each(golden.cases)('$name', (c) => {
  const result = stepMemory(c.state, c.elapsed_days, c.rating as Rating, {
    desiredRetention: c.desired_retention,
    maxInterval: c.max_interval,
    studyDayISO: c.study_day,
    easyDays: c.easy_days,
    fuzzSeed: c.fuzz_seed,
  })
  checkMemory(result, c.expected)
  expect(Math.abs(result.retrievabilityBefore - c.expected.retrievability_before)).toBeLessThan(1e-9)
  expect(result.intervalDays).toBe(c.expected.interval_days)
})

it('preserva a estabilidade acima do intervalo máximo em uma revisão', () => {
  const state = { stability: 8, difficulty: 5 }
  const capped = stepMemory(state, 8, 3, { maxInterval: 1 })
  checkMemory(capped, stepMemory(state, 8, 3))
  expect(capped.stability).toBeGreaterThan(1)
  expect(capped.intervalDays).toBe(1)
})

it('propaga o estado calculado por toda a sequência', () => {
  let state: MemoryState | null = null
  for (const c of golden.sequence) {
    const result = stepMemory(state, c.elapsed_days, c.rating as Rating)
    checkMemory(result, c)
    expect(result.intervalDays).toBe(c.interval_days)
    state = result
  }
})

it.each(golden.fuzz_bounds_checks)('limites exatos para $interval dias', ({ interval, bounds }) => {
  expect(fuzzBounds(interval)).toEqual(bounds)
})

it.each([[20, 1e-6], [5, Number.MAX_VALUE], [20, 0], [20, -1], [8, NaN], [11, Infinity], [0, 0], [1, -1], [2, 0], [3, -1]])(
  'rejeita w[%i] = %s antes do cálculo', (index, value) => {
    const weights = [...DEFAULT_FSRS6_WEIGHTS]
    weights[index] = value
    expect(() => stepMemory(null, 0, 3, { weights })).toThrow(`w[${index}]`)
  },
)

it('aceita os extremos inclusivos e rejeita valores fora de cada faixa', () => {
  expect(WEIGHT_BOUNDS).toHaveLength(21)
  WEIGHT_BOUNDS.forEach(([low, high], index) => {
    const weights = [...DEFAULT_FSRS6_WEIGHTS]
    for (const value of [low, high]) {
      weights[index] = value
      expect(stepMemory(null, 0, 3, { weights }).intervalDays).toBeGreaterThanOrEqual(1)
    }
    for (const value of [low - 1e-6, high + 1e-6]) {
      weights[index] = value
      expect(() => stepMemory(null, 0, 3, { weights })).toThrow(`w[${index}]`)
    }
  })
})
