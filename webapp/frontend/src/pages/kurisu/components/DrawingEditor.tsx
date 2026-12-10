// Nota de desenho (Excalidraw): o canvas ocupa a folha inteira. O Excalidraw é grande (~1 MB), então só é baixado
// quando a primeira nota de desenho abre. Cada mudança vira Markdown (`excalidrawMd.ts`) e sobe pelo mesmo caminho de
// salvamento das outras notas, com um pequeno atraso para não gravar a cada traço.

import { lazy, Suspense, useEffect, useMemo, useRef } from 'react'
import { LoadingState } from '../../../design'
import { buildDrawing, drawingTitle, emptyDrawing, parseDrawing, type DrawingData, type DrawingElement } from '../lib/excalidrawMd'

// O CSS do Excalidraw vem junto com o pacote, no mesmo carregamento.
const Excalidraw = lazy(async () => {
  const [mod] = await Promise.all([import('@excalidraw/excalidraw'), import('@excalidraw/excalidraw/index.css')])
  return { default: mod.Excalidraw }
})

/** Tema do app (claro/escuro) para o canvas: o atributo do <html> manda; sem ele vale o do sistema. */
function appTheme(): 'light' | 'dark' {
  const pref = document.documentElement.getAttribute('data-ds-theme')
  if (pref === 'light' || pref === 'dark') return pref
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

interface Props {
  noteId: string
  /** Texto atual da nota (Markdown do desenho). Só vale na abertura: o canvas é o dono do desenho depois. */
  md: string
  onChange: (noteId: string, md: string) => void
}

export function DrawingEditor({ noteId, md, onChange }: Props) {
  // O desenho inicial é lido uma vez por nota; ler a cada edição reiniciaria o canvas (perde o zoom e a seleção).
  const initial = useMemo(() => parseDrawing(md) ?? emptyDrawing(), [noteId]) // eslint-disable-line react-hooks/exhaustive-deps
  const title = useRef(drawingTitle(md))
  const last = useRef(buildDrawing(initial, title.current))
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const live = useRef({ noteId, onChange })
  live.current = { noteId, onChange }

  // Ao trocar de nota ou sair da tela, o que está esperando o atraso ainda vai para o salvamento.
  const pending = useRef<string | null>(null)
  useEffect(() => () => {
    clearTimeout(timer.current)
    if (pending.current != null) live.current.onChange(live.current.noteId, pending.current)
    pending.current = null
  }, [noteId])

  const handleChange = (elements: readonly unknown[], appState: Record<string, unknown>) => {
    const data: DrawingData = { ...emptyDrawing(), elements: elements as DrawingElement[], appState }
    const next = buildDrawing(data, title.current)
    // Mexer na tela (zoom, seleção) dispara o evento sem mudar o desenho: só salva se o texto mudou de verdade.
    if (next === last.current) return
    last.current = next
    pending.current = next
    clearTimeout(timer.current)
    timer.current = setTimeout(() => { pending.current = null; live.current.onChange(live.current.noteId, next) }, 800)
  }

  return (
    <div className="kr-drawing" aria-label="Desenho">
      <Suspense fallback={<div className="kr-pad"><LoadingState variant="row" count={3} /></div>}>
        <Excalidraw
          key={noteId}
          initialData={{ elements: initial.elements as never, appState: { ...initial.appState, theme: appTheme() } as never, scrollToContent: true }}
          theme={appTheme()}
          langCode="pt-BR"
          onChange={(els, st) => handleChange(els, st as unknown as Record<string, unknown>)}
        />
      </Suspense>
    </div>
  )
}
