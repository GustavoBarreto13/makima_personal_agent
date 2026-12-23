import { isolateHistory } from '@codemirror/commands'
import { search, SearchQuery, setSearchQuery } from '@codemirror/search'
import { Annotation, EditorSelection, EditorState, Prec, StateEffect, StateField, Transaction, type TransactionSpec } from '@codemirror/state'
import { Decoration, EditorView, keymap } from '@codemirror/view'
import { frontmatterRange, type TextEdit } from './frontmatter'

type Projection = { structured: boolean; end: number }
export const setStructuredProperties = StateEffect.define<boolean>()
export const frontmatterWrite = Annotation.define<boolean>()

function endOfFrontmatter(state: EditorState) {
  // O Text do CodeMirror usa uma posição por quebra, inclusive com lineSeparator CRLF.
  if (!state.doc.line(1).text.startsWith('---')) return 0
  return frontmatterRange(state.doc.toString())?.to ?? 0
}

const hidden = StateField.define<Projection>({
  create: state => ({ structured: true, end: endOfFrontmatter(state) }),
  update(value, tr) {
    const toggle = tr.effects.find(effect => effect.is(setStructuredProperties))
    let refresh = tr.docChanged && !value.end
    if (tr.docChanged && value.end) tr.changes.iterChangedRanges(from => { if (from <= value.end) refresh = true })
    return tr.docChanged || toggle
      ? { structured: toggle?.value ?? value.structured, end: refresh ? endOfFrontmatter(tr.state) : value.end }
      : value
  },
})

/** As Propriedades estão no painel (e o YAML oculto no texto)? */
export const isStructured = (state: EditorState): boolean => state.field(hidden, false)?.structured ?? false

export function firstBodyPosition(state: EditorState): number {
  const projection = state.field(hidden, false)
  return projection?.structured ? projection.end : 0
}

const empty = Decoration.none
const decoration = StateField.define({
  create: state => mask(firstBodyPosition(state)),
  update: (value, tr) => {
    const end = firstBodyPosition(tr.state)
    return firstBodyPosition(tr.startState) === end ? value : mask(end)
  },
  provide: field => [
    EditorView.decorations.from(field),
    EditorView.atomicRanges.of(view => view.state.field(field)),
  ],
})

/** Com o YAML à mostra, cada linha do cabeçalho ganha cara de código. */
const yamlLine = Decoration.line({ class: 'nb-yaml' })
const yaml = StateField.define({
  create: () => empty,
  update(value, tr) {
    const now = tr.state.field(hidden)
    if (now === tr.startState.field(hidden, false) && !tr.docChanged) return value
    if (now.structured || !now.end) return empty
    const lines = []
    for (let pos = 0; pos < now.end;) { const line = tr.state.doc.lineAt(pos); lines.push(yamlLine.range(line.from)); pos = line.to + 1 }
    return Decoration.set(lines)
  },
  provide: field => EditorView.decorations.from(field),
})

function mask(end: number) {
  return end ? Decoration.set([Decoration.replace({ block: true, inclusiveStart: true, inclusiveEnd: false }).range(0, end)]) : empty
}

export const frontmatterProjection = [
  hidden,
  decoration,
  yaml,
  search(),
  EditorState.transactionExtender.of(tr => {
    const effect = [...tr.effects].reverse().find(effect => effect.is(setSearchQuery))
    if (!effect) return null
    const query = effect.value
    return { effects: setSearchQuery.of(new SearchQuery({
      ...query,
      test: (match, state, from, to) => from >= firstBodyPosition(state) && (query.test?.(match, state, from, to) ?? true),
    })) }
  }),
  EditorState.transactionFilter.of(tr => {
    const previousEnd = firstBodyPosition(tr.startState)
    if (previousEnd && tr.docChanged && !tr.annotation(frontmatterWrite) && !tr.isUserEvent('undo') && !tr.isUserEvent('redo')) {
      let touches = false
      tr.changes.iterChangedRanges(from => { if (from < previousEnd) touches = true })
      if (touches) return []
      const old = tr.startState.doc
      if (previousEnd === old.length && old.lineAt(previousEnd).length && tr.newDoc.lineAt(previousEnd).to > previousEnd) {
        // Ao começar o corpo após um delimitador sem quebra no EOF, separe os dois
        // na mesma transação da primeira digitação.
        return [tr, { changes: { from: previousEnd, insert: tr.startState.lineBreak }, sequential: true }]
      }
    }
    const end = firstBodyPosition(tr.state)
    const selection = tr.newSelection
    if (end && selection.ranges.some(range => range.from < end)) {
      return [tr, {
        sequential: true,
        // Só acertar o cursor não é um passo do Desfazer. Se o texto também mudou, a edição precisa ficar no histórico.
        annotations: tr.docChanged ? [] : Transaction.addToHistory.of(false),
        selection: EditorSelection.create(selection.ranges.map(range =>
          EditorSelection.range(Math.max(end, range.anchor), Math.max(end, range.head))), selection.mainIndex),
      }]
    }
    return tr
  }),
  Prec.high(keymap.of([{
    key: 'Mod-a',
    run(view) {
      const from = firstBodyPosition(view.state)
      if (!from) return false
      view.dispatch({ selection: { anchor: from, head: view.state.doc.length } })
      return true
    },
  }])),
]

/** Transação de uma operação de Propriedades: um passo só do histórico da nota. `source` é o texto inteiro do estado. */
export function frontmatterEditSpec(state: EditorState, source: string, edits: readonly TextEdit[]): TransactionSpec {
  const position = state.lineBreak === '\n' ? (offset: number) => offset
    : (offset: number) => state.toText(source.slice(0, offset)).length
  return {
    changes: edits.map(({ from, to, insert }) => ({ from: position(from), to: position(to), insert })),
    annotations: [frontmatterWrite.of(true), isolateHistory.of('full'), Transaction.userEvent.of('input.properties')],
  }
}

/** Despacha uma operação de Propriedades, se o texto ainda é o que ela esperava. */
export function dispatchFrontmatterEdits(view: EditorView, expected: string, edits: readonly TextEdit[]) {
  if (view.state.sliceDoc() !== expected) throw new Error('A nota mudou. Revise o campo e tente novamente.')
  if (edits.length) view.dispatch(frontmatterEditSpec(view.state, expected, edits))
}
