import { DEFAULT_MAX_INTERVAL, applyFuzzAndEasyDays, stepMemory, previewRatings, retrievability, type MemoryState, type Rating, type StepOptions } from './fsrs'

const local = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', hourCycle: 'h23',
})

function shiftDay(day: string, delta: number): string {
  const [y, m, d] = day.split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1, d + delta))
  return [date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate()]
    .map(n => String(n).padStart(2, '0')).join('-')
}

/** Dia de estudo YYYY-MM-DD em São Paulo, com virada às 04h por padrão. */
export function studyDayISO(now: Date, rolloverHour = 4): string {
  if (!Number.isInteger(rolloverHour) || rolloverHour < 0 || rolloverHour > 23) {
    throw new RangeError('Hora de virada inválida')
  }
  const parts = Object.fromEntries(local.formatToParts(now).map(p => [p.type, p.value]))
  const day = [parts.year, parts.month, parts.day].join('-')
  return Number(parts.hour) < rolloverHour ? shiftDay(day, -1) : day
}

type ActiveQueue = 'new' | 'learn' | 'review' | 'day_learn'
/** Estado local do cartão. Datas com hora são instantes ISO com fuso explícito. */
export interface Card {
  id: number
  noteId: number
  deck: string
  queue: ActiveQueue | 'suspended' | 'user_buried' | 'sched_buried'
  prevQueue?: ActiveQueue | null
  buriedUntilDay?: string | null
  dueAt?: string | null
  dueOrder?: number
  difficulty?: number | null
  stability?: number | null
  lastReviewAt?: string | null
  intervalDays?: number
  reps?: number
  lapses?: number
  stepIndex?: number
  flag?: 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7
}

interface DeckLimits {
  newPerDay?: number
  reviewsPerDay?: number
  newToday?: number
  reviewsToday?: number
  overrideDate?: string
  todayNewOverride?: number | null
  todayRevOverride?: number | null
}

interface BuryOptions {
  buryNewSiblings?: boolean
  buryReviewSiblings?: boolean
  buryInterdayLearningSiblings?: boolean
}

/** Filtros, limites por caminho e preferências da sessão offline. */
export interface QueueOptions extends BuryOptions {
  deck?: string
  rolloverHour?: number
  learnAheadMin?: number
  /** Contagens do dia já agregadas por caminho, incluindo os descendentes. */
  limits?: Readonly<Record<string, DeckLimits>>
  reviewSortOrder?: 'due_asc' | 'retrievability_desc' | 'retrievability_asc' |
    'difficulty_asc' | 'interval_asc' | 'random'
  randomSeed?: number
  weights?: readonly number[]
  lowEnergy?: boolean
  lowEnergyBatchSize?: number
  gentleReturn?: boolean
  newMixMode?: 'before' | 'mix' | 'after'
}

function shouldBury(queue: Card['queue'], options: BuryOptions) {
  switch (queue) {
    case 'new': return options.buryNewSiblings ?? true
    case 'review': return options.buryReviewSiblings ?? true
    case 'day_learn': return options.buryInterdayLearningSiblings ?? true
    default: return false
  }
}

/** Devolve cópias dos irmãos elegíveis enterrados até a próxima virada. */
export function burySiblings(cards: readonly Card[], current: Card, day: string, options: BuryOptions = {}): Card[] {
  return cards.map(card => {
    if (card.id === current.id || card.noteId !== current.noteId ||
        !shouldBury(card.queue, options)) return card
    return { ...card, prevQueue: card.queue as ActiveQueue, queue: 'sched_buried',
      buriedUntilDay: shiftDay(day, 1) }
  })
}

/** Ação no limiar de lapsos e a cada meio limiar depois dele, ou null. */
export function leechAction(lapses: number, threshold = 8, action: 'tag_only' | 'suspend' = 'tag_only') {
  return lapses >= threshold && (lapses - threshold) % Math.max(1, Math.floor(threshold / 2)) === 0
    ? action : null
}

