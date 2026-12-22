// Testes do modo sem internet dos cards: banco local, sincronização e mídia.
import { describe, expect, it, vi } from 'vitest'
import { openCardsDb } from './cardsDb'
import { createSyncEngine, type PullResponse, type PushResponse } from './syncEngine'
import { createMediaCache } from './mediaCache'
import { fakeIndexedDB } from './fakeIdb'

const open = () => openCardsDb(fakeIndexedDB())
const uuid = (n: number) => `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`
const review = (n: number) => ({ client_rev_id: uuid(n), card_id: n, rating: 3, reviewed_at: new Date(1_700_000_000_000 + n * 1000).toISOString(), duration_ms: 10 })
const page = (more: Partial<PullResponse> = {}): PullResponse => ({
  status: 'ok', server_time: '2026-12-22T10:00:00-03:00', next_page: null, config: null,
  presets: [], decks: [], notetypes: [], notes: [], cards: [], ...more,
})

/** Servidor de mentira: guarda o que recebeu e responde o que o teste mandar. */
function server(status: (id: string) => string = () => 'applied', pages: PullResponse[] = []) {
  const calls: { path: string; body: any }[] = []
  const post = vi.fn(async (path: string, body: any) => {
    calls.push({ path, body })
    if (path.endsWith('/push')) {
      return { status: 'ok', cards: [], results: body.reviews.map((r: any) => ({ client_rev_id: r.client_rev_id, card_id: r.card_id, status: status(r.client_rev_id), revlog_id: null, message: 'motivo' })) } as PushResponse
    }
    return pages.shift() ?? page()
  })
  return { calls, post: post as any }
}

describe('cardsDb', () => {
  it('grava e lê, e uma gravação com erro não deixa nada pela metade', async () => {
    const db = await open()
    await db.write([{ store: 'cards', put: { id: 1 } }])
    await expect(db.write([{ store: 'cards', put: { id: 2 } }, { store: 'cards', put: {} }])).rejects.toThrow()
    expect(await db.getAll('cards')).toEqual([{ id: 1 }])
  })
})

describe('envio das respostas', () => {
  it('manda em lotes de 500, em ordem, só com os campos do contrato', async () => {
    const db = await open()
    const api = server()
    const engine = createSyncEngine({ db, post: api.post })
    for (let n = 1201; n >= 1; n--) await engine.record(review(n))
    const report = await engine.push()
    expect(api.calls.map(c => c.body.reviews.length)).toEqual([500, 500, 201])
    expect(api.calls[0].body.reviews[0]).toEqual(review(1))
    expect(report.sent).toBe(1201)
    expect(await engine.pending()).toEqual([])
    // 1201 gravações seguidas passam dos 5s padrão quando a máquina está ocupada
  }, 30_000)

  it('só tira do aparelho o que o servidor confirmou', async () => {
    const db = await open()
    const statuses = ['applied', 'logged', 'duplicate', 'retry', 'rejected', 'conflict', 'novidade']
    const engine = createSyncEngine({ db, post: server(id => statuses[Number(id.slice(-12)) - 1]).post })
    for (let n = 1; n <= 7; n++) await engine.record(review(n))
    await engine.push()
    // retry e status desconhecido continuam na fila; recusadas ficam visíveis, com o motivo
    expect((await engine.pending()).map(r => r.card_id)).toEqual([4, 7])
    expect((await engine.problems()).map(r => [r.card_id, r.status, r.message])).toEqual([[5, 'rejected', 'motivo'], [6, 'conflict', 'motivo']])
  })

  it('não reenvia recusadas, e descartar pode ser desfeito', async () => {
    const db = await open()
    const api = server(() => 'rejected')
    const engine = createSyncEngine({ db, post: api.post })
    await engine.record(review(1))
    await engine.push()
    await engine.push()
    expect(api.calls).toHaveLength(1)
    const removed = await engine.discard([uuid(1)])
    expect(await engine.problems()).toEqual([])
    await engine.restore(removed)
    expect((await engine.problems())[0].card_id).toBe(1)
  })

  it('falha de rede mantém tudo na fila', async () => {
    const db = await open()
    const engine = createSyncEngine({ db, post: (async () => { throw new TypeError('offline') }) as any })
    await engine.record(review(1))
    await expect(engine.sync()).rejects.toThrow('offline')
    expect(await engine.pending()).toHaveLength(1)
  })

  it('recusa na hora uma resposta que o servidor recusaria (um item ruim travaria o lote)', async () => {
    const engine = createSyncEngine({ db: await open(), post: server().post })
    await expect(engine.record({ ...review(1), rating: 5 })).rejects.toThrow()
    await expect(engine.record({ ...review(1), reviewed_at: '2026-12-22T10:00:00' })).rejects.toThrow()
    await expect(engine.record({ ...review(1), client_rev_id: 'abc' })).rejects.toThrow()
  })

  it('desfazer uma resposta ainda não enviada tira da fila', async () => {
    const engine = createSyncEngine({ db: await open(), post: server().post })
    await engine.record(review(1))
    expect(await engine.cancel(uuid(1))).toBe(true)
    expect(await engine.cancel(uuid(1))).toBe(false)
  })
})

