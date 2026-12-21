import { expect, it } from 'vitest'
import { answerCard, cardsToUnbury, planBacklogSmoothing, recoveryOptions } from './scheduler'
import { stepMemory } from './fsrs'
import { buildQueue, burySiblings, formatInterval, leechAction, ratingButtons, studyDayISO,
  type Card, type QueueOptions } from './scheduler'

const now = new Date('2026-01-01T07:00:00Z')
function card(id: number, queue: Card['queue'] = 'review', props: Partial<Card> = {}): Card {
  return { id, noteId: id, deck: 'Pai::A', queue, dueAt: '2025-12-31T07:00:00Z', ...props }
}
function ids(cards: Card[], options?: QueueOptions) {
  return buildQueue(cards, now, options).map(c => c.id)
}

it('vira às 04h locais e aceita outra hora, inclusive meia-noite', () => {
  expect(studyDayISO(new Date(+now - 1))).toBe('2025-12-31')
  expect(studyDayISO(now)).toBe('2026-01-01')
  expect(studyDayISO(now, 5)).toBe('2025-12-31')
  expect(studyDayISO(new Date('2024-03-01T03:00:00Z'), 0)).toBe('2024-03-01')
  expect(studyDayISO(new Date('2024-03-01T03:00:00Z'))).toBe('2024-02-29')
  expect(() => studyDayISO(now, 24)).toThrow(RangeError)
})

it('prioriza aprendizado vencido e antecipa por último até o limite inclusivo', () => {
  const cards = [card(1, 'new'), card(2, 'day_learn'), card(3), card(4, 'learn', { dueAt: now.toISOString() }),
    card(5, 'learn', { dueAt: '2026-01-01T07:20:00Z' }), card(6, 'learn', { dueAt: '2026-01-01T07:20:01Z' }),
    card(7, 'suspended'), card(8, 'review', { dueAt: '2026-01-02T07:00:00Z' }), card(9, 'learn')]
  expect(ids(cards)).toEqual([9, 4, 2, 3, 1, 5])
  expect(ids(cards, { learnAheadMin: 0 })).toEqual([9, 4, 2, 3, 1])
})

it('mistura ou antecipa novos e aprendizado entre dias', () => {
  const cards = [card(1), card(2), card(3, 'new'), card(4, 'day_learn')]
  expect(ids(cards, { newMixMode: 'before' })).toEqual([4, 3, 1, 2])
  expect(ids(cards, { newMixMode: 'mix' })).toEqual([4, 1, 3, 2])
})

it('respeita limites de ancestrais, uso diário, ordem e override só hoje', () => {
  const cards = [card(1, 'new'), card(2, 'new', { deck: 'Pai::B', dueOrder: 2 }),
    card(3, 'new', { deck: 'Pai::B::C', dueOrder: 1 }), card(4), card(5, 'day_learn'),
    card(6, 'learn'), card(7, 'new', { deck: 'Pais' })]
  const limits = { Pai: { newPerDay: 2, newToday: 1, reviewsPerDay: 1 },
    'Pai::A': { overrideDate: '2026-01-01', todayNewOverride: 0 } }
  expect(ids(cards, { deck: 'Pai', limits })).toEqual([6, 5, 4, 3])
  limits['Pai::A'].overrideDate = '2025-12-31'
  expect(ids(cards, { deck: 'Pai', limits })).toEqual([6, 5, 4, 1])
  expect(ids(cards, { deck: 'Pai::B', limits })).toEqual([3])
})

it('enterra irmãos até a próxima virada sem afetar aprendizado intradia ou consumir vagas', () => {
  const cards = [card(1), card(2, 'new', { noteId: 1 }), card(3, 'review', { noteId: 1 }),
    card(4, 'day_learn', { noteId: 1 }), card(5, 'learn', { noteId: 1 }), card(6, 'new')]
  expect(ids(cards, { limits: { Pai: { newPerDay: 1 } } })).toEqual([5, 6])
  const buried = burySiblings(cards, cards[0], '2026-01-01')
  expect(buried.map(c => c.queue)).toEqual(['review', 'sched_buried', 'sched_buried', 'sched_buried', 'learn', 'new'])
  expect(ids(buried.slice(1, 4))).toEqual([])
  expect(buildQueue([buried[1]], new Date(+now + 86400000))[0].queue).toBe('new')
  expect(burySiblings(cards, cards[0], '2026-01-01', { buryNewSiblings: false,
    buryReviewSiblings: false, buryInterdayLearningSiblings: false })).toEqual(cards)
})

