// O que o Yato mostra primeiro durante a viagem, e o endereço que ele entrega ao mapa.

import { describe, expect, it } from 'vitest'
import type { Itinerary, ItineraryItem, Trip } from '../types'
import { defaultTrip, mapUrl, nextPlace, ongoing, whenText } from './trips'

const trip = (id: string, start_date: string, end_date: string, status: Trip['status'] = 'confirmada'): Trip => ({ id, title: null, city: id, state_uf: 'MG', start_date, end_date, profile: 'economia', status, notes: null })
const place = (title: string, period: ItineraryItem['period'], start_time: string | null = null): ItineraryItem => ({ id: title, title, day_date: null, period, start_time, address: null, transport_mode: null, cost_estimate: null, position: 0 })

describe('viagem da vez', () => {
  const past = trip('antiga', '2026-01-01', '2026-01-03', 'concluida')
  const next = trip('proxima', '2026-08-10', '2026-08-12')
  it('em andamento vem antes da próxima, que vem antes da antiga', () => {
    const now = trip('agora', '2026-07-01', '2026-07-05', 'planejando')
    expect(defaultTrip([past, next, now], '2026-07-03')?.id).toBe('agora')
    expect(defaultTrip([past, next], '2026-07-03')?.id).toBe('proxima')
    expect(defaultTrip([past], '2026-07-03')?.id).toBe('antiga')
    expect(defaultTrip([], '2026-07-03')).toBeNull()
  })
  it('duas ao mesmo tempo aparecem as duas; cancelada não', () => {
    const all = [trip('a', '2026-07-01', '2026-07-09'), trip('b', '2026-07-03', '2026-07-04'), trip('c', '2026-07-01', '2026-07-09', 'cancelada')]
    expect(ongoing(all, '2026-07-03').map((t) => t.id)).toEqual(['b', 'a'])
  })
  it('conta os dias sem cobrar', () => {
    expect(whenText(next, '2026-08-01')).toBe('Faltam 9 dias')
    expect(whenText(next, '2026-08-11')).toBe('Dia 2 de 3')
    expect(whenText(past, '2026-08-11')).toBe('')
  })
})

describe('próxima atividade', () => {
  const it2: Itinerary = {
    unscheduled: [place('Sem dia', null)],
    days: [
      { day_date: '2026-07-01', items: [place('Ontem', 'noite')] },
      { day_date: '2026-07-02', items: [place('Igreja', 'manha', '09:00:00'), place('Feira', 'manha'), place('Museu', 'tarde', '15:00:00'), place('Café', 'tarde', '14:00:00')] },
      { day_date: '2026-07-03', items: [place('Trilha', 'manha')] },
    ],
  }
  it.each([['08:00', 'Feira'], ['09:30', 'Feira'], ['12:00', 'Café'], ['14:30', 'Museu'], ['15:30', 'Trilha']])('às %s é %s', (now, title) => {
    expect(nextPlace(it2, '2026-07-02', now)?.title).toBe(title)
  })
  it('depois do fim não sobra nada', () => { expect(nextPlace(it2, '2026-07-04', '08:00')).toBeNull() })
})

it('o mapa recebe só o endereço', () => {
  expect(mapUrl(' R. Direita, 71 ', 'Mozilla (Linux; Android 17)')).toBe('geo:0,0?q=R.%20Direita%2C%2071')
  expect(mapUrl('R. Direita, 71', 'Mozilla (Windows NT 10.0)')).toBe('https://www.google.com/maps/search/?api=1&query=R.%20Direita%2C%2071')
})
