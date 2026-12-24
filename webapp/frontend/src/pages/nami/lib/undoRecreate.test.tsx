// @vitest-environment jsdom
// Desfazer que RECRIA algo: nunca grava por cima do que já está no lugar, e nunca cria duas vezes.

import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { __resetToasts, toast, undoLast } from '../../../design/headless/toast'
import { useToastItems } from '../../../design/headless/toast'
import { makeApi, resetApi, type TestApi } from '../testApi'
import { useUndo, type UndoAction, type UndoApi } from './undo'

const api = makeApi() as TestApi
beforeEach(() => resetApi(api))
afterEach(() => { cleanup(); __resetToasts(); sessionStorage.clear(); vi.restoreAllMocks(); document.body.innerHTML = '' })

const reload = vi.fn()
const mount = () => renderHook(() => ({ ...useUndo(api as unknown as UndoApi, reload), toasts: useToastItems() })).result
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)) })
const undo = async (r: ReturnType<typeof mount>) => { await act(async () => { r.current.undoLatest() }); await flush() }
const texts = (r: ReturnType<typeof mount>) => r.current.toasts.map((t) => t.message).join(' | ')

const tx = { name: 'Mercado', valor: 80, tipo: 'Despesa', categoria: 'Lazer', data: '2026-10-03', conta: 'Itaú' }
// Cada caso: a ação, quem recria, e como o servidor lista o item quando ele existe (com um id qualquer).
const cases: { nome: string; action: UndoAction; create: string; list: string; row: (id: string) => object }[] = [
  { nome: 'lançamento', action: { type: 'tx-deleted', id: 'old', body: tx }, create: 'createTransaction', list: 'listTransactions', row: (id) => ({ transactions: [{ ...tx, id }] }) },
  { nome: 'transferência', action: { type: 'transfer-deleted', id: 'old', body: { from_account: 'Itaú', to_account: 'Nu', valor: 50, data: '2026-10-03' } }, create: 'createTransfer', list: 'listTransactions',
    row: (id) => ({ transactions: [{ id: `${id}1`, transfer_id: id, tipo: 'Transferencia', conta: 'Itaú', valor: -50, data: '2026-10-03' }, { id: `${id}2`, transfer_id: id, tipo: 'Transferencia', conta: 'Nu', valor: 50, data: '2026-10-03' }] }) },
  { nome: 'parcelamento', action: { type: 'installment-deleted', id: 'old', body: { name: 'TV', valor_total: 1200, num_parcelas: 10, conta: 'Itaú', data_inicio: '2026-10-03' } }, create: 'createInstallment', list: 'getInstallments',
    row: (id) => ({ installments: [{ id, name: 'TV', total_valor: 1200, num_parcelas: 10, conta: 'Itaú', first_due: '2026-10-03' }] }) },
  { nome: 'recorrente', action: { type: 'subscription-deleted', id: 'old', body: { name: 'Internet', valor: 97 } as never }, create: 'createSubscription', list: 'getSubscriptions', row: (id) => ({ subscriptions: [{ id, name: 'Internet', valor: 120 }] }) },
  { nome: 'item da lista', action: { type: 'shopping-item-deleted', listId: 'l1', name: 'Arroz' }, create: 'addShoppingItems', list: 'getShoppingList', row: (id) => ({ items: [{ id, name: 'arroz' }] }) },
  { nome: 'orçamento', action: { type: 'budget-deleted', body: { month: '2026-10', categoria: 'Lazer', limite: 300 } }, create: 'createBudget', list: 'getBudgets', row: () => ({ envelopes: [{ categoria: 'Lazer', limite: 300 }] }) },
]
const empty = { transactions: [], installments: [], subscriptions: [], items: [], envelopes: [] }

