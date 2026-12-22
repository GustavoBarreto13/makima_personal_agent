// Estatísticas dos flashcards: do contrato GET /stats para o StatsPage do Design System. Sem sequências nem recordes.
import { WEEKDAYS_SHORT, addDaysISO, parseISODate } from '../../../../design/core/format'
import type { StatsKpi, StatsPayload } from '../../../../design/core/stats'
import type { CardsStats } from '../api/cardsApi'

export type Horizon = 7 | 30 | 90
/** Uma barra com rótulo próprio, no formato do `Distribution`. */
export interface Row { value: number; label: string; count: number; text?: string }

const percent = (rate: number) => Math.round(rate * 100)

/** O calendário traz os últimos 365 dias, que passam por dois anos: aqui fica só o ano pedido. */
export function calendarPayload(stats: CardsStats, year: number): StatsPayload {
  const daily = stats.calendar.filter(d => d.date.startsWith(year + '-')).map(d => ({ date: d.date, value: d.count }))
  const months = new Map<number, number>()
  for (const { date, value } of daily) months.set(+date.slice(5, 7), (months.get(+date.slice(5, 7)) ?? 0) + value)
  const month = stats.true_retention.month.all.rate
  const kpis: StatsKpi[] = [
    { key: 'answers', label: 'Respostas em ' + year, value: daily.reduce((sum, d) => sum + d.value, 0) },
    ...month === null ? [] : [{ key: 'retention', label: 'Lembrados no mês', value: percent(month), unit: '%' }],
    { key: 'next_7', label: 'Próximos 7 dias', value: stats.future_due.next_7, unit: 'cards' },
    { key: 'mature', label: 'Cards maduros', value: stats.maturity.mature },
  ]
  return { period: { year, label: 'Seu estudo em ' + year }, previous: null, kpis, daily, monthly: Array.from(months, ([m, value]) => ({ month: m, value })),
    monthlyUnit: 'respostas', distribution: [], rankings: {}, records: [], moments: [] }
}

const GROUPS = { young: 'Jovens', mature: 'Maduros', all: 'Todos' } as const
/** Quanto a pessoa lembrou em cada grupo; sem respostas, a barra fica vazia e o texto explica. */
export const retentionRows = (period: CardsStats['true_retention']['month']): Row[] => (['all', 'young', 'mature'] as const).map((key, value) => {
  const { rate, total } = period[key]
  return { value, label: GROUPS[key], count: rate === null ? 0 : percent(rate), text: rate === null ? 'sem respostas' : `${percent(rate)}% de ${total}` }
})

/** Carga futura em poucas barras: por dia, por semana ou em blocos de 30 dias. */
export function dueRows(daily: number[], horizon: Horizon, today: string): Row[] {
  const size = horizon === 7 ? 1 : horizon === 30 ? 7 : 30
  return Array.from({ length: Math.ceil(horizon / size) }, (_, value) => {
    const from = value * size
    const to = Math.min(from + size, horizon)
    const date = addDaysISO(today, from)
    const label = size > 1 ? `Dias ${from + 1} a ${to}` : from === 0 ? 'Hoje' : from === 1 ? 'Amanhã'
      : `${WEEKDAYS_SHORT[parseISODate(date).getDay()]} ${date.slice(8)}/${date.slice(5, 7)}`
    return { value, label, count: daily.slice(from, to).reduce((sum, n) => sum + n, 0) }
  })
}

const STAGES = { new: 'Novos', learning: 'Aprendendo', young: 'Jovens', mature: 'Maduros', suspended: 'Suspensos' } as const
export const maturityRows = (maturity: CardsStats['maturity']): Row[] =>
  (Object.keys(STAGES) as (keyof typeof STAGES)[]).map((key, value) => ({ value, label: STAGES[key], count: maturity[key] }))
export const bucketRows = (buckets: { label: string; count: number }[]): Row[] => buckets.map((b, value) => ({ value, ...b }))
/** Só as horas em que houve estudo. */
export const hourRows = (hours: CardsStats['hours']['by_hour']): Row[] => hours.flatMap(({ hour, total, rate }) =>
  rate === null ? [] : [{ value: hour, label: hour + 'h', count: percent(rate), text: `${percent(rate)}% de ${total}` }])
