// Estado da sincronização compartilhado pelo indicador do topo e pelo diálogo (um só poll de `GET /sync`, que só olha o banco).

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { kurisuApi } from '../kurisuApi'
import type { SyncStatus } from '../types'

const IDLE_MS = 30_000    // com tudo calmo
const FAST_MS = 3_000     // ciclo rodando ou diálogo aberto

export interface SyncCtx {
  /** `null` enquanto a primeira leitura não chegou. */
  st: SyncStatus | null
  error: string | null
  reload: () => Promise<void>
  /** Sobe a cada ciclo que termina: as telas recarregam notas e pastas. */
  cycles: number
  /** O diálogo aberto acelera o poll. */
  setWatching: (on: boolean) => void
}

const Ctx = createContext<SyncCtx | null>(null)

export function SyncProvider({ children }: { children: ReactNode }) {
  const [st, setSt] = useState<SyncStatus | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [cycles, setCycles] = useState(0)
  const [watching, setWatching] = useState(false)
  const wasRunning = useRef(false)

  const reload = useCallback(async () => {
    try {
      const next = await kurisuApi.syncStatus()
      setSt(next); setError(null)
      if (wasRunning.current && !next.running) setCycles((n) => n + 1)
      wasRunning.current = next.running
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : 'Não foi possível ler o estado da sincronização.')
    }
  }, [])

  const fast = watching || !!st?.running
  useEffect(() => { void reload() }, [reload])
  useEffect(() => {
    if (st && !st.configured) return          // servidor sem o repositório configurado: nada a acompanhar
    const t = setInterval(() => { void reload() }, fast ? FAST_MS : IDLE_MS)
    return () => clearInterval(t)
  }, [fast, reload, st])

  const value = useMemo(() => ({ st, error, reload, cycles, setWatching }), [st, error, reload, cycles])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useSync(): SyncCtx {
  const v = useContext(Ctx)
  if (!v) throw new Error('useSync fora do SyncProvider')
  return v
}
