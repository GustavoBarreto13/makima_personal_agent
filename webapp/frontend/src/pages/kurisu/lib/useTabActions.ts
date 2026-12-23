import { useCallback, useRef, useState } from 'react'
import { toast } from '../../../design/headless/toast'
import type { NoteSessions } from './noteSessions'
import type { NoteSaver } from './saver'
import type { useTabs } from './useTabs'
import { divide, group, layoutOf, mark, paneOf, removeTabs, select, transfer, undoBatch, visit, type OpenIntent, type Pane, type TabAction } from './tabLayout'

export interface OpenOptions { atEnd?: boolean; intent?: OpenIntent; target?: Pane }

export function useTabActions(tabs: ReturnType<typeof useTabs>, sessions: NoteSessions, saver: NoteSaver,
  goTab: (id: string | null) => void, conflicts: Readonly<Record<string, unknown>>, files: ReadonlyMap<string, unknown>,
  close: (id: string) => Promise<void>, reveal: () => void) {
  const { now, commit, state, edit } = tabs
  const [revealRev, setRevealRev] = useState(0)
  const blocked = useRef(conflicts)
  blocked.current = conflicts
  const pending = useCallback((id: string) => {
    if (blocked.current[id] || sessions.hasDraft(id) || sessions.drawings.get(id)?.holding() || saver.status(id) !== 'saved') return true
    const text = sessions.text(id)
    return text !== null && saver.isDirty(id, text)
  }, [sessions, saver])

  const open = useCallback((id: string, opts?: OpenOptions) => {
    const s = now.current
    const intent = opts?.intent ?? 'replace'
    const split = s.layout?.split
    const other = paneOf(s, s.active) === 'left' ? 'right' : 'left'
    const side = intent === 'beside' ? other : opts?.target ?? (split && !split.rightId && !s.ids.includes(id) ? 'right' : paneOf(s, s.active))
    const old = split ? (side === 'left' ? split.leftId : split.rightId) : s.active
    if (intent === 'beside' && s.active && !split && s.active !== id) commit(select(divide(s, id), id))
    else if (intent === 'beside' && split && s.ids.includes(id) && paneOf(s, id) !== side) commit(transfer(s, id, side))
    else commit(visit(s, id, intent, !!old && pending(old), side))
    goTab(id)
  }, [commit, now, pending, goTab])

  // O pointerdown e o focus do mesmo clique podem chegar antes da transição da rota.
  const activate = useCallback((id: string) => {
    if (now.current.active !== id) open(id)
  }, [now, open])

  function toggle() {
    const s = now.current
    const other = [...layoutOf(s).recent, ...s.ids].find(id => id !== s.active && (s.ids.includes(id) || files.has(id)))
    commit(divide(s, other))
  }
  function moveTo(id: string, side: Pane) {
    const next = transfer(now.current, id, side)
    commit(next)
    goTab(next.active)
  }
  function action(key: TabAction, id: string) {
    const s = now.current
    const l = layoutOf(s)
    if (key === 'undo') {
      const next = undoBatch(s)
      commit(next)
      goTab(next.active)
      return
    }
    if (key === 'close') return void close(id)
    if (key === 'lock') return commit(mark(s, id, 'locked', !l.locked.includes(id)))
    if (key === 'release') {
      if (pending(id)) return toast('Aguarde a gravação e confira as pendências da nota.')
      return commit(mark(s, id, 'edited', false))
    }
    if (key === 'reveal') { open(id); reveal(); setRevealRev(n => n + 1); return }
    if (key === 'beside') {
      if (l.split) return moveTo(id, paneOf(s, id) === 'left' ? 'right' : 'left')
      if (id === s.active) return toggle()
      return open(id, { intent: 'beside' })
    }
    const local = group(s, paneOf(s, id))
    const candidates = key === 'all' ? s.ids : key === 'others' ? s.ids.filter(x => x !== id) : local.slice(local.indexOf(id) + 1)
    const removed = new Set(candidates.filter(x => !l.locked.includes(x) && !l.edited.includes(x) && !pending(x)))
    if (!removed.size) return toast('Nenhuma aba disponível para fechar.')
    const next = removeTabs(s, removed, true)
    commit(next)
    if (s.active !== next.active) goTab(next.active)
    toast(removed.size === 1 ? 'Uma aba fechada' : removed.size + ' abas fechadas', {
      undo: () => { if (now.current.layout?.batch === next.layout?.batch) action('undo', '') },
    })
  }
  function resize(ratio: number) {
    const s = now.current
    commit({ ...s, layout: { ...layoutOf(s), ratio: Math.max(.25, Math.min(.75, ratio)) } })
  }
  return { state, open, activate, pending, edit, toggle, moveTo, action, resize, revealRev }
}
