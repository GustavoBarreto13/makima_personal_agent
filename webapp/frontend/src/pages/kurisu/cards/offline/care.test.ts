// Testes dos casos de borda do envio (resposta perdida, corrida com o desfazer) e da limpeza no logout.
import { describe, expect, it, vi } from 'vitest'
import { openCardsDb } from './cardsDb'
import { createSyncEngine } from './syncEngine'
import { createMediaCache, MEDIA_CACHE } from './mediaCache'
import { clearOfflineCards } from './clearOfflineCards'
import { fakeIndexedDB } from './fakeIdb'

const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const review = (n: number) => ({ client_rev_id: uuid(n), card_id: n, rating: 3, reviewed_at: '2026-12-22T10:00:00-03:00' })
const pulled = { status: 'ok', server_time: 't', next_page: null, config: null, presets: [], decks: [], notetypes: [], notes: [], cards: [] }
const applied = (body: any) => ({
  status: 'ok', cards: [],
  results: body.reviews.map((r: any) => ({ client_rev_id: r.client_rev_id, card_id: r.card_id, status: 'applied', revlog_id: 1, message: null })),
})

describe('desfazer x envio', () => {
  it('resposta perdida depois de gravar: não dá mais para cancelar no aparelho, mas reenvia', async () => {
    let lost = true
    const post = vi.fn(async (path: string, body: any) => {
      if (!path.endsWith('/push')) return pulled
      if (lost) { lost = false; throw new TypeError('caiu depois de gravar') }
      return applied(body)
    })
    const engine = createSyncEngine({ db: await openCardsDb(fakeIndexedDB()), post: post as any })
    await engine.record(review(1))
    await expect(engine.push()).rejects.toThrow()
    expect(await engine.cancel(uuid(1))).toBe(false)
    expect(await engine.pending()).toHaveLength(1)
    expect((await engine.push()).sent).toBe(1)
  })

  it('cancel chamado antes do sync começar a enviar: nada é enviado', async () => {
    const paths: string[] = []
    const post = async (path: string, body: any) => { paths.push(path); return path.endsWith('/push') ? applied(body) : pulled }
    const engine = createSyncEngine({ db: await openCardsDb(fakeIndexedDB()), post: post as any })
    await engine.record(review(1))
    const [cancelled] = await Promise.all([engine.cancel(uuid(1)), engine.sync()])
    expect(cancelled).toBe(true)
    expect(paths.filter(p => p.endsWith('/push'))).toEqual([])
  })

  it('cancel x sync iniciado logo depois: ou cancela e não envia, ou envia e responde false', async () => {
    for (const syncFirst of [true, false]) {
      const sent: string[] = []
      const post = async (path: string, body: any) => {
        if (!path.endsWith('/push')) return pulled
        sent.push(...body.reviews.map((r: any) => r.client_rev_id))
        return applied(body)
      }
      const engine = createSyncEngine({ db: await openCardsDb(fakeIndexedDB()), post: post as any })
      await engine.record(review(1))
      let cancel: Promise<boolean>, sync: Promise<unknown>
      if (syncFirst) { sync = engine.sync(); cancel = engine.cancel(uuid(1)) }
      else { cancel = engine.cancel(uuid(1)); sync = engine.sync() }
      const [cancelled] = await Promise.all([cancel, sync])
      expect(sent.length).toBe(cancelled ? 0 : 1)
    }
  })

  it('resposta dada com o sync em voo é enviada na mesma chamada', async () => {
    const sent: number[] = []
    let engine: ReturnType<typeof createSyncEngine>
    let extra: Promise<unknown> | undefined
    const post = async (path: string, body: any) => {
      if (path.endsWith('/push')) { sent.push(...body.reviews.map((r: any) => r.card_id)); return applied(body) }
      // Durante o download a pessoa responde outro card e a tela pede sync de novo.
      if (!extra) extra = engine.record(review(2)).then(() => { void engine.sync() })
      await extra
      return pulled
    }
    engine = createSyncEngine({ db: await openCardsDb(fakeIndexedDB()), post: post as any })
    await engine.record(review(1))
    const report = await engine.sync()
    expect(sent).toEqual([1, 2])
    expect(report.sent).toBe(2)
  })
})

/** Cache Storage de mentira, com `delete` do depósito inteiro. */
function fakeCaches() {
  const stores = new Map<string, Map<string, Response>>()
  return {
    stores,
    storage: {
      open: async (name: string) => {
        const files = stores.get(name) ?? new Map<string, Response>()
        stores.set(name, files)
        return {
          match: async (k: string) => files.get(k)?.clone(),
          put: async (k: string, r: Response) => void files.set(k, r),
          delete: async (k: string) => files.delete(k),
        }
      },
      delete: async (name: string) => stores.delete(name),
    } as any,
  }
}

describe('apagar do aparelho', () => {
  it('remove() sem baralho apaga o depósito inteiro, até arquivo sem anotação', async () => {
    const db = await openCardsDb(fakeIndexedDB())
    const caches = fakeCaches()
    await (await caches.storage.open(MEDIA_CACHE)).put('/orfao', new Response('x'))
    await db.write([{ store: 'meta', put: { key: 'media:a', name: 'a', size: 1 } }, { store: 'meta', put: { key: 'since', value: 't' } }])
    await createMediaCache({ db, caches: caches.storage }).remove()
    expect(caches.stores.has(MEDIA_CACHE)).toBe(false)
    expect((await db.getAll('meta')).map(r => r.key)).toEqual(['since'])
  })

  it('logout com respostas pendentes avisa e não apaga; confirmado, apaga tudo', async () => {
    const factory = fakeIndexedDB()
    const caches = fakeCaches()
    await caches.storage.open(MEDIA_CACHE)
    const db = await openCardsDb(factory)
    await db.write([{ store: 'cards', put: { id: 1 } }, { store: 'revlog_outbox', put: review(1) },
      { store: 'revlog_outbox', put: { ...review(2), status: 'rejected' } }])
    const options = { factory, caches: caches.storage }
    expect(await clearOfflineCards(options)).toEqual({ cleared: false, pending: 2 })
    expect(await db.getAll('cards')).toHaveLength(1)
    expect(await clearOfflineCards({ ...options, discardPending: true })).toEqual({ cleared: true, pending: 2 })
    expect(caches.stores.size).toBe(0)
    const again = await openCardsDb(factory)
    expect(await again.getAll('cards')).toEqual([])
    expect(await again.getAll('revlog_outbox')).toEqual([])
  })
})
