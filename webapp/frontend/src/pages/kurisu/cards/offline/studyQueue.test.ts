// Testes da fila de estudo montada só com o que está guardado no aparelho (sem internet).
import { describe, expect, it } from 'vitest'
import { buildStudyQueue, type LocalData } from './studyQueue'

const NOW = new Date('2026-12-22T12:00:00-03:00')
const preset = { id: 1, new_per_day: 2, reviews_per_day: 2, learning_steps_sec: [60, 600] }
const card = (id: number, more: object = {}) => ({
  id, note_id: id, deck_id: 1, template_ord: 0, queue: 'new', due_order: id, reps: 0, lapses: 0, ...more,
})
const due = (id: number, more: object = {}) => card(id, {
  queue: 'review', due_at: '2026-12-22T08:00:00-03:00', last_review_at: '2026-12-12T08:00:00-03:00',
  stability: 10, difficulty: 5, interval_days: 10, reps: 3, ...more,
})
function data(cards: any[], more: Partial<LocalData> = {}): LocalData {
  return {
    cards, outbox: [], config: { rollover_hour: 4, low_energy_batch_size: 1 }, presets: [preset],
    decks: [{ id: 1, name: 'Inglês', preset_id: 1 }, { id: 2, name: 'Inglês::Verbos', preset_id: 1, parent_id: 1 }],
    notetypes: [{ id: 9, name: 'Básico', kind: 'standard', css: '.a{}', templates: [{ qfmt: '{{F}}', afmt: '{{V}}' }] }],
    notes: cards.map(c => ({ id: c.note_id, notetype_id: 9, fields: { F: 'f' + c.id }, tags: [] })),
    ...more,
  }
}
const answer = (card_id: number, rating = 3, more: object = {}) =>
  ({ client_rev_id: 'r' + card_id, card_id, rating, reviewed_at: '2026-12-22T11:00:00-03:00', ...more })
const ids = (d: LocalData, opts: object = {}) => buildStudyQueue(d, NOW, opts).items.map(i => i.card_id)

describe('fila offline', () => {
  it('traz vencidos e novos no mesmo formato da fila do servidor, respeitando o limite do dia', () => {
    const q = buildStudyQueue(data([card(1), card(2), card(3), due(4)]), NOW)
    expect(q.items.map(i => i.card_id)).toEqual([4, 1, 2])
    expect(q.counts).toMatchObject({ new: 2, learn: 0, review: 1 })
    expect(q.items[0]).toMatchObject({
      note_id: 4, deck_id: 1, deck_name: 'Inglês', kind: 'review', fields: { F: 'f4' },
      notetype: { id: 9, css: '.a{}', qfmt: '{{F}}', afmt: '{{V}}' }, card: { reps: 3 },
    })
    expect(Object.keys(q.items[0].buttons)).toEqual(['1', '2', '3', '4'])
    expect(q.items[1].buttons['1'].label).toBe('1 min')
  })

  it('card já respondido no aparelho não volta, e a resposta conta no limite', () => {
    const d = data([due(1), due(2), due(3)], { outbox: [answer(1)] })
    expect(ids(d)).toEqual([2])
  })

  it('"Errei" sem rede volta depois do passo de aprendizado', () => {
    const q = buildStudyQueue(data([due(1)], { outbox: [answer(1, 1)] }), NOW)
    expect(q.items.map(i => [i.card_id, i.kind, i.card.queue, i.card.reps])).toEqual([[1, 'learn', 'learn', 4]])
  })

  it('ignora respostas que o servidor recusou ou que o card baixado já contém', () => {
    const d = data([due(1), due(2, { last_review_at: '2026-12-22T11:00:00-03:00' })], {
      outbox: [answer(1, 3, { status: 'rejected' }), answer(2, 1)],
    })
    expect(ids(d)).toContain(1)
    expect(buildStudyQueue(d, NOW).items.find(i => i.card_id === 2)?.kind).not.toBe('learn')
  })

  it('pula suspensos, enterrados de hoje e irmãos de quem foi respondido', () => {
    const d = data([
      card(1, { queue: 'suspended' }), card(2, { queue: 'user_buried', buried_until_day: '2026-12-22', prev_queue: 'new' }),
      card(3, { queue: 'sched_buried', buried_until_day: '2026-12-22', prev_queue: 'new' }),
      due(4, { note_id: 7 }), card(5, { note_id: 7 }),
    ], { outbox: [answer(4)] })
    expect(ids(d)).toEqual([3])
  })

  it('filtra pelo baralho (com filhos) e faz bloco curto no modo leve', () => {
    const d = data([due(1), due(2, { deck_id: 2 })])
    expect(ids(d, { deckId: 2 })).toEqual([2])
    expect(ids(d, { deckId: 1 })).toEqual([1, 2])
    expect(ids(d, { mode: 'low_energy' })).toHaveLength(1)
  })

  it('baralho apagado ou nota ausente não quebram a fila', () => {
    expect(ids(data([due(1, { deck_id: 99 }), due(2)], { notes: [] }))).toEqual([])
  })

  it('oclusão de imagem fica de fora sem internet, para não entregar a resposta', () => {
    const q = buildStudyQueue(data([due(1)], { notetypes: [{ id: 9, kind: 'image_occlusion' }] }), NOW)
    expect([q.items.length, q.skipped_occlusion]).toEqual([0, 1])
  })
})
