// Fila de revisão montada só com o que está no aparelho, para estudar sem internet.
// Função pura: não lê banco nem rede; recebe os dados (ver `readLocalData`) e o instante.
// Devolve o mesmo formato da rota /queue do servidor, para a tela de estudo usar sem adaptação.

import type { Item, Mode, Queue } from '../api/cardsApi'
import { answerCard, buildQueue, formatInterval, studyDayISO, type AnswerOptions, type Card } from '../core/scheduler'
import type { Rating } from '../core/fsrs'
import type { CardRow, DeckRow, NoteRow, NoteTypeRow, OutboxRecord, Row } from './cardsDb'

export interface LocalData {
  cards: CardRow[]
  notes: NoteRow[]
  notetypes: NoteTypeRow[]
  decks: DeckRow[]
  presets: Row[]
  outbox: OutboxRecord[]
  config: Record<string, unknown>
}
export interface OfflineQueue extends Queue {
  /** Cards de oclusão de imagem que venceram mas só podem ser estudados com internet. */
  skipped_occlusion: number
}

// Os registros chegam do servidor com nomes de coluna; aqui só damos tipo aos que usamos.
type StoredCard = CardRow & Item['card'] & {
  note_id: number; deck_id: number; template_ord: number; prev_queue?: Card['queue'] | null
  buried_until_day?: string | null; step_index?: number; due_order?: number
}
type Preset = Row & {
  new_per_day?: number; reviews_per_day?: number; learning_steps_sec?: number[]; relearning_steps_sec?: number[]
  desired_retention?: number; fsrs_weights?: number[]; max_interval_days?: number; easy_days?: number[]
  bury_new_siblings?: boolean; bury_review_siblings?: boolean; bury_interday_learning_siblings?: boolean
  leech_threshold?: number; leech_action?: string; review_sort_order?: string; new_mix_mode?: string
  autoplay_audio?: boolean
}
type Deck = DeckRow & {
  name: string; preset_id: number; is_filtered?: boolean; filter_reschedule?: boolean
  today_new_override?: number | null; today_rev_override?: number | null; override_date?: string | null
}

const toCore = (c: StoredCard, path = ''): Card => ({
  id: c.id, noteId: c.note_id, deck: path, queue: c.queue as Card['queue'], prevQueue: c.prev_queue as Card['prevQueue'],
  buriedUntilDay: c.buried_until_day, dueAt: c.due_at, dueOrder: c.due_order, difficulty: c.difficulty,
  stability: c.stability, lastReviewAt: c.last_review_at, intervalDays: c.interval_days, reps: c.reps,
  lapses: c.lapses, stepIndex: c.step_index,
})

const answerOptions = (preset: Preset, rolloverHour: number): AnswerOptions => ({
  rolloverHour, weights: preset.fsrs_weights, desiredRetention: preset.desired_retention,
  maxInterval: preset.max_interval_days, easyDays: preset.easy_days, learningStepsSec: preset.learning_steps_sec,
  relearningStepsSec: preset.relearning_steps_sec, leechThreshold: preset.leech_threshold,
})

const BURY: Record<string, keyof Preset> = {
  new: 'bury_new_siblings', review: 'bury_review_siblings', day_learn: 'bury_interday_learning_siblings',
}

