// Comandos de formatação do Caderno (cápsula BIU, atalhos e menu "/"). Todos operam sobre o Markdown cru do
// CodeMirror: nada de modelo próprio de "negrito". Cada função devolve true quando tratou a tecla.

import { EditorSelection, type ChangeSpec, type SelectionRange } from '@codemirror/state'
import type { EditorView } from '@codemirror/view'
import { closeTag, findColorSpans, openTag, type ColorKind, type ColorSpan, type NoteColor } from '../../core/noteColors'

// Devolve o foco ao editor e sinaliza que o comando foi tratado.
const done = (view: EditorView) => { view.focus(); return true }

/** Envolve/desenvolve a seleção com marcadores (`**`, `_`, `==`, `` ` ``). Sem seleção, abre o par e põe o cursor no meio. */
export function toggleWrap(view: EditorView, open: string, close = open): boolean {
  const { state } = view
  const tr = state.changeByRange((range) => {
    const before = state.sliceDoc(Math.max(0, range.from - open.length), range.from)
    const after = state.sliceDoc(range.to, range.to + close.length)
    if (before === open && after === close) {
      return {
        changes: [{ from: range.from - open.length, to: range.from }, { from: range.to, to: range.to + close.length }],
        range: EditorSelection.range(range.from - open.length, range.to - open.length),
      }
    }
    // Do documento, e não `sliceDoc`: aqui cada quebra vale uma posição, também em nota CRLF.
    const text = state.doc.sliceString(range.from, range.to)
    if (text.length >= open.length + close.length && text.startsWith(open) && text.endsWith(close)) {
      const inner = text.slice(open.length, text.length - close.length)
      return { changes: { from: range.from, to: range.to, insert: inner }, range: EditorSelection.range(range.from, range.from + inner.length) }
    }
    return {
      changes: [{ from: range.from, insert: open }, { from: range.to, insert: close }],
      range: EditorSelection.range(range.from + open.length, range.to + open.length),
    }
  })
  view.dispatch(tr, { scrollIntoView: true, userEvent: 'input.format' })
  return done(view)
}

// Aplica uma função geradora de alterações em cada linha única tocada pela seleção.
const forEachSelectedLine = (view: EditorView, fn: (line: { from: number; text: string; number: number }, index: number) => ChangeSpec | null) => {
  const { state } = view
  const seen = new Set<number>()
  const changes: ChangeSpec[] = []
  for (const r of state.selection.ranges) {
    for (let n = state.doc.lineAt(r.from).number; n <= state.doc.lineAt(r.to).number; n++) {
      if (seen.has(n)) continue
      seen.add(n)
      const line = state.doc.line(n)
      const c = fn({ from: line.from, text: line.text, number: n }, seen.size - 1)
      if (c) changes.push(c)
    }
  }
  return changes
}

/** Título H1–H3 na(s) linha(s); repetir o mesmo nível tira o título. */
export function setHeading(view: EditorView, level: 1 | 2 | 3): boolean {
  const changes = forEachSelectedLine(view, (line) => {
    const m = /^(#{1,6})\s+/.exec(line.text)
    const current = m ? m[1].length : 0
    return { from: line.from, to: line.from + (m ? m[0].length : 0), insert: current === level ? '' : `${'#'.repeat(level)} ` }
  })
  view.dispatch({ changes, userEvent: 'input.format' })
  return done(view)
}

// Tipos de lista ou citação suportados pelos comandos de linha.
export type ListKind = 'bullet' | 'task' | 'ordered' | 'quote'
// Expressão que reconhece qualquer marcador de lista ou citação no início da linha.
const MARKER_RE = /^(\s*)(?:[-*+]\s+\[[ xX]\]\s+|[-*+]\s+|\d+[.)]\s+|>\s?)/
// Expressões que identificam cada tipo específico de lista ou citação.
const KIND_RE: Record<ListKind, RegExp> = {
  bullet: /^\s*[-*+]\s+(?!\[[ xX]\])/,
  task: /^\s*[-*+]\s+\[[ xX]\]\s+/,
  ordered: /^\s*\d+[.)]\s+/,
  quote: /^\s*>\s?/,
}

