// Gravar uma leitura e o "Desfazer" que devolve o livro ao estado de antes.

import { describe, expect, it, vi } from 'vitest'
import { normalizeBook } from './normalize'
import { submitLog } from './submit'
import type { LogDraft } from './log'
import type { ApiBook } from '../types'

const base: ApiBook = {
  id: 'b1', title: 'Duna', author: 'Frank Herbert', total_pages: 400, status: 'quero_ler', cover_url: null, date_started: null,
  date_finished: null, date_abandoned: null, rating: null, genre: null, isbn: null, published_year: null, language: null, notes: null,
  store_url: null, price: null, liked: false, created_at: null, updated_at: null, current_page: 0, last_read: null, shelves: [],
}
// Cada gravação devolve o próprio `undo`; aqui basta reconhecer qual é qual.
const step = (name: string) => ({ before: {}, after: {}, created: [name], last_log: name })
const api = () => ({
  log: vi.fn(async () => ({ status: 'ok' as const, log_id: 'log-1', undo: step('log') })),
  finish: vi.fn(async () => ({ status: 'ok' as const, undo: step('finish') })),
  updateMetadata: vi.fn(async () => ({ status: 'ok' as const, undo: step('rating') })),
  undo: vi.fn(async () => ({ status: 'ok' as const })),
})
const draft = (over: Partial<LogDraft>): LogDraft => ({ bookId: 'b1', title: '', page: 50, date: '2026-10-07', note: '', finished: false, rating: null, ...over })

describe('submitLog', () => {
  it('terminar com página nova: registra, conclui e desfaz as duas gravações juntas', async () => {
    const a = api()
    const book = normalizeBook({ ...base, status: 'lendo', current_page: 100 })
    const r = await submitLog(draft({ page: 400, finished: true, rating: 4.5, note: ' que fim ' }), book, a)
    expect(a.log).toHaveBeenCalledWith('b1', { current_page: 400, session_notes: 'que fim', log_date: '2026-10-07' })
    expect(a.finish).toHaveBeenCalledWith('b1', { date_finished: '2026-10-07', rating: 4.5 })
    await r.undo?.()
    expect(a.undo).toHaveBeenCalledWith('b1', [step('log'), step('finish')])
  })

  it('reler até o fim: o servidor já conclui no registro, então só a nota vai à parte', async () => {
    const a = api()
    const book = normalizeBook({ ...base, status: 'lido', current_page: 400, rating: 3 })
    const r = await submitLog(draft({ page: 400, finished: true, rating: 5 }), book, a)
    expect(a.log).toHaveBeenCalledWith('b1', { current_page: 400, log_date: '2026-10-07', reread: true })
    expect(a.finish).not.toHaveBeenCalled()
    expect(a.updateMetadata).toHaveBeenCalledWith('b1', { rating: 5 })
    await r.undo?.()
    expect(a.undo).toHaveBeenCalledWith('b1', [step('log'), step('rating')])
  })

  it('terminar sem página nova só conclui; gravação na fila (sem internet) não oferece um Desfazer que falharia', async () => {
    const a = { ...api(), finish: vi.fn(async () => ({ status: 'ok' as const })) }
    const book = normalizeBook({ ...base, status: 'lendo', current_page: 400 })
    const r = await submitLog(draft({ page: 400, finished: true }), book, a)
    expect(a.log).not.toHaveBeenCalled()
    expect(r.undo).toBeUndefined()
  })
})
