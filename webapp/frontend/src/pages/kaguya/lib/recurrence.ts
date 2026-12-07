// Presets de recorrência do painel de detalhe: a regra RFC 5545 que o backend entende, a partir de uma escolha simples
// ("todo dia", "dias úteis", "toda quarta"…). Regras fora dos presets (a cada 3 dias, vários dias) aparecem como
// "Personalizada" com o texto do servidor e não são sobrescritas até o usuário escolher outro preset.

import { parseISODate } from '../../../design/core/format'

export type RecurrencePreset = 'none' | 'daily' | 'weekdays' | 'weekly' | 'monthly' | 'yearly' | 'custom'

const BYDAY = ['SU', 'MO', 'TU', 'WE', 'TH', 'FR', 'SA']
const DAY_NAME = ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado']

/** Regra para um preset, ancorada na data de vencimento (a semanal usa o dia dela; a mensal, o dia do mês). */
export function ruleFor(preset: Exclude<RecurrencePreset, 'none' | 'custom'>, due: string): string {
  const d = parseISODate(due)
  switch (preset) {
    case 'daily': return 'FREQ=DAILY'
    case 'weekdays': return 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR'
    case 'weekly': return `FREQ=WEEKLY;BYDAY=${BYDAY[d.getDay()]}`
    case 'monthly': return `FREQ=MONTHLY;BYMONTHDAY=${d.getDate()}`
    case 'yearly': return 'FREQ=YEARLY'
  }
}

/** Como a série termina: nunca, numa data (UNTIL) ou depois de N ocorrências (COUNT). */
export type RecurrenceEnd = { kind: 'never' } | { kind: 'until'; date: string } | { kind: 'count'; count: number }

const END_PART = /;?(UNTIL|COUNT)=[^;]*/gi

/** Lê o fim da regra: `UNTIL=20261231` vira `{kind:'until', date:'2026-12-31'}`. */
export function parseEnd(rrule: string | null | undefined): RecurrenceEnd {
  const rule = (rrule ?? '').replace(/^RRULE:/i, '')
  const count = /(?:^|;)COUNT=(\d+)/i.exec(rule)
  if (count) return { kind: 'count', count: Number(count[1]) }
  const until = /(?:^|;)UNTIL=(\d{4})(\d{2})(\d{2})/i.exec(rule)
  if (until) return { kind: 'until', date: `${until[1]}-${until[2]}-${until[3]}` }
  return { kind: 'never' }
}

/** A mesma regra sem o fim (a base do preset). */
export function stripEnd(rrule: string): string {
  return rrule.replace(/^RRULE:/i, '').replace(END_PART, '')
}

/** Regra com o fim trocado; `never` só remove. COUNT e UNTIL nunca coexistem. */
export function withEnd(rrule: string, end: RecurrenceEnd): string {
  const base = stripEnd(rrule)
  if (end.kind === 'until') return `${base};UNTIL=${end.date.replace(/-/g, '')}`
  if (end.kind === 'count') return `${base};COUNT=${Math.max(1, Math.floor(end.count))}`
  return base
}

/** Qual preset descreve a regra atual (comparando com os gerados para a mesma data). O fim não conta. */
export function presetOf(rrule: string | null | undefined, due: string | null): RecurrencePreset {
  if (!rrule) return 'none'
  const rule = stripEnd(rrule)
  if (due) {
    for (const p of ['daily', 'weekdays', 'weekly', 'monthly', 'yearly'] as const) if (ruleFor(p, due) === rule) return p
  } else {
    if (rule === 'FREQ=DAILY') return 'daily'
    if (rule === 'FREQ=YEARLY') return 'yearly'
    if (rule === 'FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR') return 'weekdays'
  }
  return 'custom'
}

/** Rótulos das opções; "toda quarta" e "todo dia 5" dependem da data. */
export function presetLabels(due: string | null): { value: RecurrencePreset; label: string }[] {
  const d = due ? parseISODate(due) : null
  return [
    { value: 'none', label: 'Não repete' },
    { value: 'daily', label: 'Todo dia' },
    { value: 'weekdays', label: 'Dias úteis' },
    { value: 'weekly', label: d ? `Toda ${DAY_NAME[d.getDay()]}` : 'Toda semana' },
    { value: 'monthly', label: d ? `Todo dia ${d.getDate()}` : 'Todo mês' },
    { value: 'yearly', label: 'Todo ano' },
  ]
}