/** Lista, lista de tarefas, numerada ou citação. Todas as linhas já no tipo = remove; senão troca/insere o marcador. */
export function setListKind(view: EditorView, kind: ListKind): boolean {
  const { state } = view
  const lines: string[] = []
  for (const r of state.selection.ranges) {
    for (let n = state.doc.lineAt(r.from).number; n <= state.doc.lineAt(r.to).number; n++) lines.push(state.doc.line(n).text)
  }
  const allIn = lines.length > 0 && lines.every((t) => KIND_RE[kind].test(t))
  const changes = forEachSelectedLine(view, (line, i) => {
    const m = MARKER_RE.exec(line.text)
    const indent = m ? m[1] : /^\s*/.exec(line.text)![0]
    const marker = allIn ? '' : kind === 'bullet' ? '- ' : kind === 'task' ? '- [ ] ' : kind === 'quote' ? '> ' : `${i + 1}. `
    return { from: line.from + indent.length, to: line.from + (m ? m[0].length : indent.length), insert: marker }
  })
  view.dispatch({ changes, userEvent: 'input.format' })
  return done(view)
}

/** Tab / Shift+Tab em item de lista: aninha ou desaninha. Fora de lista devolve false (o Tab segue o foco normal). */
export function nestList(view: EditorView, dir: 1 | -1): boolean {
  const { state } = view
  const rows: string[] = []
  for (const r of state.selection.ranges) {
    for (let n = state.doc.lineAt(r.from).number; n <= state.doc.lineAt(r.to).number; n++) rows.push(state.doc.line(n).text)
  }
  if (!rows.length || !rows.every((t) => MARKER_RE.test(t))) return false
  const changes = forEachSelectedLine(view, (line) => {
    if (dir === 1) return { from: line.from, insert: '  ' }
    const lead = /^( {1,2}|\t)/.exec(line.text)
    return lead ? { from: line.from, to: line.from + lead[0].length } : null
  })
  if (changes.length) view.dispatch({ changes, userEvent: 'input.indent' })
  return true
}

/** `[texto](url)`: com seleção vira o texto do link e seleciona a url; sem seleção cria `[](url)` com o cursor no texto. */
export function insertLink(view: EditorView, url = 'https://'): boolean {
  const { state } = view
  const tr = state.changeByRange((range) => {
    // Do documento, e não `sliceDoc`: aqui cada quebra vale uma posição, também em nota CRLF.
    const text = state.doc.sliceString(range.from, range.to)
    const insert = `[${text}](${url})`
    if (range.empty) return { changes: { from: range.from, insert }, range: EditorSelection.cursor(range.from + 1) }
    const urlFrom = range.from + text.length + 3
    return { changes: { from: range.from, to: range.to, insert }, range: EditorSelection.range(urlFrom, urlFrom + url.length) }
  })
  view.dispatch(tr, { scrollIntoView: true, userEvent: 'input.format' })
  return done(view)
}

/** Cola uma URL sobre texto selecionado e vira link (mesmo gesto do MarkdownEditor do Design System). */
export function pasteUrlAsLink(view: EditorView, clipboard: string): boolean {
  const url = clipboard.trim()
  if (!/^https?:\/\/\S+$/.test(url)) return false
  if (view.state.selection.ranges.every((r) => r.empty)) return false
  return insertLink(view, url)
}

// ── cor do texto e do fundo (estilo Notion) ─────────────────────────────────────────────────────────────────────

/** Última cor aplicada (para "repetir a cor" com um clique ou Ctrl+Shift+L). Vale para a sessão do navegador. */
let last: { kind: ColorKind; color: NoteColor } = { kind: 'text', color: 'red' }
// Retorna a última cor de texto ou fundo aplicada na sessão.
export const lastColor = () => last

