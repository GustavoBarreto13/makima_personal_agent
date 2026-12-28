// Testes da escrita offline (src/lib/offlineWrites.ts): rede e navegador simulados (ambiente node).

import { beforeEach, describe, expect, it, vi } from 'vitest'

/** Navegador mínimo: o módulo só usa `window` (eventos) e `navigator.onLine`. */
function navegador(onLine: boolean) {
  vi.stubGlobal('window', new EventTarget())
  vi.stubGlobal('navigator', { onLine })
}

/** Importa o módulo "do zero" (fila vazia, sem estado de um teste para o outro). */
async function carregar() {
  vi.resetModules()
  navegador(true)
  const m = await import('./offlineWrites')
  const { webStorage } = await import('../design/headless/web')
  const ler = (k: string) => JSON.parse(webStorage.get(k) ?? 'null')
  return { ...m, ler }
}

function resposta(status: number, corpo: unknown = {}): Response {
  return new Response(JSON.stringify(corpo), { status, headers: { 'Content-Type': 'application/json' } })
}

describe('writeOrQueue', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('com rede: envia na hora, com Idempotency-Key, e devolve a resposta', async () => {
    const m = await carregar()
    const fetchMock = vi.fn().mockResolvedValue(resposta(201, { id: 7 }))
    vi.stubGlobal('fetch', fetchMock)
    const r = await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })
    expect(r).toEqual({ queued: false, data: { id: 7 } })
    const headers = new Headers(fetchMock.mock.calls[0][1].headers)
    expect(headers.get('Idempotency-Key')).toBeTruthy()
  })

  it('sem rede (fetch rejeita): guarda na fila com o MESMO id da tentativa', async () => {
    const m = await carregar()
    const fetchMock = vi.fn().mockRejectedValue(new TypeError('Failed to fetch'))
    vi.stubGlobal('fetch', fetchMock)
    const r = await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })
    expect(r).toEqual({ queued: true })
    const idTentativa = new Headers(fetchMock.mock.calls[0][1].headers).get('Idempotency-Key')
    const guardado = m.ler('makima-offline-queue') ?? []
    expect(guardado).toHaveLength(1)
    expect(guardado[0].id).toBe(idTentativa)
  })

  it('aparelho offline: nem tenta enviar', async () => {
    const m = await carregar()
    vi.stubGlobal('navigator', { onLine: false })
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    expect(await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })).toEqual({ queued: true })
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('erro do servidor (400) é lançado e NÃO vai para a fila', async () => {
    const m = await carregar()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(resposta(400, { detail: 'inválido' })))
    await expect(m.writeOrQueue('POST', '/api/tasks', {})).rejects.toThrow('inválido')
    expect(m.ler('makima-offline-queue')).toBeNull()
  })

  it('flush: envia em ordem, reaproveita o id e avisa as telas', async () => {
    const m = await carregar()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('x')))
    await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })
    await m.writeOrQueue('POST', '/api/tasks', { title: 'B' })
    const ids = m.ler('makima-offline-queue').map((i: { id: string }) => i.id)

    const enviados: string[] = []
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      if (url.startsWith('/api/idempotency/')) return resposta(200, { state: 'unknown' })
      enviados.push(new Headers(init.headers).get('Idempotency-Key')!)
      return resposta(201)
    }))
    const sincronizou = vi.fn()
    m.onOfflineSynced(sincronizou)
    await m.flushOfflineWrites()

    expect(enviados).toEqual(ids)
    expect(sincronizou).toHaveBeenCalledOnce()
    expect(m.ler('makima-offline-queue')).toEqual([])
  })

  it('resposta perdida (504): confere sozinho pela chave, sem enviar de novo', async () => {
    const m = await carregar()
    vi.useFakeTimers()
    try {
      const fetchMock = vi.fn().mockResolvedValueOnce(resposta(504)).mockResolvedValue(resposta(200, { state: 'done', response: { id: 7 } }))
      vi.stubGlobal('fetch', fetchMock)
      expect(await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })).toEqual({ queued: true })
      await vi.advanceTimersByTimeAsync(3_000)
      // Pergunta ao servidor pela chave e, como ele já gravou, não envia de novo.
      const id = new Headers(fetchMock.mock.calls[0][1].headers).get('Idempotency-Key')
      expect(fetchMock.mock.calls.map((c) => c[0])).toEqual(['/api/tasks', `/api/idempotency/${id}`])
      expect(m.ler('makima-offline-queue')).toEqual([])
    } finally { vi.useRealTimers() }
  })

  it('flush: sessão expirada (401) mantém o item para depois', async () => {
    const m = await carregar()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('x')))
    await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(resposta(401, { detail: 'x' })))
    await m.flushOfflineWrites()
    expect(m.ler('makima-offline-queue')).toHaveLength(1)
  })

  it('flush: recusa definitiva (422) vai para a lista de não enviados', async () => {
    const m = await carregar()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('x')))
    await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(resposta(422, { detail: 'x' })))
    await m.flushOfflineWrites()
    expect(m.ler('makima-offline-queue')).toEqual([])
    expect(m.ler('makima-offline-queue:failed')).toHaveLength(1)
  })

  it('clearOfflineWrites apaga fila e recusados', async () => {
    const m = await carregar()
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('x')))
    await m.writeOrQueue('POST', '/api/tasks', { title: 'A' })
    m.clearOfflineWrites()
    expect(m.ler('makima-offline-queue')).toEqual([])
  })
})