it('ordena revisões por retenção, intervalo, vencimento ou sorteio reproduzível', () => {
  const cards = [card(1, 'review', { stability: 2, lastReviewAt: '2025-12-29T07:00Z', intervalDays: 4 }),
    card(2, 'review', { stability: 8, lastReviewAt: '2025-12-30T07:00Z', intervalDays: 2 })]
  expect(ids(cards)).toEqual([1, 2])
  expect(ids(cards, { gentleReturn: true })).toEqual([2, 1])
  expect(ids(cards, { reviewSortOrder: 'retrievability_asc' })).toEqual([1, 2])
  expect(ids(cards, { reviewSortOrder: 'interval_asc' })).toEqual([2, 1])
  const opts = { reviewSortOrder: 'random', randomSeed: 10 } as const
  expect(ids(cards, opts)).toEqual(ids(cards, opts))
})

it('seleciona cinco mais fáceis sem reordenar a entrada', () => {
  const cards = Array.from({ length: 7 }, (_, i) => card(i, 'review', { difficulty: 8 - i }))
  expect(ids(cards, { lowEnergy: true })).toEqual([6, 5, 4, 3, 2])
  expect(cards[0].id).toBe(0)
})

it('sinaliza leeches no limiar e a cada meio limiar', () => {
  expect([7, 8, 9, 12].map(n => leechAction(n))).toEqual([null, 'tag_only', null, 'tag_only'])
  expect(leechAction(4, 4, 'suspend')).toBe('suspend')
})

it('preserva notas FSRS e permite ocultar os intervalos', () => {
  expect(ratingButtons(null, 0, { twoButtonMode: true, stepsSec: { 1: 60, 3: 600 } })).toEqual([
    { rating: 1, label: 'Errei', interval: '1 min' }, { rating: 3, label: 'Lembrei', interval: '10 min' },
  ])
  const all = ratingButtons(null, 0, { hideIntervals: true })
  expect(all.map(b => b.rating)).toEqual([1, 2, 3, 4])
  expect(all.every(b => b.interval === null)).toBe(true)
  expect([30, 3600, 86400, 172800, 2592000, 31536000].map(formatInterval))
    .toEqual(['<1 min', '1 h', '1 d', '2 d', '1 mes', '1,0 a'])
})

it('considera o dia de estudo inteiro e reserva novos para quando não há revisões nos modos leves', () => {
  const cards = [card(1, 'new'), card(2, 'review', { dueAt: '2026-01-02T06:59:59Z' }),
    card(3, 'day_learn', { dueAt: '2026-01-02T07:00:00Z' })]
  expect(ids(cards)).toEqual([2, 1])
  expect(ids(cards, { lowEnergy: true })).toEqual([2])
  expect(ids(cards, { gentleReturn: true })).toEqual([2])
  expect(ids([cards[0]], { lowEnergy: true })).toEqual([1])
})

const review = card(42, 'review', {
  stability: 3, difficulty: 5, lastReviewAt: '2026-01-01T06:55:00Z',
  intervalDays: 3, reps: 10, lapses: 7,
})

it('separa 03:55 e 04:05 por dia de estudo, inclusive com virada personalizada', () => {
  const when = new Date('2026-01-01T07:05:00Z')
  for (const [hour, elapsed] of [[4, 1], [5, 10 / 1440]]) {
    const expected = stepMemory({ stability: 3, difficulty: 5 }, elapsed, 3)
    const result = answerCard(review, 3, when, { rolloverHour: hour, fuzz: false })
    expect(result.elapsedDays).toBe(10 / 1440)
    expect(result.stability).toBe(expected.stability)
    expect(result.retrievabilityBefore).toBe(expected.retrievabilityBefore)
    expect(result.dueAt.endsWith(hour === 4 ? 'T07:00:00.000Z' : 'T08:00:00.000Z')).toBe(true)
  }
})

it('reproduz os quatro passos de novos e os dois atalhos sem alterar o cartão', () => {
  const fresh = card(7, 'new')
  const results = ([1, 2, 3, 4] as const).map(r => answerCard(fresh, r, now))
  expect(results.map(r => r.queue)).toEqual(['learn', 'learn', 'learn', 'review'])
  expect(results.slice(0, 3).map(r => r.delaySeconds)).toEqual([60, 330, 600])
  expect(answerCard(fresh, 'Errei', now)).toEqual(results[0])
  expect(answerCard(fresh, 'Lembrei', now)).toEqual(results[2])
  expect(answerCard({ ...fresh, ...results[2] }, 3, new Date(results[2].dueAt)).queue).toBe('review')
  expect(fresh).toEqual(card(7, 'new'))
})

