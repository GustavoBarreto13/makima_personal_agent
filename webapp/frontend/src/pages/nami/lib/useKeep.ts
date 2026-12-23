// Carrega dados de uma parte da tela SEM apagar o que já está nela.
//   - Recarregar é silencioso: os dados antigos ficam até os novos chegarem (quem está digitando não perde nada).
//   - Se a recarga falhar, os dados antigos continuam à vista, marcados como `stale` (só para consulta).
//   - `drop(id)` esconde um item já resolvido até chegar uma lista pedida DEPOIS disso. Assim, uma resposta
//     atrasada não faz a compra confirmada piscar de volta na tela.

import { useCallback, useEffect, useRef, useState } from 'react'

interface Loaded<T> { key: string; data: T; seq: number }

export interface Keep<T> {
  /** Últimos dados bons, ou null se ainda não chegou nada (para esta `key`). */
  data: T | null
  status: 'loading' | 'ok' | 'error'
  /** Os dados na tela são antigos: a última recarga falhou. */
  stale: boolean
  retry: () => void
  /** Troca os dados na hora, sem esperar o servidor. */
  patch: (fn: (data: T) => T) => void
  drop: (id: string) => void
  isDropped: (id: string) => boolean
}

/** `key` identifica o que está sendo visto (ex.: o mês); mudar a `key` mostra "carregando". `rev` só atualiza. */
export function useKeep<T>(load: () => Promise<T>, key: string, rev: number): Keep<T> {
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null)
  const [status, setStatus] = useState<'loading' | 'ok' | 'error'>('loading')
  const [tries, setTries] = useState(0)
  // Número de cada pedido ao servidor, em ordem; serve para saber se uma resposta é mais nova que uma ação.
  const seq = useRef(0)
  const [dropped, setDropped] = useState<Record<string, number>>({})
  const loadRef = useRef(load)
  loadRef.current = load

  useEffect(() => {
    let live = true
    const mine = ++seq.current
    setStatus('loading')
    loadRef.current()
      .then((data) => { if (live) { setLoaded({ key, data, seq: mine }); setStatus('ok') } })
      .catch(() => { if (live) setStatus('error') })
    return () => { live = false }
  }, [key, rev, tries])

  const current = loaded?.key === key ? loaded : null
  return {
    data: current ? current.data : null,
    status,
    stale: status === 'error' && current !== null,
    retry: useCallback(() => setTries((n) => n + 1), []),
    patch: useCallback((fn: (data: T) => T) => setLoaded((l) => (l ? { ...l, data: fn(l.data) } : l)), []),
    drop: useCallback((id: string) => { const now = seq.current; setDropped((d) => ({ ...d, [id]: now })) }, []),
    isDropped: (id) => dropped[id] !== undefined && (loaded?.seq ?? 0) <= dropped[id],
  }
}
