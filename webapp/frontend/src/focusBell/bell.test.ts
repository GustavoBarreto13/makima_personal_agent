import { describe, expect, it } from 'vitest'
import type { FocusSession } from '../pages/kaguya/types'
import { endsOf } from './bell'

// A hora do sinal vem do que o servidor guardou. Errar aqui faz o aviso não tocar, ou tocar fora de hora.
describe('quando o sinal toca', () => {
  const start = Date.parse('2026-12-30T10:00:00-03:00')
  const min = (n: number) => start + n * 60_000
  const session = (over: Partial<FocusSession> = {}) => ({ started_at: new Date(start).toISOString(), ended_at: null, duration_planned_min: 25, break_planned_min: 5, ...over }) as FocusSession

  it('toca no fim do foco e no fim da pausa, e só no que ainda não passou', () => {
    expect(endsOf(session(), min(1))).toEqual([{ end: 'foco', at: min(25) }, { end: 'pausa', at: min(30) }])
    expect(endsOf(session(), min(26))).toEqual([{ end: 'pausa', at: min(30) }])
    expect(endsOf(session({ break_planned_min: 0 }), min(1))).toEqual([{ end: 'foco', at: min(25) }])
  })
  it('pausado, encerrado ou cronômetro não toca', () => {
    expect(endsOf(session({ paused_at: new Date(min(3)).toISOString() }), min(4))).toEqual([])
    expect(endsOf(session({ ended_at: new Date(min(3)).toISOString() }), min(4))).toEqual([])
    expect(endsOf(session({ count_up: true }), min(4))).toEqual([])
  })
})
