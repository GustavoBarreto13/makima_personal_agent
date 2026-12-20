// Rotas reais da Mai: /mai, /mai/catalogo[/<status>], /mai/diario, /mai/watchlist, /mai/proximos, /mai/estatisticas, /mai/serie/<id>.

import { describe, expect, it } from 'vitest'
import { navFromSub, subFromNav } from './routes'

describe('navFromSub', () => {
  it.each([
    ['', { view: 'home', param: null }],
    ['catalogo', { view: 'catalog', param: null }],
    ['catalogo/assistindo', { view: 'catalog', param: 'assistindo' }],
    ['diario', { view: 'diary', param: null }],
    ['watchlist', { view: 'watchlist', param: null }],
    ['proximos', { view: 'upcoming', param: null }],
    ['estatisticas', { view: 'stats', param: null }],
    ['serie/abc-1', { view: 'detail', param: 'abc-1' }],
    ['desconhecida', { view: 'home', param: null }],
    ['serie', { view: 'home', param: null }],
  ])('%j → %j', (sub, nav) => {
    expect(navFromSub(sub)).toEqual(nav)
  })
})

describe('navFromSub — ids codificados', () => {
  it('decodifica %3F e %23', () => {
    expect(navFromSub('serie/a%3Fb')).toEqual({ view: 'detail', param: 'a?b' })
    expect(navFromSub('serie/a%23b').param).toBe('a#b')
  })
  it('"100%" malformado não lança e volta como veio', () => {
    expect(navFromSub('serie/100%')).toEqual({ view: 'detail', param: '100%' })
    expect(navFromSub('serie/100%25').param).toBe('100%')
  })
})

describe('subFromNav', () => {
  it.each([
    ['home', undefined, ''],
    ['catalog', undefined, 'catalogo'],
    ['catalog', 'concluida', 'catalogo/concluida'],
    ['diary', undefined, 'diario'],
    ['watchlist', undefined, 'watchlist'],
    ['upcoming', undefined, 'proximos'],
    ['stats', undefined, 'estatisticas'],
    ['detail', 'abc-1', 'serie/abc-1'],
  ])('%s/%s → %j', (view, param, sub) => {
    expect(subFromNav(view, param)).toBe(sub)
  })

  it('é o inverso de navFromSub', () => {
    for (const sub of ['', 'catalogo', 'catalogo/assistindo', 'diario', 'serie/9']) {
      const n = navFromSub(sub)
      expect(subFromNav(n.view, n.param)).toBe(sub)
    }
  })
})
