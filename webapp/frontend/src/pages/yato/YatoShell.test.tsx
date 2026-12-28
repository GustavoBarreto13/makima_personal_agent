// @vitest-environment jsdom
// Casca do Yato: rotas novas e antigas, a próxima atividade com o mapa, encolher datas sem perder nada e o Desfazer.

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { addDaysISO, todayISO } from '../../design/core/format'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import type { Itinerary, Trip } from './types'

const calls = vi.hoisted(() => ({ listTrips: vi.fn(), listItinerary: vi.fn(), updateTrip: vi.fn(), undo: vi.fn(), addPlace: vi.fn() }))
vi.mock('./yatoApi', () => ({
  yatoApi: {
    getReadiness: async () => ({ readiness_pct: 40, checklist_done: 1, checklist_total: 5, dossier_pending: 7, budget_defined: false }),
    listChecklist: async () => ({ items: ['A', 'B', 'C', 'D'].map((label, position) => ({ id: label, label, category: null, done: false, origin: 'manual', position })) }),
    getBudget: async () => ({ items: [], total_estimated: 0, total_actual: 0, total_balance: 0, meta: null }), listExpenses: async () => ({ expenses: [] }),
    getDossier: async () => Promise.reject(new Error('sem rede')), stats: async () => Promise.reject(new Error('sem rede')), ...calls,
  },
}))
vi.mock('../nami/namiApi', () => ({ namiApi: {} }))

import { YatoShell } from './YatoShell'

const today = todayISO()
const trip = (id: string, from: number, to: number): Trip => ({ id, title: null, city: id, state_uf: 'MG', start_date: addDaysISO(today, from), end_date: addDaysISO(today, to), profile: 'economia', status: 'confirmada', notes: null })
const EMPTY: Itinerary = { days: [], unscheduled: [] }
const PREVIOUS = { changed: { trip: { end_date: '2027-01-05' } }, mark: 'm1' }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  localStorage.clear()
  for (const f of Object.values(calls)) f.mockReset()
  calls.listTrips.mockResolvedValue({ trips: [trip('Tiradentes', 10, 14)], total: 1 })
  calls.listItinerary.mockResolvedValue(EMPTY)
  calls.undo.mockResolvedValue({})
})
afterEach(cleanup)
const open = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><YatoShell /></MemoryRouter>)

describe('YatoShell', () => {
  it.each([['/yato', 'Início'], ['/yato/viagens', 'Viagens'], ['/yato/mobilidade', 'Mobilidade'], ['/yato/estatisticas', 'Estatísticas']])('%s abre %s', async (entry, title) => {
    open(entry)
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeTruthy()
  })

  it.each([['/yato/roteiro', 'Roteiro'], ['/yato/orcamento', 'Orçamento'], ['/yato/checklist', 'Checklist']])('%s, endereço antigo, abre a aba da viagem da vez', async (entry, tab) => {
    open(entry)
    expect((await screen.findByRole('tab', { name: tab })).getAttribute('aria-selected')).toBe('true')
  })

  it('antes da viagem mostra no máximo três pendências', async () => {
    open('/yato')
    expect(await screen.findAllByRole('checkbox')).toHaveLength(3)
  })

  it('em viagem, o Início traz a próxima atividade; o mapa só existe quando há endereço', async () => {
    calls.listTrips.mockResolvedValue({ trips: [trip('Agora', -1, 2)], total: 1 })
    const place = { id: 'p1', day_date: addDaysISO(today, 1), period: 'manha', start_time: '09:00:00', title: 'Igreja', address: 'R. Direita, 71', transport_mode: null, cost_estimate: null, position: 0 }
    calls.listItinerary.mockResolvedValue({ days: [{ day_date: place.day_date, items: [place] }], unscheduled: [] })
    open('/yato')
    expect((await screen.findByRole('link', { name: 'Abrir mapa' })).getAttribute('href')).toContain('R.%20Direita%2C%2071')
    cleanup()
    calls.listItinerary.mockResolvedValue({ days: [{ day_date: place.day_date, items: [{ ...place, address: null }] }], unscheduled: [] })
    open('/yato')
    await screen.findByText('Igreja')
    expect(screen.queryByRole('link', { name: 'Abrir mapa' })).toBeNull()
  })

  it('encolher as datas pergunta o que fazer com o que sobra, e o Desfazer devolve tudo', async () => {
    const user = userEvent.setup()
    calls.updateTrip.mockResolvedValueOnce({ status: 'orphans_pending', orphan_count: 2, orphan_item_ids: ['x', 'y'], message: '' })
    open('/yato/viagem/Tiradentes')
    await user.click(await screen.findByRole('button', { name: 'Mais ações da viagem' }))
    await user.click(await screen.findByRole('menuitem', { name: 'Mudar datas e dados' }))
    await user.click(await screen.findByRole('button', { name: /Salvar/ }))
    expect(calls.updateTrip).toHaveBeenLastCalledWith('Tiradentes', expect.objectContaining({ orphan_action: undefined }))
    calls.updateTrip.mockResolvedValueOnce({ status: 'ok', trip: trip('Tiradentes', 10, 12), previous: PREVIOUS })
    await user.click(await screen.findByRole('button', { name: 'Guardar sem dia' }))
    await waitFor(() => expect(calls.updateTrip).toHaveBeenLastCalledWith('Tiradentes', expect.objectContaining({ orphan_action: 'unschedule' })))
    await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
    await waitFor(() => expect(calls.undo).toHaveBeenCalledWith('Tiradentes', PREVIOUS))
  })
})