/** Monta a fila offline, já considerando as respostas que ainda estão esperando envio. */
export function buildStudyQueue(data: LocalData, now: Date,
  { mode = 'normal', deckId, limit = 10 }: { mode?: Mode; deckId?: number; limit?: number } = {}): OfflineQueue {
  const rollover = Number(data.config.rollover_hour ?? 4)
  const today = studyDayISO(now, rollover)
  const dayOf = (iso: string) => studyDayISO(new Date(iso), rollover)
  const decks = new Map((data.decks as Deck[]).filter(d => !d.deleted_at).map(d => [d.id, d]))
  const presets = new Map((data.presets as Preset[]).map(p => [p.id, p]))
  const presetOf = (id: number): Preset => presets.get(decks.get(id)?.preset_id ?? -1) ?? { id: 0 }
  /** O baralho e os pais dele, do topo para baixo. */
  const chain = (id: number) => {
    const ids: number[] = []
    for (let d = decks.get(id); d && !ids.includes(d.id); d = decks.get(d.parent_id ?? -1)) ids.unshift(d.id)
    return ids
  }

  // Cópias de trabalho: nada do que foi recebido é alterado.
  const cards = new Map((data.cards as StoredCard[]).filter(c => !c.deleted_at && decks.has(c.deck_id)).map(c => [c.id, { ...c }]))
  for (const card of cards.values()) {
    const expired = card.queue === 'user_buried' ? !card.buried_until_day || card.buried_until_day < today
      : card.queue === 'sched_buried' && (!card.buried_until_day || card.buried_until_day <= today)
    if (expired) Object.assign(card, { queue: card.prev_queue ?? 'new', prev_queue: null, buried_until_day: null })
  }

  // O que já foi estudado hoje, para descontar do limite diário: primeiro o que veio do servidor...
  const studied = new Map<number, 'new' | 'review'>()
  for (const card of cards.values()) {
    if (!card.last_review_at || dayOf(card.last_review_at) !== today) continue
    if (card.reps === 1) studied.set(card.id, 'new')
    else if (card.queue === 'review') studied.set(card.id, 'review')
  }

  // ...depois as respostas que só existem no aparelho, aplicadas na ordem em que foram dadas.
  const done = new Set<number>() // saíram de um baralho filtrado
  const answeredToday: StoredCard[] = []
  const waiting = data.outbox.filter(r => !r.status).sort((a, b) => Date.parse(a.reviewed_at) - Date.parse(b.reviewed_at))
  for (const record of waiting) {
    const card = cards.get(record.card_id)
    // Se o card baixado já é desta resposta (ou mais novo), aplicar de novo contaria em dobro.
    if (!card || (card.last_review_at && Date.parse(card.last_review_at) >= Date.parse(record.reviewed_at))) continue
    if (dayOf(record.reviewed_at) === today) {
      answeredToday.push(card)
      if (card.queue === 'new') studied.set(card.id, 'new')
      else if (card.queue === 'review') studied.set(card.id, 'review')
    }
    const deck = decks.get(card.deck_id)!
    if (deck.is_filtered && deck.filter_reschedule === false) {
      if (record.rating > 1) done.add(card.id) // só treino: as datas não mudam
      continue
    }
    const preset = presetOf(card.deck_id)
    const after = answerCard(toCore(card), record.rating as Rating, new Date(record.reviewed_at), answerOptions(preset, rollover))
    const held = ['suspended', 'user_buried'].includes(card.queue) // decisão manual continua valendo
    Object.assign(card, {
      queue: held ? card.queue : after.leech && preset.leech_action === 'suspend' ? 'suspended' : after.queue,
      step_index: after.stepIndex, due_at: after.dueAt, interval_days: after.intervalDays, stability: after.stability,
      difficulty: after.difficulty, last_review_at: after.lastReviewAt, reps: after.reps, lapses: after.lapses,
    })
    if (deck.is_filtered && after.queue === 'review') done.add(card.id)
  }
  // Irmãos (cards da mesma nota) de quem foi respondido hoje ficam para amanhã.
  for (const answered of answeredToday) {
    for (const card of cards.values()) {
      const flag = BURY[card.queue]
      if (card.id !== answered.id && card.note_id === answered.note_id && flag && (presetOf(card.deck_id)[flag] ?? true)) {
        card.queue = 'suspended'
      }
    }
  }

  const notes = new Map(data.notes.filter(n => !n.deleted_at).map(n => [n.id, n as NoteRow & Pick<Item, 'fields' | 'tags' | 'kurisu_notes'>]))
  const types = new Map(data.notetypes.map(t => [t.id, t as unknown as Item['notetype'] & { templates?: { qfmt?: string; afmt?: string }[] }]))
  const focus = deckId !== undefined && !!decks.get(deckId)?.is_filtered // estudar o filtrado: tudo, sem teto

  // Cada baralho vira um caminho de números ("1::2"), que é como o montador da fila entende pais e filhos.
  const path = (id: number) => chain(id).join('::')
  const counted = new Map<number, { new: number; review: number }>()
  for (const [cardId, kind] of studied) {
    for (const id of chain(cards.get(cardId)!.deck_id)) {
      const total = counted.get(id) ?? { new: 0, review: 0 }
      total[kind]++
      counted.set(id, total)
    }
  }
  const limits = Object.fromEntries([...decks.values()].map(deck => {
    const preset = presetOf(deck.id)
    return [path(deck.id), focus && deck.id === deckId ? { newPerDay: Infinity, reviewsPerDay: Infinity } : {
      newPerDay: preset.new_per_day, reviewsPerDay: preset.reviews_per_day, overrideDate: deck.override_date ?? undefined,
      todayNewOverride: deck.today_new_override, todayRevOverride: deck.today_rev_override,
      newToday: counted.get(deck.id)?.new ?? 0, reviewsToday: counted.get(deck.id)?.review ?? 0,
    }]
  }))

  let skipped = 0
  const candidates: Card[] = []
  for (const card of cards.values()) {
    const note = notes.get(card.note_id)
    const type = note && types.get(note.notetype_id ?? -1)
    if (!note || !type || done.has(card.id) || (deckId !== undefined && !chain(card.deck_id).includes(deckId))) continue
    if (type.kind === 'image_occlusion') {
      // As máscaras só o servidor sabe ler; mostrar sem elas entregaria a resposta.
      if (card.queue !== 'suspended' && (card.queue === 'new' || Date.parse(card.due_at ?? '') <= now.getTime())) skipped++
      continue
    }
    const core = toCore(card, path(card.deck_id))
    if (focus && (core.queue === 'review' || core.queue === 'day_learn')) core.dueAt = now.toISOString()
    candidates.push(core)
  }

  const root = presetOf(deckId ?? Math.min(...[...decks.values()].filter(d => d.parent_id == null).map(d => d.id)))
  const batch = Number(data.config.low_energy_batch_size ?? 5)
  const all = buildQueue(candidates, now, {
    rolloverHour: rollover, learnAheadMin: Number(data.config.learn_ahead_min ?? 20), limits,
    buryNewSiblings: root.bury_new_siblings, buryReviewSiblings: root.bury_review_siblings,
    buryInterdayLearningSiblings: root.bury_interday_learning_siblings, weights: root.fsrs_weights,
    reviewSortOrder: mode === 'normal' ? root.review_sort_order as 'due_asc' | undefined : undefined,
    newMixMode: root.new_mix_mode as 'after' | undefined, randomSeed: Number(today.replaceAll('-', '')),
    lowEnergy: mode === 'low_energy', gentleReturn: mode === 'recovery', lowEnergyBatchSize: batch,
  })

  const two = !!data.config.two_button_mode
  const counts: Record<string, number> = { learn: 0, day_learn: 0, review: 0, new: 0, learn_ahead: 0 }
  const items = all.slice(0, limit).map((entry): Item => {
    const card = cards.get(entry.id)!
    const note = notes.get(card.note_id)!
    const type = types.get(note.notetype_id!)!
    const deck = decks.get(card.deck_id)!
    const preset = presetOf(card.deck_id)
    const kind = card.queue === 'learn' && Date.parse(card.due_at!) > now.getTime() ? 'learn_ahead' : card.queue
    counts[kind]++
    const buttons = (ratings: Rating[]) => Object.fromEntries(ratings.map(rating => {
      const result = answerCard(toCore(card), rating, now, { ...answerOptions(preset, rollover), fuzz: false })
      return [String(rating), { label: formatInterval(result.delaySeconds), interval_days: result.intervalDays }]
    }))
    const buttons_4 = buttons([1, 2, 3, 4])
    const buttons_2 = buttons([1, 3])
    const template = type.templates?.[type.kind === 'cloze' ? 0 : card.template_ord ?? 0]
    return {
      card_id: card.id, note_id: card.note_id, deck_id: card.deck_id, deck_name: deck.name,
      autoplay_audio: preset.autoplay_audio ?? true, kind, template_ord: card.template_ord, notetype_id: type.id,
      notetype: { id: type.id, name: type.name, kind: type.kind, lang: type.lang ?? null, css: type.css ?? '',
        qfmt: template?.qfmt ?? '', afmt: template?.afmt ?? '' },
      fields: note.fields, tags: note.tags, kurisu_notes: note.kurisu_notes ?? null,
      card: {
        queue: card.queue, stability: card.stability, difficulty: card.difficulty, interval_days: card.interval_days,
        reps: card.reps, lapses: card.lapses, flag: card.flag, due_at: card.due_at, last_review_at: card.last_review_at,
      },
      buttons: two ? buttons_2 : buttons_4, buttons_4, buttons_2, occlusion: null,
      reschedule: deck.is_filtered ? deck.filter_reschedule ?? true : true,
    }
  })
  return {
    items, counts, mode, total_available: all.length, skipped_occlusion: skipped,
    two_button_mode: two, show_intervals: data.config.show_intervals_on_buttons !== false,
    sound_fx_enabled: !!data.config.sound_fx_enabled, low_energy_batch_size: batch,
  }
}
