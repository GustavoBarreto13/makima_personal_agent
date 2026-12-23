// Desenhos vivos do Caderno. O histórico do Excalidraw não dá para guardar fora dele, então um desenho que foi mexido
// continua montado (fora da página) enquanto a aba existir. Os que só foram olhados guardam zoom e posição e saem.
// Cada canvas vale para uma versão da nota no gravador: ele nasce do texto mais novo dessa versão e grava dizendo qual ela
// é. Se o servidor impõe outro texto, a versão muda e o canvas recomeça.

import { useCallback, useEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import { DrawingEditor } from '../components/DrawingEditor'
import { forgetImages } from './drawingKeep'
import { embeddedFiles } from './excalidrawMd'
import type { NoteSessions } from './noteSessions'
import type { NoteSaver } from './saver'

interface Open { id: string; md: string }

export interface DrawingDeck {
  show: (id: string, md: string, slot: HTMLElement) => void
  hide: (id: string) => void
  /** O servidor tem outra versão: o canvas recomeça com ela. */
  replace: (id: string, md: string) => void
  full: boolean
  setFull: (full: boolean) => void
}

export function useDrawings(sessions: NoteSessions, saver: NoteSaver, tabs: readonly string[], onEscape: () => void): { deck: DrawingDeck; canvases: ReactElement[] } {
  const [open, setOpen] = useState<Open[]>([])
  const [slot, setSlot] = useState<{ id: string; el: HTMLElement } | null>(null)
  const [full, setFull] = useState(false)
  const show = useCallback((id: string, md: string, el: HTMLElement) => {
    setOpen((cur) => (cur.some((d) => d.id === id) ? cur : [...cur, { id, md }]))
    setSlot({ id, el })
  }, [])
  const hide = useCallback((id: string) => {
    const handle = sessions.drawings.get(id)
    handle?.flush()
    setFull(false)
    setSlot((cur) => (cur?.id === id ? null : cur))
    if (!handle?.getText() && !handle?.holding()) setOpen((cur) => cur.filter((d) => d.id !== id))
  }, [sessions])
  const replace = useCallback((id: string, md: string) => {
    // O canvas antigo só sai no próximo desenho da tela. Até lá ele não responde mais pelo texto da nota.
    sessions.drawings.delete(id)
    setOpen((cur) => cur.map((d) => (d.id === id ? { id, md } : d)))
  }, [sessions])
  // Sem aba e fora da tela, o canvas sai, mas só depois que as imagens dele terminam de subir.
  const wanted = useRef<(id: string) => boolean>(() => false)
  wanted.current = (id) => id === slot?.id || tabs.includes(id)
  useEffect(() => {
    for (const { id } of open) {
      if (wanted.current(id)) continue
      const handle = sessions.drawings.get(id)
      void Promise.resolve(handle?.settled()).then(() => { if (!wanted.current(id)) setOpen((cur) => cur.filter((d) => d.id !== id)) })
    }
  }, [open, slot, tabs, sessions])
  const deck = useMemo(() => ({ show, hide, replace, full, setFull }), [show, hide, replace, full])
  // Com a nota gravada, as imagens que ela cita não precisam mais da cópia guardada no aparelho.
  const send = async (id: string, md: string, version: number) => {
    await saver.submit(id, md, version)
    if (['saved', 'queued'].includes(saver.status(id))) await forgetImages(id, Object.keys(embeddedFiles(md)))
  }
  const canvases = open.map((d) => {
    const version = saver.version(d.id)
    return <DrawingEditor key={`${d.id}:${version}`} noteId={d.id} md={saver.textOf(d.id) ?? d.md} onChange={(id, md) => { void send(id, md, version) }} slot={slot?.id === d.id ? slot.el : null}
      full={full && slot?.id === d.id} onFullChange={setFull} view={sessions.views.get(d.id)} onView={(v) => sessions.views.set(d.id, v)} onEscape={onEscape}
      ref={(h) => { if (h) sessions.drawings.set(d.id, h); else sessions.drawings.delete(d.id) }} />
  })
  return { deck, canvases }
}
