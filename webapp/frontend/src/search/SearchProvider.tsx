// Liga a busca e os itens fixados ao app inteiro (spec 097, Entrega 4). Fica acima dos shells: qualquer tela abre a busca
// com `useSearch().open()`, e o Hoje, Apps e a própria busca mostram a mesma lista de fixados.

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import { failed, saved } from '../pages/makima/undo'
import { useHiddenAgents } from '../native/protection'
import { searchApi, type Pin, type SearchHit } from './searchApi'
import { useGlobalSearch } from './useGlobalSearch'

export interface PinsState {
  /** `error` só enquanto nada carregou: uma recarga que falha não apaga o que já está na tela. */
  status: 'loading' | 'error' | 'ok'
  list: Pin[]
}
interface Search {
  /** Texto com que a busca abriu; `null` = fechada. */
  seed: string | null
  open: (text?: string) => void
  close: () => void
  pins: PinsState
  reloadPins: () => void
  pin: (hit: Pick<SearchHit, 'kind' | 'ref_id'>) => void
  unpin: (pin: Pin) => void
  /** Troca um atalho de lugar com o vizinho: -1 sobe, +1 desce. */
  movePin: (id: number, dir: -1 | 1) => void
}

const nothing = () => {}
const SearchContext = createContext<Search>({
  seed: null, open: nothing, close: nothing, pins: { status: 'loading', list: [] }, reloadPins: nothing, pin: nothing, unpin: nothing, movePin: nothing,
})
export const useSearch = (): Search => useContext(SearchContext)

/** Fixados já carregados (ou a caminho): cada tela que os mostra pede a lista de novo ao abrir. */
export function usePins(): PinsState {
  const { pins, reloadPins } = useSearch()
  useEffect(() => reloadPins(), [reloadPins])
  return pins
}

export function SearchProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate()
  const [seed, setSeed] = useState<string | null>(null)
  const open = useCallback((text = '') => setSeed(text), [])
  const close = useCallback(() => setSeed(null), [])

  // A lista vive aqui, na memória: ao sair da conta este componente some e ela vai junto.
  const [pins, setPins] = useState<PinsState>({ status: 'loading', list: [] })
  // Número do último pedido: uma resposta atrasada não pode desfazer na tela o que a pessoa acabou de mudar.
  const asked = useRef(0)
  const reloadPins = useCallback(() => {
    const mine = ++asked.current
    searchApi.pins().then(
      (list) => { if (mine === asked.current) setPins({ status: 'ok', list }) },
      () => { if (mine === asked.current) setPins((cur) => (cur.status === 'ok' ? cur : { status: 'error', list: [] })) },
    )
  }, [])

  // Proteger ou liberar um agente muda o que pode aparecer fora dele.
  const hidden = useHiddenAgents()
  useEffect(() => { if (asked.current) reloadPins() }, [hidden, reloadPins])

  // Tocar duas vezes no mesmo alfinete não pode mandar dois pedidos.
  const busy = useRef(false)
  const once = useCallback(async (run: () => Promise<void>) => {
    if (busy.current) return
    busy.current = true
    try { await run() } catch (e) { failed(e) } finally { busy.current = false }
  }, [])

  const pin = useCallback((hit: Pick<SearchHit, 'kind' | 'ref_id'>) => void once(async () => {
    const made = await searchApi.pin(hit.kind, hit.ref_id)
    saved('Fixado no Hoje e em Apps', () => searchApi.unpin(made.id), reloadPins)
  }), [once, reloadPins])

  const unpin = useCallback((p: Pin) => void once(async () => {
    await searchApi.unpin(p.id)
    saved('Atalho retirado', () => searchApi.restore(p.id), reloadPins)
  }), [once, reloadPins])

  const movePin = useCallback((id: number, dir: -1 | 1) => void once(async () => {
    const before = pins.list.map((p) => p.id)
    const at = before.indexOf(id)
    if (at < 0 || at + dir < 0 || at + dir >= before.length) return
    const next = [...before]
    ;[next[at], next[at + dir]] = [next[at + dir], next[at]]
    await searchApi.order(next)
    saved('Ordem mudada', () => searchApi.order(before), reloadPins)
  }), [once, pins.list, reloadPins])

  // No computador a busca de todos os agentes mora na paleta Ctrl+K, em qualquer tela.
  useGlobalSearch(navigate, open)

  const value = useMemo(() => ({ seed, open, close, pins, reloadPins, pin, unpin, movePin }), [seed, open, close, pins, reloadPins, pin, unpin, movePin])
  return <SearchContext.Provider value={value}>{children}</SearchContext.Provider>
}
