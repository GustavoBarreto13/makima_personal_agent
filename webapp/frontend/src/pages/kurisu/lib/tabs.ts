import { readLayout, type Layout } from './tabLayout'
import type { SpaceChoice } from '../types'

interface ClosedTab {
  id: string
  left: string | null
  right: string | null
}

export interface TabsState {
  readonly layout?: Layout
  readonly ids: readonly string[]
  readonly active: string | null
  /** Mais recente primeiro. As âncoras da posição também são IDs. */
  readonly closed: readonly ClosedTab[]
}

export function emptyTabs(): TabsState {
  return { ids: [], active: null, closed: [] }
}

export function adjacentTab(ids: readonly string[], id: string): string | null {
  const index = ids.indexOf(id)
  return index < 0 ? null : ids[index + 1] ?? ids[index - 1] ?? null
}

export function openTab(state: TabsState, id: string): TabsState {
  if (!isId(id) || state.active === id) return state
  return {
    ids: state.ids.includes(id) ? state.ids : [...state.ids, id],
    active: id,
    closed: state.closed.filter(tab => tab.id !== id),
  }
}

export function closeTab(state: TabsState, id: string): TabsState {
  const index = state.ids.indexOf(id)
  if (index < 0) return state
  return {
    ids: state.ids.filter(tab => tab !== id),
    active: state.active === id ? adjacentTab(state.ids, id) : state.active,
    closed: [{ id, left: state.ids[index - 1] ?? null, right: state.ids[index + 1] ?? null }, ...state.closed],
  }
}

export function reopenTab(state: TabsState): TabsState {
  const [last, ...closed] = state.closed
  if (!last) return state
  const left = last.left === null ? -1 : state.ids.indexOf(last.left)
  const right = last.right === null ? -1 : state.ids.indexOf(last.right)
  const position = left >= 0 ? left + 1 : right >= 0 ? right : state.ids.length
  const ids = [...state.ids]
  ids.splice(position, 0, last.id)
  return { ...state, ids, active: last.id, closed }
}

/** O destino é o índice final na faixa. A seleção continua vinculada ao ID. */
export function moveTab(state: TabsState, id: string, index: number): TabsState {
  const oldIndex = state.ids.indexOf(id)
  if (oldIndex < 0 || !Number.isInteger(index) || index < 0 || index >= state.ids.length || index === oldIndex) return state
  const ids = [...state.ids]
  ids.splice(oldIndex, 1)
  ids.splice(index, 0, id)
  return { ...state, ids }
}

/** Usar somente com IDs cuja ausência já foi confirmada. */
export function discardTabs(state: TabsState, missing: ReadonlySet<string>): TabsState {
  const ids = state.ids.filter(id => !missing.has(id))
  const index = state.active === null ? -1 : state.ids.indexOf(state.active)
  const active = state.active !== null && !missing.has(state.active) ? state.active :
    state.ids.slice(index + 1).find(id => !missing.has(id)) ??
    state.ids.slice(0, Math.max(0, index)).reverse().find(id => !missing.has(id)) ?? null
  return { ids, active, closed: state.closed.filter(tab => !missing.has(tab.id)) }
}

type Session = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
const spaces: readonly SpaceChoice[] = ['all', 'personal', 'work']

function sessionKey(account: string, space: SpaceChoice): string {
  return `kurisu:tabs:v1:${encodeURIComponent(account)}:${space}`
}

function isId(value: unknown): value is string {
  return typeof value === 'string' && value.trim() !== ''
}

function readTabs(raw: unknown): TabsState {
  if (typeof raw !== 'object' || raw === null || !('ids' in raw) || !Array.isArray(raw.ids)) return emptyTabs()
  const ids = [...new Set(raw.ids.filter(isId))]
  const active = 'active' in raw && isId(raw.active) && ids.includes(raw.active) ? raw.active : ids[0] ?? null
  const used = new Set(ids)
  const closed: ClosedTab[] = []
  if ('closed' in raw && Array.isArray(raw.closed)) {
    for (const tab of raw.closed) {
      if (!tab || !isId(tab.id) || used.has(tab.id)) continue
      used.add(tab.id)
      closed.push({ id: tab.id, left: isId(tab.left) ? tab.left : null, right: isId(tab.right) ? tab.right : null })
    }
  }
  const layout = readLayout('layout' in raw ? raw.layout : undefined, ids)
  return layout ? { ids, active, closed, layout } : { ids, active, closed }
}

export function loadTabs(storage: Session, account: string, space: SpaceChoice): TabsState {
  if (!account.trim()) return emptyTabs()
  try {
    return readTabs(JSON.parse(storage.getItem(sessionKey(account, space)) ?? 'null'))
  } catch {
    return emptyTabs()
  }
}

export function saveTabs(storage: Session, account: string, space: SpaceChoice, state: TabsState): boolean {
  if (!account.trim()) return false
  try {
    // A projeção também impede que campos extras do objeto recebido cheguem à sessão.
    storage.setItem(sessionKey(account, space), JSON.stringify(readTabs(state)))
    return true
  } catch {
    return false
  }
}

export function clearTabSessions(storage: Session, account: string): boolean {
  if (!account.trim()) return false
  let success = true
  for (const space of spaces) {
    try {
      storage.removeItem(sessionKey(account, space))
    } catch {
      success = false
    }
  }
  return success
}
