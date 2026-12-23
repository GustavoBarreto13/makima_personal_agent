// A ordem é única (inclusive quando a tela estreita junta as faixas). O painel direito
// guarda só a pertença dos IDs. Cada nota tem exatamente um editor e um histórico.
import type { TabsState } from './tabs'

export type Pane = 'left' | 'right'
export type OpenIntent = 'replace' | 'new' | 'lock' | 'beside' | 'created'
export type TabAction = 'lock' | 'release' | 'beside' | 'reveal' | 'close' | 'others' | 'after' | 'all' | 'undo'
export interface Split { right: string[]; leftId: string | null; rightId: string | null }
export interface Batch {
  ids: string[]
  removed: string[]
  active: string | null
  split?: Split
}
export interface Layout {
  edited: string[]
  locked: string[]
  recent: string[]
  ratio: number
  split?: Split
  batch?: Batch
}

export function layoutOf(s: TabsState): Layout {
  return s.layout ?? { edited: [], locked: [], recent: [], ratio: 0.5 }
}
export function paneOf(s: TabsState, id: string | null): Pane {
  return id && s.layout?.split?.right.includes(id) ? 'right' : 'left'
}
export function group(s: TabsState, side: Pane) {
  return s.ids.filter(id => paneOf(s, id) === side)
}

export function select(s: TabsState, id: string): TabsState {
  const l = layoutOf(s)
  const split = l.split && { ...l.split, [paneOf(s, id) === 'right' ? 'rightId' : 'leftId']: id }
  const recent = [id, ...l.recent.filter(x => x !== id)].slice(0, 32)
  return { ...s, active: id, layout: { ...l, split, recent } }
}

export function mark(s: TabsState, id: string, flag: 'edited' | 'locked', value = true): TabsState {
  const l = layoutOf(s)
  if (!s.ids.includes(id) || l[flag].includes(id) === value) return s
  return { ...s, layout: { ...l, [flag]: value ? [...l[flag], id] : l[flag].filter(x => x !== id) } }
}

export function divide(s: TabsState, other?: string): TabsState {
  const l = layoutOf(s)
  if (l.split) return { ...s, ids: [...group(s, 'left'), ...group(s, 'right')], layout: { ...l, split: undefined } }
  if (!s.active) return s
  const id = other && other !== s.active ? other : null
  return {
    ...s, ids: id && !s.ids.includes(id) ? [...s.ids, id] : s.ids,
    closed: s.closed.filter(t => t.id !== id),
    layout: { ...l, split: { leftId: s.active, rightId: id, right: id ? [id] : [] } },
  }
}

export function transfer(s: TabsState, id: string, side: Pane): TabsState {
  const l = layoutOf(s)
  const split = l.split
  if (!split || !s.ids.includes(id)) return s
  const right = split.right.filter(x => x !== id)
  if (side === 'right') right.push(id)
  const leftId = s.ids.find(x => !right.includes(x))
  if (!leftId || !right.length) return select(divide(s), id)
  return select({ ...s, layout: { ...l, split: {
    right, leftId: split.leftId === id ? leftId : split.leftId,
    rightId: split.rightId === id ? right[0] : split.rightId,
  } } }, id)
}

/** Um clique nunca expulsa uma nota protegida nem cria uma cópia de outra aba. */
export function visit(s: TabsState, id: string, intent: OpenIntent, pending: boolean, target?: Pane): TabsState {
  const l = layoutOf(s)
  const active = s.active
  const side = target ?? paneOf(s, active)
  const old = l.split ? (side === 'right' ? l.split.rightId : l.split.leftId) : active
  const existing = s.ids.includes(id)
  const replace = !existing && intent === 'replace' && old && !pending && !l.edited.includes(old) && !l.locked.includes(old)
  const ids = existing ? s.ids : replace ? s.ids.map(x => x === old ? id : x) : [...s.ids, id]
  const split = l.split && side === 'right' && !existing
    ? { ...l.split, right: [...l.split.right.filter(x => !replace || x !== old), id] } : l.split
  const recent = active && !l.recent.includes(active) ? [active, ...l.recent] : l.recent
  const next = select({ ids, closed: s.closed.filter(t => t.id !== id), active, layout: { ...l, recent, split } }, id)
  return intent === 'lock' ? mark(next, id, 'locked') : intent === 'created' ? mark(next, id, 'edited') : next
}

