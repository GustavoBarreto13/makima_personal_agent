// useCollection — liga o motor core/collection a uma lista de itens.
// Filtra, agrupa e ordena no cliente (como a lista da Kaguya), persiste o estado em
// `ds:collection:<scope>` e, opcionalmente, espelha filtros/ordenação na URL (compartilhável).
// A busca (q) nunca é persistida.

import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  activeChips, clearChip, clearFilters, defaultState, normalizeState, queryToState, runCollection, stateToQuery,
  type ActiveChip, type CollectionResult, type CollectionSchema, type CollectionState, type DateBucket, type FacetValue,
} from '../core/collection'
import { readJSON, writeJSON, type Storage } from '../core/ports'
import { todayISO } from '../core/format'
import { toast } from './toast'
import { webStorage } from './web'

export interface UseCollectionOptions {
  storage?: Storage
  /** Persistir o estado (padrão true). */
  persist?: boolean
  /** Espelhar filtros e ordenação na query string da URL (padrão false). */
  syncUrl?: boolean
  /** Data de hoje (testes). */
  today?: string
}

export interface UseCollection<T> {
  state: CollectionState
  result: CollectionResult<T>
  chips: ActiveChip[]
  hasActive: boolean
  setQ: (q: string) => void
  setGroup: (id: string) => void
  setSort: (id: string) => void
  toggleDir: () => void
  /** Marca/desmarca um valor de faceta enum, tags ou people. */
  toggleValue: (facetId: string, value: string) => void
  setTagMode: (facetId: string, mode: 'has' | 'nothas') => void
  setBucket: (facetId: string, bucket: DateBucket) => void
  setMin: (facetId: string, min: number) => void
  setFlag: (facetId: string, flag: boolean) => void
  /** Tira um filtro. Mostra aviso com Desfazer. */
  removeChip: (chip: ActiveChip) => void
  /** Limpa a busca e os filtros. Mostra aviso com Desfazer. */
  clearAll: () => void
  /** Troca todos os filtros de uma vez, sem aviso (ex.: abrir a tela já filtrada, ou desfazer). O que faltar volta ao padrão. */
  applyFilters: (next: { q?: string; facets?: Record<string, FacetValue> }) => void
}

export function useCollection<T>(schema: CollectionSchema<T>, items: T[], opts: UseCollectionOptions = {}): UseCollection<T> {
  const storage = opts.storage ?? webStorage
  const persist = opts.persist !== false
  const key = `ds:collection:${schema.scope}`

  // O estado guardado desta coleção (ou o padrão dela).
  const saved = () => (persist ? normalizeState(schema, readJSON<Partial<CollectionState> | null>(storage, key, null)) : defaultState(schema))
  const [state, setState] = useState<CollectionState>(() => {
    if (opts.syncUrl && typeof window !== 'undefined' && window.location.search.length > 1) {
      return queryToState(schema, window.location.search.slice(1))
    }
    return saved()
  })
  // A mesma tela pode passar a mostrar outra coleção (ex.: de uma lista para outra): cada uma tem os próprios filtros.
  const [loaded, setLoaded] = useState(key)
  if (loaded !== key) { setLoaded(key); setState(saved()) }

  useEffect(() => {
    if (persist) writeJSON(storage, key, { ...state, q: '' })
  }, [state, persist, storage, key])

  useEffect(() => {
    if (!opts.syncUrl || typeof window === 'undefined') return
    const q = stateToQuery(schema, state)
    const url = `${window.location.pathname}${q ? `?${q}` : ''}${window.location.hash}`
    window.history.replaceState(window.history.state, '', url)
  }, [state, schema, opts.syncUrl])

  const today = opts.today ?? todayISO()
  const result = useMemo(() => runCollection(schema, state, items, today), [schema, state, items, today])
  const chips = useMemo(() => activeChips(schema, state, items), [schema, state, items])

  const patchFacet = useCallback((id: string, patch: Partial<FacetValue>) => {
    setState((s) => ({ ...s, facets: { ...s.facets, [id]: { ...(s.facets[id] ?? {}), ...patch } } }))
  }, [])

  // Troca busca e filtros; agrupar e ordenar ficam como estão.
  const applyFilters = useCallback((next: { q?: string; facets?: Record<string, FacetValue> }) => {
    setState((s) => ({ ...s, q: next.q ?? '', facets: { ...defaultState(schema).facets, ...next.facets } }))
  }, [schema])
  // Tirar um filtro: Desfazer devolve só o grupo dele, sem mexer no que foi marcado depois.
  const removeChip = (chip: ActiveChip) => {
    const { q, facets } = state
    setState((s) => clearChip(schema, s, chip))
    if (chip.facetId === 'q') toast('Busca limpa.', { undo: () => setState((s) => ({ ...s, q })) })
    else toast(`Filtro “${chip.label}” removido.`, { undo: () => setState((s) => ({ ...s, facets: { ...s.facets, [chip.facetId]: facets[chip.facetId] ?? {} } })) })
  }
  // Limpar tudo: Desfazer devolve a busca e os filtros de antes.
  const clearAll = () => {
    const { q, facets } = state
    setState((s) => clearFilters(schema, s))
    toast('Filtros limpos.', { undo: () => applyFilters({ q, facets }) })
  }

  return {
    state,
    result,
    chips,
    hasActive: chips.length > 0,
    setQ: (q) => setState((s) => ({ ...s, q })),
    setGroup: (groupBy) => setState((s) => ({ ...s, groupBy })),
    setSort: (sortBy) => setState((s) => ({ ...s, sortBy })),
    toggleDir: () => setState((s) => ({ ...s, dir: s.dir === 'asc' ? 'desc' : 'asc' })),
    toggleValue: (facetId, value) =>
      setState((s) => {
        const cur = s.facets[facetId] ?? {}
        const values = { ...(cur.values ?? {}) }
        const had = Object.values(values).some(Boolean)
        values[value] = !values[value]
        // "Todas, menos" só vale enquanto há algo marcado; a primeira marcação sempre quer dizer "só estas".
        const mode = had && Object.values(values).some(Boolean) ? cur.mode : cur.mode && 'has'
        return { ...s, facets: { ...s.facets, [facetId]: { ...cur, values, ...(mode ? { mode } : {}) } } }
      }),
    setTagMode: (facetId, mode) => patchFacet(facetId, { mode }),
    setBucket: (facetId, bucket) => patchFacet(facetId, { bucket }),
    setMin: (facetId, min) => patchFacet(facetId, { min }),
    setFlag: (facetId, flag) => patchFacet(facetId, { flag }),
    removeChip,
    clearAll,
    applyFilters,
  }
}
