// Rotas da Mai por URL limpa: /mai, /mai/catalogo, /mai/catalogo/<status>, /mai/diario, /mai/watchlist,
// /mai/proximos, /mai/estatisticas e /mai/serie/<id>. A tela aberta vive na URL, então o Voltar do navegador,
// links salvos e o recarregar funcionam (antes ela ficava só na memória).

import type { MaiView, NavState } from '../types'
import { safeDecode } from '../../../design/headless/useShellRoute'

/** Segmento de URL de cada tela (a série aberta usa `serie/<id>`). */
const SEGMENT: Record<Exclude<MaiView, 'detail' | 'search'>, string> = {
  home: '',
  catalog: 'catalogo',
  diary: 'diario',
  watchlist: 'watchlist',
  upcoming: 'proximos',
  stats: 'estatisticas',
}

/** Segmento → tela (inclui nomes sem acento aceitos como apelido). */
const VIEW_BY_SEGMENT: Record<string, Exclude<MaiView, 'detail' | 'search'>> = {
  catalogo: 'catalog',
  diario: 'diary',
  watchlist: 'watchlist',
  proximos: 'upcoming',
  estatisticas: 'stats',
  inicio: 'home',
}

/**
 * Converte o subcaminho (`serie/12`, `catalogo/assistindo`) na navegação da Mai.
 *
 * @example
 *   navFromSub('serie/12')          // { view: 'detail', param: '12' }
 *   navFromSub('catalogo/assistindo') // { view: 'catalog', param: 'assistindo' }
 *   navFromSub('')                  // { view: 'home', param: null }
 */
export function navFromSub(sub: string): NavState {
  const [head = '', rest] = sub.split('/').filter(Boolean)
  const key = head.toLowerCase()
  if (key === 'serie' && rest) return { view: 'detail', param: safeDecode(rest) }
  const view = VIEW_BY_SEGMENT[key]
  if (!view) return { view: 'home', param: null }
  return { view, param: view === 'catalog' && rest ? rest : null }
}

/**
 * Subcaminho de uma tela (o contrário de `navFromSub`).
 *
 * @example
 *   subFromNav('detail', '12')      // 'serie/12'
 *   subFromNav('catalog', 'concluida') // 'catalogo/concluida'
 *   subFromNav('home')              // ''
 */
export function subFromNav(view: string, param?: string | null): string {
  if (view === 'detail') return param ? `serie/${encodeURIComponent(param)}` : ''
  const seg = SEGMENT[view as Exclude<MaiView, 'detail' | 'search'>] ?? ''
  if (view === 'catalog' && param) return `${seg}/${param}`
  return seg
}
