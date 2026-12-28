// NoteEditor — editor de Markdown em live preview (CodeMirror 6) do Design System.
// O texto vive DENTRO do EditorState (nunca em useState por tecla): o React só recebe `onChange` com debounce.
// Cada nota guarda o próprio EditorState, então o desfazer e o cursor sobrevivem à troca de nota.
// A camada `design/` nunca chama a rede: a tela entrega os dados do autocomplete e recebe os eventos.

import { EditorView } from '@codemirror/view'
import type { EditorState, TransactionSpec } from '@codemirror/state'
import { landOn } from './landing'
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState, type KeyboardEvent } from 'react'
import { useDismissable } from '../../headless/overlay'
import { Icon } from '../Icon'
import type { IconName } from '../icons'
import { insertLink, lastColor, setColor, setHeading, setListKind, toggleWrap } from './commands'
import { NOTE_COLORS, NOTE_COLOR_LABEL, type ColorKind, type NoteColor } from '../../core/noteColors'
import { colorClass } from './livePreview'
import type { CompletionData } from './completions'
import { replaceCardContent } from './blockCards'
import { createNoteState, editableSlot, insertFiles, SELECTION_MENU_CLASS, type EditorActivity, type EditorSetup } from './editor'
import { toast } from '../../headless/toast'
import { fenceAt, fenceCode, fenceCodeSpec, findFence, type CodeEditorRequest } from './codeBlock'
import { CodeEditorDialog } from './CodeEditor'
import type { CardKey } from '../../core/noteBlocks'
import type { LivePreviewOptions } from './livePreview'
import './note-editor.css'

export type { AgentInfo, CompletionData, MentionPerson, MentionRef, NoteHit, TemplateHit } from './completions'
export type { EditorActivity, EditorSetup } from './editor'
export { CodeEditor, CodeEditorDialog } from './CodeEditor'
export type { AttachmentView, EmbedInfo, LivePreviewOptions, NoteTarget } from './livePreview'

// Comandos que quem usa o editor pode chamar de fora (ler o texto, focar, formatar…).
export interface NoteEditorHandle {
  /** Texto atual (inclui o que ainda não passou pelo debounce). `null` se o editor não está montado. */
  getText: () => string | null
  focus: (atEnd?: boolean) => void
  /** Rola e põe o cursor na posição (sumário). */
  jumpTo: (pos: number) => void
  /** Rola até a posição e destaca a linha por um instante, sem mexer no cursor nem no foco (sumário). */
  show: (pos: number) => void
  /**
   * Onde a linha da posição começa na tela (px, coordenada da janela) — para o sumário da margem saber qual título está
   * visível. Vale também para linhas fora da área desenhada (altura estimada). `null` se o editor não está montado.
   */
  lineTop: (pos: number) => number | null
  /** Início da linha que está na altura `y` da janela; `null` acima do texto (nome da nota, propriedades). */
  posAt: (y: number) => number | null
  /** Troca o texto por fora (restaurar versão, conflito resolvido). Não dispara `onChange`. */
  replaceText: (text: string) => void
  /** Aplica um comando de formatação à seleção (cápsula). */
  format: (cmd: FormatCommand) => void
  /** Pinta a seleção (cor das letras ou do fundo) com uma cor da paleta; `null` tira a cor. */
  setColor: (kind: ColorKind, color: NoteColor | null) => void
  /** Troca o conteúdo de um cartão dos agentes (o modal salvou). `false` se o cartão não está mais na nota. */
  replaceCard: (key: CardKey, content: string) => boolean
  /** Abre o 1º bloco de código da nota no editor em tela cheia (nota de código). `false` se a nota não tem bloco. */
  openCode: () => boolean
  /** Anexa arquivos no ponto do cursor, pelo mesmo caminho de colar. */
  attach: (files: File[]) => void
  /** Escreve no ponto do cursor (ditado). Vira um passo só do Ctrl+Z. */
  insert: (text: string) => void
}

export type { CardKey } from '../../core/noteBlocks'

/**
 * Memória do editor por nota (seleção, histórico de desfazer e texto), guardada FORA do componente: sobrevive a sair da
 * tela, a abrir um desenho no lugar do texto e a trocar de aba. Com ela, o estado guardado sempre vence `initialText`;
 * quem usa apaga a entrada de `states` quando o texto do servidor deve valer.
 */
export interface NoteEditorSession {
  states: Map<string, EditorState>
  /** Editor montado agora: as funções dos estados guardados chamam sempre por aqui, nunca uma tela que já saiu. */
  live: { current: NoteEditorProps | null }
  ui: { current: { select: (range: { from: number; to: number } | null, view: EditorView) => void; code: (req: CodeEditorRequest) => void } | null }
  view: { current: { id: string; view: EditorView } | null }
  /** Casa fixa do autocomplete: os estados guardam este elemento, e ele acompanha a tela que estiver montada. */
  tooltips: HTMLElement | null
}