function mix(base: Card[], extra: Card[], mode = 'after') {
  if (mode === 'before') return extra.concat(base)
  if (mode === 'after') return base.concat(extra)
  const result: Card[] = []
  let j = 0
  for (const [i, card] of base.entries()) {
    result.push(card)
    while (j < extra.length && (j + 1) * base.length / (extra.length + 1) <= i + 1) {
      result.push(extra[j++])
    }
  }
  return result.concat(extra.slice(j))
}

function sortReviews(cards: Card[], now: number, opts: QueueOptions) {
  const order = opts.reviewSortOrder ?? (opts.lowEnergy ? 'difficulty_asc'
    : opts.gentleReturn ? 'retrievability_desc' : 'due_asc')
  let seed = opts.randomSeed ?? now
  function score(card: Card) {
    switch (order) {
      case 'difficulty_asc': return card.difficulty ?? 10
      case 'interval_asc': return card.intervalDays ?? 0
      case 'random':
        seed = (Math.imul(1664525, seed) + 1013904223) >>> 0
        return seed
      case 'retrievability_asc':
      case 'retrievability_desc': {
        const elapsed = card.lastReviewAt ? (now - Date.parse(card.lastReviewAt)) / 86400000 : 0
        const r = retrievability(elapsed, card.stability ?? 0, opts.weights)
        return order === 'retrievability_desc' ? -r : r
      }
      default: return Date.parse(card.dueAt!)
    }
  }
  return cards.map(card => ({ card, key: score(card) }))
    .sort((a, b) => a.key - b.key || a.card.id - b.card.id).map(item => item.card)
}

function dailyBudget(day: string, opts: QueueOptions) {
  const remaining = new Map<string, { new: number, review: number }>()
  return (card: Card) => {
    if (card.queue === 'learn' || card.queue === 'day_learn') return true
    const kind = card.queue === 'new' ? 'new' : 'review'
    const parts = card.deck.split('::')
    const budgets = parts.map((_, i) => {
      const path = parts.slice(0, i + 1).join('::')
      const existing = remaining.get(path)
      if (existing) return existing
      const limits = opts.limits?.[path] ?? {}
      const override = limits.overrideDate === day ? limits : undefined
      const budget = {
        new: (override?.todayNewOverride ?? limits.newPerDay ?? 15) - (limits.newToday ?? 0),
        review: (override?.todayRevOverride ?? limits.reviewsPerDay ?? 200) - (limits.reviewsToday ?? 0),
      }
      remaining.set(path, budget)
      return budget
    })
    if (budgets.some(b => b[kind] <= 0)) return false
    for (const b of budgets) b[kind]--
    return true
  }
}

/** Monta a fila no instante informado sem alterar cartões ou limites. */
export function buildQueue(cards: readonly Card[], now: Date, opts: QueueOptions = {}): Card[] {
  const day = studyDayISO(now, opts.rolloverHour)
  const time = now.getTime()
  const ahead = time + (opts.learnAheadMin ?? 20) * 60000
  const learn: Card[] = [], future: Card[] = [], reviews: Card[] = [], interday: Card[] = [], fresh: Card[] = []
  for (let card of cards) {
    if (opts.deck && card.deck !== opts.deck && !card.deck.startsWith(opts.deck + '::')) continue
    if (card.queue === 'sched_buried') {
      if (!card.prevQueue || !canUnbury(card, day)) continue
      card = { ...card, queue: card.prevQueue, prevQueue: null, buriedUntilDay: null }
    }
    const due = card.dueAt ? Date.parse(card.dueAt) : Infinity
    if (card.queue === 'new') fresh.push(card)
    if (card.queue === 'learn' && due <= ahead) (due <= time ? learn : future).push(card)
    if ((card.queue === 'review' || card.queue === 'day_learn') && Number.isFinite(due)
        && studyDayISO(new Date(due), opts.rolloverHour) <= day) {
      if (card.queue === 'review') reviews.push(card)
      else interday.push(card)
    }
  }
  const byDue = (a: Card, b: Card) => Date.parse(a.dueAt!) - Date.parse(b.dueAt!) || a.id - b.id
  fresh.sort((a, b) => (a.dueOrder ?? 0) - (b.dueOrder ?? 0) || a.id - b.id)
  const consume = dailyBudget(day, opts)
  const notes = new Set<number>()
  function eligible(card: Card) {
    if (notes.has(card.noteId) && shouldBury(card.queue, opts)) return false
    if (!consume(card)) return false
    notes.add(card.noteId)
    return true
  }
  const learning = learn.sort(byDue).concat(interday.sort(byDue)).filter(eligible)
  const dueReviews = sortReviews(reviews, time, opts).filter(eligible)
  const light = opts.lowEnergy || opts.gentleReturn
  const newCards = light && (learning.length || dueReviews.length) ? [] : fresh.filter(eligible)
  const result = learning.concat(mix(dueReviews, newCards, opts.newMixMode), future.sort(byDue))
  return light ? result.slice(0, batchSize(opts.lowEnergyBatchSize)) : result
}

