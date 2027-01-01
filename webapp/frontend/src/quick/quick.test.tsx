// @vitest-environment jsdom
// Registro rápido: só o que faria a pessoa perder dado ou gravar errado. O servidor é falso (responde ao `fetch`).

import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ConfirmHost, ToastHost } from '../design'
import { __resetToasts } from '../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../design/test-utils'
import { cancelQueued, undoCapture } from './actions'
import { CaptureForm } from './CaptureForm'
import { runDirect } from './direct'
import { draftOf, fieldsOf, missingOf, offlinePreview } from './model'
import type { Preview } from './types'

const EXPENSE: Preview = {
  kind: 'expense', agent: 'nami', confidence: 'high', people: [], warnings: [], choices: [],
  fields: { name: 'Almoço', valor: 32, tipo: 'Despesa', categoria: 'Comer Fora' },
  options: { categories: ['Comer Fora', 'Inbox'], accounts: [] },
}
interface Call { path: string; key: string | null; body: any }
let calls: Call[]
let commit: () => Response | Promise<Response>
let undo: (body: any) => Response
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
const to = (end: string) => calls.filter((c) => c.path.endsWith(end))

beforeEach(() => {
  mockMatchMedia(false)
  mockLayoutApis()
  calls = []
  commit = () => json({ status: 'ok', summary: 'Gasto salvo', capture_id: 'c1', href: '/nami' })
  undo = () => json({ status: 'ok', found: true })
  vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit = {}) => {
    const path = new URL(url, 'http://x').pathname
    const body = init.body ? JSON.parse(String(init.body)) : null
    calls.push({ path, key: new Headers(init.headers).get('Idempotency-Key'), body })
    if (path.endsWith('/parse')) return json(EXPENSE)
    if (path.endsWith('/commit')) return commit()
    if (path.endsWith('/undo')) return undo(body)
    if (path === '/api/movies') return json({ status: 'merged', id: 'm-antigo' })
    if (path.endsWith('/log')) return json({ status: 'ok', log_id: 'l1', undo: { passo: 1 } })
    return json({ status: 'ok' })
  }))
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); vi.unstubAllGlobals() })

const show = () => render(<MemoryRouter><CaptureForm inline name="t" onLeave={() => {}} /><ToastHost /><ConfirmHost /></MemoryRouter>)
/** Escreve e espera a prévia ficar pronta para salvar. */
async function write(text: string) {
  fireEvent.change(screen.getByLabelText('O que você quer registrar?'), { target: { value: text } })
  await screen.findByRole('button', { name: /^Valor: R\$\s32,00$/ })
  const save = screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar' })
  await waitFor(() => expect(save.disabled).toBe(false))
  return save
}

it('trocar a dúvida de gasto para tarefa devolve o texto inteiro ("3 maçãs" não perde o 3)', () => {
  const p: Preview = { ...EXPENSE, fields: { name: 'maçãs', valor: 3, data: '2026-12-25' } }
  expect(fieldsOf(draftOf(p, '3 maçãs', { kind: 'task' }))).toEqual({ title: '3 maçãs', due_date: null })
})

it('sem internet, "/diario" continua sendo diário: o texto privado nunca vira tarefa ou nota', () => {
  const p = offlinePreview('/diario Hoje foi difícil')
  expect([p.kind, p.choices.map((c) => c.do)]).toEqual(['action', ['diary']])
})

it('gasto sem conta pergunta qual é antes de enviar (o servidor recusaria)', () => {
  expect(missingOf(draftOf(EXPENSE, '32 almoço', {}), 2)?.field).toBe('source')
  expect(missingOf(draftOf(EXPENSE, '32 almoço', { source: 'card:k1' }), 2)).toBeNull()
})

