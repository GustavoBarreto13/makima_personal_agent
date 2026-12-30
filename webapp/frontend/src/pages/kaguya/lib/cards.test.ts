// Regras da visão Cartões: um teste por regra que, se quebrar, esconde um item ou mostra o dia errado.
import { describe, expect, it } from 'vitest'
import type { CalEvent, Task } from '../types'
import { DEFAULT_CARD_PREFS, buildCards, cardsByDay, readCardPrefs, weekendCount, weeksOf } from './cards'

// Evento de mentira: só preenche o que o teste precisa.
const ev = (over: Partial<CalEvent> = {}): CalEvent => ({ id: 'e', cal: 'nami', day: '2026-12-10', start: null, end: null, allDay: true, color: null, kind: 'event', title: 'x', ...over })
const cards = (events: CalEvent[]) => buildCards(events, [] as Task[], [])

describe('cartões do calendário', () => {
  it('o mês mostra só as semanas de que precisa: 4, 5 ou 6', () => {
    expect(weeksOf('2026-02-15')).toHaveLength(4) // começa no domingo e tem 28 dias
    expect(weeksOf('2026-12-29')).toHaveLength(5)
    expect(weeksOf('2026-08-10')).toHaveLength(6) // começa no sábado e tem 31 dias
    // A primeira semana começa no domingo, mesmo que ele seja do mês anterior.
    expect(weeksOf('2026-12-29')[0][0]).toBe('2026-11-29')
  })

  it('no dia, o que não tem horário vem primeiro, e o resto segue o relógio', () => {
    const day = cardsByDay(cards([
      ev({ title: 'noite', start: '2026-12-10T19:30:00', allDay: false }), ev({ title: 'livre A' }),
      ev({ title: 'manhã', start: '2026-12-10T09:00:00', allDay: false }), ev({ title: 'livre B' }),
    ]))['2026-12-10']
    expect(day.map((c) => c.ev.title)).toEqual(['livre A', 'livre B', 'manhã', 'noite'])
  })

  it('esconder o fim de semana conta tudo o que ficou de fora', () => {
    // 12/12/2026 é sábado, 13 é domingo e 14 é segunda.
    const byDay = cardsByDay(cards([ev({ day: '2026-12-12' }), ev({ day: '2026-12-13' }), ev({ day: '2026-12-13' }), ev({ day: '2026-12-14' })]))
    expect(weekendCount(weeksOf('2026-12-10').flat(), byDay)).toBe(3)
  })

  it('ajuste guardado inválido volta ao inicial, e os válidos continuam', () => {
    expect(readCardPrefs('lixo')).toEqual(DEFAULT_CARD_PREFS)
    expect(readCardPrefs({ fields: ['tag', 'outro'], perDay: 99, color: 'none', showDone: 'sim' })).toEqual({ ...DEFAULT_CARD_PREFS, fields: ['tag'], color: 'none' })
  })
})
