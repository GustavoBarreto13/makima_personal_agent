// @vitest-environment jsdom
import { act, renderHook, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { api } from '../../../../lib/api'
import { cardsApi } from '../api/cardsApi'
import { __resetUndo, forgetReviews, offerUndo, undo } from '../undo'
import { useReviewSession } from '../useReviewSession'
import { openCardsDb, readLocalData } from './cardsDb'
import { fakeIndexedDB } from './fakeIdb'
import { offlineCards } from './runtime'
import { buildStudyQueue } from './studyQueue'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  __resetUndo()
})

async function seed(factory: IDBFactory) {
  const db = await openCardsDb(factory)
  await db.write([
    { store: 'decks', put: { id: 1, name: 'Inglês' } },
    { store: 'notetypes', put: { id: 1, kind: 'standard', templates: [{ qfmt: '{{F}}', afmt: '{{V}}' }] } },
    { store: 'notes', put: { id: 1, notetype_id: 1, fields: { F: 'Olá', V: 'Hello' } } },
    { store: 'cards', put: { id: 1, note_id: 1, deck_id: 1, template_ord: 0, queue: 'new', reps: 0 } },
  ])
  return db
}

it('revisa com a fila local, guarda o UUID e desfaz sem chamar o servidor', async () => {
  const factory = fakeIndexedDB()
  vi.stubGlobal('indexedDB', factory)
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  const onlineQueue = vi.spyOn(cardsApi, 'queue').mockRejectedValue(new TypeError('Sem rede'))
  const onlineReview = vi.spyOn(cardsApi, 'review')
  const onlineUndo = vi.spyOn(cardsApi, 'undo')
  const db = await seed(factory)
  const { result } = renderHook(() => useReviewSession('normal', 1))
  await waitFor(() => expect(result.current.item?.card_id).toBe(1))
  act(() => result.current.rate(3, async () => {}, () => {}))
  await waitFor(() => expect(result.current.status).toBe('complete'))
  expect(await db.getAll('revlog_outbox')).toEqual([
    expect.objectContaining({ client_rev_id: expect.stringMatching(/^[\da-f-]{36}$/), card_id: 1, rating: 3 }),
  ])
  await act(async () => { await undo() })
  expect(await db.getAll('revlog_outbox')).toEqual([])
  expect(result.current.item?.card_id).toBe(1)
  expect(onlineQueue).not.toHaveBeenCalled()
  expect(onlineReview).not.toHaveBeenCalled()
  expect(onlineUndo).not.toHaveBeenCalled()
})

it('repete o UUID pelo sync e usa o Desfazer do servidor quando uma tentativa online perdeu a resposta', async () => {
  const factory = fakeIndexedDB()
  vi.stubGlobal('indexedDB', factory)
  let connected = true
  vi.spyOn(navigator, 'onLine', 'get').mockImplementation(() => connected)
  const db = await seed(factory)
  const queue = buildStudyQueue(await readLocalData(db), new Date())
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  const review = vi.spyOn(cardsApi, 'review').mockImplementation(async () => {
    connected = false
    throw new TypeError('A resposta se perdeu')
  })
  const onlineUndo = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  const post = vi.spyOn(api, 'post')
  const { result } = renderHook(() => useReviewSession('normal', 1))
  await waitFor(() => expect(result.current.item?.card_id).toBe(1))
  act(() => result.current.rate(3, async () => {}, () => {}))
  await waitFor(() => expect(result.current.status).toBe('complete'))
  const sent = review.mock.calls[0][0]
  expect(await db.getAll('revlog_outbox')).toEqual([
    expect.objectContaining({ client_rev_id: sent.client_rev_id, attempted: true }),
  ])
  await act(async () => { await undo() })
  expect(onlineUndo).not.toHaveBeenCalled()
  expect(await db.getAll('revlog_outbox')).toHaveLength(1)

  connected = true
  post.mockResolvedValueOnce({
    results: [{ client_rev_id: sent.client_rev_id, status: 'duplicate' }], cards: [],
  }).mockResolvedValue({
    server_time: new Date().toISOString(), next_page: null, presets: [], decks: [], notetypes: [], notes: [], cards: [],
  })
  await act(async () => { await undo() })
  expect(post).toHaveBeenCalledWith('/api/kurisu/cards/sync/push', {
    reviews: [expect.objectContaining({ client_rev_id: sent.client_rev_id })],
  })
  expect(onlineUndo).toHaveBeenCalledWith(1, sent.client_rev_id)
  expect(await db.getAll('revlog_outbox')).toEqual([])
})

it('mantém o Desfazer local quando o servidor invalida uma resposta online do mesmo card', async () => {
  vi.stubGlobal('indexedDB', fakeIndexedDB())
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(false)
  const { db, engine } = await offlineCards()
  const id = crypto.randomUUID()
  await engine.record({ card_id: 1, client_rev_id: id, rating: 3, reviewed_at: new Date().toISOString() })
  offerUndo({ kind: 'review', text: 'Guardada no aparelho.', review: { card_id: 1, client_rev_id: id, offline: true } })
  offerUndo({ kind: 'review', text: 'Registrada.', review: { card_id: 1, client_rev_id: crypto.randomUUID() } })
  expect(forgetReviews(1)).toBe(true)
  await undo()
  expect(await db.getAll('revlog_outbox')).toEqual([])
})
