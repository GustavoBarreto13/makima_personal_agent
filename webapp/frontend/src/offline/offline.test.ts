// @vitest-environment jsdom
// O que protege o uso sem internet (spec 102): nada legível no disco, nada perdido na fila, nada gravado duas vezes.

import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPersistentQueue, type QueuedRequest } from '../design/core/offlineQueue'
import { fakeIndexedDB } from '../pages/kurisu/cards/offline/fakeIdb'
import { derive } from './derive'
import { leaving } from './files'
import { hold } from './hold'
import { applyWrite, findRow, isPending, newTmp, ruleFor } from './rules'
import { diff } from './sync'
import { canonical, Vault, type FileEntry } from './vault'

vi.mock('@aparajita/capacitor-secure-storage', () => ({ SecureStorage: {} }))

function memoryStorage() {
  const m = new Map<string, string>()
  return { get: (k: string) => m.get(k) ?? null, set: (k: string, v: string) => { m.set(k, v) }, remove: (k: string) => { m.delete(k) } }
}

function phone() {
  const keys = new Map<string, string>()
  const idb = fakeIndexedDB()
  const make = () => new Vault({ get: async (n) => keys.get(n) ?? null, set: async (n, v) => { keys.set(n, v) }, remove: async (n) => { keys.delete(n) } }, () => idb)
  /** Tudo que está no disco, em texto: é o que veria quem copiasse os arquivos do app. */
  const disk = () => new Promise<string>((resolve) => {
    const r = idb.open('makima-eu@x', 1)
    r.onsuccess = () => {
      const tx = r.result.transaction(['rows'], 'readonly')
      const all = tx.objectStore('rows').getAll()
      tx.oncomplete = () => resolve(all.result.map((row) => `${row.id} ${new TextDecoder('latin1').decode(new Uint8Array(row.body))}`).join())
    }
  })
  return { keys, make, disk }
}

describe('cofre', () => {
  it('guarda cifrado, com o endereço junto, e abre de novo com a mesma chave', async () => {
    const p = phone()
    const a = p.make()
    await a.open('eu@x')
    await a.save([{ path: '/api/journal/page?date=2026-12-27', agent: 'violet', version: '1', data: { text: 'segredo do diário' } }])
    a.state.set('fila', 'texto da fila')
    await a.settled()
    const raw = await p.disk()
    expect(raw).not.toMatch(/segredo|diário|journal|2026-12-27|fila/)
    await a.close()
    expect(await a.read('/api/journal/page?date=2026-12-27')).toBeNull()

    const b = p.make()
    await b.open('eu@x')
    expect((await b.read('/api/journal/page?date=2026-12-27'))?.data).toEqual({ text: 'segredo do diário' })
    expect(b.state.get('fila')).toBe('texto da fila')
  })

  it('apagar leva a chave: o que sobrasse no disco não abriria mais', async () => {
    const p = phone()
    const a = p.make()
    await a.open('eu@x')
    await a.save([{ path: '/x', agent: 'nami', version: '1', data: 1 }])
    await a.erase('eu@x')
    expect(p.keys.size).toBe(0)
    await a.open('eu@x')
    expect(a.entries()).toEqual([])
  })

  it('escreve o endereço igual ao servidor', () => {
    expect(canonical('/a?q=&b=2&a=caf%C3%A9 x')).toBe('/a?a=caf%C3%A9+x&b=2')
  })
})

describe('o que baixar', () => {
  it('pede só o que mudou, tira o que sumiu e não mexe no agente que falhou', () => {
    const e = (agent: string, version: string) => ({ agent, version })
    const r = diff({ generated_at: '', agents: { nami: { entries: { '/n/1': '1', '/n/2': '2' } }, violet: { error: true } } },
      [['/n/1', e('nami', '1')], ['/n/2', e('nami', '1')], ['/n/3', e('nami', '1')], ['/v/1', e('violet', '1')]])
    expect(r.get.map((g) => g.path)).toEqual(['/n/2'])
    expect(r.drop).toEqual(['/n/3'])
  })

  it('sem espaço, sai primeiro a imagem vista há mais tempo, e nunca o arquivo que espera envio', () => {
    const f = (agent: string, usedAt: number): FileEntry => ({ id: '', agent, version: '', size: 10, usedAt, type: '' })
    expect(leaving([['nova', f('mai', 9)], ['velha', f('mai', 1)], ['envio', f('fila', 0)]], 10)).toEqual(['velha'])
  })
})

