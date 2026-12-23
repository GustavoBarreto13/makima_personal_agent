// Nota de desenho (Excalidraw): o canvas mora num quadro abaixo do nome e das propriedades da nota. O Excalidraw é grande
// (~1 MB), então só é baixado quando a primeira nota de desenho abre. Cada mudança vira Markdown (`excalidrawMd.ts`) e
// sobe pelo mesmo caminho de salvamento das outras notas, com um pequeno atraso para não gravar a cada traço.
//
// TELA CHEIA: cobre a área do app (tudo abaixo da barra do navegador), sem usar a tela cheia do sistema. O canvas mora
// num <div> próprio (`host`) que a gente MUDA DE LUGAR no DOM: para a raiz do app quando a tela cheia liga, de volta
// para a coluna quando desliga. Assim o Excalidraw nunca é remontado (zoom, seleção e desfazer continuam), e a tela
// cheia escapa das caixas de contenção das colunas (um `position: fixed` ficaria preso a elas).

import { forwardRef, lazy, Suspense, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'
import { ErrorState, IconButton, LoadingState, usePortalRoot } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { loadDrawingImages, sendDrawingImage, type CanvasFiles } from '../lib/drawingImages'
import { buildDrawing, drawingTitle, embeddedFiles, emptyDrawing, isUnreadableDrawing, parseDrawing, type DrawingData, type DrawingElement } from '../lib/excalidrawMd'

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
  /** Onde o canvas aparece quando quem o mantém vivo é o shell. `null` = aba escondida (o canvas fica fora da página). */
  slot?: HTMLElement | null
  /** Zoom e posição de quando este desenho foi visto pela última vez. */
  view?: DrawingView
  onView?: (view: DrawingView) => void
  /** Esc fora da tela cheia, sem nada em andamento no desenho. */
  onEscape?: () => void
}

export type DrawingView = Pick<Record<string, unknown>, 'scrollX' | 'scrollY' | 'zoom'>

export interface DrawingHandle {
  /** Entrega já o desenho como está, se alguém mexeu nele. */
  flush: () => void
  /** Espera as imagens que estão subindo entrarem na nota. `false` = alguma não foi salva (o aviso já apareceu). */
  settled: () => Promise<boolean>
  uploading: () => boolean
  /** Markdown do desenho; `null` se ninguém mexeu nele. */
  getText: () => string | null
  /** O cabeçalho da nota mudou por fora do canvas (propriedades): o desenho segue o mesmo, e as próximas gravações o levam. */
  rewrite: (md: string) => void
}