// Mesmo arredondamento para o inteiro par usado nos empates pelo scheduler Python.
function nearest(value: number) {
  return value % 2 === 0.5 ? Math.floor(value) : Math.round(value)
}

/** Converte uma espera em segundos no rótulo curto dos botões. */
export function formatInterval(seconds: number): string {
  if (seconds < 60) return '<1 min'
  if (seconds < 3600) return nearest(seconds / 60) + ' min'
  if (seconds < 86400) return nearest(seconds / 3600) + ' h'
  const days = seconds / 86400
  if (days < 30) return nearest(days) + ' d'
  if (days < 365) return nearest(days / 30) + ' mes'
  return (days / 365).toFixed(1).replace('.', ',') + ' a'
}

/** Previsões FSRS por nota, com esperas de aprendizado opcionais em segundos. */
export function ratingButtons(state: MemoryState | null, elapsedDays: number,
  opts: StepOptions & { twoButtonMode?: boolean, hideIntervals?: boolean,
    stepsSec?: Partial<Record<Rating, number>> } = {}) {
  const previews = previewRatings(state, elapsedDays, opts)
  const labels = opts.twoButtonMode ? ['', 'Errei', '', 'Lembrei'] : ['', 'Again', 'Hard', 'Good', 'Easy']
  return Object.values(previews).map(({ rating, intervalDays }) => ({
    rating, label: labels[rating],
    interval: opts.hideIntervals ? null : formatInterval(opts.stepsSec?.[rating] ?? intervalDays * 86400),
  }))
}

function canUnbury(card: Card, day: string) {
  return card.queue === 'sched_buried' && (!card.buriedUntilDay || card.buriedUntilDay <= day)
}

/** IDs cujo enterro automático expirou no dia informado. Preserva enterros manuais. */
export function cardsToUnbury(cards: readonly Card[], today: string): number[] {
  return cards.filter(card => canUnbury(card, today)).map(card => card.id)
}

function batchSize(size = 5) {
  return Number.isFinite(size) ? Math.max(1, Math.trunc(size)) : 5
}

/** Três alternativas de retomada. A escolha e a aprovação ficam com a pessoa. */
export function recoveryOptions(lowEnergyBatchSize = 5) {
  return [
    { id: 'resume_light', label: `Retomar leve (${batchSize(lowEnergyBatchSize)})`,
      description: 'Um bloco curto com os cards que ainda estão mais frescos na memória.' },
    { id: 'spread_backlog', label: 'Espalhar os acumulados',
      description: 'Distribui as revisões acumuladas pelos próximos dias. Só muda algo se você aprovar.' },
    { id: 'normal_queue', label: 'Fila normal', description: 'Seguir como de costume, no seu ritmo.' },
  ] as const
}

const dayMs = 86400000

