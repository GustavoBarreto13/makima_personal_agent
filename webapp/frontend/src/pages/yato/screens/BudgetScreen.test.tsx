// @vitest-environment jsdom
// Orçamento da viagem → meta na Nami (spec 092, FR-036): criar, ver quanto já foi juntado, desfazer e erro de rede.

import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

vi.mock('../yatoApi', () => ({ yatoApi: { getBudget: vi.fn(), listExpenses: vi.fn(async () => ({ expenses: [] })) } }))
vi.mock('../../nami/namiApi', () => ({ namiApi: {} }))
vi.mock('../../nami/goalsApi', () => ({ goalsApi: { create: vi.fn(), undo: vi.fn() }, newRequestId: () => 'r1' }))

import { goalsApi } from '../../nami/goalsApi'
import type { Trip } from '../types'
import { yatoApi } from '../yatoApi'
import { BudgetScreen } from './BudgetScreen'

const trip = { id: 't1', city: 'Salvador', state_uf: 'BA', start_date: '2027-07-01', end_date: '2027-07-08' } as Trip
const budget = (meta: object | null) => ({ items: [], total_estimated: 4000, total_actual: 0, total_balance: 4000, meta }) as never
const META = { id: 'g1', name: 'Férias', valor: 4000, juntado: 500, falta: 3500, pct: 12 }

beforeEach(() => vi.mocked(yatoApi.getBudget).mockResolvedValue(budget(null)))
afterEach(() => { cleanup(); vi.clearAllMocks(); sessionStorage.clear() })

it('cria com um toque, mostra o que já juntei e desfaz ali mesmo', async () => {
  vi.mocked(goalsApi.create).mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue({ undo_token: 'u1', message: '', meta: null })
  vi.mocked(goalsApi.undo).mockResolvedValue({ changed: true })
  const user = userEvent.setup()
  render(<BudgetScreen trip={trip} onLogExpense={() => undefined} reloadKey={0} onChanged={() => undefined} />)
  await user.click(await screen.findByRole('button', { name: 'Criar meta na Nami' }))
  expect((await screen.findByRole('alert')).textContent).toMatch(/Não consegui criar/)
  vi.mocked(yatoApi.getBudget).mockResolvedValue(budget(META))
  await user.click(screen.getByRole('button', { name: 'Criar meta na Nami' }))
  expect(await screen.findByText(/Já juntei/)).toBeTruthy()
  expect(vi.mocked(goalsApi.create).mock.calls.map((c) => c[0])).toEqual([{ trip_id: 't1', request_id: 'r1' }, { trip_id: 't1', request_id: 'r1' }])
  vi.mocked(yatoApi.getBudget).mockResolvedValue(budget(null))
  await user.click(screen.getByRole('button', { name: 'Desfazer' }))
  await waitFor(() => expect(goalsApi.undo).toHaveBeenCalledExactlyOnceWith('u1'))
  expect(await screen.findByRole('button', { name: 'Criar meta na Nami' })).toBeTruthy()
})

it('recarregar a página não tira o Desfazer, e outra viagem não o recebe', async () => {
  vi.mocked(goalsApi.create).mockResolvedValue({ undo_token: 'u1', message: '', meta: null })
  vi.mocked(goalsApi.undo).mockResolvedValue({ changed: true })
  const user = userEvent.setup()
  const show = (t: Trip) => render(<BudgetScreen trip={t} onLogExpense={() => undefined} reloadKey={0} onChanged={() => undefined} />)
  show(trip)
  const create = await screen.findByRole('button', { name: 'Criar meta na Nami' })
  vi.mocked(yatoApi.getBudget).mockResolvedValue(budget(META))
  await user.click(create)
  await screen.findByRole('button', { name: 'Desfazer' })
  cleanup()
  show({ ...trip, id: 't2' })
  await screen.findByText(/Já juntei/)
  expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
  cleanup()
  show(trip)
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await waitFor(() => expect(goalsApi.undo).toHaveBeenCalledExactlyOnceWith('u1'))
  cleanup()
  show(trip)
  await screen.findByText(/Já juntei/)
  expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
})
