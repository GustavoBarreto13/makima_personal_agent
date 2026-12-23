// Testes do bloco de código do Caderno, só com EditorState (sem DOM): medir o bloco, decorar (cabeçalho, números,
// recolhido) e colar código. O que depende do DOM (widgets, teclado) é visto na tela.
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { ensureSyntaxTree } from '@codemirror/language'
import { EditorState, type TransactionSpec } from '@codemirror/state'
import type { Decoration, EditorView } from '@codemirror/view'
import type { Range } from '@codemirror/state'
import { describe, expect, it } from 'vitest'
import { codeFoldField, decorateFence, fenceAt, fenceCode, fenceCodeSpec, findFence, measureFence, pasteAsCodeBlock, type FenceSink } from './codeBlock'

const DOC = ['# Título', '', '```sql title="gastos.sql" {2}', 'select 1', 'from gastos', '```', '', 'texto depois'].join('\n')

function stateOf(doc: string, anchor = 0): EditorState {
  const s = EditorState.create({ doc, selection: { anchor }, extensions: [markdown({ base: markdownLanguage }), codeFoldField] })
  ensureSyntaxTree(s, s.doc.length, 2000)
  return s
}

/** Um "editor" mínimo: guarda o estado e aplica o que `dispatch` pedir (o suficiente para `pasteAsCodeBlock`). */
function fakeView(doc: string, anchor: number) {
  let state = stateOf(doc, anchor)
  const view = { get state() { return state }, dispatch(spec: TransactionSpec) { state = state.update(spec).state } }
  return view as unknown as EditorView & { state: EditorState }
}

const spec = (r: Range<Decoration>) => r.value.spec as { class?: string; widget?: object; block?: boolean; attributes?: Record<string, string> }

function decorate(doc: string, anchor: number) {
  const state = stateOf(doc, anchor)
  const sink: FenceSink = { deco: [], hidden: [] }
  const f = fenceAt(state, doc.indexOf('select'))
  const touches = (a: number, b: number) => state.selection.ranges.some((r) => r.from <= b && r.to >= a)
  decorateFence(state, f!.from, f!.to, touches, sink)
  return sink
}

describe('measureFence / fenceAt', () => {
  it('mede o bloco: linhas, info e código', () => {
    const state = stateOf(DOC)
    const f = fenceAt(state, DOC.indexOf('select'))!
    expect(f.openLine).toBe(3)
    expect(f.bodyLast).toBe(5)
    expect(f.closes).toBe(true)
    expect(f.info).toMatchObject({ lang: 'sql', title: 'gastos.sql', highlight: [2] })
    expect(fenceCode(state, f)).toBe('select 1\nfrom gastos')
  })

  it('fora de um bloco não acha nada', () => {
    expect(fenceAt(stateOf(DOC), DOC.indexOf('texto depois'))).toBeNull()
  })

  it('bloco sem fechamento vai até o fim', () => {
    const doc = '```py\nprint(1)\nprint(2)'
    const state = stateOf(doc)
    const f = fenceAt(state, doc.indexOf('print'))!
    expect(f.closes).toBe(false)
    expect(fenceCode(state, f)).toBe('print(1)\nprint(2)')
    expect(measureFence(state, f.from, f.to)?.bodyLast).toBe(3)
  })
})