export function createNoteEditorSession(): NoteEditorSession {
  return { states: new Map(), live: { current: null }, ui: { current: null }, view: { current: null }, tooltips: null }
}

/** Texto atual de uma nota da sessão (aberta ou guardada); `null` se ela não passou pelo editor. */
export function sessionText(s: NoteEditorSession, id: string): string | null {
  const state = s.view.current?.id === id ? s.view.current.view.state : s.states.get(id)
  return state?.sliceDoc() ?? null
}

/**
 * Mede todas as linhas de novo no próximo quadro. Depois de `setState` o CodeMirror pode ficar com a altura estimada
 * (igual para título e texto) quando a altura total não muda, e o clique cairia na linha de baixo. A biblioteca faz o
 * mesmo quando as fontes terminam de carregar, mas não expõe isso.
 */
function remeasure(view: EditorView) {
  requestAnimationFrame(() => {
    if (!view.dom.isConnected) return
    const inner = (view as unknown as { viewState?: { mustMeasureContent: boolean | 'refresh' } }).viewState
    if (inner) inner.mustMeasureContent = 'refresh'
    view.requestMeasure()
  })
}

// Comandos de formatação da cápsula e dos atalhos.
export type FormatCommand = 'bold' | 'italic' | 'highlight' | 'code' | 'heading' | 'bullet' | 'task' | 'quote' | 'link'

// Propriedades do editor de notas (texto, callbacks e menus).
export interface NoteEditorProps {
  /** Identifica a nota: trocar o id guarda o estado da anterior e abre (ou cria) o da nova. */
  noteId: string
  /** Memória por nota que vive fora do editor (abas do Caderno). Não muda com o editor montado. */
  session?: NoteEditorSession
  /** Texto inicial da nota ao ser aberta. Mudanças posteriores só valem via `replaceText`. */
  initialText: string
  /** Texto com debounce (padrão 600 ms) e só se mudou. Recebe o id da nota que gerou a edição. */
  onChange: (noteId: string, text: string) => void
  /** Chamado em toda edição (barato): alimenta o "chrome que desaparece" enquanto se digita. */
  onType?: () => void
  /** Edição, movimento do cursor e perda de foco (com a linha do cursor): para saber quando o título assentou. */
  onActivity?: (e: EditorActivity) => void
  data: CompletionData
  preview: LivePreviewOptions
  /** Arquivo colado/arrastado: devolve o caminho do anexo (`anexos/x.png`) para virar `![[…]]` no texto; `null` = não anexou. */
  onAttach?: (file: File) => Promise<string | null>
  /** Onde ancorar o menu de autocomplete: fora de qualquer ancestral com `transform`. */
  tooltipParent?: HTMLElement | null
  /**
   * Cartões dos agentes como blocos arrastáveis (a nota do Caderno). Ausente = o bloco aparece como Markdown, que é o
   * que a página do item quer (ela edita só o texto livre). Vale na abertura da nota: não muda com o editor montado.
   */
  cards?: { onEdit: (key: CardKey, inner: string) => void }
  /** Extensões da tela. Valem para todas as notas da sessão: quem usa mantém a mesma referência. */
  setup?: EditorSetup
  debounceMs?: number
  /** `serif` usa a fonte editorial do Design System no corpo do texto. */
  font?: 'sans' | 'serif'
  /**
   * Põe o cursor no editor ao abrir: `true` = no fim do texto; `'title'` = seleciona o texto do `# Título` da primeira
   * linha (nota recém-criada com "Sem título": é só começar a digitar que o título é trocado).
   */
  autoFocus?: boolean | 'title'
  /** Menu que aparece ao selecionar texto (só com mouse). Padrão: ligado. */
  selectionMenu?: boolean
  /** Tipografia esperta: aspas curvas, -- vira —, ... vira …, -> vira →, <- vira ←. Padrão: ligada. */
  smartTypography?: boolean
  className?: string
}

/**
 * Coloca o cursor onde a pessoa vai escrever. Com `'title'` e a primeira linha sendo `# Algo`, seleciona "Algo" (o que
 * vier depois do `# `); em qualquer outro caso, cursor no fim do texto.
 */
