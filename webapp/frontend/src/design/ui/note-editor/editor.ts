// Montagem do CodeMirror 6 do Caderno. O texto da nota vive DENTRO do EditorState (nunca em useState por tecla);
// o React só recebe o texto com debounce. Cada nota guarda o próprio EditorState, então o desfazer sobrevive à troca.

import { defaultKeymap, history, historyKeymap } from '@codemirror/commands'
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { EditorState, Prec, type Extension } from '@codemirror/state'
import { EditorView, keymap, placeholder, tooltips } from '@codemirror/view'
import { insertLink, nestList, pasteUrlAsLink, setHeading, toggleWrap } from './commands'
import { notebookCompletions, type CompletionData } from './completions'
import { livePreview, toggleTaskAt, type LivePreviewOptions } from './livePreview'

export interface EditorActivity { kind: 'edit' | 'move' | 'blur'; line: string }

export interface NoteStateConfig {
  preview: LivePreviewOptions
  data: CompletionData
  /** Texto da nota, com debounce (padrão 600 ms) e só se mudou. Recebe o texto do estado que gerou a edição. */
  onDoc: (text: string) => void
  /** Chamado em toda edição (barato): alimenta o "chrome que desaparece" enquanto se digita. */
  onType: () => void
  /**
   * O que o usuário está fazendo no texto, com a linha onde o cursor está: `edit` (digitou), `move` (só moveu o cursor)
   * ou `blur` (o editor perdeu o foco). A tela usa isso para saber quando o `# Título` "assentou".
   */
  onActivity?: (e: EditorActivity) => void
  debounceMs?: number
  /** Onde ancorar o menu de autocomplete. Precisa ficar FORA de qualquer ancestral com `transform` (o modo foco usa um). */
  tooltipParent?: HTMLElement
}

const formatKeymap = keymap.of([
  { key: 'Mod-b', run: (v) => toggleWrap(v, '**') },
  { key: 'Mod-i', run: (v) => toggleWrap(v, '_') },
  { key: 'Mod-e', run: (v) => toggleWrap(v, '`') },
  { key: 'Mod-Shift-h', run: (v) => toggleWrap(v, '==') },
  // Ctrl+K é a paleta de comandos do app; o link do editor fica em Ctrl+Shift+K.
  { key: 'Mod-Shift-k', run: (v) => insertLink(v) },
  { key: 'Mod-Alt-1', run: (v) => setHeading(v, 1) },
  { key: 'Mod-Alt-2', run: (v) => setHeading(v, 2) },
  { key: 'Mod-Alt-3', run: (v) => setHeading(v, 3) },
  { key: 'Mod-Enter', run: (v) => toggleTaskAt(v, v.state.selection.main.head) },
  { key: 'Tab', run: (v) => nestList(v, 1) },
  { key: 'Shift-Tab', run: (v) => nestList(v, -1) },
])

export function createNoteState(doc: string, cfg: NoteStateConfig): EditorState {
  let timer: ReturnType<typeof setTimeout> | undefined
  let latest: EditorState | null = null
  const flush = () => { timer = undefined; if (latest) cfg.onDoc(latest.doc.toString()) }

  const extensions: Extension[] = [
    history(),
    EditorView.lineWrapping,
    markdown({ base: markdownLanguage }),
    livePreview(cfg.preview),
    notebookCompletions(cfg.data),
    ...(cfg.tooltipParent ? [tooltips({ parent: cfg.tooltipParent, position: 'absolute' })] : []),
    placeholder('Comece a escrever…'),
    Prec.high(formatKeymap),
    keymap.of([...defaultKeymap, ...historyKeymap]),
    EditorView.contentAttributes.of({ 'aria-label': 'Texto da nota', spellcheck: 'true', lang: 'pt-BR', autocapitalize: 'sentences' }),
    EditorView.domEventHandlers({
      paste(event, view) {
        const text = event.clipboardData?.getData('text/plain') ?? ''
        if (!pasteUrlAsLink(view, text)) return false
        event.preventDefault()
        return true
      },
    }),
    EditorView.domEventHandlers({
      blur(_e, view) {
        cfg.onActivity?.({ kind: 'blur', line: view.state.doc.lineAt(view.state.selection.main.head).text })
        return false
      },
    }),
    EditorView.updateListener.of((u) => {
      if (cfg.onActivity && (u.docChanged || u.selectionSet)) {
        cfg.onActivity({ kind: u.docChanged ? 'edit' : 'move', line: u.state.doc.lineAt(u.state.selection.main.head).text })
      }
      if (!u.docChanged) return
      cfg.onType()
      latest = u.state
      if (timer !== undefined) clearTimeout(timer)
      timer = setTimeout(flush, cfg.debounceMs ?? 600)
    }),
  ]
  return EditorState.create({ doc, extensions })
}
