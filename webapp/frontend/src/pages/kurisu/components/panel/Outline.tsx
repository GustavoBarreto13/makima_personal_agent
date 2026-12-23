// Sumário: os títulos H1 a H3 da nota. O do trecho que está na tela fica em destaque; clicar leva até ele.

import { useEffect, useRef, useState, type CSSProperties, type RefObject } from 'react'
import { readingMinutes, type OutlineItem } from '../../../../design/core/notes'
import type { NoteEditorHandle } from '../../../../design/ui/note-editor'
import { activeIndex, sameHeading } from '../../lib/connections'
import type { Note } from '../../types'

/** Quanto abaixo do topo da área de texto um título conta como "o trecho que está na tela". */
const READ_LINE = 96

interface Props {
  note: Note
  words: number
  outline: OutlineItem[]
  /** Sumário do texto deste instante: o de cima acompanha a digitação com atraso. */
  fresh: () => OutlineItem[]
  editorRef: RefObject<NoteEditorHandle | null>
  canvasRef: RefObject<HTMLElement | null>
  onPicked: () => void
  onTag: (tag: string) => void
}

export function Outline({ note, words, outline, fresh, editorRef, canvasRef, onPicked, onTag }: Props) {
  const [active, setActive] = useState(0)
  // O título clicado no fim da nota nunca chega ao topo: ele fica marcado até a pessoa rolar por conta própria.
  const pinned = useRef<number | null>(null)
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    let frame = 0
    const update = () => {
      frame = 0
      const ed = editorRef.current
      if (!ed) return
      setActive(pinned.current ?? activeIndex(outline.map((o) => ed.lineTop(o.from)), canvas.getBoundingClientRect().top + READ_LINE))
    }
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update) }
    const release = () => { pinned.current = null }
    const own = ['wheel', 'touchmove', 'pointerdown', 'keydown'] as const
    pinned.current = null
    // O editor da nota nova só é medido depois do desenho.
    onScroll()
    canvas.addEventListener('scroll', onScroll, { passive: true })
    own.forEach((e) => canvas.addEventListener(e, release, { passive: true }))
    return () => { canvas.removeEventListener('scroll', onScroll); own.forEach((e) => canvas.removeEventListener(e, release)); cancelAnimationFrame(frame) }
  }, [canvasRef, editorRef, outline, note.id])

  const go = (i: number) => {
    const hit = sameHeading(outline, i, fresh())
    if (!hit) return
    pinned.current = i
    setActive(i)
    editorRef.current?.jumpTo(hit.from)
    onPicked()
  }
  return (
    <>
      {outline.length ? (
        <ol className="kr-toc">
          {outline.map((o, i) => (
            <li key={`${o.from}-${o.text}`} data-level={o.level} style={{ '--lvl': o.level - 1 } as CSSProperties}>
              <button type="button" aria-current={i === active ? 'location' : undefined} onClick={() => go(i)}>{o.text}</button>
            </li>
          ))}
        </ol>
      ) : <p className="kr-panel-hint">Sem títulos nesta nota.</p>}
      <details className="kr-panel-info">
        <summary>Sobre a nota</summary>
        <p>{words.toLocaleString('pt-BR')} {words === 1 ? 'palavra' : 'palavras'} · {readingMinutes(words)} min de leitura</p>
        {note.tags.length > 0 && <div className="kr-conn-chips">{note.tags.map((t) => <button key={t} type="button" className="ds-chip" onClick={() => { onTag(t); onPicked() }}>#{t}</button>)}</div>}
        <p>{note.path}</p>
      </details>
    </>
  )
}