function placeCursor(view: EditorView, mode: true | 'title') {
  setEditable(view, true) // nota nova com autoFocus: aqui o teclado abre de propósito
  const first = view.state.doc.line(1)
  const m = mode === 'title' ? /^(#\s+)(.*\S)\s*$/.exec(first.text) : null
  if (m) view.dispatch({ selection: { anchor: first.from + m[1].length, head: first.from + m[1].length + m[2].length } })
  else view.dispatch({ selection: { anchor: view.state.doc.length } })
  view.focus()
}

/** Liga ou desliga a edição do texto (só muda algo no celular, onde o editor nasce "toque para escrever"). */
function setEditable(view: EditorView, on: boolean) {
  if (view.state.facet(EditorView.editable) === on) return
  view.dispatch({ effects: editableSlot.reconfigure(EditorView.editable.of(on)) })
}

const COMMANDS: Record<FormatCommand, (v: EditorView) => void> = {
  bold: (v) => toggleWrap(v, '**'),
  italic: (v) => toggleWrap(v, '_'),
  highlight: (v) => toggleWrap(v, '=='),
  code: (v) => toggleWrap(v, '`'),
  heading: (v) => setHeading(v, 2),
  bullet: (v) => setListKind(v, 'bullet'),
  task: (v) => setListKind(v, 'task'),
  quote: (v) => setListKind(v, 'quote'),
  link: (v) => insertLink(v),
}

export const NoteEditor = forwardRef<NoteEditorHandle, NoteEditorProps>(function NoteEditor(props, ref) {
  const { noteId, initialText, font = 'sans', autoFocus, className } = props
  const hostRef = useRef<HTMLDivElement>(null)
  const viewRef = useRef<EditorView | null>(null)
  const own = useRef<NoteEditorSession | null>(null)
  const s = props.session ?? (own.current ??= createNoteEditorSession())
  const session = useRef(s).current
  const kept = !!props.session
  const currentId = useRef(noteId)
  // Props de vida longa entram por ref: o EditorState nunca pode ficar com uma função velha.
  const live = session.live as { current: NoteEditorProps }
  const applyRef = useRef<(id: string, make: (state: EditorState) => TransactionSpec | null) => boolean>(() => false)
  live.current = props
  const initialRef = useRef(initialText)
  initialRef.current = initialText

  // Menu ao selecionar texto: posição (relativa à folha .ds-note-doc) ou null. Só com mouse (ponteiro fino): no
  // celular fica a cápsula, para não brigar com o menu nativo de seleção do sistema.
  const docRef = useRef<HTMLDivElement>(null)
  const [selMenu, setSelMenu] = useState<SelMenuPos | null>(null)
  // Bloco de código aberto em tela cheia (botão "Abrir como editor" do cabeçalho do bloco).
  // Fica preso à nota em que foi aberto: trocar de nota com a janela aberta não muda para onde o código volta.
  const [codeReq, setCodeReq] = useState<(CodeEditorRequest & { noteId: string }) | null>(null)
  const openCode = useRef((req: CodeEditorRequest) => setCodeReq({ ...req, noteId: currentId.current })).current
  const showSel = useRef((range: { from: number; to: number } | null, view: EditorView) => {
    if (!range || live.current.selectionMenu === false || isCoarsePointer()) { setSelMenu(null); return }
    setSelMenu(menuPosition(view, range, docRef.current))
  })
  session.ui.current = { select: showSel.current, code: openCode }
  // O autocomplete dos estados guardados acompanha a tela atual.
  if (kept) session.tooltips ??= document.createElement('div')
  const { tooltipParent } = props
  useEffect(() => { if (kept && session.tooltips) tooltipParent?.appendChild(session.tooltips) }, [kept, session, tooltipParent])

  // Estado do editor para uma nota: reaproveita o guardado (cursor e desfazer) se o texto não mudou; senão cria um novo.
  const stateFor = useCallback((id: string, text: string): EditorState => {
    // Estado guardado só vale se o texto ainda é o da nota (a nota pode ter mudado em outro lugar desde a última vez).
    const cached = session.states.get(id)
    if (cached && (kept || cached.sliceDoc() === text)) return cached
    return createNoteState(text, {
      tooltipParent: session.tooltips ?? live.current.tooltipParent ?? undefined,
      debounceMs: live.current.debounceMs,
      setup: live.current.setup,
      cards: live.current.cards ? { onEdit: (k, i) => live.current.cards?.onEdit(k, i) } : undefined,
      code: { onFullscreen: (req) => session.ui.current?.code(req) },
      onType: () => live.current.onType?.(),
      onActivity: (e) => live.current.onActivity?.(e),
      onSelect: (r, v) => session.ui.current?.select(r, v),
      smartTypography: () => live.current.smartTypography !== false,
      tapToWrite: isCoarsePointer(),
      // O aviso chega atrasado (debounce): se o texto da nota foi trocado nesse meio tempo (versão do servidor), ele é velho
      // e gravá-lo desfaria a troca.
      onDoc: (t) => { if (sessionText(session, id) === t) live.current.onChange(id, t) },
      onAttach: live.current.onAttach ? (f) => live.current.onAttach?.(f) ?? Promise.resolve(null) : undefined,
      apply: (make) => applyRef.current(id, make),
      data: {
        notes: (q) => live.current.data.notes(q),
        headings: (t) => live.current.data.headings?.(t) ?? [],
        tags: () => live.current.data.tags(),
        people: (q) => live.current.data.people(q),
        agents: () => live.current.data.agents(),
        refs: (a, q) => live.current.data.refs(a, q),
        templates: () => live.current.data.templates?.() ?? [],
        applyTemplate: async (id) => (await live.current.data.applyTemplate?.(id)) ?? null,
      },
      preview: {
        highlightExamples: live.current.preview.highlightExamples,
        documentLayout: live.current.preview.documentLayout,
        resolveNote: (t) => live.current.preview.resolveNote(t),
        onOpenNote: (t) => live.current.preview.onOpenNote(t),
        onTag: (t) => live.current.preview.onTag(t),
        onOpenLink: (h) => live.current.preview.onOpenLink(h),
        onOpenPerson: (id) => live.current.preview.onOpenPerson?.(id),
        onOpenRef: (a, t, id) => live.current.preview.onOpenRef?.(a, t, id),
        embedInfo: (t) => live.current.preview.embedInfo?.(t) ?? null,
        attachment: live.current.preview.attachment ? (p) => live.current.preview.attachment?.(p) ?? Promise.resolve(null) : undefined,
      },
    })
  }, [kept, live, session])

  // Monta o editor CodeMirror uma vez; o cleanup guarda o estado e o destrói.
  useEffect(() => {
    const parent = hostRef.current
    if (!parent) return
    const view = new EditorView({ parent, state: stateFor(currentId.current, initialRef.current) })
    viewRef.current = view
    session.view.current = { id: currentId.current, view }
    if (autoFocus) placeCursor(view, autoFocus)

    // "Toque para escrever" (celular): o texto nasce só para ler, então rolar a nota nunca abre o teclado. Rolagem não
    // gera `click`; um toque de verdade gera: aí liga a edição, põe o cursor onde o dedo tocou e abre o teclado.
    // Ao perder o foco (teclado fechado), volta a ser só leitura. No mouse, nada disso existe.
    const onTap = (e: MouseEvent) => {
      if (!isCoarsePointer() || view.state.facet(EditorView.editable)) return
      // Links, caixas de tarefa e cartões respondem ao próprio toque; só o texto comum liga a edição.
      if ((e.target as HTMLElement).closest('a,button,input,select,textarea,label,[role="button"],.nb-card')) return
      setEditable(view, true)
      let pos: number | null = null
      try { pos = view.posAtCoords({ x: e.clientX, y: e.clientY }) } catch { /* sem layout: cursor fica onde estava */ }
      if (pos != null) view.dispatch({ selection: { anchor: pos } })
      view.focus()
    }
    // No celular, ao sair do foco o editor volta a “só leitura” (o teclado não reabre sozinho).
    const onLeave = () => { setTimeout(() => { if (isCoarsePointer() && !view.hasFocus) setEditable(view, false) }, 0) }
    parent.addEventListener('click', onTap)
    view.dom.addEventListener('focusout', onLeave)

    return () => {
      parent.removeEventListener('click', onTap)
      view.dom.removeEventListener('focusout', onLeave)
      session.states.set(currentId.current, view.state); session.view.current = null; view.destroy(); viewRef.current = null
    }
    // O editor monta uma vez; a troca de nota é o efeito abaixo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateFor])

  // Trocou de nota: guarda o estado da anterior e carrega o da nova.
  useEffect(() => {
    const view = viewRef.current
    if (!view || currentId.current === noteId) return
    session.states.set(currentId.current, view.state)
    setSelMenu(null)
    currentId.current = noteId
    session.view.current = { id: noteId, view }
    view.setState(stateFor(noteId, initialRef.current))
    remeasure(view)
    // O estado guardado pode ter ficado "editável" (a nota estava com foco quando se saiu dela): no toque, volta a ler.
    if (isCoarsePointer()) setEditable(view, false)
    if (live.current.autoFocus) placeCursor(view, live.current.autoFocus)
  }, [noteId, stateFor, live, session])

  useImperativeHandle(ref, () => ({
    getText: () => viewRef.current?.state.sliceDoc() ?? null,
    focus: (atEnd) => {
      const v = viewRef.current
      if (!v) return
      setEditable(v, true) // quem chama `focus` quer escrever: aqui o teclado pode abrir
      if (atEnd) v.dispatch({ selection: { anchor: v.state.doc.length } })
      v.focus()
    },
    jumpTo: (pos) => {
      const v = viewRef.current
      if (!v) return
      const at = Math.max(0, Math.min(pos, v.state.doc.length))
      v.dispatch({ selection: { anchor: at }, effects: EditorView.scrollIntoView(at, { y: 'start', yMargin: 48 }) })
      v.focus()
    },
    show: (pos) => { if (viewRef.current) landOn(viewRef.current, pos) },
    lineTop: (pos) => {
      const v = viewRef.current
      if (!v) return null
      const at = Math.max(0, Math.min(pos, v.state.doc.length))
      try { return v.lineBlockAt(at).top + v.documentTop } catch { return null }
    },
    posAt: (y) => {
      const v = viewRef.current
      if (!v) return null
      try { return y < v.documentTop ? null : v.lineBlockAtHeight(y - v.documentTop).from } catch { return null }
    },
    replaceText: (text) => {
      const v = viewRef.current
      if (!v) return
      session.states.delete(currentId.current)
      v.setState(stateFor(currentId.current, text))
      remeasure(v)
    },
    format: (cmd) => { const v = viewRef.current; if (v) COMMANDS[cmd](v) },
    setColor: (kind, color) => { const v = viewRef.current; if (v) setColor(v, kind, color) },
    replaceCard: (key, content) => { const v = viewRef.current; return v ? replaceCardContent(v, key, content) : false },
    insert: (text) => {
      const v = viewRef.current
      if (!v) return
      const { from } = v.state.selection.main
      // Encosta na palavra de antes com um espaço; no começo da linha, não.
      const gap = from > 0 && !/\s/.test(v.state.sliceDoc(from - 1, from)) && !/^[\n,;:.?!)]/.test(text) ? ' ' : ''
      v.dispatch(v.state.replaceSelection(gap + text), { scrollIntoView: true, userEvent: 'input' })
    },
    attach: (files) => viewRef.current?.dispatch({ effects: insertFiles.of(files) }),
    openCode: () => {
      const v = viewRef.current
      if (!v) return false
      const m = /^[ \t]*(```|~~~)/m.exec(v.state.doc.toString())
      const f = m ? fenceAt(v.state, m.index + m[0].length) : null
      if (!f) return false
      openCode({ from: f.from, code: fenceCode(v.state, f), lang: f.info.lang, title: f.info.title })
      return true
    },
  }), [stateFor, session])

  // Aplica uma edição na nota `id`, esteja ela na tela ou guardada numa aba. `false` se a edição não cabe mais.
  const applyTo = useCallback((id: string, make: (state: EditorState) => TransactionSpec | null): boolean => {
    const open = session.view.current?.id === id ? session.view.current.view : null
    const state = open?.state ?? session.states.get(id)
    const spec = state && make(state)
    if (!state || !spec) return false
    if (open) { open.dispatch(spec); return true }
    const tr = state.update(spec)
    session.states.set(id, tr.state)
    if (tr.docChanged) live.current.onChange(id, tr.state.sliceDoc())
    return true
  }, [live, session])
  applyRef.current = applyTo

  // O código do editor ampliado volta ao bloco de onde saiu, na nota de onde saiu.
  const saveCode = (req: CodeEditorRequest & { noteId: string }, code: string) => {
    const saved = applyTo(req.noteId, (state) => {
      const from = findFence(state, req)
      return from === null ? null : fenceCodeSpec(state, from, code)
    })
    if (saved && session.view.current?.id !== req.noteId) toast('Código salvo na nota de origem. Ctrl+Z nela desfaz.', { tone: 'success' })
    return saved
  }

  // Comandos do menu de seleção: agem no editor e deixam o menu onde está (a seleção continua).
  const run = (fn: (v: EditorView) => void) => { const v = viewRef.current; if (v) fn(v) }

  return (
    <div ref={docRef} className={`ds-note-doc ${className ?? ''}`.trim()} data-font={font}>
      <div ref={hostRef} className="ds-note-editor" />
      {selMenu && (
        <SelectionMenu pos={selMenu}
          onFormat={(cmd) => run((v) => COMMANDS[cmd](v))}
          onColor={(kind, c) => run((v) => setColor(v, kind, c))}
          onClose={() => { setSelMenu(null); viewRef.current?.focus() }} />
      )}
      {codeReq && (
        <CodeEditorDialog
          key={`${codeReq.noteId}:${codeReq.from}`}
          lang={codeReq.lang}
          title={codeReq.title}
          code={codeReq.code}
          onSave={(code) => saveCode(codeReq, code)}
          onClose={() => { setCodeReq(null); viewRef.current?.focus() }}
        />
      )}
    </div>
  )
})

// ── menu ao selecionar texto ─────────────────────────────────────────────────────────────────────────────────

/** Onde o menu de seleção fica, em px relativos à folha (`.ds-note-doc`). `below` = não coube acima da seleção. */
interface SelMenuPos { left: number; top: number; below: boolean }

/** Toque (celular/tablet)? Aí o menu de seleção não aparece. Sem `matchMedia` (testes), conta como mouse. */
function isCoarsePointer(): boolean {
  try { return window.matchMedia('(pointer: coarse)').matches } catch { return false }
}

/** Posição do menu: centrado acima da seleção (numa linha só) ou no começo dela; embaixo se não couber em cima. */
function menuPosition(view: EditorView, range: { from: number; to: number }, doc: HTMLElement | null): SelMenuPos {
  // Medir pode falhar (texto ainda não desenhado, ambiente sem layout): o menu aparece no canto da folha em vez de sumir.
  let a: ReturnType<EditorView['coordsAtPos']> = null
  let b: ReturnType<EditorView['coordsAtPos']> = null
  try { a = view.coordsAtPos(range.from, 1); b = view.coordsAtPos(range.to, -1) } catch { /* fica no canto */ }
  if (!doc || !a) return { left: 0, top: 0, below: false }
  const box = doc.getBoundingClientRect()
  const sameLine = !!b && Math.abs(b.top - a.top) < 4
  const x = sameLine && b ? (a.left + b.right) / 2 : a.left
  // ~56px acima da seleção é o espaço do menu; perto do topo da janela ele desce para baixo da seleção.
  const below = a.top < 64
  const half = Math.min(150, box.width / 2)
  return {
    left: Math.min(Math.max(x - box.left, half), box.width - half),
    top: below ? (b ?? a).bottom - box.top : a.top - box.top,
    below,
  }
}

const SEL_BUTTONS: Array<{ cmd: FormatCommand; icon: IconName; label: string }> = [
  { cmd: 'bold', icon: 'bold', label: 'Negrito (Ctrl+B)' },
  { cmd: 'italic', icon: 'italic', label: 'Itálico (Ctrl+I)' },
  { cmd: 'highlight', icon: 'highlight', label: 'Marca-texto (Ctrl+Shift+H)' },
  { cmd: 'code', icon: 'code', label: 'Código (Ctrl+E)' },
  { cmd: 'link', icon: 'link', label: 'Link (Ctrl+Shift+K)' },
]

/**
 * Barrinha que aparece sobre o texto selecionado (como no Notion/Medium): negrito, itálico, marca-texto, código, link e
 * cores. Usa os mesmos comandos da cápsula. Os botões não tiram o foco do texto ao clicar (`mousedown` cancelado).
 */
function SelectionMenu({ pos, onFormat, onColor, onClose }: {
  pos: SelMenuPos
  onFormat: (cmd: FormatCommand) => void
  onColor: (kind: ColorKind, color: NoteColor | null) => void
  onClose: () => void
}) {
  const [colors, setColors] = useState(false)
  const [, redraw] = useState(0)
  const last = lastColor()
  const lastLabel = `Repetir a cor (${last.kind === 'text' ? 'texto' : 'fundo'} ${NOTE_COLOR_LABEL[last.color].toLowerCase()}) · Ctrl+Shift+L`
  // Aplica a cor e força um redesenho (a “última cor” mora fora do React).
  const paint = (kind: ColorKind, c: NoteColor | null) => { onColor(kind, c); redraw((n) => n + 1) }
  // Impede o botão de roubar o foco (a seleção do texto continua).
  const keep = (e: { preventDefault: () => void }) => e.preventDefault()
  return (
    <div className={SELECTION_MENU_CLASS} data-below={pos.below ? 'true' : 'false'} style={{ left: pos.left, top: pos.top }}
      role="toolbar" aria-label="Formatar a seleção"
      onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); if (colors) setColors(false); else onClose() } }}>
      <div className="ds-note-selmenu-bar">
        {SEL_BUTTONS.map((b) => (
          <button key={b.cmd} type="button" className="ds-note-cap-btn" aria-label={b.label} title={b.label} onMouseDown={keep} onClick={() => onFormat(b.cmd)}>
            <Icon name={b.icon} size={16} />
          </button>
        ))}
        <span className="ds-note-cap-sep" aria-hidden="true" />
        <button type="button" className="ds-note-cap-btn" aria-label={lastLabel} title={lastLabel} onMouseDown={keep} onClick={() => paint(last.kind, last.color)}>
          <span className={`ds-note-color-a ${colorClass(last.kind, last.color)}`}>A</span>
        </button>
        <button type="button" className="ds-note-cap-btn" aria-label="Cores do texto e do fundo" title="Cores do texto e do fundo" aria-haspopup="menu" aria-expanded={colors}
          onMouseDown={keep} onClick={() => setColors((v) => !v)}>
          <Icon name="palette" size={16} />
        </button>
      </div>
      {colors && <ColorMenu className="ds-note-selcolors" onClose={() => setColors(false)} onPick={(kind, c) => { setColors(false); paint(kind, c) }} />}
    </div>
  )
}

// ── cápsula de formatação (BIU), para a tela posicionar onde quiser ───────────────────────────────────────────

const BUTTONS: Array<{ cmd: FormatCommand; icon: IconName; label: string } | 'sep'> = [
  { cmd: 'bold', icon: 'bold', label: 'Negrito (Ctrl+B)' },
  { cmd: 'italic', icon: 'italic', label: 'Itálico (Ctrl+I)' },
  { cmd: 'highlight', icon: 'highlight', label: 'Marca-texto (Ctrl+Shift+H)' },
  { cmd: 'code', icon: 'code', label: 'Código (Ctrl+E)' },
  'sep',
  { cmd: 'heading', icon: 'heading', label: 'Título (Ctrl+Alt+2)' },
  { cmd: 'bullet', icon: 'list', label: 'Lista' },
  { cmd: 'task', icon: 'checklist', label: 'Lista de tarefas (Ctrl+Enter marca)' },
  { cmd: 'quote', icon: 'quote', label: 'Citação' },
  { cmd: 'link', icon: 'link', label: 'Link (Ctrl+Shift+K)' },
]

// ── seletor de cores (cor das letras e do fundo, estilo Notion) ──────────────────────────────────────────────────

// Propriedades do menu de cores.
export interface ColorMenuProps {
  /** Escolheu uma cor (ou `null` = "Padrão", tira a cor daquele tipo). */
  onPick: (kind: ColorKind, color: NoteColor | null) => void
  onClose: () => void
  className?: string
}

/**
 * Duas linhas de cores — "Cor do texto" (um "A" pintado) e "Cor do fundo" (um quadradinho pintado) — mais "Padrão"
 * em cada linha. As amostras usam as mesmas classes do editor, então mostram exatamente o tom que vai aparecer no texto
 * (claro ou escuro). Setas andam entre as opções; Esc fecha. Os botões não roubam o foco do texto ao clicar.
 */
export function ColorMenu({ onPick, onClose, className }: ColorMenuProps) {
  const boxRef = useRef<HTMLDivElement>(null)
  // Abriu: o foco vai para a primeira opção (teclado já sai navegando).
  useEffect(() => { boxRef.current?.querySelector<HTMLButtonElement>('button')?.focus({ preventScroll: true }) }, [])
  // Esc fecha; setas andam entre as cores.
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onClose(); return }
    const keys: Record<string, number> = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: NOTE_COLORS.length + 1, ArrowUp: -(NOTE_COLORS.length + 1) }
    if (!(e.key in keys)) return
    e.preventDefault()
    const items = [...(boxRef.current?.querySelectorAll<HTMLButtonElement>('button') ?? [])]
    const i = items.indexOf(document.activeElement as HTMLButtonElement)
    const next = items[Math.min(items.length - 1, Math.max(0, i + keys[e.key]))]
    next?.focus()
  }
  // Uma linha de cores (texto ou fundo).
  const row = (kind: ColorKind, title: string) => (
    <div className="ds-note-colors-row" role="group" aria-label={title}>
      <span className="ds-note-colors-title">{title}</span>
      <div className="ds-note-colors-swatches">
        <button type="button" role="menuitem" className="ds-note-color" aria-label={`${title}: padrão`} title="Padrão"
          onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(kind, null)}>
          {kind === 'text' ? <span className="ds-note-color-a">A</span> : <span className="ds-note-color-sq is-none" />}
        </button>
        {NOTE_COLORS.map((c) => (
          <button key={c} type="button" role="menuitem" className="ds-note-color" aria-label={`${title}: ${NOTE_COLOR_LABEL[c]}`} title={NOTE_COLOR_LABEL[c]}
            onMouseDown={(e) => e.preventDefault()} onClick={() => onPick(kind, c)}>
            {kind === 'text'
              ? <span className={`ds-note-color-a ${colorClass('text', c)}`}>A</span>
              : <span className={`ds-note-color-sq ${colorClass('bg', c)}`} />}
          </button>
        ))}
      </div>
    </div>
  )
  return (
    <div ref={boxRef} className={`ds-note-colors ${className ?? ''}`.trim()} role="menu" aria-label="Cores" onKeyDown={onKeyDown}>
      {row('text', 'Cor do texto')}
      {row('bg', 'Cor do fundo')}
    </div>
  )
}

// Propriedades da cápsula de formatação.
export interface FormatBarProps {
  onFormat: (cmd: FormatCommand) => void
  /** Cores do texto/fundo. Sem isto a cápsula não mostra os botões de cor. */
  onColor?: (kind: ColorKind, color: NoteColor | null) => void
  /** Cápsula aberta (botões visíveis) ou recolhida (só o botão de abrir). */
  open: boolean
  onToggle: () => void
  className?: string
}

/** Cápsula de formatação (negrito, itálico, listas, cores…) que abre e recolhe. */
export function FormatBar({ onFormat, onColor, open, onToggle, className }: FormatBarProps) {
  const [colors, setColors] = useState(false)
  // A "última cor" mora fora do React (commands.ts); este contador só força a cápsula a redesenhar o "A" depois de pintar.
  const [, redraw] = useState(0)
  // Aplica a cor e força um redesenho do “A” da cápsula.
  const paint = (kind: ColorKind, c: NoteColor | null) => { onColor?.(kind, c); redraw((n) => n + 1) }
  const wrapRef = useRef<HTMLDivElement>(null)
  // Menu de cores aberto: clicar fora ou Esc fecha (o Esc não chega a recolher a cápsula).
  useDismissable(wrapRef, () => setColors(false), colors)
  // A cápsula recolheu: o menu de cores vai junto.
  useEffect(() => { if (!open) setColors(false) }, [open])
  // Esc recolhe a cápsula (se o menu de cores não estiver aberto).
  const onKeyDown = (e: KeyboardEvent) => { if (e.key === 'Escape' && open && !colors) onToggle() }
  const last = lastColor()
  const lastLabel = `Repetir a cor (${last.kind === 'text' ? 'texto' : 'fundo'} ${NOTE_COLOR_LABEL[last.color].toLowerCase()}) · Ctrl+Shift+L`
  // A cápsula rola na horizontal quando falta espaço, o que cortaria um menu dentro dela: por isso o menu de cores
  // fica num invólucro de fora (posicionado acima da cápsula), e a classe da tela vai para esse invólucro.
  return (
    <div ref={wrapRef} className={`ds-note-capwrap ${className ?? ''}`.trim()}>
      {colors && onColor && (
        <ColorMenu className="ds-note-capcolors" onClose={() => setColors(false)} onPick={(kind, c) => { setColors(false); paint(kind, c) }} />
      )}
    <div className="ds-note-capsule" role="toolbar" aria-label="Formatação do texto" onKeyDown={onKeyDown}>
      {open && (
        <div className="ds-note-cap-group">
          {BUTTONS.map((b, i) => b === 'sep'
            ? <span key={`s${i}`} className="ds-note-cap-sep" aria-hidden="true" />
            : (
              // mousedown não pode roubar o foco do texto: o comando age na seleção que já existe.
              <button key={b.cmd} type="button" className="ds-note-cap-btn" aria-label={b.label} title={b.label}
                onMouseDown={(e) => e.preventDefault()} onClick={() => onFormat(b.cmd)}>
                <Icon name={b.icon} size={16} />
              </button>
            ))}
          {onColor && (
            <>
              <span className="ds-note-cap-sep" aria-hidden="true" />
              {/* "A" na última cor usada: um clique repete a cor na seleção */}
              <button type="button" className="ds-note-cap-btn" aria-label={lastLabel} title={lastLabel}
                onMouseDown={(e) => e.preventDefault()} onClick={() => paint(last.kind, last.color)}>
                <span className={`ds-note-color-a ${colorClass(last.kind, last.color)}`}>A</span>
              </button>
              <button type="button" className="ds-note-cap-btn" aria-label="Cores do texto e do fundo" title="Cores do texto e do fundo" aria-haspopup="menu" aria-expanded={colors}
                onMouseDown={(e) => e.preventDefault()} onClick={() => setColors((v) => !v)}>
                <Icon name="palette" size={16} />
              </button>
            </>
          )}
        </div>
      )}
      <button type="button" className="ds-note-cap-btn ds-note-cap-toggle" aria-expanded={open} aria-label={open ? 'Recolher formatação' : 'Mostrar formatação'} onClick={onToggle}>
        <Icon name="font" size={16} />
      </button>
    </div>
    </div>
  )
}