describe('fila por conta (spec 093, história 14)', () => {
  const comConta = async (email: string) => {
    const { webStorage } = await import('../design/headless/web')
    webStorage.set('makima-last-user', JSON.stringify({ email, name: '' }))
  }

  it('reiniciar, cancelar um e reconectar duas vezes: só o outro é enviado, uma vez', async () => {
    let m = await carregar()
    vi.stubGlobal('navigator', { onLine: false })
    await m.writeOrQueue('POST', '/api/tasks', { title: 'fica' }, 'k-fica')
    await m.writeOrQueue('POST', '/api/tasks', { title: 'cancelada' }, 'k-cancelada')
    const { webStorage } = await import('../design/headless/web')
    const disco = webStorage.get('makima-offline-queue')!
    m = await carregar()
    ;(await import('../design/headless/web')).webStorage.set('makima-offline-queue', disco)
    expect(await m.cancelOfflineWrite('k-cancelada')).toBe(true)
    const enviados: unknown[] = []
    vi.stubGlobal('fetch', vi.fn(async (_u: string, init: RequestInit) => { enviados.push(new Headers(init.headers).get('Idempotency-Key')); return resposta(201) }))
    await Promise.all([m.flushOfflineWrites(), m.flushOfflineWrites()])
    await m.flushOfflineWrites()
    expect(enviados).toEqual(['k-fica'])
  })

  it('o que uma conta escreveu não vai para outra, e volta quando ela entra de novo', async () => {
    const m = await carregar()
    await comConta('a@x')
    m.setOfflineOwner('a@x')
    vi.stubGlobal('navigator', { onLine: false })
    await m.writeOrQueue('POST', '/api/tasks', { title: 'de A' })
    vi.stubGlobal('navigator', { onLine: true })
    const fetchMock = vi.fn().mockImplementation(async () => resposta(201))
    vi.stubGlobal('fetch', fetchMock)
    m.setOfflineOwner('b@x')
    await m.flushOfflineWrites()
    expect(fetchMock).not.toHaveBeenCalled()
    m.setOfflineOwner('a@x')
    await m.flushOfflineWrites()
    expect(fetchMock).toHaveBeenCalledOnce()
  })

  it('nota que mudou nos dois lados fica guardada para a pessoa comparar', async () => {
    const m = await carregar()
    m.setOfflineOwner('a@x')
    vi.stubGlobal('navigator', { onLine: false })
    await m.writeOrQueue('PATCH', '/api/kurisu/notes/n1', { body_md: 'meu' })
    vi.stubGlobal('navigator', { onLine: true })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(resposta(200, { status: 'conflict', note: { id: 'n1', title: 'Aulas' }, copy: { id: 'c1' } })))
    await m.flushOfflineWrites()
    expect(m.ler('makima-offline-queue:a@x:conflicts')).toEqual([{ note: 'n1', copy: 'c1', title: 'Aulas' }])
  })
})
