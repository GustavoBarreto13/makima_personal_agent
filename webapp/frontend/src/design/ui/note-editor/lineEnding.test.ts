// @vitest-environment jsdom
// Quebra de linha original (spec 090, YML-04). A prova é sempre a mesma: um gesto numa nota do Windows (CRLF) tem de dar
// o texto que ele daria numa nota LF, só com a outra quebra; e o Desfazer devolve a nota byte a byte.
import { deleteCharBackward, deleteCharForward, cursorCharRight, insertNewline, redo, undo } from '@codemirror/commands'
import { ensureSyntaxTree } from '@codemirror/language'
import { EditorSelection, type TransactionSpec } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { mockLayoutApis, mockMatchMedia } from '../../test-utils'
import { cardInner, findCards, planMove } from '../../core/noteBlocks'
import { replaceCardContent } from './blockCards'
import { fenceAt, fenceCode, fenceCodeSpec, pasteAsCodeBlock, setFenceInfo } from './codeBlock'
import { insertLink, nestList, setColor, setHeading, setListKind, toggleWrap } from './commands'
import { applyCommand, completionSources, type Command, type CompletionData } from './completions'
import { createNoteState, type NoteStateConfig } from './editor'
import { CompletionContext, type Completion } from '@codemirror/autocomplete'

const crlf = (text: string) => text.replaceAll('\n', '\r\n')
const NOTE = '---\ntipo: guia\n---\n# Título\n\num\ndois\n\n> [!marcacoes] Marcações\n> > trecho\n\n```js\na()\nb()\nc()\n```\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nfim\n'

const data = (over: Partial<CompletionData> = {}) => ({ notes: async () => [], tags: () => [], people: async () => [], agents: () => [], refs: async () => [], ...over }) as CompletionData
const config = { data: data(), preview: { resolveNote: () => true, onOpenNote: vi.fn(), onTag: vi.fn(), onOpenLink: vi.fn() }, onDoc: vi.fn(), onType: vi.fn(), cards: { onEdit: vi.fn() } } as unknown as NoteStateConfig

const views: EditorView[] = []
const open = (doc: string) => {
  const view = new EditorView({ parent: document.body, state: createNoteState(doc, config) })
  ensureSyntaxTree(view.state, view.state.doc.length, 5000)
  views.push(view)
  return view
}
const at = (view: EditorView, text: string) => view.state.doc.toString().indexOf(text)
const select = (view: EditorView, from: string, to = from) => view.dispatch({ selection: { anchor: at(view, from), head: at(view, to) + to.length } })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { views.splice(0).forEach((v) => v.destroy()); document.body.innerHTML = '' })

const template = async (view: EditorView, text: string) => {
  const from = at(view, 'fim')
  view.dispatch({ changes: { from, to: from + 3, insert: '/modelo ' } })
  const src = completionSources(data({ templates: () => [{ id: 't', title: 'Modelo' }], applyTemplate: async () => text }) as CompletionData).at(-1)!
  const found = await src(new CompletionContext(view.state, from + 8, true))
  const option = found!.options[0] as Completion
  await (option.apply as (...a: unknown[]) => unknown)(view, option, from, from + 8)
}
const table: Command = { key: 't', label: 't', hint: '', icon: 'table', kind: 'block', insert: () => '| a |\n|---|\n|  |' } as Command

const GESTURES: Array<[string, (view: EditorView, eol: string) => unknown]> = [
  ['digitar numa linha', (v) => v.dispatch({ changes: { from: at(v, 'dois') + 4, insert: ' mais' }, userEvent: 'input.type' })],
  ['Enter', (v) => { select(v, 'um'); v.dispatch({ selection: { anchor: v.state.selection.main.head } }); insertNewline(v) }],
  ['colar várias linhas', (v, eol) => v.dispatch(v.state.replaceSelection(['x', 'y', 'z'].join(eol)), { userEvent: 'input.paste' })],
  ['negrito em duas linhas', (v) => { select(v, 'um', 'dois'); toggleWrap(v, '**') }],
  ['tirar o negrito de duas linhas', (v) => { select(v, 'um', 'dois'); toggleWrap(v, '**'); const { from, to } = v.state.selection.main; v.dispatch({ selection: { anchor: from - 2, head: to + 2 } }); toggleWrap(v, '**'); insertLink(v) }],
  ['link em duas linhas', (v) => { select(v, 'um', 'dois'); insertLink(v) }],
  ['link até o fim da nota', (v) => { v.dispatch({ selection: { anchor: at(v, 'um'), head: v.state.doc.length } }); insertLink(v) }],
  ['lista, recuo e título', (v) => { select(v, 'um', 'dois'); setListKind(v, 'bullet'); nestList(v, 1); select(v, 'fim'); setHeading(v, 2) }],
  ['cor em duas linhas', (v) => { select(v, 'um', 'dois'); setColor(v, 'text', 'red') }],
  ['comando de tabela', (v) => { const from = at(v, 'fim'); v.dispatch({ changes: { from: from + 3, insert: ' /t' } }); applyCommand(v, table, from + 4, from + 6) }],
  ['modelo LF', (v) => template(v, '## Um\n\n- a\n- b\n')],
  ['modelo CRLF', (v) => template(v, '## Um\r\n\r\n- a\r\n- b\r\n')],
  ['código ampliado', (v) => { const f = fenceAt(v.state, at(v, 'a()'))!; v.dispatch(fenceCodeSpec(v.state, f.from, fenceCode(v.state, f).replace('b()', 'novo()\nb2()')) as TransactionSpec) }],
  ['cartão salvo', (v) => replaceCardContent(v, 'marcacoes', '> trecho\n> outro')],
  ['cartão movido', (v) => { const md = v.state.doc.toString(); v.dispatch({ changes: planMove(md, findCards(md)[0], md.split('\n').length)! }) }],
]

