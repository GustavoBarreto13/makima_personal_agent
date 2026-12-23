// Liga o painel de Propriedades ao editor de cada nota (spec 090, H4). O cabeçalho YAML continua no texto da nota: aqui
// ficam o que o painel lembra por aba, o aviso de que o cabeçalho mudou e a volta de cada edição.

import { undo } from '@codemirror/commands'
import type { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import type { EditorSetup, NoteEditorSession } from '../../../design/ui/note-editor'
import { applyTextEdits, frontmatterRange, type TextEdit } from './frontmatter'
import { readPropertyDraft, writePropertyDraft, type FieldDrafts } from './propertyDrafts'
import { dispatchFrontmatterEdits, firstBodyPosition, frontmatterEditSpec, frontmatterProjection, isStructured, setStructuredProperties } from './frontmatterEditor'

export interface PropertiesPanel {
  collapsed: boolean
  adding: boolean
  /** `changed` guarda o rascunho na sessão, para ele voltar depois de recarregar a página. */
  draft: { key: string; value: string; fields: FieldDrafts; changed: () => void }
}

/** Desfaz uma edição do painel. Devolve o texto novo da nota, ou `null` se as propriedades já mudaram depois. */
export type PropertiesUndo = () => string | null

/** Cabeçalho YAML do texto, com os `---`; vazio se não há. */
export const header = (text: string) => text.slice(0, frontmatterRange(text)?.to ?? 0)

export class NoteProperties {
  readonly panels = new Map<string, PropertiesPanel>()
  /** A tela montada escuta aqui: os estados guardados do editor vivem mais do que ela. */
  readonly live: { current: ((text: string) => void) | null } = { current: null }
  readonly setup: EditorSetup = {
    extensions: [frontmatterProjection, EditorView.updateListener.of((u) => {
      // Digitar no corpo não redesenha o painel. Só o cabeçalho interessa, e ele começa na primeira linha.
      if (!u.docChanged || ![u.startState, u.state].some((s) => s.doc.line(1).text.startsWith('---'))) return
      const text = u.state.sliceDoc()
      if (header(text) !== header(u.startState.sliceDoc()) || !isStructured(u.state)) this.live.current?.(text)
    })],
    start: firstBodyPosition,
  }

  constructor(private readonly editor: NoteEditorSession, private readonly account = '') {}

  panel(id: string): PropertiesPanel {
    const panel = this.panels.get(id)
    if (panel) return panel
    const { adding, ...kept } = readPropertyDraft(this.account, id)
    const fresh: PropertiesPanel = { collapsed: false, adding, draft: { ...kept, changed: () => writePropertyDraft(this.account, id, { ...fresh.draft, adding: fresh.adding }) } }
    this.panels.set(id, fresh)
    return fresh
  }

  private view(id: string): EditorView | null {
    const cur = this.editor.view.current
    return cur?.id === id ? cur.view : null
  }

  private state(id: string): EditorState | undefined {
    return this.view(id)?.state ?? this.editor.states.get(id)
  }

  /** O YAML está à mostra no editor? */
  sourceOpen(id: string): boolean {
    const state = this.state(id)
    return !!state && !isStructured(state)
  }

  /** Alterna entre o painel e o YAML no próprio texto. Não muda a nota. */
  showSource(id: string, source: boolean): void {
    const view = this.view(id)
    if (!view) return
    view.dispatch({ effects: setStructuredProperties.of(!source), ...(source ? { selection: { anchor: 0 }, scrollIntoView: true } : {}) })
    view.focus()
  }

  /**
   * Aplica a edição do painel como um passo só do histórico e devolve como desfazê-la.
   * `seen` é o texto em que o painel calculou a edição: o corpo pode ter mudado desde então, o cabeçalho não.
   */
  edit(id: string, seen: string, edits: readonly TextEdit[]): PropertiesUndo {
    const view = this.view(id)
    const now = view?.state.sliceDoc()
    if (!view || now === undefined || (now !== seen && (!header(seen) || header(now) !== header(seen)))) {
      throw new Error('A nota mudou. Revise o campo e tente novamente.')
    }
    dispatchFrontmatterEdits(view, now, edits)
    const done = view.state.doc
    const after = applyTextEdits(now, edits)
    // Cada trecho novo, com o texto que estava no lugar dele.
    let shift = 0
    const back = [...edits].sort((a, b) => a.from - b.from).map(({ from, to, insert }) => {
      const at = from + shift
      shift += insert.length - (to - from)
      return { from: at, to: at + insert.length, insert: now.slice(from, to) }
    })
    const touched = after.slice(0, Math.max(header(after).length, ...back.map((e) => e.to)))
    return () => {
      const open = this.view(id)
      // Ainda é a última ação: o Desfazer do editor também devolve o cursor.
      if (open?.state.doc.eq(done) && undo(open)) return open.state.sliceDoc()
      const state = this.state(id)
      const text = state?.sliceDoc()
      if (!state || text === undefined || !text.startsWith(touched) || header(text) !== header(after)) return null
      if (open) dispatchFrontmatterEdits(open, text, back)
      else this.editor.states.set(id, state.update(frontmatterEditSpec(state, text, back)).state)
      return applyTextEdits(text, back)
    }
  }
}