it('escrever não grava nada, e tocar duas vezes em Salvar grava uma vez só', async () => {
  show()
  const save = await write('32 almoço')
  expect(to('/commit')).toHaveLength(0)
  fireEvent.click(save)
  fireEvent.click(save)
  await screen.findByText('Gasto salvo')
  expect(to('/commit')).toHaveLength(1)
})

it('falha sem certeza (500) mantém o texto e repete com o mesmo id; se algo mudou, desfaz a tentativa anterior antes', async () => {
  commit = () => json({ detail: 'caiu' }, 500)
  show()
  fireEvent.click(await write('32 almoço'))
  await screen.findByRole('alert')
  expect(screen.getByLabelText<HTMLTextAreaElement>('O que você quer registrar?').value).toBe('32 almoço')

  fireEvent.click(screen.getByRole('button', { name: 'Salvar' }))
  await waitFor(() => expect(to('/commit')).toHaveLength(2))
  const first = to('/commit')[0].key
  expect(to('/commit')[1].key).toBe(first)
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar' }).disabled).toBe(false))

  commit = () => json({ status: 'ok', summary: 'Gasto salvo', capture_id: 'c1', href: '/nami' })
  fireEvent.click(screen.getByRole('button', { name: 'Categoria: Comer Fora' }))
  fireEvent.click(screen.getByRole('button', { name: 'Sem categoria' }))
  fireEvent.click(screen.getByRole('button', { name: 'Salvar' }))
  await screen.findByText('Gasto salvo')
  expect(to('/undo').map((c) => c.path)).toEqual([`/api/hub/capture/${first}/undo`])
  expect(to('/commit')[2].key).not.toBe(first)
})

it('cancelar um registro que espera internet tira da fila e avisa o servidor (a resposta podia ter se perdido)', async () => {
  commit = () => { throw new TypeError('Sem rede') }
  show()
  fireEvent.click(await write('32 almoço'))
  await screen.findByText(/Salvo no aparelho/)
  const { key, body } = to('/commit')[0]
  expect(localStorage.getItem('makima-offline-queue')).toContain(key)
  await cancelQueued(key!, body)
  expect(localStorage.getItem('makima-offline-queue')).not.toContain(key)
  await waitFor(() => expect(to(`${key}/undo`)).toHaveLength(1))
})

it('desfazer um item que mudou depois mostra a mudança e só força com o ok da pessoa', async () => {
  const item = { id: 'c1', kind: 'expense', agent: 'nami', label: 'Almoço', amount: 'R$ 40', day: null, status: 'saved', created_at: '', href: '', editable: true, fields: {} }
  undo = (body) => (body.force ? json({ status: 'ok', found: true }) : json({ detail: { message: 'mudou', changed: ['valor'], current: item, saved: item } }, 409))
  show()
  void undoCapture('c1')
  const dialog = await screen.findByRole('alertdialog')
  expect(dialog.textContent).toContain('R$ 40')
  expect(to('/undo').map((c) => c.body.force)).toEqual([false])
  fireEvent.click(screen.getByRole('button', { name: 'Desfazer mesmo assim' }))
  await screen.findByText('Registro desfeito')
  expect(to('/undo').map((c) => c.body.force)).toEqual([false, true])
})

it('ação direta: desfazer a leitura devolve o livro inteiro, e filme que já era seu não oferece Desfazer (apagaria o antigo)', async () => {
  render(<ToastHost />)
  await runDirect({ kind: 'do', do: 'reading', label: '', args: { id: 'b1', current_page: 80 } }, 'k1')
  fireEvent.click(await screen.findByRole('button', { name: /Desfazer/ }))
  await waitFor(() => expect(to('/api/books/b1/undo')[0].body).toEqual({ steps: [{ passo: 1 }] }))

  __resetToasts()
  await runDirect({ kind: 'do', do: 'add-movie', label: '', args: { tmdb_id: 7 } }, 'k2')
  await screen.findByText('Esse filme já estava na Akane')
  expect(screen.queryByRole('button', { name: /Desfazer/ })).toBeNull()
})
