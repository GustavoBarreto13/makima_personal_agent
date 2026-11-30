// Testes das funções de data do Yato (viagens). A regra do projeto (fuso UTC-3): "hoje" e a data de um
// timestamp SEMPRE vêm das partes LOCAIS do navegador, nunca de toISOString().

import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  daysBetween, dayList, fmtBR, fmtBRfull, fmtRange, isoDateOnly, money, parseLocalDate, todayLocalISO,
} from './dateUtils'

afterEach(() => vi.useRealTimers())

describe('todayLocalISO', () => {
  it('usa o dia LOCAL, não o dia em UTC (às 22h de São Paulo já é "amanhã" em UTC)', () => {
    vi.useFakeTimers()
    // 30/11/2026 22:30 no horário local do ambiente de teste (new Date com partes locais).
    vi.setSystemTime(new Date(2026, 10, 30, 22, 30))
    expect(todayLocalISO()).toBe('2026-11-30')
  })

  it('completa mês e dia com zero à esquerda', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date(2026, 0, 5, 9, 0))
    expect(todayLocalISO()).toBe('2026-01-05')
  })
})

describe('formatação', () => {
  it('parseLocalDate devolve meia-noite local (sem escorregar de dia pelo fuso)', () => {
    const d = parseLocalDate('2026-09-12')
    expect([d.getFullYear(), d.getMonth(), d.getDate(), d.getHours()]).toEqual([2026, 8, 12, 0])
  })

  it('fmtBR e fmtBRfull', () => {
    expect(fmtBR('2026-09-05')).toBe('05/09')
    expect(fmtBRfull('2026-09-05')).toBe('05/09/2026')
  })

  it('fmtRange dentro do mesmo mês e cruzando meses', () => {
    expect(fmtRange('2026-09-12', '2026-09-15')).toBe('12–15 set 2026')
    expect(fmtRange('2026-08-28', '2026-09-03')).toBe('28 ago – 3 set 2026')
  })

  it('money usa o formato brasileiro e aceita vazio', () => {
    expect(money(1234)).toBe('R$ ' + (1234).toLocaleString('pt-BR'))
    expect(money(null)).toBe('R$ 0')
    expect(money(undefined)).toBe('R$ 0')
  })
})

describe('intervalos', () => {
  it('daysBetween conta dias e aceita resultado negativo', () => {
    expect(daysBetween('2026-09-12', '2026-09-15')).toBe(3)
    expect(daysBetween('2026-09-15', '2026-09-12')).toBe(-3)
    expect(daysBetween('2026-09-12', '2026-09-12')).toBe(0)
  })

  it('dayList inclui o primeiro e o último dia e atravessa a virada de mês', () => {
    expect(dayList('2026-08-30', '2026-09-02')).toEqual(['2026-08-30', '2026-08-31', '2026-09-01', '2026-09-02'])
    expect(dayList('2026-09-12', '2026-09-12')).toEqual(['2026-09-12'])
  })
})

describe('isoDateOnly', () => {
  it('extrai o dia local de um timestamp com fuso (meio-dia não muda de dia em nenhum fuso)', () => {
    expect(isoDateOnly('2026-08-20T15:00:00+00:00')).toBe('2026-08-20')
  })
})