describe('decorateFence', () => {
  it('põe o cabeçalho no lugar da abertura, numera as linhas e destaca a 2ª', () => {
    const { deco } = decorate(DOC, 0)
    expect(deco.filter((r) => spec(r).widget).length).toBe(1)
    const codeLines = deco.filter((r) => spec(r).class?.includes('nb-codeline'))
    expect(codeLines.map((r) => spec(r).attributes?.['data-ln'])).toEqual(['1', '2'])
    expect(codeLines.map((r) => !!spec(r).class?.includes('nb-code-hl'))).toEqual([false, true])
  })

  it('esconde a cerca de fechamento quando o cursor está longe', () => {
    const { deco } = decorate(DOC, 0)
    expect(deco.some((r) => spec(r).class?.includes('nb-fence-close-hidden'))).toBe(true)
  })

  it('mostra a cerca crua com o cursor na linha de abertura', () => {
    const { deco } = decorate(DOC, DOC.indexOf('```sql') + 2)
    expect(deco.filter((r) => spec(r).widget).length).toBe(0)
  })

  it('`fold` na info-string começa recolhido, com uma faixa no lugar do código', () => {
    const doc = ['```sql fold', 'select 1', 'from x', '```', '', 'fim'].join('\n')
    const { deco } = decorate(doc, doc.indexOf('fim'))
    const folded = deco.filter((r) => spec(r).block)
    expect(folded.length).toBe(1)
    expect(deco.some((r) => spec(r).class?.includes('nb-codeline'))).toBe(false)
  })

  it('com o cursor dentro do código, o bloco recolhido abre sozinho', () => {
    const doc = ['```sql fold', 'select 1', '```'].join('\n')
    const { deco } = decorate(doc, doc.indexOf('select') + 2)
    expect(deco.some((r) => spec(r).block)).toBe(false)
    expect(deco.some((r) => spec(r).class?.includes('nb-codeline'))).toBe(true)
  })
})

describe('pasteAsCodeBlock', () => {
  const SQL = 'SELECT id, nome\nFROM pessoas\nWHERE ativo = true'

  it('código colado fora de bloco vira bloco com a linguagem', () => {
    const view = fakeView('antes\n', 6)
    expect(pasteAsCodeBlock(view, SQL)).toBe(true)
    expect(view.state.doc.toString()).toBe('antes\n```sql\n' + SQL + '\n```\n')
  })

  it('o "Desfazer" do aviso devolve o texto como foi colado', () => {
    const view = fakeView('', 0)
    let undo: (() => void) | undefined
    pasteAsCodeBlock(view, SQL, (_m, u) => { undo = u })
    undo?.()
    expect(view.state.doc.toString()).toBe(SQL)
  })

  it('prosa, seleção e colagem dentro de bloco seguem o caminho normal', () => {
    expect(pasteAsCodeBlock(fakeView('', 0), 'Uma frase.\nOutra frase simples.')).toBe(false)
    const inside = '```sql\n\n```'
    expect(pasteAsCodeBlock(fakeView(inside, 7), SQL)).toBe(false)
    const withSel = EditorState.create({ doc: 'abc', selection: { anchor: 0, head: 3 } })
    expect(withSel.selection.main.empty).toBe(false)
  })
})

describe('editor ampliado: devolver o código ao bloco', () => {
  const save = (doc: string, code: string) => {
    const state = stateOf(doc)
    return state.update(fenceCodeSpec(state, doc.indexOf('```'), code)!).state.doc.toString()
  }

  it('crases dentro do código aumentam a cerca em vez de partir o bloco', () => {
    const out = save(DOC, 'a\n```\nb')
    expect(out).toContain('````sql title="gastos.sql" {2}\na\n```\nb\n````\n\ntexto depois')
    const back = stateOf(out)
    expect(fenceCode(back, fenceAt(back, out.indexOf('\na\n') + 1)!)).toBe('a\n```\nb')
  })

  it('código comum e bloco vazio mantêm a cerca de três', () => {
    expect(save(DOC, 'x')).toContain('```sql title="gastos.sql" {2}\nx\n```\n')
    expect(save('```py\n```\n', 'x')).toBe('```py\nx\n```\n')
  })

  it('acha o bloco que andou; não confunde com outro que começa no mesmo lugar', () => {
    const req = { from: DOC.indexOf('```'), code: 'select 1\nfrom gastos', lang: 'sql' }
    expect(findFence(stateOf(DOC), req)).toBe(req.from)
    expect(findFence(stateOf(`acima\n${DOC}`), req)).toBe(req.from + 6)
    expect(findFence(stateOf(DOC.replace('select 1', 'select 9')), req)).toBeNull()
  })
})
