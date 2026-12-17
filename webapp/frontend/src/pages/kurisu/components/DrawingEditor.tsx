// Nota de desenho (Excalidraw): o canvas ocupa a coluna da nota inteira, de ponta a ponta. O Excalidraw é grande
// (~1 MB), então só é baixado quando a primeira nota de desenho abre. Cada mudança vira Markdown (`excalidrawMd.ts`) e
// sobe pelo mesmo caminho de salvamento das outras notas, com um pequeno atraso para não gravar a cada traço.
//
// TELA CHEIA: cobre a área do app (tudo abaixo da barra do navegador), sem usar a tela cheia do sistema. O canvas mora
// num <div> próprio (`host`) que a gente MUDA DE LUGAR no DOM: para a raiz do app quando a tela cheia liga, de volta
// para a coluna quando desliga. Assim o Excalidraw nunca é remontado (zoom, seleção e desfazer continuam), e a tela
// cheia escapa das caixas de contenção das colunas (um `position: fixed` ficaria preso a elas).

import { lazy, Suspense, useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { IconButton, LoadingState, usePortalRoot } from '../../../design'
import { buildDrawing, drawingTitle, emptyDrawing, parseDrawing, type DrawingData, type DrawingElement } from '../lib/excalidrawMd'

// Carregamento sob demanda do canvas Excalidraw para não pesar o bundle inicial.
const ExcalidrawCanvas = lazy(() => import('./ExcalidrawCanvas'))

/** Tema do app (claro/escuro) para o canvas: o atributo do <html> manda; sem ele vale o do sistema. */
function appTheme(): 'light' | 'dark' {
  const pref = document.documentElement.getAttribute('data-ds-theme')
  if (pref === 'light' || pref === 'dark') return pref
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

/** O tema do app, ao vivo: acompanha a troca claro/escuro (e a do sistema) sem recarregar o desenho. */
function useAppTheme(): 'light' | 'dark' {
  const [theme, setTheme] = useState(appTheme)
  useEffect(() => {
    const on = () => setTheme(appTheme())
    const mo = new MutationObserver(on)
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-ds-theme'] })
    const mq = window.matchMedia?.('(prefers-color-scheme: dark)')
    mq?.addEventListener?.('change', on)
    return () => { mo.disconnect(); mq?.removeEventListener?.('change', on) }
  }, [])
  return theme
}

/**
 * O Excalidraw está no meio de algo (texto sendo digitado, janela aberta, ferramenta ou seleção ativa)? Então o Esc é
 * dele, e a tela cheia só sai com o Esc seguinte.
 */
function isBusy(st: Record<string, unknown>): boolean {
  const selected = st.selectedElementIds as Record<string, boolean> | undefined
  const tool = st.activeTool as { type?: string } | undefined
  return !!(st.openDialog || st.editingTextElement || st.newElement || st.openMenu || st.openPopup || st.openSidebar || st.contextMenu
    || (tool?.type && tool.type !== 'selection' && tool.type !== 'hand') || (selected && Object.keys(selected).length))
}

// Propriedades do editor de desenho Excalidraw integrado à nota.
interface Props {
  noteId: string
  /** Texto atual da nota (Markdown do desenho). Só vale na abertura: o canvas é o dono do desenho depois. */
  md: string
  onChange: (noteId: string, md: string) => void
  /** Tela cheia (controlada pela tela da nota, que tem o botão na barra de ações). */
  full: boolean
  onFullChange: (full: boolean) => void
}

// Editor de notas de desenho baseado em Excalidraw com suporte a tela cheia via portal.
export function DrawingEditor({ noteId, md, onChange, full, onFullChange }: Props) {
  // O desenho inicial é lido uma vez por nota; ler a cada edição reiniciaria o canvas (perde o zoom e a seleção).
  const initial = useMemo(() => parseDrawing(md) ?? emptyDrawing(), [noteId]) // eslint-disable-line react-hooks/exhaustive-deps
  const title = useRef(drawingTitle(md))
  const last = useRef(buildDrawing(initial, title.current))
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const live = useRef({ noteId, onChange })
  live.current = { noteId, onChange }
  const theme = useAppTheme()

  // Ao trocar de nota ou sair da tela, o que está esperando o atraso ainda vai para o salvamento.
  const pending = useRef<string | null>(null)
  useEffect(() => () => {
    clearTimeout(timer.current)
    if (pending.current != null) live.current.onChange(live.current.noteId, pending.current)
    pending.current = null
  }, [noteId])

  // O Excalidraw avisa a cada mudança; guardamos se ele está ocupado para decidir o que o Esc faz.
  const busy = useRef(false)
  // Serializa alterações do canvas para Markdown e agenda o salvamento com debounce.
  const handleChange = (elements: readonly unknown[], appState: Record<string, unknown>) => {
    busy.current = isBusy(appState)
    const data: DrawingData = { ...emptyDrawing(), elements: elements as DrawingElement[], appState }
    const next = buildDrawing(data, title.current)
    // Mexer na tela (zoom, seleção) dispara o evento sem mudar o desenho: só salva se o texto mudou de verdade.
    if (next === last.current) return
    last.current = next
    pending.current = next
    clearTimeout(timer.current)
    timer.current = setTimeout(() => { pending.current = null; live.current.onChange(live.current.noteId, next) }, 800)
  }

  // O canvas mora em `host`, que vai para a raiz do app (tela cheia) ou volta para a coluna (`slot`).
  const root = usePortalRoot()
  const slot = useRef<HTMLDivElement>(null)
  const host = useMemo(() => { const d = document.createElement('div'); d.className = 'kr-drawing-host'; return d }, [])
  useLayoutEffect(() => {
    const target = full ? root : slot.current
    if (target && host.parentElement !== target) target.appendChild(host)
    host.dataset.full = full ? 'true' : 'false'
  }, [full, root, host])
  useEffect(() => () => host.remove(), [host])

  // Esc sai da tela cheia, mas só quando o Excalidraw não está usando a tecla (ver `isBusy`). Quando está ocupado, o
  // Esc é só dele: não deixa subir até o modo zen do Caderno, que também sairia.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'Escape') return
    if (busy.current) { e.stopPropagation(); return }
    if (full) { e.preventDefault(); e.stopPropagation(); onFullChange(false) }
  }

  return (
    <div ref={slot} className="kr-drawing" aria-label="Desenho">
      {createPortal(
        <div className="kr-drawing-in" onKeyDown={onKeyDown}>
          <Suspense fallback={<div className="kr-pad"><LoadingState variant="row" count={3} /></div>}>
            <ExcalidrawCanvas
              key={noteId}
              initialData={{ elements: initial.elements, appState: { ...initial.appState, theme }, scrollToContent: true }}
              theme={theme}
              full={full}
              onToggleFull={() => onFullChange(!full)}
              onChange={handleChange}
            />
          </Suspense>
          {full && <IconButton className="kr-drawing-exit" icon="zen-exit" label="Sair da tela cheia (Esc)" onClick={() => onFullChange(false)} />}
        </div>,
        host,
      )}
    </div>
  )
}
