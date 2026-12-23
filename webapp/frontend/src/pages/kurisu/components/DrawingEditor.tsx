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
import { Button, ErrorState, Icon, IconButton, LoadingState, usePortalRoot } from '../../../design'
import { toast } from '../../../design/headless/toast'
import { loadDrawingImages, sendDrawingImage, type CanvasFile, type CanvasFiles } from '../lib/drawingImages'
import { claimImage, forgetImages, isClaimed, keepImage, keptImages, releaseImage, type KeptImage } from '../lib/drawingKeep'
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
  onEdit?: () => void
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
  /** Espera as imagens entrarem na nota, reenviando as que falharam. `false` = alguma ainda não foi salva. */
  settled: () => Promise<boolean>
  /** Há imagem no canvas que ainda não está na nota (subindo ou que falhou)? */
  holding: () => boolean
  /** Markdown do desenho; `null` se ninguém mexeu nele. */
  getText: () => string | null
  /** O cabeçalho da nota mudou por fora do canvas (propriedades): o desenho segue o mesmo, e as próximas gravações o levam. */
  rewrite: (md: string) => void
}

/** Imagem do canvas que ainda não está na nota. `stored` = o que o aparelho guardou dela, para não regravar à toa. */
interface Waiting { file: CanvasFile; failed: boolean; stored: string }