// Busca a primeira hora UTC do dia de estudo, inclusive nas trocas de horário de verão em SP.
function dayStart(day: string, hour: number) {
  const midnight = Date.parse(day + 'T00:00:00Z')
  let lo = hour
  let hi = hour + 6
  while (lo < hi) {
    const mid = Math.floor((lo + hi) / 2)
    if (studyDayISO(new Date(midnight + mid * 3600000), hour) < day) lo = mid + 1
    else hi = mid
  }
  return new Date(midnight + lo * 3600000)
}

/** Parâmetros do preset para uma resposta offline. Passos em segundos, teto em dias. */
export interface AnswerOptions extends Omit<StepOptions, 'studyDayISO'> {
  rolloverHour?: number
  learningStepsSec?: readonly number[]
  relearningStepsSec?: readonly number[]
  leechThreshold?: number
  fuzz?: boolean
}

/** Campos atualizados do cartão e dados da revisão para registrar na sincronização. */
export interface AnswerResult extends MemoryState {
  queue: ActiveQueue
  stepIndex: number
  dueAt: string
  intervalDays: number
  lastReviewAt: string
  reps: number
  lapses: number
  reviewType: 'learn' | 'relearn' | 'review'
  rating: Rating
  /** Tempo real em dias fracionários para o histórico, antes do ajuste de virada. */
  elapsedDays: number
  lastIntervalDays: number
  retrievabilityBefore: number
  leech: boolean
  delaySeconds: number
}

function learningDelay(steps: readonly number[], index: number, rating: Rating) {
  if (!steps.length || rating === 4) return null
  if (rating === 1) return { index: 0, seconds: steps[0] }
  if (rating === 3) return index + 1 < steps.length ? { index: index + 1, seconds: steps[index + 1] } : null
  if (index > 0) return { index, seconds: steps[Math.min(index, steps.length - 1)] }
  const seconds = steps.length > 1 ? (steps[0] + steps[1]) / 2 : Math.min(steps[0] * 1.5, steps[0] + 86400)
  return { index: 0, seconds }
}

function orderedInterval(memory: MemoryState, elapsed: number, rating: Rating, opts: StepOptions) {
  const max = opts.maxInterval ?? DEFAULT_MAX_INTERVAL
  let base = 0
  let final = 0
  for (const grade of [2, 3, 4] as const) {
    const raw = stepMemory(memory, elapsed, grade, { ...opts, fuzzSeed: undefined })
    base = Math.min(max, Math.max(base + 1, raw.intervalDays))
    const fuzzed = applyFuzzAndEasyDays(base, opts)
    final = Math.min(max, Math.max(final + 1, fuzzed))
    if (grade === rating) break
  }
  return final
}