describe('guardar uma gravação', () => {
  let queue: ReturnType<typeof createPersistentQueue>
  const sent: QueuedRequest[] = []
  beforeEach(() => { sent.length = 0; queue = createPersistentQueue({ storage: memoryStorage(), send: async (r) => { sent.push(r) } }) })
  let n = 0
  const put = (method: 'POST' | 'PATCH' | 'DELETE', path: string, body?: unknown, shown: Record<string, unknown> | null = null) => hold(queue, { id: `k${++n}`, method, path, body }, shown)

  it('apagar o que foi criado aqui tira a criação e as mudanças dela: nada vai ao servidor', () => {
    const made = put('POST', '/api/maomao/meals', { title: 'Sopa' }) as { meal: { id: number } }
    put('PATCH', `/api/maomao/meals/${made.meal.id}`, { portion_eaten: 'tudo' })
    expect(queue.size()).toBe(2)
    put('DELETE', `/api/maomao/meals/${made.meal.id}`)
    expect(queue.size()).toBe(0)
  })

  it('duas mudanças viram uma, com o valor de antes da primeira; voltar ao que era tira da fila', () => {
    const task = { id: 5, title: 'A', due_date: null }
    put('PATCH', '/api/tasks/5', { title: 'B' }, task)
    put('PATCH', '/api/tasks/5', { title: 'C', due_date: '2026-12-30' }, { ...task, title: 'B' })
    expect(queue.pending()).toHaveLength(1)
    expect(queue.pending()[0]).toMatchObject({ body: { title: 'C', due_date: '2026-12-30' }, base: { title: 'A', due_date: null } })
    put('PATCH', '/api/tasks/5', { title: 'A', due_date: null }, task)
    expect(queue.size()).toBe(0)
  })

  it('Desfazer a segunda mudança do mesmo item deixa a primeira na fila', () => {
    put('PATCH', '/api/games/g1', { liked: true }, { id: 'g1', liked: false, status: 'backlog' })
    const second = put('PATCH', '/api/games/g1', { status: 'playing' }, { id: 'g1', liked: true, status: 'backlog' })
    const log = put('POST', '/api/games/logs', { game_id: 'g1', duration_minutes: 30 }) // o formulário grava os dois juntos
    put('POST', '/api/games/fila/undo', { steps: [second.undo, log.undo] })
    expect(queue.pending()).toHaveLength(1)
    expect(queue.pending()[0]).toMatchObject({ body: { liked: true }, base: { liked: false } })
    expect(queue.pending()[0].body).not.toHaveProperty('status')
  })

  it('Desfazer cancela a gravação que ainda não saiu', () => {
    const r = put('POST', '/api/tasks/bulk', { task_ids: [5], action: 'complete' }) as { undo: unknown }
    put('POST', '/api/tasks/bulk/undo', { undo: r.undo })
    put('POST', '/api/tasks/7/complete', {})
    put('POST', '/api/tasks/7/reopen', {})
    expect(queue.size()).toBe(0)
    // Terminar um livro são duas gravações, desfeitas juntas. Com uma só delas na fila, nenhuma é cancelada.
    const [read, done] = [put('POST', '/api/books/b1/log', { current_page: 300 }), put('POST', '/api/books/b1/finish', {})]
    put('POST', '/api/books/b1/undo', { steps: [{ before: {}, after: {} }, done.undo] })
    expect(queue.size()).toBe(3)
    queue.remove(queue.pending()[2].id)
    put('POST', '/api/books/b1/undo', { steps: [read.undo, done.undo] })
    expect(queue.size()).toBe(0)
  })

  it('o que pode já estar no servidor não é cancelado: o contrário entra depois dele', () => {
    hold(queue, { id: 'x', method: 'POST', path: '/api/tasks/7/complete', body: {}, uncertain: true }, null)
    put('POST', '/api/tasks/7/reopen', {})
    expect(queue.pending().map((q) => q.path)).toEqual(['/api/tasks/7/complete', '/api/tasks/7/reopen'])
  })

  it('escrever de novo no mesmo momento do diário troca o texto, sem criar outro', () => {
    put('POST', '/api/journal/bullets', { page_id: 3, position: 0, content: 'oi', kind: 'bullet' })
    put('POST', '/api/journal/bullets', { page_id: 3, position: 0, content: 'oi, tudo bem', kind: 'bullet' })
    expect(queue.pending()).toHaveLength(1)
    // `null` = ali não havia nada. Se outro aparelho escreveu nessa posição, o servidor põe este no fim.
    expect(queue.pending()[0]).toMatchObject({ body: { content: 'oi, tudo bem' }, base: { content: null } })
  })
})

