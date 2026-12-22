// Rotas por hash do Caderno (/kurisu#notas, /kurisu#nota/<id>, /kurisu#notas/pasta/Faculdade%2FCálculo).
// A tela, o filtro e a nota aberta vivem na URL: Voltar, links salvos e recarregar funcionam.
// `#nota/<id>` é também o link que outras páginas usam para abrir uma nota, então não muda de nome.

import type { NoteFilter } from '../types'

export type ViewId = 'home' | 'notes' | 'trash' | 'stats' | 'graph' | 'cards'

export interface Route {
  view: ViewId
  /** Filtro da coluna de notas (só na tela Notas). */
  filter: NoteFilter
  /** Nota aberta (#nota/<id>). */
  noteId?: string
  /** Grafo local: nota central (#grafo/<id>). Sem ela, o grafo é o global. */
  graphFrom?: string
  graphTag?: string
  review?: 'normal' | 'low_energy'
  deckId?: number
  /** Editor de cards: 'new' (#cards/novo) ou o id da nota do Anki (#cards/nota/<id>). */
  editor?: 'new' | number
  /** Propostas de melhoria da Kurisu (#cards/propostas). */
  proposals?: true
  /** Modelos de card: a lista (#cards/modelos) ou o editor de um (#cards/modelos/<id>). */
  models?: 'list' | number
  /** Navegador de cards (#cards/navegar). */
  browse?: true
  /** Lista de cards de um baralho (#cards/baralho/<id>). */
  deckCards?: number
  /** Telas de apoio dos cards (#cards/estatisticas e #cards/manutencao). */
  cardsPage?: 'estatisticas' | 'manutencao'
}

export const VIEW_HASH: Record<ViewId, string> = { home: 'inicio', notes: 'notas', trash: 'lixeira', stats: 'estatisticas', graph: 'grafo', cards: 'cards' }

const ALL: NoteFilter = { kind: 'all' }

/** Lê o hash (com ou sem `#`). Hash desconhecido vira o Início. */
export function routeFromHash(hash: string): Route {
  const parts = hash.replace(/^#/, '').split('/').filter(Boolean).map((p) => {
    try { return decodeURIComponent(p) } catch { return p }
  })
  const [head, a, ...rest] = parts
  if (head === 'cards') {
    const base: Route = { view: 'cards', filter: ALL }
    if (a === 'leve') return { ...base, review: 'low_energy' }
    if (a === 'revisar') {
      const id = Number(rest[0])
      return { ...base, review: 'normal', deckId: Number.isSafeInteger(id) && id > 0 ? id : undefined }
    }
    if (a === 'baralho') {
      const id = Number(rest[0])
      return Number.isSafeInteger(id) && id > 0 ? { ...base, deckCards: id } : base
    }
    if (a === 'propostas') return { ...base, proposals: true }
    if (a === 'navegar') return { ...base, browse: true }
    if (a === 'estatisticas' || a === 'manutencao') return { ...base, cardsPage: a }
    if (a === 'modelos') {
      const id = Number(rest[0])
      return { ...base, models: Number.isSafeInteger(id) && id > 0 ? id : 'list' }
    }
    if (a === 'novo') return { ...base, editor: 'new' }
    if (a === 'nota') {
      const id = Number(rest[0])
      return Number.isSafeInteger(id) && id > 0 ? { ...base, editor: id } : base
    }
    return base
  }
  if (head === 'nota' && a) return { view: 'notes', filter: ALL, noteId: a }
  if (head === 'lixeira') return { view: 'trash', filter: ALL }
  if (head === 'estatisticas') return { view: 'stats', filter: ALL }
  if (head === 'grafo' && a === 'tag' && rest.length) return { view: 'graph', filter: ALL, graphTag: rest.join('/') }
  if (head === 'grafo') return a ? { view: 'graph', filter: ALL, graphFrom: a } : { view: 'graph', filter: ALL }
  if (head === 'notas') {
    const value = rest.join('/')
    if (a === 'pasta' && value) return { view: 'notes', filter: { kind: 'folder', path: value } }
    if (a === 'raiz') return { view: 'notes', filter: { kind: 'root' } }
    if (a === 'tag' && value) return { view: 'notes', filter: { kind: 'tag', path: value } }
    if (a === 'sem-tag') return { view: 'notes', filter: { kind: 'untagged' } }
    if (a === 'fixadas') return { view: 'notes', filter: { kind: 'pinned' } }
    return { view: 'notes', filter: ALL }
  }
  return { view: 'home', filter: ALL }
}

/** Gera o hash (sem `#`) de uma rota. Inverso de `routeFromHash`. */
export function hashFor(route: Route): string {
  if (route.view === 'cards') {
    if (route.proposals) return 'cards/propostas'
    if (route.browse) return 'cards/navegar'
    if (route.deckCards) return 'cards/baralho/' + route.deckCards
    if (route.cardsPage) return 'cards/' + route.cardsPage
    if (route.models) return route.models === 'list' ? 'cards/modelos' : 'cards/modelos/' + route.models
    if (route.editor) return route.editor === 'new' ? 'cards/novo' : 'cards/nota/' + route.editor
    if (route.review === 'low_energy') return 'cards/leve'
    return route.review ? 'cards/revisar' + (route.deckId ? '/' + route.deckId : '') : 'cards'
  }
  if (route.noteId) return `nota/${encodeURIComponent(route.noteId)}`
  if (route.view === 'trash') return VIEW_HASH.trash
  if (route.view === 'stats') return VIEW_HASH.stats
  if (route.view === 'graph' && route.graphTag) return `grafo/tag/${encodeURIComponent(route.graphTag)}`
  if (route.view === 'graph') return route.graphFrom ? `${VIEW_HASH.graph}/${encodeURIComponent(route.graphFrom)}` : VIEW_HASH.graph
  if (route.view === 'home') return VIEW_HASH.home
  const f = route.filter
  const enc = (path: string) => path.split('/').map(encodeURIComponent).join('/')
  switch (f.kind) {
    case 'folder': return `notas/pasta/${enc(f.path)}`
    case 'root': return 'notas/raiz'
    case 'tag': return `notas/tag/${enc(f.path)}`
    case 'untagged': return 'notas/sem-tag'
    case 'pinned': return 'notas/fixadas'
    default: return VIEW_HASH.notes
  }
}

export function filterLabel(f: NoteFilter): string {
  switch (f.kind) {
    case 'all': return 'Todas as notas'
    case 'root': return 'Raiz'
    case 'untagged': return 'Sem tag'
    case 'pinned': return 'Fixadas'
    case 'tag': return `#${f.path}`
    default: return f.path.split('/').pop() ?? f.path
  }
}

export const sameFilter = (a: NoteFilter, b: NoteFilter): boolean =>
  a.kind === b.kind && ('path' in a ? 'path' in b && a.path === b.path : true)
