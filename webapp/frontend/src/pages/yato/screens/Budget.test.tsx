// @vitest-environment jsdom
// Orçamento da viagem → meta na Nami (spec 092, FR-036): o Desfazer sobrevive a recarregar a página e não vaza para outra viagem.

import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'

vi.mock('../yatoApi', () => ({ yatoApi: { listTrips: vi.fn(), getBudget: vi.fn(), listExpenses: vi.fn(async () => ({ expenses: [] })) } }))
vi.mock('../../nami/namiApi', () => ({ namiApi: {} }))
vi.mock('../../nami/goalsApi', () => ({ goalsApi: { create: vi.fn(), undo: vi.fn() }, newRequestId: () => 'r1' }))

import { goalsApi } from '../../nami/goalsApi'
import type { Trip } from '../types'
import { yatoApi } from '../yatoApi'
import { YatoShell } from '../YatoShell'

const trip = (id: string) => ({ id, title: null, city: 'Salvador', state_uf: 'BA', start_date: '2027-07-01', end_date: '2027-07-08', profile: 'economia', status: 'planejando', notes: null }) as Trip
const budget = (meta: object | null) => ({ items: [], total_estimated: 4000, total_actual: 0, total_balance: 4000, meta }) as never
const META = { id: 'g1', name: 'Férias', valor: 4000, juntado: 500, falta: 3500, pct: 12 }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  vi.mocked(yatoApi.listTrips).mockResolvedValue({ trips: [trip('t1'), trip('t2')], total: 2 })
  vi.mocked(yatoApi.getBudget).mockResolvedValue(budget(null))
})
afterEach(() => { cleanup(); vi.clearAllMocks(); sessionStorage.clear() })

it('recarregar a página não tira o Desfazer, e outra viagem não o recebe', async () => {
  vi.mocked(goalsApi.create).mockResolvedValue({ undo_token: 'u1', message: '', meta: null })
  vi.mocked(goalsApi.undo).mockResolvedValue({ changed: true })
  const user = userEvent.setup()
  const show = (id: string) => render(<MemoryRouter initialEntries={[`/yato/viagem/${id}/orcamento`]}><YatoShell /></MemoryRouter>)
  show('t1')
  const create = await screen.findByRole('button', { name: 'Criar meta na Nami' })
  vi.mocked(yatoApi.getBudget).mockResolvedValue(budget(META))
  await user.click(create)
  await screen.findByRole('button', { name: 'Desfazer' })
  cleanup()
  show('t2')
  await screen.findByText(/Já juntei/)
  expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
  cleanup()
  show('t1')
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await waitFor(() => expect(goalsApi.undo).toHaveBeenCalledExactlyOnceWith('u1'))
  cleanup()
  show('t1')
  await screen.findByText(/Já juntei/)
  expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
})