export function removeTabs(s: TabsState, removed: Set<string>, batch = false, discard = false): TabsState {
  const ids = s.ids.filter(id => !removed.has(id))
  const l = layoutOf(s)
  const closed = s.closed.filter(t => !removed.has(t.id))
  if (!discard) {
    s.ids.forEach((id, i) => {
      if (removed.has(id)) closed.unshift({ id, left: s.ids[i - 1] ?? null, right: s.ids[i + 1] ?? null })
    })
  }
  const neighbor = (id: string | null, choices: string[]) => {
    if (id && choices.includes(id)) return id
    const i = id ? s.ids.indexOf(id) : -1
    return choices.find(x => s.ids.indexOf(x) > i) ?? choices.at(-1) ?? null
  }
  const right = ids.filter(id => paneOf(s, id) === 'right')
  const left = ids.filter(id => paneOf(s, id) === 'left')
  const split = l.split && left.length && right.length
    ? { right, leftId: neighbor(l.split.leftId, left), rightId: neighbor(l.split.rightId, right) } : undefined
  const active = split ? (paneOf(s, s.active) === 'right' ? split.rightId : split.leftId) : neighbor(s.active, ids)
  const keep = (id: string) => !removed.has(id)
  return { ids, active, closed, layout: {
    ...l, split, edited: l.edited.filter(keep), locked: l.locked.filter(keep),
    recent: l.recent.filter(keep),
    batch: batch ? { ids: [...s.ids], active: s.active, removed: [...removed], split: l.split } : l.batch,
  } }
}

export function undoBatch(s: TabsState): TabsState {
  const l = layoutOf(s)
  const b = l.batch
  if (!b) return s
  const restore = new Set(b.removed.filter(id => s.closed.some(t => t.id === id)))
  const ids = [...s.ids]
  for (const [i, id] of b.ids.entries()) {
    if (!restore.has(id) || ids.includes(id)) continue
    const next = b.ids.slice(i + 1).find(x => ids.includes(x))
    ids.splice(next ? ids.indexOf(next) : ids.length, 0, id)
  }
  const active = b.active && ids.includes(b.active) ? b.active : s.active
  const split = b.split ?? l.split
  const right = ids.filter(id => split?.right.includes(id) || (!b.ids.includes(id) && l.split?.right.includes(id)))
  const left = ids.filter(id => !right.includes(id))
  const next = { ...s, ids, active, closed: s.closed.filter(t => !restore.has(t.id)), layout: {
    ...l, batch: undefined, split: split && right.length && left.length ? {
      right, leftId: left.find(id => id === split.leftId) ?? left[0], rightId: right.find(id => id === split.rightId) ?? right[0],
    } : undefined,
  } }
  return active ? select(next, active) : next
}

// A sessão antiga contém apenas ids/active/closed. Nunca copiar objetos de nota para o storage.
export function readLayout(raw: unknown, ids: string[]): Layout | undefined {
  if (!raw || typeof raw !== 'object') return
  const list = (xs: unknown) => Array.isArray(xs) ? [...new Set(xs.filter((v): v is string => typeof v === 'string' && !!v.trim()))] : []
  const readSplit = (v: unknown, keys: string[]): Split | undefined => {
    if (!v || typeof v !== 'object') return
    const x = v as Partial<Split>
    const right = list(x.right).filter(id => keys.includes(id))
    const left = keys.filter(id => !right.includes(id))
    if (left.length) return { right, leftId: left.find(id => id === x.leftId) ?? left[0], rightId: right.find(id => id === x.rightId) ?? right[0] ?? null }
  }
  const x = raw as Partial<Layout>
  const b = x.batch
  const keys = list(b?.ids)
  return {
    edited: list(x.edited).filter(id => ids.includes(id)), locked: list(x.locked).filter(id => ids.includes(id)),
    recent: list(x.recent).slice(0, 32), ratio: typeof x.ratio === 'number' && x.ratio >= .25 && x.ratio <= .75 ? x.ratio : .5,
    split: readSplit(x.split, ids),
    batch: b && keys.length ? { ids: keys, removed: list(b.removed).filter(id => keys.includes(id)),
      active: keys.find(id => id === b.active) ?? null, split: readSplit(b.split, keys) } : undefined,
  }
}

export function clickIntent(e: { ctrlKey: boolean; metaKey: boolean; altKey: boolean; detail: number; button: number }): OpenIntent {
  if (e.ctrlKey || e.metaKey || e.button === 1) return e.altKey ? 'beside' : 'new'
  return e.detail > 1 ? 'lock' : 'replace'
}