describe('nota com quebra do Windows', () => {
  it('abrir, mover o cursor e selecionar não muda nada', () => {
    const view = open(crlf(NOTE))
    for (let i = 0; i <= view.state.doc.length; i++) view.dispatch({ selection: { anchor: i } })
    expect(view.state.sliceDoc()).toBe(crlf(NOTE))
  })

  it.each(GESTURES)('%s: mesmo resultado, só com a outra quebra, e o Desfazer devolve tudo', async (_name, act) => {
    const lf = open(NOTE)
    await act(lf, '\n')
    const win = open(crlf(NOTE))
    await act(win, '\r\n')
    expect(lf.state.sliceDoc()).not.toBe(NOTE)
    expect(win.state.sliceDoc()).toBe(crlf(lf.state.sliceDoc()))
    expect(win.state.selection.eq(lf.state.selection)).toBe(true)
    const after = win.state.sliceDoc()
    while (undo(win));
    expect(win.state.sliceDoc()).toBe(crlf(NOTE))
    while (redo(win));
    expect(win.state.sliceDoc()).toBe(after)
  })

  it.each(['\n', '\r\n'])('o "Desfazer" do código colado devolve o texto como foi copiado (quebra %j)', (eol) => {
    const view = open(['# T', '', 'fim', ''].join(eol))
    const code = ['def soma(a, b):', '    return a + b', '', 'print(soma(1, 2))'].join('\n')
    view.dispatch({ selection: { anchor: 5 } })
    let back = () => {}
    expect(pasteAsCodeBlock(view, code, (_m, fn) => { back = fn })).toBe(true)
    expect(view.state.sliceDoc()).toContain('```')
    back()
    expect(view.state.sliceDoc()).toBe(['# T', '', code.replaceAll('\n', eol) + 'fim', ''].join(eol))
  })
})

describe('nota com finais mistos', () => {
  const MIXED = '# T\r\num\ndois\r\n\ntrês\r\n> [!marcacoes] Marcações\r\n> > trecho\r\n> > fim\n\n```js\r\na()\r\nb()\nc()\r\n```\nfim'
  const lines = (text: string) => text.split('\n')

  it('digitar no fim de uma linha CRLF não deixa um CR perdido no meio dela', () => {
    const view = open(MIXED)
    view.dispatch({ selection: { anchor: view.state.doc.line(3).to } })
    view.dispatch(view.state.replaceSelection(' mais'), { userEvent: 'input.type' })
    expect(view.state.sliceDoc()).toBe(MIXED.replace('dois', 'dois mais'))
    while (undo(view));
    expect(view.state.sliceDoc()).toBe(MIXED)
  })

  it('Enter, Backspace, Delete e seta tratam CR e LF como uma quebra só', () => {
    const view = open(MIXED)
    const line = (n: number) => view.state.doc.line(n)
    view.dispatch({ selection: { anchor: line(3).to } })
    const end = view.state.selection.main.head
    cursorCharRight(view)
    expect(view.state.selection.main.head).toBe(line(4).from)
    view.dispatch({ selection: { anchor: end } })
    insertNewline(view)
    expect(view.state.sliceDoc()).not.toMatch(/\r(?!\n)/)
    undo(view)
    view.dispatch({ selection: { anchor: line(4).from } })
    deleteCharBackward(view)
    expect(view.state.sliceDoc()).toBe(MIXED.replace('dois\r\n', 'dois'))
    undo(view)
    view.dispatch({ selection: { anchor: end } })
    deleteCharForward(view)
    expect(view.state.sliceDoc()).toBe(MIXED.replace('dois\r\n', 'dois'))
    undo(view)
    expect(view.state.sliceDoc()).toBe(MIXED)
  })

  it('selecionar a linha e pôr negrito deixa o CR fora das marcas', () => {
    const view = open(MIXED)
    const l = view.state.doc.line(3)
    view.dispatch({ selection: EditorSelection.range(l.from, l.to) })
    toggleWrap(view, '**')
    expect(view.state.sliceDoc()).toBe(MIXED.replace('dois', '**dois**'))
  })

  it('código ampliado: salvar igual não muda nada, e mudar uma linha muda só ela', () => {
    const view = open(MIXED)
    const f = fenceAt(view.state, at(view, 'a()'))!
    const code = fenceCode(view.state, f)
    expect(code).toBe('a()\nb()\nc()')
    view.dispatch(fenceCodeSpec(view.state, f.from, code)!)
    expect(view.state.sliceDoc()).toBe(MIXED)
    view.dispatch(fenceCodeSpec(view.state, f.from, 'a2()\nb()\nc()')!)
    expect(view.state.sliceDoc()).toBe(MIXED.replace('a()', 'a2()'))
  })

  it('trocar a linguagem do bloco mexe só nela', () => {
    const view = open(MIXED)
    const f = fenceAt(view.state, at(view, 'a()'))!
    setFenceInfo(view, f, { ...f.info, lang: 'ts' })
    expect(view.state.sliceDoc()).toBe(MIXED.replace('```js', '```ts'))
  })

  it('cartão: salvar igual não muda nada, e mudar uma linha muda só ela', () => {
    const view = open(MIXED)
    const md = view.state.doc.toString()
    const inner = cardInner(md, findCards(md)[0])
    replaceCardContent(view, 'marcacoes', inner)
    expect(view.state.sliceDoc()).toBe(MIXED)
    replaceCardContent(view, 'marcacoes', inner.replace('trecho', 'outro'))
    expect(lines(view.state.sliceDoc()).filter((l, i) => l !== lines(MIXED)[i])).toEqual(['> > outro\r'])
  })
})
