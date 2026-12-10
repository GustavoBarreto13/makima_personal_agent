// Fórmulas no editor: `$$ … $$` (bloco, em várias linhas ou numa só) e `$…$` (no meio do texto). Viram a fórmula
// desenhada (KaTeX, baixado só quando aparece a primeira) e voltam ao texto cru quando o cursor encosta nelas.

import type { EditorState, Range } from '@codemirror/state'
import { Decoration, EditorView, WidgetType } from '@codemirror/view'
import { renderMath } from './richRender'

class MathWidget extends WidgetType {
  constructor(readonly tex: string, readonly display: boolean) { super() }
  eq(o: MathWidget) { return o.tex === this.tex && o.display === this.display }
  toDOM(view: EditorView) {
    const el = document.createElement(this.display ? 'div' : 'span')
    el.className = `nb-math${this.display ? ' nb-math-block' : ''}`
    el.setAttribute('role', 'math')
    el.setAttribute('aria-label', this.tex)
    el.textContent = this.tex
    el.classList.add('nb-math-pending')
    void renderMath(this.tex, this.display).then((html) => { el.classList.remove('nb-math-pending'); el.innerHTML = html }).catch(() => { /* fica o texto cru */ })
    el.addEventListener('mousedown', (e) => {
      e.preventDefault()
      view.dispatch({ selection: { anchor: Math.min(view.posAtDOM(el) + (this.display ? 3 : 1), view.state.doc.length) }, scrollIntoView: true })
      view.focus()
    })
    return el
  }
  ignoreEvent() { return true }
}

/** `$…$` sem espaço junto dos `$` e sem letra/dígito colado fora: "R$5 e R$6" e "$5 e $6" NÃO são fórmula. */
const INLINE_RE = /(?<![\\$\w])\$(?!\s)([^$\n]+?)(?<!\s)\$(?![\w$])/g

export interface MathSink { deco: Range<Decoration>[]; hidden: Range<Decoration>[] }

/** Acha as fórmulas do texto e põe a versão desenhada onde o cursor não está. `inCode` pula código e tabelas. */
export function decorateMath(state: EditorState, touches: (a: number, b: number) => boolean, inCode: (pos: number) => boolean, sink: MathSink) {
  const doc = state.doc
  const blocks: Array<[number, number]> = []
  const put = (from: number, to: number, w: MathWidget, block: boolean) => {
    if (touches(from, to)) return
    const r = Decoration.replace({ widget: w, block }).range(from, to)
    sink.deco.push(r)
    sink.hidden.push(r)
  }
  for (let n = 1; n <= doc.lines; n++) {
    const line = doc.line(n)
    if (!line.text.includes('$$') || inCode(line.from)) continue
    const single = /^\s*\$\$(.+)\$\$\s*$/.exec(line.text)
    if (single) { blocks.push([line.from, line.to]); put(line.from, line.to, new MathWidget(single[1].trim(), true), true); continue }
    if (!/^\s*\$\$\s*$/.test(line.text)) continue
    // `$$` sozinho abre; o próximo `$$` sozinho fecha (sem fechar, não é fórmula).
    for (let m = n + 1; m <= doc.lines; m++) {
      if (!/^\s*\$\$\s*$/.test(doc.line(m).text)) continue
      const tex = state.sliceDoc(doc.line(n + 1 <= m - 1 ? n + 1 : n).from, doc.line(m).from).trim().replace(/^\$\$/, '').trim()
      blocks.push([line.from, doc.line(m).to])
      if (m > n + 1) put(line.from, doc.line(m).to, new MathWidget(tex, true), true)
      n = m
      break
    }
  }
  for (let n = 1; n <= doc.lines; n++) {
    const line = doc.line(n)
    if (!line.text.includes('$') || blocks.some(([a, b]) => line.from >= a && line.to <= b)) continue
    for (const m of line.text.matchAll(INLINE_RE)) {
      const from = line.from + (m.index ?? 0)
      const to = from + m[0].length
      if (inCode(from)) continue
      put(from, to, new MathWidget(m[1], false), false)
    }
  }
}