// Editor de notas de desenho baseado em Excalidraw com suporte a tela cheia via portal.
export const DrawingEditor = forwardRef<DrawingHandle, Props>(function DrawingEditor({ noteId, md, onChange, onEdit, full, onFullChange, slot: outer, view, onView, onEscape }, ref) {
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
  const storeNow = useRef<() => void>(() => {})
  const drain = useRef((id: string) => {
    clearTimeout(timer.current)
    const text = pending.current
    pending.current = null
    if (text !== null) live.current.onChange(id, text)
  }).current
  // `noteId` da própria limpeza: o de `live` já seria o da nota seguinte, e o traço iria parar nela.
  useEffect(() => () => { storeNow.current(); drain(noteId) }, [noteId, drain])
  // Imagens que faltam entrar na nota. Uma falha não tira a imagem daqui: só o envio que deu certo tira. A que a pessoa
  // apagou continua na lista, sem contar, porque o Ctrl+Z do Excalidraw pode trazê-la de volta.
  const waiting = useRef(new Map<string, Waiting>())
  const uploads = useRef(new Set<Promise<boolean>>())
  const [unsaved, setUnsaved] = useState(0)
  const onScreen = useRef(false)
  // O que o aparelho guardou deste desenho entra no canvas já na abertura; até ler, ele não monta.
  const [kept, setKept] = useState<{ noteId: string; images: KeptImage[] } | null>(null)
  useEffect(() => {
    let live = true
    void keptImages(noteId).then((images) => {
      if (!live) return
      const saved = images.filter((i) => i.file.id in embedded.current).map((i) => i.file.id)
      void forgetImages(noteId, saved)
      setKept({ noteId, images: images.filter((i) => !saved.includes(i.file.id) && !isClaimed(noteId, i.file.id)) })
    })
    return () => { live = false }
  }, [noteId])
  const restored = kept?.noteId === noteId ? kept.images : null
  const start = useMemo(() => {
    const ids = new Set(initial.elements.map((e) => e.id))
    return {
      elements: [...initial.elements, ...(restored ?? []).flatMap((i) => i.elements).filter((e) => !ids.has(e.id))],
      files: { ...initial.files, ...Object.fromEntries((restored ?? []).map((i) => [i.file.id, i.file])) },
    }
  }, [initial, restored])
  useImperativeHandle(ref, () => ({
    flush: () => { storeNow.current(); if (edited.current) pending.current = last.current; drain(noteId) },
    settled: async () => {
      retry.current()
      await Promise.all(uploads.current)
      return failedNow().length === 0
    },
    holding: () => uploads.current.size > 0 || failedNow().length > 0,
    getText: () => (edited.current ? last.current : null),
    rewrite: (next) => {
      opened.current = { noteId, md: next }
      const now = scene.current
      last.current = buildDrawing(now ? { ...initial, elements: now.elements as DrawingElement[], appState: now.appState } : initial, title.current, next, embedded.current)
      if (pending.current !== null) pending.current = last.current
    },
  }), [noteId, drain, initial, start])

  // O Excalidraw avisa a cada mudança; guardamos se ele está ocupado para decidir o que o Esc faz.
  const busy = useRef(false)
  // Serializa alterações do canvas para Markdown e agenda o salvamento com debounce.
  const scene = useRef<{ elements: readonly unknown[]; appState: Record<string, unknown> } | null>(null)
  const now = () => scene.current ?? { elements: start.elements as readonly unknown[], appState: initial.appState }
  const placed = (id: string) => (now().elements as DrawingElement[]).filter((e) => e.type === 'image' && !e.isDeleted && String(e.fileId ?? '') === id)
  const failedNow = () => [...waiting.current].filter(([id, w]) => w.failed && placed(id).length > 0).map(([id]) => id)
  const count = () => setUnsaved(failedNow().length)
  // Guarda no aparelho as imagens pendentes como estão no canvas agora, e tira de lá as que foram apagadas.
  const keepTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const store = () => {
    clearTimeout(keepTimer.current)
    for (const [id, w] of waiting.current) {
      const elements = placed(id)
      const next = elements.length ? JSON.stringify(elements) : ''
      if (next === w.stored) continue
      w.stored = next
      void (next ? keepImage({ noteId, file: w.file, elements }) : forgetImages(noteId, [id]))
    }
  }
  storeNow.current = store
  // O arquivo vira anexo e, quando chega ao servidor, a imagem entra no texto da nota.
  const sendImage = (id: string, w: Waiting) => {
    w.failed = false
    claimImage(noteId, id)
    const upload = sendDrawingImage(w.file).catch(() => null).then((path) => {
      uploads.current.delete(upload)
      if (!path) {
        w.failed = true
        releaseImage(noteId, id)
        count()
        if (!onScreen.current) toast('Uma imagem do desenho ainda não foi salva. Abra o desenho para tentar de novo.', { tone: 'error' })
        return false
      }
      store()
      waiting.current.delete(id)
      embedded.current = { ...embedded.current, [id]: path }
      // Só sobe imagem que a pessoa colou, então isto é uma edição, mesmo se o canvas acabou de reabrir.
      touched.current = true
      const { elements, appState } = now()
      handleChange(elements, appState, {})
      return true
    })
    uploads.current.add(upload)
  }
  const retry = useRef<() => void>(() => {})
  retry.current = () => {
    for (const id of failedNow()) sendImage(id, waiting.current.get(id)!)
    count()
  }
  const keepImages = (elements: DrawingElement[], files: CanvasFiles) => {
    for (const e of elements) {
      const id = String(e.fileId ?? '')
      if (e.type !== 'image' || e.isDeleted || !files[id] || id in embedded.current || id in initial.files || waiting.current.has(id)) continue
      const w: Waiting = { file: files[id], failed: false, stored: '' }
      waiting.current.set(id, w)
      store()
      sendImage(id, w)
    }
  }
  // As que voltaram do aparelho sobem já na abertura.
  const resume = useRef<(images: readonly KeptImage[]) => void>(() => {})
  resume.current = (images) => {
    for (const { file, elements } of images) {
      if (waiting.current.has(file.id)) continue
      const w: Waiting = { file, failed: false, stored: JSON.stringify(elements) }
      waiting.current.set(file.id, w)
      sendImage(file.id, w)
    }
  }
  useEffect(() => { resume.current(restored ?? []) }, [restored])
  useEffect(() => {
    const on = () => retry.current()
    window.addEventListener('online', on)
    return () => window.removeEventListener('online', on)
  }, [])
  const handleChange = (elements: readonly unknown[], appState: Record<string, unknown>, files: CanvasFiles = {}) => {
    scene.current = { elements, appState }
    if (touched.current) keepImages(elements as DrawingElement[], files)
    if (waiting.current.size) {
      count()
      clearTimeout(keepTimer.current)
      keepTimer.current = setTimeout(store, 300)
    }
    busy.current = isBusy(appState)
    live.current.onView?.({ scrollX: appState.scrollX, scrollY: appState.scrollY, zoom: appState.zoom })
    const data: DrawingData = { ...initial, elements: elements as DrawingElement[], appState }
    const next = buildDrawing(data, title.current, opened.current.md, embedded.current)
    // Mexer na tela (zoom, seleção) dispara o evento sem mudar o desenho: só salva se o texto mudou de verdade.
    if (next === last.current) return
    last.current = next
    if (!touched.current) return // abrir para olhar nunca grava a nota
    onEdit?.()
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
  useEffect(() => { onScreen.current = outer !== null; return () => { onScreen.current = false } }, [outer])
  // O Excalidraw guarda onde está na página: sem este aviso, depois de rolar a nota o traço sairia longe do cursor.
  const refresh = useRef<() => void>(() => {})
  useLayoutEffect(() => { refresh.current() }, [unsaved])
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
      <>
        {unsaved > 0 && (
          <div className="kr-drawing-unsaved" role="status">
            <Icon name="info" size={16} />
            <p>{unsaved === 1 ? '1 imagem ainda não foi salva. Tente de novo ou apague-a do desenho.' : `${unsaved} imagens ainda não foram salvas. Tente de novo ou apague-as do desenho.`}</p>
            <Button size="sm" onClick={() => retry.current()}>Tentar de novo</Button>
          </div>
        )}
        <div className="kr-drawing-in" onKeyDown={onKeyDown} onPointerDownCapture={touch} onKeyDownCapture={onKeyDownCapture} onClickCapture={touch} onPasteCapture={touch} onDropCapture={touch}>
          <Suspense fallback={<div className="kr-pad"><LoadingState variant="row" count={3} /></div>}>
            {unreadable ? <ErrorState title="Este desenho não abre aqui" hint="Ele foi salvo em um formato compactado ou está incompleto. Nada foi alterado: abra no Obsidian e desligue a compressão do plugin Excalidraw." /> : !restored ? <div className="kr-pad"><LoadingState variant="row" count={3} /></div> : <ExcalidrawCanvas
              key={noteId}
              initialData={{ elements: start.elements, appState: { ...initial.appState, ...view, theme }, files: start.files, scrollToContent: !view }}
              theme={theme}
              full={full}
              onToggleFull={() => onFullChange(!full)}
              onChange={handleChange}
              onReady={(addFiles, measure) => { refresh.current = measure; void loadDrawingImages(embedded.current).then((list) => { if (list.length) addFiles(list) }) }}
            />}
          </Suspense>
          {full && <IconButton className="kr-drawing-exit" icon="zen-exit" label="Sair da tela cheia (Esc)" onClick={() => onFullChange(false)} />}
        </div>
      </>,
        host,
      )
  return outer === undefined ? <div ref={slot} className="kr-drawing" aria-label="Desenho">{canvas}</div> : canvas
})