/** Calcula a resposta sem gravar. Errei/Lembrei equivalem a 1/3. A virada local separa dias FSRS. */
export function answerCard(card: Card, answer: Rating | 'Errei' | 'Lembrei', now: Date,
  options: AnswerOptions = {}): AnswerResult {
  const rating = answer === 'Errei' ? 1 : answer === 'Lembrei' ? 3 : answer
  if (![1, 2, 3, 4].includes(rating)) throw new RangeError('Nota inválida')
  const hour = options.rolloverHour ?? 4
  const today = studyDayISO(now, hour)
  const lastDay = card.lastReviewAt ? studyDayISO(new Date(card.lastReviewAt), hour) : today
  const elapsedDays = card.lastReviewAt ? Math.max(0, (now.getTime() - Date.parse(card.lastReviewAt)) / dayMs) : 0
  const fsrsElapsed = today === lastDay ? Math.min(elapsedDays, 0.999999) : Math.max(elapsedDays, 1)
  const memory = card.stability != null && card.difficulty != null
    ? { stability: card.stability, difficulty: card.difficulty } : null
  const reps = card.reps ?? 0
  const seed = (Math.imul(card.id, 2654435761) + Math.imul(reps, 40503) + 1) >>> 0
  const opts = { ...options, studyDayISO: today, fuzzSeed: options.fuzz === false ? undefined : options.fuzzSeed ?? seed }
  const outcome = stepMemory(memory, fsrsElapsed, rating, opts)
  const review = card.queue === 'review'
  const lapse = review && rating === 1
  const lapses = (card.lapses ?? 0) + Number(lapse)
  const relearn = (card.queue === 'learn' || card.queue === 'day_learn') && lapses > 0
  const steps = relearn || lapse ? options.relearningStepsSec ?? [600] : options.learningStepsSec ?? [60, 600]
  const index = card.queue === 'new' ? 0 : card.stepIndex ?? 0
  const delay = review && !lapse ? null : learningDelay(steps, index, rating)
  const lastIntervalDays = card.intervalDays ?? 0
  let intervalDays = outcome.intervalDays
  let queue: ActiveQueue = 'review'
  let due: Date
  if (delay) {
    queue = delay.seconds >= 86400 ? 'day_learn' : 'learn'
    due = new Date(now.getTime() + delay.seconds * 1000)
    if (queue === 'day_learn') due = dayStart(studyDayISO(due, hour), hour)
    intervalDays = review ? lastIntervalDays : 0
  } else {
    if (review && !lapse && memory) intervalDays = orderedInterval(memory, fsrsElapsed, rating, opts)
    due = dayStart(shiftDay(today, intervalDays), hour)
  }
  return {
    queue, stepIndex: delay?.index ?? 0, dueAt: due.toISOString(), intervalDays,
    stability: outcome.stability, difficulty: outcome.difficulty, lastReviewAt: now.toISOString(),
    reps: reps + 1, lapses, reviewType: review ? 'review' : relearn ? 'relearn' : 'learn',
    rating, elapsedDays, lastIntervalDays, retrievabilityBefore: outcome.retrievabilityBefore,
    leech: lapse && leechAction(lapses, options.leechThreshold) !== null,
    delaySeconds: delay?.seconds ?? (due.getTime() - now.getTime()) / 1000,
  }
}

/** Propõe redistribuição por retenção decrescente. Só aplicar após aprovação explícita.
 * Dias sem capacidade ficam livres. Sem capacidade na semana, devolve um plano vazio.
 */
export function planBacklogSmoothing(cards: readonly Card[], now: Date, options: {
  horizonDays?: number
  dailyCap?: number
  rolloverHour?: number
  weights?: readonly number[]
  easyDays?: readonly number[]
} = {}) {
  const hour = options.rolloverHour ?? 4
  const today = studyDayISO(now, hour)
  const overdue = cards.filter(c => c.queue === 'review' && c.dueAt && studyDayISO(new Date(c.dueAt), hour) < today)
  const sorted = sortReviews(overdue, now.getTime(), { weights: options.weights, reviewSortOrder: 'retrievability_desc' })
  const horizon = Math.max(1, Math.trunc(options.horizonDays ?? 7))
  const cap = Math.max(1, Math.trunc(options.dailyCap ?? Math.ceil(sorted.length / horizon)))
  const weights = options.easyDays?.length === 7 ? options.easyDays : Array<number>(7).fill(1)
  const capacity = weights.map(w => Math.floor(cap * Math.min(1, Math.max(0, w))))
  const plan: { cardId: number, dayOffset: number, dueAt: string }[] = []
  if (!capacity.some(n => n > 0)) return plan
  const weekday = (new Date(today).getUTCDay() + 6) % 7
  for (let offset = 0; plan.length < sorted.length; offset++) {
    const slots = capacity[(weekday + offset) % 7]
    if (!(slots > 0)) continue
    const dueAt = dayStart(shiftDay(today, offset), hour).toISOString()
    for (let i = 0; i < slots && plan.length < sorted.length; i++) {
      plan.push({ cardId: sorted[plan.length].id, dayOffset: offset, dueAt })
    }
  }
  return plan
}
