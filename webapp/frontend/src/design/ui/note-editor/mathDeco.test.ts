// Testes das fórmulas no editor (só EditorState): o que vira fórmula e o que NÃO vira (valores em reais, código).
import { EditorState, type Range } from '@codemirror/state'
import type { Decoration } from '@codemirror/view'
import { describe, expect, it } from 'vitest'
import { decorateMath } from './mathDeco'

function run(doc: string, anchor = 0) {
  const state = EditorState.create({ doc, selection: { anchor } })
  const sink = { deco: [] as Range<Decoration>[], hidden: [] as Range<Decoration>[] }
  decorateMath(state, (a, b) => state.selection.ranges.some((r) => r.from <= b && r.to >= a), () => false, sink)
  return sink.deco.map((r) => ({ from: r.from, to: r.to, block: !!(r.value.spec as { block?: boolean }).block }))
}

describe('decorateMath', () => {
  it('fórmula inline entre $…$', () => {
    const d = run('A área é $\\pi r^2$ ok')
    expect(d).toHaveLength(1)
    expect(d[0].block).toBe(false)
  })
  it('valores em reais não são fórmula', () => {
    expect(run('Custa R$5 ou $5 e $6 no total')).toHaveLength(0)
  })
  it('bloco $$ em várias linhas', () => {
    const d = run('antes\n$$\nx^2 + y^2\n$$\ndepois', 0)
    expect(d).toHaveLength(1)
    expect(d[0].block).toBe(true)
  })
  it('com o cursor na fórmula, aparece o texto cru', () => {
    expect(run('A área é $\\pi r^2$ ok', 12)).toHaveLength(0)
  })
  it('$$ sem fechamento não vira nada', () => {
    expect(run('$$\nx')).toHaveLength(0)
  })
})
