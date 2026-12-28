// @vitest-environment jsdom
// Recibo e vários pedidos (spec 099): nada é gravado sem o toque em Salvar, e a falha de um não derruba os outros.

import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ManyReview } from './ManyReview'
import { quickApi } from './quickApi'
import { ReceiptReview } from './ReceiptReview'
import type { Item, Preview } from './types'

vi.mock('../media/prepareImage', () => ({ cleanImage: async (f: File) => f }))
const options = { categories: ['Mercado'], accounts: [{ id: '1', name: 'Nubank', type: 'account' as const }] }
const item = (text: string, over: Partial<Item>): Item => ({ text, kind: 'task', agent: 'kaguya', confidence: 'high', fields: { title: text }, people: [], warnings: [], choices: [], options, ...over })

beforeEach(() => { Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} }) })
afterEach(() => { cleanup(); vi.restoreAllMocks() })

it('vários pedidos: cada um com o próprio número; o que falha fica para tentar de novo, e o de saúde só abre', async () => {
  const commit = vi.spyOn(quickApi, 'commit').mockImplementation(async (_id, body) => {
    if (body.fields.title === 'pagar luz') throw new Error('caiu')
    return { queued: false, data: { status: 'ok', summary: '', capture_id: 'x', href: '/kaguya' } }
  })
  const progress = vi.fn()
  const go = vi.fn()
  render(<ManyReview go={go} onProgress={progress} onDone={() => {}} onBack={() => {}} items={[
    item('comprar pão', {}), item('pagar luz', {}), item('ligar', { confidence: 'low' }),
    item('almocei arroz', { kind: 'open', agent: 'maomao', choices: [{ kind: 'open', label: 'Abrir a Maomao', href: '/maomao' }] }),
  ]} />)
  expect(commit).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'Salvar 2' })) // a dúvida começa desmarcada
  await waitFor(() => expect(screen.getByRole('button', { name: 'Salvar 1' })).toBeTruthy())
  expect(new Set(commit.mock.calls.map(([id]) => id)).size).toBe(2)
  expect(progress).toHaveBeenLastCalledWith('pagar luz\nligar\nalmocei arroz')
  // Tentar de novo usa o mesmo número: se a resposta se perdeu, o servidor não grava duas vezes.
  const failed = commit.mock.calls[1][0]
  await userEvent.click(screen.getByRole('button', { name: 'Salvar 1' }))
  await waitFor(() => expect(commit).toHaveBeenCalledTimes(3))
  expect(commit.mock.calls[2][0]).toBe(failed)

  const undo = vi.spyOn(quickApi, 'undo').mockResolvedValue({ found: true })
  await userEvent.click(screen.getByRole('button', { name: 'Desfazer: comprar pão' }))
  expect(undo).toHaveBeenCalledWith(commit.mock.calls[0][0])
  await userEvent.click(screen.getByRole('button', { name: 'Abrir a Maomao' }))
  expect(go).toHaveBeenCalledWith('/maomao')
})

it('recibo: preenche, avisa do gasto parecido e só grava com o toque', async () => {
  vi.spyOn(quickApi, 'receipt').mockResolvedValue({ store: 'Padaria', amount: 18.5, date: null })
  vi.spyOn(quickApi, 'parse').mockResolvedValue({ kind: 'expense', agent: 'nami', confidence: 'high', fields: { name: 'Padaria', valor: 18.5, account_id: '1' }, people: [], warnings: [], choices: [], options } as Preview)
  const similar = vi.spyOn(quickApi, 'similar').mockResolvedValue({ id: '9', name: 'Padaria', valor: 18.5, data: '2026-12-27' })
  const commit = vi.spyOn(quickApi, 'commit').mockResolvedValue({ queued: false, data: { status: 'ok', summary: 'Padaria', capture_id: 'x', href: '/nami' } })
  const done = vi.fn()
  render(<ReceiptReview onDone={done} />)
  await userEvent.upload(screen.getByLabelText('Escolher foto'), new File(['x'], 'r.jpg', { type: 'image/jpeg' }))
  await userEvent.click(await screen.findByRole('button', { name: 'Salvar gasto' }))
  await screen.findByText(/É o mesmo gasto/)
  expect(similar).toHaveBeenCalled()
  expect(commit).not.toHaveBeenCalled()
  await userEvent.click(screen.getByRole('button', { name: 'É outro, salvar' }))
  await waitFor(() => expect(done).toHaveBeenCalled())
  expect(commit).toHaveBeenCalledTimes(1)
})