describe('download', () => {
  it('segue as páginas, apaga o que veio com deleted_at e só então guarda o marcador', async () => {
    const db = await open()
    const next = { since: null, until: 'u', note_id: 1, card_id: 1 }
    const api = server(undefined, [
      page({ next_page: next, config: { rollover_hour: 4 }, decks: [{ id: 1 }, { id: 2 }], notes: [{ id: 1 }], cards: [{ id: 1 }] }),
      page({ cards: [{ id: 2 }] }),
      page({ decks: [{ id: 2 }], cards: [{ id: 1, deleted_at: '2026-12-22T00:00:00Z' }] }),
    ])
    const engine = createSyncEngine({ db, post: api.post })
    await engine.pull()
    expect(api.calls[1].body.page).toEqual(next)
    expect((await db.getAll('decks')).map(d => d.id)).toEqual([1, 2])
    await engine.pull()
    expect(api.calls[2].body.since).toBe('2026-12-22T10:00:00-03:00')
    expect((await db.getAll('cards')).map(c => c.id)).toEqual([2])
    expect((await db.getAll('decks')).map(d => d.id)).toEqual([2]) // listas completas substituem
    expect((await db.getAll('notes')).map(n => n.id)).toEqual([1]) // delta não apaga o resto
  })

  it('interrompido no meio, não avança o marcador', async () => {
    const db = await open()
    let first = true
    const post = async () => {
      if (!first) throw new TypeError('caiu')
      first = false
      return page({ next_page: { since: null, until: 'u', note_id: 1, card_id: 1 } })
    }
    await expect(createSyncEngine({ db, post: post as any }).pull()).rejects.toThrow('caiu')
    expect(await db.get('meta', 'since')).toBeUndefined()
  })

  it('duas chamadas ao mesmo tempo viram um envio só, e os ouvintes são avisados', async () => {
    const api = server()
    const engine = createSyncEngine({ db: await open(), post: api.post })
    const heard = vi.fn()
    engine.subscribe(heard)
    await engine.record(review(1))
    await Promise.all([engine.sync(), engine.sync()])
    expect(api.calls.map(c => c.path.split('/').pop())).toEqual(['push', 'pull'])
    expect(heard).toHaveBeenCalled()
  })

  it('sincroniza quando a fila geral é enviada ou a internet volta', async () => {
    vi.stubGlobal('window', new EventTarget()) // o teste roda sem navegador
    const api = server()
    const engine = createSyncEngine({ db: await open(), post: api.post })
    const stop = engine.start()
    await engine.sync()
    api.calls.length = 0
    window.dispatchEvent(new Event('makima:offline-synced'))
    await vi.waitFor(() => expect(api.calls.length).toBe(1))
    stop()
    vi.unstubAllGlobals()
  })
})

/** Cache Storage de mentira (o jsdom não tem). */
function fakeCaches() {
  const files = new Map<string, Response>()
  const cache = {
    match: async (k: string) => files.get(k)?.clone(),
    put: async (k: string, r: Response) => void files.set(k, r),
    delete: async (k: string) => files.delete(k),
  }
  return { files, storage: { open: async () => cache, delete: async () => { files.clear(); return true } } as any }
}

async function collection() {
  const db = await open()
  await db.write([
    { store: 'decks', put: { id: 1, parent_id: null } },
    { store: 'decks', put: { id: 2, parent_id: 1 } },
    { store: 'decks', put: { id: 3, parent_id: null } },
    { store: 'notetypes', put: { id: 9, css: "@font-face{src:url('_fontes.woff2')}", templates: [{ qfmt: '<img src="_logo.png">{{Frente}}', afmt: '[sound:_ok.mp3]' }] } },
    { store: 'notes', put: { id: 10, notetype_id: 9, media: ['a.mp3'] } },
    { store: 'notes', put: { id: 11, notetype_id: 9, media: ['b.png'] } },
    { store: 'cards', put: { id: 100, note_id: 10, deck_id: 2 } },
    { store: 'cards', put: { id: 101, note_id: 11, deck_id: 3 } },
  ])
  return db
}

describe('mídia', () => {
  const fetchMedia = async (name: string) => new Blob([name])

  it('baixa o baralho com os filhos, mostra progresso e espaço', async () => {
    const media = createMediaCache({ db: await collection(), fetchMedia, caches: fakeCaches().storage })
    const steps: number[] = []
    const done = await media.downloadDeck(1, p => steps.push(p.done))
    expect(done).toMatchObject({ total: 4, done: 4, failed: [] })
    expect(steps).toEqual([1, 2, 3, 4])
    expect((await media.usage()).files).toBe(4)
    expect((await media.usage()).bytes).toBe('a.mp3_fontes.woff2_logo.png_ok.mp3'.length)
    expect(await media.offlineDecks()).toEqual([1])
    expect(await media.get('a.mp3')).toBeDefined()
  })

  it('apagar um baralho preserva o que outro baralho guardado também usa', async () => {
    const media = createMediaCache({ db: await collection(), fetchMedia, caches: fakeCaches().storage })
    await media.downloadDeck(1)
    await media.downloadDeck(3)
    await media.remove(1)
    expect(await media.get('a.mp3')).toBeUndefined()
    expect(await media.get('_logo.png')).toBeDefined()
    expect(await media.offlineDecks()).toEqual([3])
    await media.remove()
    expect(await media.usage()).toEqual({ files: 0, bytes: 0 })
  })

  it('prefetch olha só os próximos 30 cards e conta o que falhou', async () => {
    const db = await collection()
    for (let n = 0; n < 31; n++) {
      await db.write([{ store: 'notes', put: { id: 200 + n, media: [`n${n}.png`] } }, { store: 'cards', put: { id: 300 + n, note_id: 200 + n, deck_id: 1 } }])
    }
    const media = createMediaCache({
      db, caches: fakeCaches().storage,
      fetchMedia: async name => { if (name === 'n0.png') throw new Error('404'); return new Blob(['x']) },
    })
    const done = await media.prefetch(Array.from({ length: 31 }, (_, n) => 300 + n))
    expect(done).toMatchObject({ total: 30, done: 30, failed: ['n0.png'] })
    expect(await media.get('n30.png')).toBeUndefined()
  })
})