describe('mostrar por cima da cópia', () => {
  const at = '2026-12-27T12:00:00Z'
  it('a tarefa criada aparece na lista dela, a concluída sai, e outra coisa com o mesmo número fica', () => {
    const list = [{ id: 5, title: 'A', due_date: null }, { id: 5, name: 'Lista cinco' }]
    const done = applyWrite('/api/tasks?project_id=2', list, { method: 'POST', path: '/api/tasks/5/complete', body: {}, createdAt: at })
    expect(done).toEqual([{ id: 5, name: 'Lista cinco' }])
    const made = applyWrite('/api/tasks?project_id=2', list, { method: 'POST', path: '/api/tasks', body: { title: 'N', project_id: 2 }, createdAt: at, tmp: newTmp() }) as unknown[]
    expect(isPending(made[2])).toBe(true)
    expect(applyWrite('/api/tasks?project_id=9', list, { method: 'POST', path: '/api/tasks', body: { title: 'N', project_id: 2 }, createdAt: at, tmp: 1 })).toBe(list)
  })

  it('recorta a semana e o extrato das janelas guardadas', () => {
    const known = ['/api/tasks/calendar?end=2027-04-26&start=2026-10-28', '/api/finances/transactions?end_date=2027-12-28&limit=5000&start_date=2025-01-01']
    const week = derive('/api/tasks/calendar?end=2026-12-28&start=2026-12-22', known)!
    expect(week.make([[{ id: 1, due_date: '2026-12-21' }, { id: 2, due_date: '2026-12-28' }]])).toEqual([{ id: 2, due_date: '2026-12-28' }])
    const month = derive('/api/finances/transactions?end_date=2026-12-31&q=CAFE&start_date=2026-12-01', known)!
    const tx = { data: '2026-12-05', name: 'Café', valor: 5 }
    expect(month.make([{ transactions: [tx, { ...tx, data: '2026-11-05' }, { ...tx, name: 'Luz' }] }])).toMatchObject({ transactions: [tx], total: 5 })
    expect(derive('/api/tasks/calendar?end=2028-01-01&start=2027-12-01', known)).toBeNull()
  })
})

describe('flashcards e busca no cofre', () => {
  it('cifra o que já estava legível, sem perder resposta à espera de envio', async () => {
    const { openCardsDb } = await import('../pages/kurisu/cards/offline/cardsDb')
    const idb = fakeIndexedDB()
    const answer = { client_rev_id: 'r1', card_id: 1, rating: 3, reviewed_at: 'x' }
    await (await openCardsDb(idb)).write([{ store: 'revlog_outbox', put: answer }, { store: 'notes', put: { id: 1, front: 'segredo' } }])
    const v = phone().make()
    await v.open('eu@x')
    const seal = { wrap: v.sealed.wrap, unwrap: (r: object) => v.sealed.unwrap(r as never) }
    expect(await (await openCardsDb(idb, seal)).getAll('revlog_outbox')).toEqual([answer])
    const disk = await (await openCardsDb(idb)).getAll('notes')
    expect(Object.keys(disk[0])).toEqual(['id', 'sealed'])
  })

  it('acha por palavra, sem acento, inclusive dentro da nota; assunto de saúde só acha obra', async () => {
    const { vault } = await import('./vault')
    const { INDEX, searchLocal } = await import('./search')
    const p = phone()
    Object.assign(vault, { keys: { get: async (n: string) => p.keys.get(n) ?? null, set: async (n: string, v: string) => { p.keys.set(n, v) }, remove: async () => {} }, factory: ((idb) => () => idb)(fakeIndexedDB()) })
    await vault.open('eu@x')
    const item = (kind: string, ref_id: string, label: string, personal: boolean) => ({ kind, ref_id, group: kind, agent: kind === 'note' ? 'kurisu' : kind === 'movie' ? 'akane' : 'kaguya', label, context: '', icon: 'note', href: '/', date: '2026-12-01', pinnable: true, personal, text: label })
    await vault.save([
      { path: INDEX, agent: 'local', version: '', data: [item('task', '1', 'Comprar café', true), item('note', 'n1', 'Receitas', true), item('movie', '3', 'Consulta', false), item('task', '4', 'Consulta médica', true)] },
      { path: '/api/kurisu/notes/n1', agent: 'kurisu', version: '1', data: { body_md: 'Moer o CAFÉ na hora' } },
    ])
    expect((await searchLocal('/api/hub/search?q=cafe'))!.results.map((r) => r.id)).toEqual(['task:1', 'note:n1'])
    expect((await searchLocal('/api/hub/search?q=cafe&hide=kurisu'))!.results.map((r) => r.id)).toEqual(['task:1'])
    const health = (await searchLocal('/api/hub/search?q=consulta'))!
    expect([health.private, health.results.map((r) => r.id)]).toEqual([true, ['movie:3']])
    await vault.close()
  })
})

