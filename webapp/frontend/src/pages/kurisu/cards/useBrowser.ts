import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { cardsApi, type BrowserMode, type BrowserQuery, type Row } from './api/cardsApi'

const PAGE = 100
export const ROW = 64 // px: altura fixa, igual à de .kc-hit
const EXTRA = 8 // linhas prontas acima e abaixo da tela
const FIRST = 20 // antes da primeira medida

interface Found { key: string; stamp: string; mode: BrowserMode; total: number; pages: Record<number, Row[]> }

/**
 * Resultado da busca, trazido por página conforme a rolagem. A lista anterior fica na tela até a nova chegar; enquanto
 * isso `stale` é verdadeiro e as linhas dela não podem ser selecionadas, porque talvez não estejam na busca atual.
 */
export function useBrowser(query: BrowserQuery, stamp: string) {
  const { q, mode, sort, order } = query
  const key = JSON.stringify([q, mode, sort, order])
  const [found, setFound] = useState<Found>()
  const [error, setError] = useState<unknown>()
  const [tries, setTries] = useState(0)
  const turn = useRef(0)
  const wanted = useRef([0])
  const asked = useRef(new Set<number>())
  const page = useCallback((p: number) => cardsApi.browser({ q, mode, sort, order, limit: PAGE, offset: p * PAGE }), [q, mode, sort, order])
  const shown = useRef<string>(undefined)

  useEffect(() => {
    const mine = ++turn.current
    const pages = shown.current === key ? wanted.current : [0]
    Promise.all(pages.map(page)).then(list => {
      if (mine !== turn.current) return
      asked.current = new Set(pages)
      shown.current = key
      setFound({ key, stamp, mode, total: list[0].total, pages: Object.fromEntries(pages.map((p, i) => [p, list[i].rows])) })
      setError(undefined)
    }).catch(err => { if (mine === turn.current) setError(err) })
    return () => { turn.current++ }
  }, [key, mode, page, stamp, tries])

  /** Pede as páginas das linhas `first` a `last` que ainda não vieram. */
  const need = useCallback((first: number, last: number) => {
    const mine = turn.current
    wanted.current = Array.from({ length: Math.floor(last / PAGE) - Math.floor(first / PAGE) + 1 }, (_, i) => Math.floor(first / PAGE) + i)
    if (shown.current !== key) return
    for (const p of wanted.current) {
      if (asked.current.has(p)) continue
      asked.current.add(p)
      page(p).then(({ rows }) => {
        if (mine === turn.current) setFound(old => old && { ...old, pages: { ...old.pages, [p]: rows } })
      }).catch(err => { asked.current.delete(p); if (mine === turn.current) setError(err) })
    }
  }, [key, page])
  const row = useCallback((i: number): Row | undefined => found?.pages[Math.floor(i / PAGE)]?.[i % PAGE], [found])
  const tags = useMemo(() => [...new Set(Object.values(found?.pages ?? {}).flat().flatMap(r => r.tags))].sort(), [found])
  const stale = !found || found.key !== key || found.stamp !== stamp
  return { found, stale, error, row, tags, need, retry: useCallback(() => { setError(undefined); setTries(n => n + 1) }, []) }
}

/** Quais linhas de altura fixa aparecem na área que rola. */
export function useWindow(total: number) {
  const list = useRef<HTMLUListElement>(null)
  const [[first, last], setRange] = useState([0, FIRST])
  useEffect(() => {
    const el = list.current
    const area = el?.closest<HTMLElement>('.ds-content')
    if (!el) return
    function measure() {
      const height = area?.clientHeight || window.innerHeight
      const above = (area?.getBoundingClientRect().top ?? 0) - el!.getBoundingClientRect().top
      const from = Math.max(0, Math.floor(above / ROW) - EXTRA)
      const to = Math.max(from, Math.ceil((above + height) / ROW) + EXTRA)
      setRange(old => old[0] === from && old[1] === to ? old : [from, to])
    }
    measure()
    const target = area ?? window
    target.addEventListener('scroll', measure, { passive: true })
    const size = new ResizeObserver(measure)
    size.observe(area ?? el)
    return () => { target.removeEventListener('scroll', measure); size.disconnect() }
  }, [total])
  const end = Math.min(last, total - 1)
  return { list, first: Math.min(first, Math.max(0, end)), last: end }
}