describe.each(cases)('$nome', ({ nome, action, create, list, row }) => {
  it('já existe um mais novo no lugar: não grava e avisa', async () => {
    api[list].mockResolvedValue(empty)
    const r = mount()
    act(() => r.current.offer('x', action)); await flush()
    api[list].mockResolvedValue(nome === 'orçamento' ? { envelopes: [{ categoria: 'Lazer', limite: 500 }] } : row('novo'))
    await undo(r)
    expect(api[create]).not.toHaveBeenCalled()
    expect(texts(r)).toMatch(/Isso já mudou/)
    expect(r.current.last).toBeNull()
  })

  it('a resposta se perdeu mas gravou: o segundo toque não cria de novo', async () => {
    api[list].mockResolvedValue(empty)
    const r = mount()
    act(() => r.current.offer('x', action)); await flush()
    api[create].mockImplementationOnce(async () => { api[list].mockResolvedValue(row('novo')); throw new TypeError('Failed to fetch') })
    await undo(r)
    expect(r.current.last?.message).toBe('x')
    expect(reload).toHaveBeenCalled()
    await undo(r)
    expect(api[create]).toHaveBeenCalledTimes(1)
    expect(texts(r)).toMatch(/Desfeito · x/)
    expect(r.current.last).toBeNull()
  })

  it('a resposta se perdeu e não gravou: o segundo toque cria', async () => {
    api[list].mockResolvedValue(empty)
    const r = mount()
    act(() => r.current.offer('x', action)); await flush()
    api[create].mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await undo(r); await undo(r)
    expect(api[create]).toHaveBeenCalledTimes(2)
    expect(texts(r)).toMatch(/Desfeito · x/)
  })
})

it('um igual que já existia antes da exclusão não atrapalha', async () => {
  const c = cases[1]
  api[c.list].mockResolvedValue(c.row('gemea'))
  const r = mount()
  act(() => r.current.offer('x', c.action)); await flush()
  await undo(r)
  expect(api[c.create]).toHaveBeenCalledTimes(1)
})

it('não conseguiu conferir: não grava nada e o Desfazer continua', async () => {
  const r = mount()
  act(() => r.current.offer('x', cases[1].action)); await flush()
  api.listTransactions.mockRejectedValue(new TypeError('Failed to fetch'))
  await undo(r)
  expect(api.createTransfer).not.toHaveBeenCalled()
  expect(r.current.last?.message).toBe('x')
})

it('lançamento: as duas tentativas usam a mesma chave de idempotência', async () => {
  const r = mount()
  act(() => r.current.offer('x', cases[0].action)); await flush()
  api.createTransaction.mockRejectedValueOnce(new Error('HTTP 502'))
  await undo(r); await undo(r)
  const keys = api.createTransaction.mock.calls.map((c: unknown[]) => c[1])
  expect(keys[0]).toBeTruthy()
  expect(keys[1]).toBe(keys[0])
})

it('Ctrl+Z não age com janela ou formulário aberto; o botão do aviso continua valendo', () => {
  const r = mount()
  act(() => r.current.offer('x', { type: 'tx-created', id: 't1' }))
  for (const html of ['<div role="dialog"></div>', '<div role="alertdialog"></div>', '<form class="nm-pend-panel"></form>', '<form class="nm-setup"></form>']) {
    document.body.innerHTML = html
    expect(undoLast()).toBe(false)
  }
  act(() => __resetToasts())
  expect(undoLast()).toBe(false)     // nem pela reserva, sem aviso na tela
  document.body.innerHTML = ''
  expect(api.deleteTransaction).not.toHaveBeenCalled()
  act(() => { expect(undoLast()).toBe(true) })
})

it('sair da Nami e voltar não duplica o aviso', () => {
  act(() => { toast('de outra tela') })
  const r = mount()
  act(() => r.current.offer('x', { type: 'tx-created', id: 't1' }))
  cleanup()
  const back = mount()
  expect(back.current.toasts.filter((t) => t.message === 'x')).toHaveLength(1)
  expect(texts(back)).toContain('de outra tela')
})

// ── Vários iguais excluídos: cada Desfazer traz o seu ────────────────────────────────────────────────────────────