describe('ler, gravar e enviar no app', () => {
  it('sem internet lê a cópia e guarda; com internet cria antes, troca o número provisório e grava uma vez só', async () => {
    vi.resetModules()
    vi.doMock('../native/nativeAuth', () => ({ isNativeApp: () => true }))
    const { api, setOfflineLayer } = await import('../lib/api')
    const { offlineLayer, NeedsInternet, setVaultReady, shownRow } = await import('./layer')
    const { moveQueue, waitingWrites, flushOfflineWrites, setOfflineOwner } = await import('../lib/offlineWrites')
    const { vault } = await import('./vault')
    const p = phone()
    Object.assign(vault, { keys: { get: async (n: string) => p.keys.get(n) ?? null, set: async (n: string, v: string) => { p.keys.set(n, v) }, remove: async () => {} }, factory: ((idb) => () => idb)(fakeIndexedDB()) })
    let online = false
    vi.spyOn(navigator, 'onLine', 'get').mockImplementation(() => online)
    const calls: [string, unknown][] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit = {}) => {
      if (!online) throw new TypeError('sem rede')
      calls.push([`${init.method ?? 'GET'} ${url}`, init.body ? JSON.parse(String(init.body)) : undefined])
      const answer = url === '/api/tasks' ? { status: 'ok', id: 77 } : url.startsWith('/api/idempotency') ? { state: 'unknown' } : { status: 'ok' }
      return new Response(JSON.stringify(answer), { status: 200 })
    }))
    localStorage.setItem('makima-offline-queue:eu@x', JSON.stringify([{ id: 'antiga', method: 'POST', path: '/api/kurisu/notes', body: { title: 'x' }, createdAt: '', attempts: 0 }]))
    setOfflineOwner('eu@x')
    await vault.open('eu@x')
    setOfflineLayer(offlineLayer)
    setVaultReady(true)
    await moveQueue({ storage: vault.state, ready: async () => {}, settled: () => vault.settled(), shown: shownRow })
    // A fila antiga entrou no cofre e saiu do armazenamento comum.
    expect(waitingWrites().map((w) => w.id)).toEqual(['antiga'])
    expect(localStorage.getItem('makima-offline-queue:eu@x')).toBeNull()

    await vault.save([{ path: '/api/tasks?project_id=2', agent: 'kaguya', version: '1', data: [{ id: 5, title: 'A', due_date: null }] }])
    expect(await api.get('/api/tasks?project_id=2')).toHaveLength(1)
    await expect(api.get('/api/tasks?project_id=3')).rejects.toBeInstanceOf(NeedsInternet)
    await expect(api.post('/api/tasks/projects', { name: 'x' })).rejects.toBeInstanceOf(NeedsInternet)
    const { id } = await api.post<{ id: number }>('/api/tasks', { title: 'Nova', project_id: 2 }).catch((e) => { throw e.cause })
    await api.patch(`/api/tasks/${id}`, { priority: 2 }).catch((e) => { throw e.cause })
    await api.patch('/api/tasks/5', { title: 'B' })
    expect((await api.get<{ title: string }[]>('/api/tasks?project_id=2')).map((t) => t.title)).toEqual(['B', 'Nova'])

    online = true
    await flushOfflineWrites()
    expect(waitingWrites()).toEqual([])
    expect(calls.map(([c]) => c)).toEqual(['POST /api/kurisu/notes', 'POST /api/tasks', 'PATCH /api/tasks/77', 'PATCH /api/tasks/5'])
    expect(calls[3][1]).toEqual({ title: 'B', base: { fields: { title: 'A' } } })
    // Uma tela aberta ainda usa o número provisório: vai para o item certo.
    await api.patch(`/api/tasks/${id}`, { priority: 1 })
    expect(calls.at(-1)![0]).toBe('PATCH /api/tasks/77')
    setOfflineLayer(null)
  })
})

describe('valor de antes de uma edição', () => {
  it('não usa o resumo da última sessão, que tem o número do anime e as notas da sessão', () => {
    const path = '/api/animes/a1/notes'
    const home = { last_session: { anime: { id: 'a1', log_id: 'l1', notes: 'da sessão' } }, watching: [{ id: 'a1', notes: 'do anime' }] }
    expect(findRow(ruleFor('PATCH', path)!, path, { notes: 'x' }, home)).toMatchObject({ notes: 'do anime' })
  })
})
