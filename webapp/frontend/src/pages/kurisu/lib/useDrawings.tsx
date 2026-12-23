// Desenhos vivos do Caderno. O histórico do Excalidraw não dá para guardar fora dele, então um desenho que foi mexido
// continua montado (fora da página) enquanto a aba existir. Os que só foram olhados guardam zoom e posição e saem.

import { useCallback, useMemo, useState, type ReactElement } from 'react'
import { DrawingEditor } from '../components/DrawingEditor'
import type { NoteSessions } from './noteSessions'

interface Open { id: string; md: string; rev: number }

export interface DrawingDeck {
  show: (id: string, md: string, slot: HTMLElement) => void
  hide: (id: string) => void
  /** O servidor tem outra versão: o canvas recomeça com ela. */
  replace: (id: string, md: string) => void
  full: boolean
  setFull: (full: boolean) => void
}

export function useDrawings(sessions: NoteSessions, onChange: (id: string, md: string) => void, tabs: readonly string[], onEscape: () => void): { deck: DrawingDeck; canvases: ReactElement[] } {
  const [open, setOpen] = useState<Open[]>([])
  const [slot, setSlot] = useState<{ id: string; el: HTMLElement } | null>(null)
  const [full, setFull] = useState(false)
  const show = useCallback((id: string, md: string, el: HTMLElement) => {
    setOpen((cur) => (cur.some((d) => d.id === id) ? cur : [...cur, { id, md, rev: 0 }]))
    setSlot({ id, el })
  }, [])
  const hide = useCallback((id: string) => {
    const handle = sessions.drawings.get(id)
    handle?.flush()
    setFull(false)
    setSlot((cur) => (cur?.id === id ? null : cur))
    if (!handle?.getText()) setOpen((cur) => cur.filter((d) => d.id !== id))
  }, [sessions])
  const replace = useCallback((id: string, md: string) => setOpen((cur) => cur.map((d) => (d.id === id ? { id, md, rev: d.rev + 1 } : d))), [])
  const deck = useMemo(() => ({ show, hide, replace, full, setFull }), [show, hide, replace, full])
  const canvases = open.filter((d) => d.id === slot?.id || tabs.includes(d.id)).map((d) => (
    <DrawingEditor key={`${d.id}:${d.rev}`} noteId={d.id} md={d.md} onChange={onChange} slot={slot?.id === d.id ? slot.el : null}
      full={full && slot?.id === d.id} onFullChange={setFull} view={sessions.views.get(d.id)} onView={(v) => sessions.views.set(d.id, v)} onEscape={onEscape}
      ref={(h) => { if (h) sessions.drawings.set(d.id, h); else sessions.drawings.delete(d.id) }} />
  ))
  return { deck, canvases }
}
