// Quebra de linha original da nota. O arquivo pode vir do Windows (CRLF) ou misturar as duas quebras, e editar uma linha
// não pode reescrever as outras. No editor toda quebra ocupa uma posição só; quem devolve o texto usa `state.sliceDoc()`.

import { EditorSelection, EditorState, RangeSet, StateField, Text, Transaction, type Extension } from '@codemirror/state'
import { Decoration, EditorView } from '@codemirror/view'

/** Nota toda em CRLF: o editor lê e devolve CRLF. */
const windows: Extension = [
  EditorState.lineSeparator.of('\r\n'),
  // Colar e os comandos do editor inserem `\n`; sem a divisão, a quebra viraria um caractere no meio da linha.
  EditorState.transactionFilter.of((tr) => {
    const changes: { from: number; to: number; insert: Text }[] = []
    let split = false
    tr.changes.iterChanges((from, to, _a, _b, text) => {
      const lines = text.toJSON().flatMap((l) => l.split('\n'))
      if (lines.length !== text.lines) split = true
      changes.push({ from, to, insert: Text.of(lines) })
    })
    if (!split) return tr
    return { changes, selection: tr.selection, effects: tr.effects, scrollIntoView: tr.scrollIntoView, userEvent: tr.annotation(Transaction.userEvent) }
  }),
]

// Nota mista: vale LF, e o CR de cada linha CRLF fica guardado no fim dela. Os dois juntos são uma quebra só: o cursor
// nunca para entre eles (o que fosse digitado ali deixaria o CR no meio da linha) e apagar a quebra leva os dois.
const pair = Decoration.mark({})
const crlfPairs = (doc: Text) => {
  const found = []
  for (let n = 1; n < doc.lines; n++) { const { text, to } = doc.line(n); if (text.endsWith('\r')) found.push(pair.range(to - 1, to + 1)) }
  return RangeSet.of(found)
}
const beforeBreak = (doc: Text, pos: number) => {
  const line = doc.lineAt(pos)
  return pos === line.to && line.number < doc.lines && line.text.endsWith('\r') ? pos - 1 : pos
}
const mixed: Extension = [
  EditorState.lineSeparator.of('\n'),
  StateField.define({
    create: (state) => crlfPairs(state.doc),
    update: (value, tr) => (tr.docChanged ? crlfPairs(tr.state.doc) : value),
    provide: (field) => EditorView.atomicRanges.of((view) => view.state.field(field)),
  }),
  EditorState.transactionFilter.of((tr) => {
    const { newDoc: doc, newSelection: now } = tr
    const fix = (pos: number) => beforeBreak(doc, pos)
    if (now.ranges.every((r) => fix(r.anchor) === r.anchor && fix(r.head) === r.head)) return tr
    return [tr, { sequential: true, selection: EditorSelection.create(now.ranges.map((r) => EditorSelection.range(fix(r.anchor), fix(r.head))), now.mainIndex) }]
  }),
]

/** Extensão que faz `state.sliceDoc()` devolver o texto com as quebras que ele tinha. */
export function lineEnding(doc: string): Extension {
  if (!doc.includes('\r')) return []
  return /(^|[^\r])\n|\r(?!\n)/.test(doc) ? mixed : windows
}

/**
 * Troca as linhas de `from` a `to` por `next`, mexendo só no que mudou: as linhas iguais ficam como estão, com a quebra
 * delas, e as novas herdam a da linha que substituem. `next` vem de outro editor, que não conhece a quebra da nota.
 */
export function replaceLines(doc: Text, from: number, to: number, next: string): { from: number; to: number; insert: string }[] {
  const text = doc.sliceString(from, to)
  const old = text.split('\n')
  const lines = next.split(/\r?\n/)
  const same = (a: string, b: string) => a.replace(/\r$/, '') === b
  const short = Math.min(old.length, lines.length)
  let head = 0
  while (head < short && same(old[head], lines[head])) head++
  let tail = 0
  while (tail < short - head && same(old[old.length - 1 - tail], lines[lines.length - 1 - tail])) tail++
  const middle = lines.slice(head, lines.length - tail).map((line, i) => {
    // Linha a mais: vale a quebra da última substituída, ou a da linha de cima.
    const model = old[Math.min(head + i, Math.max(head, old.length - tail - 1))] ?? old[head - 1] ?? ''
    return model.endsWith('\r') ? `${line}\r` : line
  })
  const result = [...old.slice(0, head), ...middle, ...old.slice(old.length - tail)].join('\n')
  if (result === text) return []
  const max = Math.min(text.length, result.length)
  let a = 0
  while (a < max && text[a] === result[a]) a++
  let b = 0
  while (b < max - a && text[text.length - 1 - b] === result[result.length - 1 - b]) b++
  return [{ from: from + a, to: to - b, insert: result.slice(a, result.length - b) }]
}
