// Destaque passageiro de uma linha: quem chega por um sumário vê onde parou, sem mover o cursor nem abrir o teclado.

import { StateEffect, StateField } from '@codemirror/state'
import { Decoration, EditorView, type DecorationSet } from '@codemirror/view'

/** Quanto tempo a linha fica destacada (ms). A cor entra e sai pela transição do tema, que respeita "Reduzir animações". */
export const LANDING_MS = 1600

const setLanding = StateEffect.define<number | null>()
const line = Decoration.line({ class: 'nb-landing' })

export const landingField = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(value, tr) {
    let next = value.map(tr.changes)
    for (const e of tr.effects) if (e.is(setLanding)) next = e.value === null ? Decoration.none : Decoration.set([line.range(tr.state.doc.lineAt(e.value).from)])
    return next
  },
  provide: (field) => EditorView.decorations.from(field),
})

const timers = new WeakMap<EditorView, ReturnType<typeof setTimeout>>()

/** Rola até a posição e destaca a linha por um instante. Cursor, seleção e foco ficam onde estavam. */
export function landOn(view: EditorView, pos: number): void {
  const at = Math.max(0, Math.min(pos, view.state.doc.length))
  clearTimeout(timers.get(view))
  view.dispatch({ effects: [EditorView.scrollIntoView(at, { y: 'start', yMargin: 48 }), setLanding.of(at)] })
  timers.set(view, setTimeout(() => { if (view.dom.isConnected) view.dispatch({ effects: setLanding.of(null) }) }, LANDING_MS))
}
