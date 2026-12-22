import { describe, expect, it } from 'vitest'
import { filterLabel, hashFor, routeFromHash, type Route } from './routes'

const roundTrip = (r: Route) => routeFromHash(`#${hashFor(r)}`)

describe('rotas do Caderno', () => {
  it('hash vazio ou desconhecido abre o Início', () => {
    expect(routeFromHash('').view).toBe('home')
    expect(routeFromHash('#qualquer-coisa').view).toBe('home')
  })

  it('nota aberta vive na URL', () => {
    expect(routeFromHash('#nota/abc-123')).toMatchObject({ view: 'notes', noteId: 'abc-123' })
    expect(hashFor({ view: 'notes', filter: { kind: 'all' }, noteId: 'abc-123' })).toBe('nota/abc-123')
  })

  it('pasta com acento e barra volta igual (ida e volta)', () => {
    const r: Route = { view: 'notes', filter: { kind: 'folder', path: 'Faculdade/Cálculo I' } }
    expect(hashFor(r)).toBe('notas/pasta/Faculdade/C%C3%A1lculo%20I')
    expect(roundTrip(r)).toEqual(r)
  })

  it('tag aninhada, raiz, sem tag e fixadas fazem a ida e volta', () => {
    for (const filter of [{ kind: 'tag', path: 'projetos/editor' }, { kind: 'root' }, { kind: 'untagged' }, { kind: 'pinned' }, { kind: 'all' }] as const) {
      const r: Route = { view: 'notes', filter }
      expect(roundTrip(r)).toEqual(r)
    }
    expect(hashFor({ view: 'notes', filter: { kind: 'root' } })).toBe('notas/raiz')
    expect(filterLabel({ kind: 'root' })).toBe('Raiz')
  })

  it('lixeira', () => {
    expect(routeFromHash('#lixeira').view).toBe('trash')
  })

  it('estatísticas e grafo (global e local) fazem a ida e volta', () => {
    expect(routeFromHash('#estatisticas').view).toBe('stats')
    for (const r of [
      { view: 'stats', filter: { kind: 'all' } },
      { view: 'graph', filter: { kind: 'all' } },
      { view: 'graph', filter: { kind: 'all' }, graphFrom: 'abc-123' },
      { view: 'graph', filter: { kind: 'all' }, graphTag: 'estudo/IA' },
    ] as Route[]) expect(roundTrip(r)).toEqual(r)
    expect(hashFor({ view: 'graph', filter: { kind: 'all' }, graphFrom: 'a/b' })).toBe('grafo/a%2Fb')
  })

  it('editor de cards: novo e nota (id inválido volta aos baralhos)', () => {
    for (const editor of ['new', 42] as const) {
      const r: Route = { view: 'cards', filter: { kind: 'all' }, editor }
      expect(roundTrip(r)).toEqual(r)
    }
    expect(hashFor({ view: 'cards', filter: { kind: 'all' }, editor: 42 })).toBe('cards/nota/42')
    const proposals: Route = { view: 'cards', filter: { kind: 'all' }, proposals: true }
    expect(roundTrip(proposals)).toEqual(proposals)
    expect(hashFor(proposals)).toBe('cards/propostas')
    for (const models of ['list', 7] as const) {
      const r: Route = { view: 'cards', filter: { kind: 'all' }, models }
      expect(roundTrip(r)).toEqual(r)
    }
    expect(routeFromHash('#cards/modelos/abc').models).toBe('list')
    const browse: Route = { view: 'cards', filter: { kind: 'all' }, browse: true }
    expect(hashFor(browse)).toBe('cards/navegar')
    expect(roundTrip(browse)).toEqual(browse)
    const deckCards: Route = { view: 'cards', filter: { kind: 'all' }, deckCards: 7 }
    expect(hashFor(deckCards)).toBe('cards/baralho/7')
    expect(roundTrip(deckCards)).toEqual(deckCards)
    expect(routeFromHash('#cards/baralho/abc')).toEqual({ view: 'cards', filter: { kind: 'all' } })
    for (const page of ['estatisticas', 'manutencao'] as const) {
      const r: Route = { view: 'cards', filter: { kind: 'all' }, cardsPage: page }
      expect(hashFor(r)).toBe('cards/' + page)
      expect(roundTrip(r)).toEqual(r)
    }
    expect(routeFromHash('#cards/nota/abc')).toEqual({ view: 'cards', filter: { kind: 'all' } })
  })

  it('hash com escape quebrado não derruba a leitura', () => {
    expect(routeFromHash('#notas/pasta/%E0%A4%A').view).toBe('notes')
  })
})
