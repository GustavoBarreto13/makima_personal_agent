// Copiar para o aparelho o que mudou no servidor (spec 102, FR-001 e FR-005).
//
// O servidor manda um índice: cada endereço com a versão dele. O app compara com o que tem e baixa só a diferença, em
// lotes. Cada lote entra inteiro no cofre, então fechar o app no meio não estraga nada: a próxima vez continua dali.

import { useSyncExternalStore } from 'react'
import { api } from '../lib/api'
import { flushOfflineWrites, OFFLINE_SYNCED_EVENT } from '../lib/offlineWrites'
import { coversIn, fetchFiles, makeRoom } from './files'
import { SEEN_VERSION, SYNCED_AT } from './layer'
import { INDEX, type IndexItem } from './search'
import { canonical, vault } from './vault'

interface AgentIndex { entries?: Record<string, string>; files?: Record<string, { version: string; size: number }>; error?: boolean }
interface Manifest { generated_at: string; agents: Record<string, AgentIndex> }

export interface SyncState {
  phase: 'idle' | 'copying'
  /** Endereços já copiados nesta rodada, e quantos são. */
  done: number
  total: number
  /** Por que parou antes do fim. `space`: o aparelho está cheio. */
  problem: 'space' | 'network' | null
}
let state: SyncState = { phase: 'idle', done: 0, total: 0, problem: null }
const watchers = new Set<() => void>()
const set = (next: Partial<SyncState>) => { state = { ...state, ...next }; watchers.forEach((w) => w()) }
export const useSync = (): SyncState => useSyncExternalStore((w) => { watchers.add(w); return () => { watchers.delete(w) } }, () => state)
export const lastSyncAt = (): number => Number(vault.state.get(SYNCED_AT) ?? 0)

const LOT = 100
/** Voltar ao app várias vezes seguidas não refaz a conferência. */
const REST_MS = 60_000
/** O que o próprio app escreve no cofre e o servidor não conhece. */
export const LOCAL = 'local'
export const COVERS = 'local:covers'

export const isFull = (e: unknown): boolean => (e as { name?: string } | null)?.name === 'QuotaExceededError'

/** Endereços que faltam ou mudaram, e os que não existem mais. Agente com erro no servidor fica como está. */
export function diff(manifest: Manifest, have: [string, { agent: string; version: string }][]): { get: { path: string; agent: string; version: string }[]; drop: string[] } {
  const mine = new Map(have)
  const get: { path: string; agent: string; version: string }[] = []
  const known = new Set<string>()
  const healthy = new Set<string>()
  for (const [agent, index] of Object.entries(manifest.agents)) {
    if (index.error || !index.entries) continue
    healthy.add(agent)
    for (const [raw, version] of Object.entries(index.entries)) {
      const path = canonical(raw)
      known.add(path)
      if (mine.get(path)?.version !== version) get.push({ path, agent, version })
    }
  }
  const drop = have.filter(([p, e]) => healthy.has(e.agent) && !known.has(p) && e.version !== SEEN_VERSION).map(([p]) => p)
  return { get, drop }
}

let running: Promise<void> | null = null

/** Confere e baixa o que mudou. `force` ignora o descanso entre conferências. */
export function syncNow(force = false): Promise<void> {
  if (running) return running
  if (!vault.isOpen || navigator.onLine === false || (!force && Date.now() - lastSyncAt() < REST_MS)) return Promise.resolve()
  running = run().finally(() => { running = null; set({ phase: 'idle' }) })
  return running
}

async function run(): Promise<void> {
  set({ phase: 'copying', done: 0, total: 0, problem: null })
  try {
    await flushOfflineWrites() // primeiro o que é meu vai; depois vem o resultado
    const started = Date.now()
    const manifest = await api.get<Manifest>('/api/offline/manifest')
    const { get, drop } = diff(manifest, vault.entries())
    set({ total: get.length })
    await vault.drop(drop)
    const covers = new Map(Object.entries((await vault.read<Record<string, string>>(COVERS))?.data ?? {}))
    const seen = covers.size
    let complete = true
    for (let i = 0; i < get.length && vault.isOpen; i += LOT) {
      const lot = get.slice(i, i + LOT)
      const wanted = new Map(lot.map((e) => [e.path, e]))
      const { entries, gone } = await api.post<{ entries: { path: string; data: unknown }[]; gone: string[] }>('/api/offline/batch', { paths: lot.map((e) => e.path) })
      const items = entries.flatMap(({ path, data }) => { const e = wanted.get(canonical(path)); return e ? [{ ...e, data }] : [] })
      try { await vault.save(items) } catch (e) {
        if (!isFull(e)) throw e
        // Texto vale mais que foto: libera o espaço delas e tenta uma vez.
        await makeRoom(0)
        await vault.save(items)
      }
      await vault.drop(gone)
      for (const { agent, data } of items) coversIn(data).forEach((url) => covers.set(url, agent))
      complete &&= entries.length + gone.length >= lot.length
      set({ done: Math.min(get.length, i + LOT) })
    }
    if (!vault.isOpen) return
    if (get.length || drop.length || !vault.entry(INDEX)) {
      const { items } = await api.get<{ items: IndexItem[] }>('/api/offline/index')
      await vault.save([{ path: INDEX, agent: LOCAL, version: '', data: items }])
    }
    if (covers.size !== seen) await vault.save([{ path: COVERS, agent: LOCAL, version: '', data: Object.fromEntries(covers) }])
    // Uma tela falhou no servidor: a data não anda, e a próxima conferência tenta de novo.
    if (complete) { vault.state.set(SYNCED_AT, String(started)); await vault.settled() }
    const files = Object.entries(manifest.agents).flatMap(([agent, a]) => Object.entries(a.files ?? {}).map(([path, f]) => ({ path: canonical(path), agent, version: f.version, size: f.size })))
    void fetchFiles(files, [...covers].map(([path, agent]) => ({ path, agent, version: '', size: 0 }))).catch(() => {})
  } catch (e) {
    if (vault.isOpen) set({ problem: isFull(e) ? 'space' : 'network' })
  }
}

/** Liga as conferências: ao abrir, ao voltar para o app, quando a internet volta e depois de enviar a fila. */
export function startSync(): () => void {
  const soon = () => void syncNow()
  const now = () => void syncNow(true)
  const back = () => { if (document.visibilityState === 'visible') soon() }
  window.addEventListener('online', now)
  window.addEventListener(OFFLINE_SYNCED_EVENT, now)
  document.addEventListener('visibilitychange', back)
  soon()
  return () => {
    window.removeEventListener('online', now)
    window.removeEventListener(OFFLINE_SYNCED_EVENT, now)
    document.removeEventListener('visibilitychange', back)
  }
}

