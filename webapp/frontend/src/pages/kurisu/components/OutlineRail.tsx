// Sumário na margem da folha (como no Notion): os títulos da nota viram tracinhos discretos à direita, com comprimento
// pelo nível (# maior, ### menor). O título do trecho que está na tela fica na cor de destaque. Passar o mouse (ou chegar
// pelo Tab) abre os nomes; clicar leva ao título.
//
// Só aparece quando cabe: precisa de espaço livre entre o texto e a borda da mesa (senão cobriria o texto) e de 2 ou mais
// títulos. Fora disso o sumário continua no painel de informações da nota.

import { useEffect, useRef, useState, type CSSProperties, type RefObject } from 'react'
import type { OutlineItem } from '../../../design/core/notes'
import type { NoteEditorHandle } from '../../../design/ui/note-editor'

/** Espaço mínimo (px) entre o fim do texto e a borda da mesa para o trilho não encostar no texto. */
const MIN_GAP = 76
/** Quanto abaixo do topo da mesa um título conta como "o trecho que está na tela". */
const READ_LINE = 96

interface Props {
  outline: OutlineItem[]
  editorRef: RefObject<NoteEditorHandle | null>
  /** A mesa (o elemento que rola). */
  canvasRef: RefObject<HTMLElement | null>
  /** Avisa se o trilho está visível (o painel de informações esconde o sumário repetido). */
  onShownChange?: (shown: boolean) => void
}

/**
 * Qual título está "na tela": o último cujo topo já passou da linha de leitura. Antes do primeiro, vale o primeiro.
 * Puro (exportado para teste): recebe os topos já medidos.
 */
export function activeIndex(tops: Array<number | null>, readLine: number): number {
  let active = 0
  tops.forEach((t, i) => { if (t !== null && t <= readLine) active = i })
  return active
}

export function OutlineRail({ outline, editorRef, canvasRef, onShownChange }: Props) {
  const [fits, setFits] = useState(false)
  const [active, setActive] = useState(0)
  const shown = fits && outline.length >= 2
  const live = useRef({ outline, onShownChange })
  live.current = { outline, onShownChange }

  useEffect(() => { live.current.onShownChange?.(shown) }, [shown])

  // Cabe? Mede o espaço entre o texto (.ds-note-doc) e a borda direita da mesa sempre que um dos dois muda de tamanho
  // (janela, coluna da lista, barra "Largura do texto", modo zen).
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || typeof ResizeObserver === 'undefined') return
    const measure = () => {
      const doc = canvas.querySelector('.ds-note-doc')
      if (!doc) { setFits(false); return }
      setFits(canvas.getBoundingClientRect().right - doc.getBoundingClientRect().right >= MIN_GAP)
    }
    const ro = new ResizeObserver(measure)
    ro.observe(canvas)
    const doc = canvas.querySelector('.ds-note-doc')
    if (doc) ro.observe(doc)
    measure()
    return () => ro.disconnect()
  }, [canvasRef])

  // Título ativo: recalcula ao rolar (uma vez por quadro) e quando a lista de títulos muda.
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !shown) return
    let frame = 0
    const update = () => {
      frame = 0
      const ed = editorRef.current
      if (!ed) return
      const line = canvas.getBoundingClientRect().top + READ_LINE
      setActive(activeIndex(live.current.outline.map((o) => ed.lineTop(o.from)), line))
    }
    const onScroll = () => { if (!frame) frame = requestAnimationFrame(update) }
    update()
    canvas.addEventListener('scroll', onScroll, { passive: true })
    return () => { canvas.removeEventListener('scroll', onScroll); if (frame) cancelAnimationFrame(frame) }
  }, [canvasRef, editorRef, shown, outline])

  if (!shown) return null
  return (
    <nav className="kr-rail" aria-label="Sumário da nota">
      <ol>
        {outline.map((o, i) => (
          <li key={`${o.from}-${o.text}`} style={{ '--lvl': o.level - 1 } as CSSProperties}>
            <button type="button" aria-current={i === active ? 'location' : undefined} onClick={() => editorRef.current?.jumpTo(o.from)}>
              <span className="kr-rail-label">{o.text}</span>
              <span className="kr-rail-tick" aria-hidden="true" />
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}
