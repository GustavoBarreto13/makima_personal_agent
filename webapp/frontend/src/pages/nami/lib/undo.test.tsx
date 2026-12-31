// @vitest-environment jsdom
// A pilha de Desfazer sozinha: cada tipo de ação volta do jeito certo, e nunca se desfaz algo mais antigo por engano.

import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { __resetToasts, undoLast } from '../../../design/headless/toast'
import { ApiError } from '../../../lib/api'
import { entradasApi } from '../entradasApi'
import { makeApi, resetApi, type TestApi } from '../testApi'
import { useUndo, type UndoAction, type UndoApi } from './undo'

const api = makeApi() as TestApi
beforeEach(() => resetApi(api))
afterEach(() => { cleanup(); __resetToasts(); sessionStorage.clear(); vi.restoreAllMocks() })

const stack = () => renderHook(() => useUndo(api as unknown as UndoApi, vi.fn())).result
const body = { name: 'Mercado', valor: 80 } as never
/** Desfaz a última e deixa passar a trava de toque duplo. */
const back = async () => {
  await act(async () => { undoLast(); await new Promise((r) => setTimeout(r, 0)) })
  const later = Date.now() + 1000
  vi.spyOn(Date, 'now').mockReturnValue(later)
}

describe('cada ação da Nami volta do jeito certo', () => {
  const cases: [UndoAction, string, unknown[]][] = [
    [{ type: 'tx-created', id: 't1' }, 'deleteTransaction', ['t1']],
    [{ type: 'tx-edited', id: 't1', body }, 'updateTransaction', ['t1', body]],
    [{ type: 'tx-deleted', id: 't1', body }, 'createTransaction', [body, expect.any(String)]],
    [{ type: 'transfer-deleted', id: 'p1', body }, 'createTransfer', [body]],
    [{ type: 'installment', id: 'g1' }, 'deleteInstallment', ['g1']],
    [{ type: 'installment-deleted', id: 'g1', body }, 'createInstallment', [body]],
    [{ type: 'subscription-edited', id: 's1', body }, 'updateSubscription', ['s1', body]],
    [{ type: 'subscription-deleted', id: 's1', body }, 'createSubscription', [body]],
    [{ type: 'budget-deleted', body }, 'createBudget', [body]],
    [{ type: 'shopping-item-deleted', listId: 'l1', name: 'Arroz' }, 'addShoppingItems', ['l1', 'Arroz']],
  ]
  it.each(cases)('%o', async (action, method, args) => {
    const r = stack()
    act(() => r.current.offer('x', action))
    await back()
    expect(api[method]).toHaveBeenCalledExactlyOnceWith(...args)
    expect(r.current.last).toBeNull()
  })
})

it('lançar → excluir → desfazer → desfazer: o segundo apaga o lançamento que voltou, não o id antigo', async () => {
  api.createTransaction.mockResolvedValue({ id: 't2' })
  const r = stack()
  act(() => r.current.offer('Lançado', { type: 'tx-created', id: 't1' }))
  act(() => r.current.offer('Excluído', { type: 'tx-deleted', id: 't1', body }))
  await back(); await back()
  expect(api.deleteTransaction).toHaveBeenCalledExactlyOnceWith('t2')
})

it('recusa que dá para resolver fica na linha, o Ctrl+Z segue para a de baixo e dá para deixar para lá', async () => {
  const boleto = vi.spyOn(entradasApi, 'undoBoleto').mockRejectedValue(new ApiError('Reabra na Kaguya antes de desfazer.', 409))
  const r = stack()
  act(() => r.current.offer('Primeira', { type: 'tx-created', id: 't1' }))
  act(() => r.current.offer('Segunda', { type: 'tx-created', id: 't2' }))
  act(() => r.current.offer('Boleto', { type: 'boleto', token: 'b~1' }))
  await back()
  expect(r.current.last).toMatchObject({ message: 'Boleto', stuck: true })
  await back()                                                     // Ctrl+Z não fica batendo na presa
  expect(api.deleteTransaction).toHaveBeenCalledExactlyOnceWith('t2')
  expect(r.current.last?.message).toBe('Boleto')
  // Resolvido o motivo, a linha tenta de novo o mesmo Desfazer; se a pessoa preferir, deixa para lá.
  await act(async () => { r.current.undoLatest(); await new Promise((f) => setTimeout(f, 0)) })
  expect(boleto).toHaveBeenCalledTimes(2)
  act(() => r.current.letGo())
  expect(r.current.last).toMatchObject({ message: 'Primeira' })
})

describe('depois de uma ação sem Desfazer', () => {
  const offerThenNoUndo = () => {
    const r = stack()
    act(() => r.current.offer('Lançado', { type: 'tx-created', id: 't1' }))
    act(() => r.current.noUndo())
    return r
  }

  it('só o Ctrl+Z desliga, mesmo com o aviso na tela; a linha continua e funciona', async () => {
    const r = offerThenNoUndo()
    expect(undoLast()).toBe(false)
    expect(api.deleteTransaction).not.toHaveBeenCalled()
    expect(r.current.last?.message).toBe('Lançado')
    await act(async () => { r.current.undoLatest() })
    expect(api.deleteTransaction).toHaveBeenCalledExactlyOnceWith('t1')
  })

  it('continua desligado depois de recarregar a página', () => {
    offerThenNoUndo()
    cleanup(); __resetToasts()
    const r = stack()
    expect(r.current.last?.message).toBe('Lançado')
    expect(undoLast()).toBe(false)
  })

  it('a próxima ação com Desfazer liga o Ctrl+Z de novo, e ele desfaz essa', async () => {
    const r = offerThenNoUndo()
    act(() => r.current.offer('Outro', { type: 'tx-created', id: 't2' }))
    await back()
    expect(api.deleteTransaction).toHaveBeenCalledExactlyOnceWith('t2')
  })
})
