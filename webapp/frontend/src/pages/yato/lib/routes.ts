// Rotas do Yato por URL limpa: /yato, /yato/viagens, /yato/viagem/<id>, /yato/roteiro (viagem ativa),
// /yato/mobilidade, /yato/orcamento e /yato/checklist. A tela aberta vive na URL, então o Voltar do
// navegador, links salvos e o recarregar funcionam (antes ela ficava só na memória).

import type { NavState, YatoView } from '../types'
import { safeDecode } from '../../../design/headless/useShellRoute'

/** Segmento de URL de cada tela (a viagem aberta por id usa `viagem/<id>`). */
const SEGMENT: Record<YatoView, string> = {
  home: '',
  trips: 'viagens',
  trip: 'roteiro',
  mobility: 'mobilidade',
  budget: 'orcamento',
  checklist: 'checklist',
}

/** Segmento → tela (o `viagem/<id>` é tratado à parte). */
const VIEW_BY_SEGMENT: Record<string, YatoView> = {
  viagens: 'trips',
  roteiro: 'trip',
  mobilidade: 'mobility',
  orcamento: 'budget',
  checklist: 'checklist',
  inicio: 'home',
}

/**
 * Converte o subcaminho na navegação do Yato.
 *
 * @example
 *   navFromSub('viagem/abc')  // { view: 'trip', param: 'abc' }
 *   navFromSub('roteiro')     // { view: 'trip', param: null }
 *   navFromSub('')            // { view: 'home', param: null }
 */
export function navFromSub(sub: string): NavState {
  const [head = '', rest] = sub.split('/').filter(Boolean)
  const key = head.toLowerCase()
  if (key === 'viagem' && rest) return { view: 'trip', param: safeDecode(rest) }
  return { view: VIEW_BY_SEGMENT[key] ?? 'home', param: null }
}

/**
 * Subcaminho de uma tela (o contrário de `navFromSub`).
 *
 * @example
 *   subFromNav('trip', 'abc') // 'viagem/abc'
 *   subFromNav('trip')        // 'roteiro'
 *   subFromNav('budget')      // 'orcamento'
 */
export function subFromNav(view: string, param?: string | null): string {
  if (view === 'trip' && param) return `viagem/${encodeURIComponent(param)}`
  return SEGMENT[view as YatoView] ?? ''
}