const ids = (n: number) => Array.from({ length: n }, (_, i) => `v${i + 1}`)
/** Servidor de mentira que guarda estado: o que foi criado passa a aparecer nas listas, com um id novo. */
function server(c: (typeof cases)[number], start: string[]) {
  const rows = new Set(start)
  let n = 0
  api[c.list].mockImplementation(async () => {
    const parts = [...rows].map((id) => c.row(id) as Record<string, unknown[]>)
    const key = Object.keys(c.row('x'))[0]
    return { [key]: parts.flatMap((p) => p[key]) }
  })
  const make = () => { const id = `n${++n}`; rows.add(id); return id }
  // Recorrente e item não dizem o id novo na resposta.
  api[c.create].mockImplementation(async () => { const id = make(); return { status: 'ok', ...(c.nome === 'lançamento' && { id }), ...(c.nome === 'transferência' && { transfer_id: id }), ...(c.nome === 'parcelamento' && { group_id: id }) } })
  return { rows, make }
}
/** Anda o relógio além da trava de toque duplo entre um Desfazer e outro. */
const later = () => { const t = Date.now() + 1000; vi.spyOn(Date, 'now').mockReturnValue(t) }
const without = (a: UndoAction, id: string): UndoAction => ('id' in a ? { ...a, id } : a)
async function removeAll(r: ReturnType<typeof mount>, s: ReturnType<typeof server>, c: (typeof cases)[number], list: string[]) {
  for (const id of list) {
    s.rows.delete(id)
    act(() => r.current.offer(`x ${id}`, without(c.action, id))); await flush()
  }
}

describe.each(cases.filter((c) => c.nome !== 'orçamento'))('iguais excluídos em seguida: $nome', (c) => {
  it.each([2, 3])('%i iguais: desfazer todos traz todos', async (n) => {
    const s = server(c, ids(n)); const r = mount()
    await removeAll(r, s, c, ids(n))
    for (let i = 0; i < n; i++) { later(); await undo(r) }
    expect(s.rows.size).toBe(n)
    expect(texts(r)).not.toMatch(/Isso já mudou/)
    expect(r.current.last).toBeNull()
  })

  it.each([['gravou', true], ['não gravou', false]])('3 iguais, com a resposta perdida no meio (%s): voltam 3, nem mais nem menos', async (_, saved) => {
    const s = server(c, ids(3)); const r = mount()
    await removeAll(r, s, c, ids(3))
    later(); await undo(r)
    api[c.create].mockImplementationOnce(async () => { if (saved) s.make(); throw new TypeError('Failed to fetch') })
    later(); await undo(r)                                   // a do meio: não se sabe se gravou
    expect(r.current.last?.message).toBe('x v2')
    later(); await undo(r)
    later(); await undo(r)
    expect(s.rows.size).toBe(3)
    expect(r.current.last).toBeNull()
  })

  it('a gravação perdida só aparece depois de excluir outro igual: os dois voltam', async () => {
    const s = server(c, ids(2)); const r = mount()
    await removeAll(r, s, c, ['v1'])
    api[c.create].mockRejectedValueOnce(new TypeError('Failed to fetch'))
    later(); await undo(r)
    await removeAll(r, s, c, ['v2'])
    s.make()                                                 // só agora o servidor termina a gravação do v1
    later(); await undo(r); later(); await undo(r)
    expect(s.rows.size).toBe(2)
    expect(r.current.last).toBeNull()
  })

  it('um igual feito em outro lugar ainda é respeitado, mesmo depois de desfazer um', async () => {
    const s = server(c, ids(2)); const r = mount()
    await removeAll(r, s, c, ids(2))
    later(); await undo(r)
    s.make()
    later(); await undo(r)
    expect(api[c.create]).toHaveBeenCalledTimes(1)
    expect(texts(r)).toMatch(/Isso já mudou/)
  })
})

it('lançamento recriado na fila do aparelho (sem id) não faz perder o outro igual', async () => {
  const c = cases[0]; const s = server(c, ids(2)); const r = mount()
  await removeAll(r, s, c, ids(2))
  api.createTransaction.mockResolvedValueOnce({ status: 'queued', id: '' })
  later(); await undo(r)
  s.make()                                                   // a internet voltou e a fila enviou
  later(); await undo(r)
  expect(s.rows.size).toBe(2)
})