// Editor de notas de desenho baseado em Excalidraw com suporte a tela cheia via portal.
export const DrawingEditor = forwardRef<DrawingHandle, Props>(function DrawingEditor({ noteId, md, onChange, full, onFullChange, slot: outer, view, onView, onEscape }, ref) {
  // O desenho inicial é lido uma vez por nota; ler a cada edição reiniciaria o canvas (perde o zoom e a seleção).
  const initial = useMemo(() => parseDrawing(md) ?? emptyDrawing(), [noteId]) // eslint-disable-line react-hooks/exhaustive-deps
  const title = useRef(drawingTitle(md))
  // O que já havia na nota (propriedades, seções do plugin) continua lá: cada gravação troca só o desenho.
  const opened = useRef({ noteId, md })
  if (opened.current.noteId !== noteId) opened.current = { noteId, md }
  const base = opened.current.md
  const embedded = useRef(embeddedFiles(base))
  const last = useRef(buildDrawing(initial, title.current, base, embedded.current))
  const unreadable = useMemo(() => isUnreadableDrawing(base), [base])
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const edited = useRef(false)
  // Alguém já tocou no canvas? Ao abrir, o Excalidraw completa os elementos por conta própria, e isso não é edição.
  const touched = useRef(false)
  const touch = () => { touched.current = true }
  const live = useRef({ noteId, onChange, onView })
  live.current = { noteId, onChange, onView }
  const theme = useAppTheme()

  // Ao trocar de nota ou sair da tela, o que está esperando o atraso ainda vai para o salvamento.
  const pending = useRef<string | null>(null)
  const drain = useRef((id: string) => {
    clearTimeout(timer.current)
    const text = pending.current
    pending.current = null
    if (text !== null) live.current.onChange(id, text)
  }).current
  // `noteId` da própria limpeza: o de `live` já seria o da nota seguinte, e o traço iria parar nela.
  useEffect(() => () => drain(noteId), [noteId, drain])
  const uploads = useRef(new Set<Promise<boolean>>())
  useImperativeHandle(ref, () => ({
    flush: () => { if (edited.current) pending.current = last.current; drain(noteId) },
    settled: async () => (await Promise.all(uploads.current)).every(Boolean),
    uploading: () => uploads.current.size > 0,
    getText: () => (edited.current ? last.current : null),
    rewrite: (next) => {
      opened.current = { noteId, md: next }
      const now = scene.current
      last.current = buildDrawing(now ? { ...initial, elements: now.elements as DrawingElement[], appState: now.appState } : initial, title.current, next, embedded.current)
      if (pending.current !== null) pending.current = last.current
    },
  }), [noteId, drain, initial])

  // O Excalidraw avisa a cada mudança; guardamos se ele está ocupado para decidir o que o Esc faz.
  const busy = useRef(false)
  // Serializa alterações do canvas para Markdown e agenda o salvamento com debounce.
  const scene = useRef<{ elements: readonly unknown[]; appState: Record<string, unknown> } | null>(null)
  const sent = useRef(new Set<string>())
  // Imagem nova no canvas: o arquivo vira anexo e, quando chega ao servidor, ela entra no texto da nota.
  const keepImages = (elements: DrawingElement[], files: CanvasFiles) => {
    for (const e of elements) {
      const id = String(e.fileId ?? '')
      if (e.type !== 'image' || e.isDeleted || !files[id] || id in embedded.current || id in initial.files || sent.current.has(id)) continue
      sent.current.add(id)
      const upload = sendDrawingImage(files[id]).catch(() => null).then((path) => {
        uploads.current.delete(upload)
        if (!path) { toast('A imagem aparece no desenho, mas não foi salva.', { tone: 'error' }); return false }
        embedded.current = { ...embedded.current, [id]: path }
        const now = scene.current
        if (now) handleChange(now.elements, now.appState, {})
        return true
      })
      uploads.current.add(upload)
    }
  }
  const handleChange = (elements: readonly unknown[], appState: Record<string, unknown>, files: CanvasFiles = {}) => {
    scene.current = { elements, appState }
    if (touched.current) keepImages(elements as DrawingElement[], files)
    busy.current = isBusy(appState)
    live.current.onView?.({ scrollX: appState.scrollX, scrollY: appState.scrollY, zoom: appState.zoom })
    const data: DrawingData = { ...initial, elements: elements as DrawingElement[], appState }
    const next = buildDrawing(data, title.current, opened.current.md, embedded.current)
    // Mexer na tela (zoom, seleção) dispara o evento sem mudar o desenho: só salva se o texto mudou de verdade.
    if (next === last.current) return
    last.current = next
    if (!touched.current) return // abrir para olhar nunca grava a nota
    edited.current = true
    pending.current = next
    clearTimeout(timer.current)
    timer.current = setTimeout(() => drain(noteId), 800)
  }

  // O canvas mora em `host`, que vai para a raiz do app (tela cheia) ou volta para a coluna (`slot`).
  const root = usePortalRoot()
  const slot = useRef<HTMLDivElement>(null)
  const host = useMemo(() => { const d = document.createElement('div'); d.className = 'kr-drawing-host'; return d }, [])
  useLayoutEffect(() => {
    const target = outer === null ? null : full ? root : outer ?? slot.current
    if (!target) host.remove()
    else if (host.parentElement !== target) target.appendChild(host)
    host.dataset.full = full ? 'true' : 'false'
  }, [full, root, host, outer])
  useEffect(() => () => host.remove(), [host])
  // O Excalidraw guarda onde está na página: sem este aviso, depois de rolar a nota o traço sairia longe do cursor.
  const refresh = useRef<() => void>(() => {})
  useEffect(() => {
    const on = (e: Event) => { if (e.target instanceof Node && e.target.contains(host)) refresh.current() }
    window.addEventListener('scroll', on, { capture: true, passive: true })
    return () => window.removeEventListener('scroll', on, { capture: true })
  }, [host])

  // Esc sai da tela cheia ou do modo foco, mas só quando o Excalidraw não está usando a tecla (ver `isBusy`). Na captura:
  // o Excalidraw consome todo Esc, mesmo sem nada para cancelar, e na volta ele nunca chegaria aqui.
  const onKeyDownCapture = (e: KeyboardEvent) => {
    touch()
    if (e.key !== 'Escape' || busy.current) return
    if (full) { e.preventDefault(); e.stopPropagation(); onFullChange(false) } else onEscape?.()
  }
  // Letras soltas, Ctrl+Z e o que o Excalidraw já usou são do desenho: sem isto, N criaria uma nota no meio do traço.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.defaultPrevented || !(e.ctrlKey || e.metaKey) || /^[zy]$/i.test(e.key)) e.stopPropagation()
  }

  const canvas = createPortal(
        <div className="kr-drawing-in" onKeyDown={onKeyDown} onPointerDownCapture={touch} onKeyDownCapture={onKeyDownCapture} onClickCapture={touch} onPasteCapture={touch} onDropCapture={touch}>
          <Suspense fallback={<div className="kr-pad"><LoadingState variant="row" count={3} /></div>}>
            {unreadable ? <ErrorState title="Este desenho não abre aqui" hint="Ele foi salvo em um formato compactado ou está incompleto. Nada foi alterado: abra no Obsidian e desligue a compressão do plugin Excalidraw." /> : <ExcalidrawCanvas
              key={noteId}
              initialData={{ elements: initial.elements, appState: { ...initial.appState, ...view, theme }, files: initial.files, scrollToContent: !view }}
              theme={theme}
              full={full}
              onToggleFull={() => onFullChange(!full)}
              onChange={handleChange}
              onReady={(addFiles, measure) => { refresh.current = measure; void loadDrawingImages(embedded.current).then((list) => { if (list.length) addFiles(list) }) }}
            />}
          </Suspense>
          {full && <IconButton className="kr-drawing-exit" icon="zen-exit" label="Sair da tela cheia (Esc)" onClick={() => onFullChange(false)} />}
        </div>,
        host,
      )
  return outer === undefined ? <div ref={slot} className="kr-drawing" aria-label="Desenho">{canvas}</div> : canvas
})
