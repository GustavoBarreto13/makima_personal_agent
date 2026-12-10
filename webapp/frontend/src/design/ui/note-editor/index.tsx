// NoteEditor — editor de Markdown em live preview (CodeMirror 6) do Design System.
// O texto vive DENTRO do EditorState (nunca em useState por tecla): o React só recebe `onChange` com debounce.
// Cada nota guarda o próprio EditorState, então o desfazer e o cursor sobrevivem à troca de nota.
// A camada `design/` nunca chama a rede: a tela entrega os dados do autocomplete e recebe os eventos.

import { EditorView } from '@codemirror/view'
import type { EditorState } from '@codemirror/state'
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, type KeyboardEvent } from 'react'
import { Icon } from '../Icon'
import type { IconName } from '../icons'
import { insertLink, setHeading, setListKind, toggleWrap } from './commands'
import type { CompletionData } from './completions'
import { replaceCardContent } from './blockCards'
import { createNoteState, type EditorActivity } from './editor'
import type { CardKey } from '../../core/noteBlocks'
import type { LivePreviewOptions } from './livePreview'
import './note-editor.css'

export type { AgentInfo, CompletionData, MentionPerson, MentionRef, NoteHit, TemplateHit } from './completions'
export type { EditorActivity } from './editor'
export type { AttachmentView, EmbedInfo, LivePreviewOptions, NoteTarget } from './livePreview'

export interface NoteEditorHandle {
  /** Texto atual (inclui o que ainda não passou pelo debounce). `null` se o editor não está montado. */
  getText: () => string | null
  focus: (atEnd?: boolean) => void
  /** Rola e põe o cursor na posição (sumário). */
  jumpTo: (pos: number) => void
  /** Troca o texto por fora (restaurar versão, conflito resolvido). Não dispara `onChange`. */
  replaceText: (text: string) => void
  /** Aplica um comando de formatação à seleção (cápsula). */
  format: (cmd: FormatCommand) => void
  /** Troca o conteúdo de um cartão dos agentes (o modal salvou). `false` se o cartão não está mais na nota. */
  replaceCard: (key: CardKey, content: string) => boolean
}

export type { CardKey } from '../../core/noteBlocks'

export type FormatCommand = 'bold' | 'italic' | 'highlight' | 'code' | 'heading' | 'bullet' | 'task' | 'quote' | 'link'

export interface NoteEditorProps {
  /** Identifica a nota: trocar o id guarda o estado da anterior e abre (ou cria) o da nova. */
  noteId: string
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
  debounceMs?: number
  /** `serif` usa a fonte editorial do Design System no corpo do texto. */
  font?: 'sans' | 'serif'
  /**
   * Põe o cursor no editor ao abrir: `true` = no fim do texto; `'title'` = seleciona o texto do `# Título` da primeira
   * linha (nota recém-criada com "Sem título": é só começar a digitar que o título é trocado).
   */
  autoFocus?: boolean | 'title'
  className?: string
}

/**
 * Coloca o cursor onde a pessoa vai escrever. Com `'title'` e a primeira linha sendo `# Algo`, seleciona "Algo" (o que
 * vier depois do `# `); em qualquer outro caso, cursor no fim do texto.
 */
function placeCursor(view: EditorView, mode: true | 'title') {
  const first = view.state.doc.line(1)
  const m = mode === 'title' ? /^(#\s+)(.*\S)\s*$/.exec(first.text) : null
  if (m) view.dispatch({ selection: { anchor: first.from + m[1].length, head: first.from + m[1].length + m[2].length } })
  else view.dispatch({ selection: { anchor: view.state.doc.length } })
  view.focus()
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
  const states = useRef(new Map<string, EditorState>())
  const currentId = useRef(noteId)
  // Props de vida longa entram por ref: o EditorState nunca pode ficar com uma função velha.
  const live = useRef(props)
  live.current = props
  const initialRef = useRef(initialText)
  initialRef.current = initialText

  const stateFor = useCallback((id: string, text: string): EditorState => {
    // Estado guardado só vale se o texto ainda é o da nota (a nota pode ter mudado em outro lugar desde a última vez).
    const cached = states.current.get(id)
    if (cached && cached.doc.toString() === text) return cached
    return createNoteState(text, {
      tooltipParent: live.current.tooltipParent ?? undefined,
      debounceMs: live.current.debounceMs,
      cards: live.current.cards ? { onEdit: (k, i) => live.current.cards?.onEdit(k, i) } : undefined,
      onType: () => live.current.onType?.(),
      onActivity: (e) => live.current.onActivity?.(e),
      onDoc: (t) => live.current.onChange(id, t),
      onAttach: live.current.onAttach ? (f) => live.current.onAttach?.(f) ?? Promise.resolve(null) : undefined,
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
  }, [])

  useEffect(() => {
    const parent = hostRef.current
    if (!parent) return
    const view = new EditorView({ parent, state: stateFor(currentId.current, initialRef.current) })
    viewRef.current = view
    if (autoFocus) placeCursor(view, autoFocus)
    const map = states.current
    return () => { map.set(currentId.current, view.state); view.destroy(); viewRef.current = null }
    // O editor monta uma vez; a troca de nota é o efeito abaixo.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stateFor])

  useEffect(() => {
    const view = viewRef.current
    if (!view || currentId.current === noteId) return
    states.current.set(currentId.current, view.state)
    currentId.current = noteId
    view.setState(stateFor(noteId, initialRef.current))
    if (live.current.autoFocus) placeCursor(view, live.current.autoFocus)
  }, [noteId, stateFor])

  useImperativeHandle(ref, () => ({
    getText: () => viewRef.current?.state.doc.toString() ?? null,
    focus: (atEnd) => {
      const v = viewRef.current
      if (!v) return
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
    replaceText: (text) => {
      const v = viewRef.current
      if (!v) return
      states.current.delete(currentId.current)
      v.setState(stateFor(currentId.current, text))
    },
    format: (cmd) => { const v = viewRef.current; if (v) COMMANDS[cmd](v) },
    replaceCard: (key, content) => { const v = viewRef.current; return v ? replaceCardContent(v, key, content) : false },
  }), [stateFor])

  return <div className={`ds-note-doc ${className ?? ''}`.trim()} data-font={font}><div ref={hostRef} className="ds-note-editor" /></div>
})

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

export interface FormatBarProps {
  onFormat: (cmd: FormatCommand) => void
  /** Cápsula aberta (botões visíveis) ou recolhida (só o botão de abrir). */
  open: boolean
  onToggle: () => void
  className?: string
}

export function FormatBar({ onFormat, open, onToggle, className }: FormatBarProps) {
  const onKeyDown = (e: KeyboardEvent) => { if (e.key === 'Escape' && open) onToggle() }
  return (
    <div className={`ds-note-capsule ${className ?? ''}`.trim()} role="toolbar" aria-label="Formatação do texto" onKeyDown={onKeyDown}>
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
        </div>
      )}
      <button type="button" className="ds-note-cap-btn ds-note-cap-toggle" aria-expanded={open} aria-label={open ? 'Recolher formatação' : 'Mostrar formatação'} onClick={onToggle}>
        <Icon name="font" size={16} />
      </button>
    </div>
  )
}
