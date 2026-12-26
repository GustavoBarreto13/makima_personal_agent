// Regras puras da busca: agrupar por agente, filtros de período e o que esconder.

import { getAgent } from '../design/core/agents'
import { addDaysISO, fmtDate, todayISO } from '../design/core/format'
import { hidesMoney } from '../quick/actions'
import type { SearchHit } from './searchApi'

export const MIN_CHARS = 2

/** Opções de "Período", em dias para trás. */
export const PERIODS = [{ days: 7, label: 'Últimos 7 dias' }, { days: 30, label: 'Últimos 30 dias' }, { days: 365, label: 'Último ano' }] as const
export const sinceOf = (days: number): string => addDaysISO(todayISO(), -days)

/** Nome do resultado. Com "esconder valores" ligado, o lançamento aparece sem o preço. */
export const labelOf = (h: Pick<SearchHit, 'kind' | 'label'>): string =>
  h.kind === 'transaction' && hidesMoney() ? h.label.replace(/ · R\$ [\d.,-]+$/, '') : h.label

/** "2 de abr.", com o ano quando não é o atual (uma viagem do ano que vem não pode parecer deste). */
const dayOf = (day: string): string => fmtDate(day) + (day.slice(0, 4) === todayISO().slice(0, 4) ? '' : ` ${day.slice(0, 4)}`)

/** Linha de baixo: onde o item mora e, quando a data ajuda a reconhecer, o dia. */
export const contextOf = (h: SearchHit): string =>
  [h.context || h.group, h.date && (h.kind === 'trip' || h.kind === 'transaction') ? dayOf(h.date) : ''].filter(Boolean).join(' · ')

/** Resultados separados por agente, na ordem em que o servidor os mandou. */
export function byAgent(hits: SearchHit[]): { agent: SearchHit['agent']; name: string; hits: SearchHit[] }[] {
  const groups = new Map<SearchHit['agent'], SearchHit[]>()
  for (const h of hits) groups.set(h.agent, [...(groups.get(h.agent) ?? []), h])
  return [...groups].map(([agent, list]) => ({ agent, name: getAgent(agent).name, hits: list }))
}

/** Tipos presentes nos resultados, para virarem filtros. */
export const kindsOf = (hits: SearchHit[]): { kind: string; group: string }[] =>
  [...new Map(hits.map((h) => [h.kind, { kind: h.kind, group: h.group }])).values()]