it('registra lapso e leech e preserva o intervalo até o reaprendizado', () => {
  const lapse = answerCard(review, 'Errei', now)
  expect(lapse).toMatchObject({ lapses: 8, leech: true, reps: 11, intervalDays: 3,
    queue: 'learn', delaySeconds: 600, stepIndex: 0, reviewType: 'review' })
  expect(answerCard({ ...review, ...lapse }, 3, new Date(lapse.dueAt)))
    .toMatchObject({ queue: 'review', reviewType: 'relearn', leech: false })
  expect(answerCard(review, 1, now, { relearningStepsSec: [] }).queue).toBe('review')
  expect(answerCard(review, 1, now, { relearningStepsSec: [86400] }))
    .toMatchObject({ queue: 'day_learn', dueAt: '2026-01-02T07:00:00.000Z' })
})

it('mantém Hard < Good < Easy após fuzz e Easy Days até o teto', () => {
  for (const maxInterval of [1, 2, 10, 36500]) {
    for (let fuzzSeed = 0; fuzzSeed < 64; fuzzSeed++) {
      const options = { maxInterval, fuzzSeed, easyDays: [0, 0, 1, 0, 0.5, 0, 0] }
      const sameDay = { ...review, lastReviewAt: now.toISOString() }
      const [hard, good, easy] = ([2, 3, 4] as const).map(r => answerCard(sameDay, r, now, options).intervalDays)
      expect(good).toBeGreaterThanOrEqual(Math.min(hard + 1, maxInterval))
      expect(easy).toBeGreaterThanOrEqual(Math.min(good + 1, maxInterval))
      expect(easy).toBeLessThanOrEqual(maxInterval)
    }
  }
})

it('retoma com três escolhas e o tamanho de bloco configurado', () => {
  const options = recoveryOptions(2)
  expect(options.map(o => o.id)).toEqual(['resume_light', 'spread_backlog', 'normal_queue'])
  expect(options[0].label).toBe('Retomar leve (2)')
  expect(options[1].description).toContain('aprovar')
  expect(JSON.stringify(options)).not.toMatch(/streak|perdid|atrasad|culpa/i)
  const cards = Array.from({ length: 8 }, (_, i) => card(i))
  expect(ids(cards, { gentleReturn: true, lowEnergyBatchSize: 2 })).toHaveLength(2)
  expect(ids(cards, { lowEnergy: true, lowEnergyBatchSize: 7 })).toHaveLength(7)
  expect(ids(cards, { lowEnergy: true, lowEnergyBatchSize: 0 })).toHaveLength(1)
  expect(ids(cards, { lowEnergyBatchSize: 1 })).toHaveLength(8)
})

it('planeja sem gravar, por retenção, pulando folgas e reduzindo a carga em dias leves', () => {
  const cards = [card(1), review, card(2), card(3, 'new'), card(4, 'review', { dueAt: now.toISOString() })]
  const original = structuredClone(cards)
  const plan = planBacklogSmoothing(cards, now, { dailyCap: 2, easyDays: [1, 1, 1, 0, 0.5, 1, 1] })
  expect(plan.map(p => [p.cardId, p.dayOffset])).toEqual([[42, 1], [1, 2], [2, 2]])
  expect(plan[0].dueAt).toBe('2026-01-02T07:00:00.000Z')
  expect(planBacklogSmoothing(cards, now, { horizonDays: 2 }).map(p => p.dayOffset)).toEqual([0, 0, 1])
  expect(planBacklogSmoothing(cards, now, { easyDays: Array(7).fill(0) })).toEqual([])
  expect(cards).toEqual(original)
})

it('desenterra apenas irmãos automáticos na virada ou sem data de término', () => {
  const props = { prevQueue: 'new', buriedUntilDay: '2026-01-01' } as const
  const cards = [card(1, 'sched_buried', props), card(2, 'user_buried', props),
    card(3, 'sched_buried', { prevQueue: 'review' }), card(4, 'suspended')]
  expect(cardsToUnbury(cards, studyDayISO(new Date(+now - 1)))).toEqual([3])
  expect(cardsToUnbury(cards, studyDayISO(now))).toEqual([1, 3])
  expect(ids(cards)).toEqual([3, 1])
})
