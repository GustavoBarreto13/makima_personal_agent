import { describe, expect, it } from 'vitest'
import { parseEnd, presetLabels, presetOf, ruleFor, withEnd } from './recurrence'

const QUA = '2026-06-10' // quarta-feira

describe('presets de recorrência', () => {
  it('gera a regra ancorada na data', () => {
    expect(ruleFor('daily', QUA)).toBe('FREQ=DAILY')
    expect(ruleFor('weekdays', QUA)).toBe('FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR')
    expect(ruleFor('weekly', QUA)).toBe('FREQ=WEEKLY;BYDAY=WE')
    expect(ruleFor('monthly', QUA)).toBe('FREQ=MONTHLY;BYMONTHDAY=10')
    expect(ruleFor('yearly', QUA)).toBe('FREQ=YEARLY')
  })

  it('reconhece o preset da regra atual (ida e volta)', () => {
    for (const p of ['daily', 'weekdays', 'weekly', 'monthly', 'yearly'] as const) expect(presetOf(ruleFor(p, QUA), QUA)).toBe(p)
    expect(presetOf(null, QUA)).toBe('none')
    expect(presetOf('RRULE:FREQ=DAILY', QUA)).toBe('daily')
  })

  it('regra fora dos presets é "custom" e não vira outra coisa', () => {
    expect(presetOf('FREQ=DAILY;INTERVAL=3', QUA)).toBe('custom')
    expect(presetOf('FREQ=WEEKLY;BYDAY=MO,WE,FR', QUA)).toBe('custom')
    expect(presetOf('FREQ=WEEKLY;BYDAY=MO', QUA)).toBe('custom') // semanal de OUTRO dia que o do vencimento
  })

  it('sem data, só reconhece os presets que não dependem dela', () => {
    expect(presetOf('FREQ=DAILY', null)).toBe('daily')
    expect(presetOf('FREQ=MONTHLY;BYMONTHDAY=5', null)).toBe('custom')
  })

  it('rótulos seguem a data', () => {
    const l = Object.fromEntries(presetLabels(QUA).map((o) => [o.value, o.label]))
    expect(l.weekly).toBe('Toda quarta')
    expect(l.monthly).toBe('Todo dia 10')
    expect(presetLabels(null).find((o) => o.value === 'weekly')!.label).toBe('Toda semana')
  })
})

describe('fim da série (UNTIL / COUNT)', () => {
  it('lê o fim da regra', () => {
    expect(parseEnd('FREQ=DAILY')).toEqual({ kind: 'never' })
    expect(parseEnd('FREQ=DAILY;UNTIL=20261231')).toEqual({ kind: 'until', date: '2026-12-31' })
    expect(parseEnd('RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=5')).toEqual({ kind: 'count', count: 5 })
  })

  it('troca o fim sem deixar UNTIL e COUNT juntos', () => {
    expect(withEnd('FREQ=DAILY;COUNT=3', { kind: 'until', date: '2027-01-10' })).toBe('FREQ=DAILY;UNTIL=20270110')
    expect(withEnd('FREQ=DAILY;UNTIL=20270110', { kind: 'count', count: 4 })).toBe('FREQ=DAILY;COUNT=4')
    expect(withEnd('FREQ=DAILY;UNTIL=20270110', { kind: 'never' })).toBe('FREQ=DAILY')
  })

  it('o fim não muda o preset reconhecido', () => {
    expect(presetOf('FREQ=DAILY;COUNT=3', '2026-12-07')).toBe('daily')
    expect(presetOf('FREQ=MONTHLY;BYMONTHDAY=7;UNTIL=20271207', '2026-12-07')).toBe('monthly')
  })
})
