// Rotas do Yato por URL limpa: /yato, /viagens, /viagem/<id>, /viagem/<id>/orcamento|checklist|chegar, /mobilidade,
// /mobilidade/<UF>/<cidade> e /estatisticas. Os endereços antigos /roteiro, /orcamento e /checklist continuam valendo:
// sem id, abrem a viagem da vez.

import type { NavState, YatoView } from '../types'
import { safeDecode } from '../../../design/headless/useShellRoute'

const SEGMENT: Record<YatoView, string> = {
  home: '', trips: 'viagens', trip: 'roteiro', budget: 'orcamento', checklist: 'checklist', arrive: 'chegar', mobility: 'mobilidade', stats: 'estatisticas',
}

/** Segmento → tela. */
const VIEW_BY_SEGMENT: Record<string, YatoView> = Object.fromEntries((Object.entries(SEGMENT) as [YatoView, string][]).map(([view, seg]) => [seg || 'inicio', view]))

/** Abas da página da viagem. */
const TABS: YatoView[] = ['trip', 'budget', 'checklist', 'arrive']
export const isTab = (view: YatoView): boolean => TABS.includes(view)

/**
 * Converte o subcaminho na navegação do Yato.
 *
 * @example
 *   navFromSub('viagem/abc')           // { view: 'trip', param: 'abc' }
 *   navFromSub('viagem/abc/orcamento') // { view: 'budget', param: 'abc' }
 *   navFromSub('mobilidade/MG/Ouro%20Preto') // { view: 'mobility', param: 'MG/Ouro Preto' }
 */
export function navFromSub(sub: string): NavState {
  const [head = '', id, third] = sub.split('/').filter(Boolean)
  const key = head.toLowerCase()
  if (key === 'viagem' && id) {
    const tab = VIEW_BY_SEGMENT[(third ?? '').toLowerCase()]
    return { view: tab && isTab(tab) ? tab : 'trip', param: safeDecode(id) }
  }
  const view = VIEW_BY_SEGMENT[key] ?? 'home'
  return { view, param: view === 'mobility' && id && third ? `${safeDecode(id)}/${safeDecode(third)}` : null }
}

/**
 * Subcaminho de uma tela (o contrário de `navFromSub`).
 *
 * @example
 *   subFromNav('trip', 'abc')   // 'viagem/abc'
 *   subFromNav('budget', 'abc') // 'viagem/abc/orcamento'
 *   subFromNav('budget')        // 'orcamento'
 */
export function subFromNav(view: YatoView, param?: string | null): string {
  if (param && isTab(view)) return `viagem/${encodeURIComponent(param)}${view === 'trip' ? '' : `/${SEGMENT[view]}`}`
  if (param && view === 'mobility') return `${SEGMENT.mobility}/${param.split('/').map(encodeURIComponent).join('/')}`
  return SEGMENT[view]
}