/**
 * Pinta a seleção com uma cor da paleta (`kind` = letras ou fundo), troca a cor de um trecho já pintado ou tira a cor
 * (`color = null`). Grava no formato que o Obsidian entende (`<span style="color:#…">` / `<mark style="background:#…">`).
 *
 * - Cursor ou seleção dentro de um trecho já pintado (do mesmo tipo): troca a cor do trecho inteiro (ou tira).
 * - Seleção que pega trechos pintados: junta tudo num trecho só, com a cor nova (ou sem cor).
 * - Cursor fora de qualquer trecho, sem seleção: não faz nada.
 * Seleção em várias linhas vira um trecho por linha (a etiqueta não atravessa a quebra de linha).
 */
export function setColor(view: EditorView, kind: ColorKind, color: NoteColor | null): boolean {
  const { state } = view
  const changes: ChangeSpec[] = []
  // pedaços do texto original que devem ficar selecionados no fim (o texto pintado)
  const keep: Array<[number, number]> = []

  for (const range of state.selection.ranges) {
    for (let n = state.doc.lineAt(range.from).number; n <= state.doc.lineAt(range.to).number; n++) {
      const line = state.doc.line(n)
      const segFrom = Math.max(range.from, line.from) - line.from
      const segTo = Math.min(range.to, line.to) - line.from
      const all = findColorSpans(line.text)
      const same = all.filter((sp) => sp.kind === kind)

      // 1) dentro do texto de UM trecho desse tipo: troca a etiqueta de abertura (ou tira as duas)
      const host = same.find((sp) => segFrom >= sp.innerFrom && segTo <= sp.innerTo)
      if (host) {
        if (color) changes.push({ from: line.from + host.from, to: line.from + host.innerFrom, insert: openTag(kind, color) })
        else changes.push({ from: line.from + host.from, to: line.from + host.innerFrom }, { from: line.from + host.innerTo, to: line.from + host.to })
        keep.push([line.from + host.innerFrom, line.from + host.innerTo])
        continue
      }
      if (segTo <= segFrom) continue

      // 2) trecho escolhido: a seleção, aumentada para não cortar nenhum trecho pintado ao meio (de qualquer tipo,
      //    senão as etiquetas ficariam cruzadas e o arquivo deixaria de ser HTML válido)
      let a = segFrom
      let b = segTo
      for (let grew = true; grew;) {
        grew = false
        for (const sp of all) {
          if (sp.from < b && sp.to > a && (sp.from < a || sp.to > b)) { a = Math.min(a, sp.from); b = Math.max(b, sp.to); grew = true }
        }
      }
      // as etiquetas do mesmo tipo que estão dentro saem (o trecho todo fica com uma cor só)
      const inside: ColorSpan[] = same.filter((sp) => sp.from >= a && sp.to <= b)
      if (!color && inside.length === 0) continue
      if (color) changes.push({ from: line.from + a, insert: openTag(kind, color) })
      for (const sp of inside) {
        changes.push({ from: line.from + sp.from, to: line.from + sp.innerFrom }, { from: line.from + sp.innerTo, to: line.from + sp.to })
      }
      if (color) changes.push({ from: line.from + b, insert: closeTag(kind) })
      keep.push([line.from + a, line.from + b])
    }
  }

  if (color) last = { kind, color }
  if (!changes.length) return done(view)
  const set = state.changes(changes)
  // o texto pintado fica selecionado (dá para trocar de cor de novo sem selecionar outra vez)
  const ranges: SelectionRange[] = keep.map(([f, t]) => EditorSelection.range(set.mapPos(f, 1), set.mapPos(t, -1)))
  view.dispatch({ changes: set, selection: ranges.length ? EditorSelection.create(ranges) : undefined, scrollIntoView: true, userEvent: 'input.format' })
  return done(view)
}

/** Repete a última cor usada na seleção atual (Ctrl+Shift+L e o botão "última cor" da cápsula). */
export function repeatLastColor(view: EditorView): boolean {
  return setColor(view, last.kind, last.color)
}
