// @vitest-environment jsdom
// Tipografia esperta: regra pura (smartReplace), contexto Markdown (inPlainText) e o desfazer que volta só a troca.
import { history, undo } from '@codemirror/commands'
import { markdown, markdownLanguage } from '@codemirror/lang-markdown'
import { ensureSyntaxTree } from '@codemirror/language'
import { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { afterEach, describe, expect, it } from 'vitest'
import { handleSmartInput, inPlainText, smartReplace } from './smartTypography'

describe('smartReplace (regra pura)', () => {
  it('aspas abrem depois de espaço/começo e fecham depois de letra', () => {
    expect(smartReplace('', '"')).toEqual({ back: 0, insert: '“' })
    expect(smartReplace('ele disse ', '"')).toEqual({ back: 0, insert: '“' })
    expect(smartReplace('“oi', '"')).toEqual({ back: 0, insert: '”' })
    expect(smartReplace('(', "'")).toEqual({ back: 0, insert: '‘' })
    expect(smartReplace('d', "'")).toEqual({ back: 0, insert: '’' })
  })

  it('travessão, reticências e setas', () => {
    expect(smartReplace('isso -', '-')).toEqual({ back: 1, insert: '—' })
    expect(smartReplace('espera..', '.')).toEqual({ back: 2, insert: '…' })
    expect(smartReplace('a -', '>')).toEqual({ back: 1, insert: '→' })
    expect(smartReplace('a <', '-')).toEqual({ back: 1, insert: '←' })
  })

  it('não mexe em régua, lista, tabela nem em um ponto só', () => {
    expect(smartReplace('-', '-')).toBeNull()       // virando "---"
    expect(smartReplace('--', '-')).toBeNull()
    expect(smartReplace('| a |-', '-')).toBeNull()  // tabela
    expect(smartReplace('-', '>')).toBeNull()       // "- " de lista virando seta
    expect(smartReplace('fim.', '.')).toBeNull()
    expect(smartReplace('fim...', '.')).toBeNull()
  })
})

// Editor de verdade, só com o mínimo: Markdown (para a árvore), histórico e a regra.
let view: EditorView | null = null
afterEach(() => { view?.destroy(); view = null })

function editor(doc: string): EditorView {
  const state = EditorState.create({ doc, extensions: [history(), markdown({ base: markdownLanguage })] })
  view = new EditorView({ state, parent: document.body })
  ensureSyntaxTree(view.state, view.state.doc.length, 1000)
  return view
}

/** Digita `ch` no fim do texto pelo mesmo caminho do inputHandler. Devolve se houve troca. */
function typeAtEnd(v: EditorView, ch: string): boolean {
  const pos = v.state.doc.length
  v.dispatch({ selection: { anchor: pos } })
  const insert = () => v.state.update({ changes: { from: pos, insert: ch }, selection: { anchor: pos + ch.length }, userEvent: 'input.type' })
  const handled = handleSmartInput(v, pos, pos, ch, insert, () => true)
  if (!handled) v.dispatch(insert())
  return handled
}

describe('no editor', () => {
  it('troca e Ctrl+Z desfaz só a troca (fica o que foi digitado)', () => {
    const v = editor('ele disse ')
    expect(typeAtEnd(v, '"')).toBe(true)
    expect(v.state.doc.toString()).toBe('ele disse “')
    undo(v)
    expect(v.state.doc.toString()).toBe('ele disse "')
  })

  it('reticências trocam os três pontos', () => {
    const v = editor('espera..')
    typeAtEnd(v, '.')
    expect(v.state.doc.toString()).toBe('espera…')
  })

  it('não troca em código, link, URL, etiqueta HTML nem no frontmatter', () => {
    for (const doc of ['texto `code ', '[[Nota ', '[a](http://x.com/a', 'veja https://x.com/', '<span style=', '```\ncódigo ', '---\ntitulo: ']) {
      const v = editor(doc)
      expect(inPlainText(v.state, v.state.doc.length), doc).toBe(false)
      v.destroy(); view = null
    }
  })

  it('depois do frontmatter fechado volta a trocar; desligada não troca', () => {
    const v = editor('---\na: 1\n---\nOlá ')
    expect(inPlainText(v.state, v.state.doc.length)).toBe(true)
    const pos = v.state.doc.length
    expect(handleSmartInput(v, pos, pos, '"', () => ({ changes: { from: pos, insert: '"' } }), () => false)).toBe(false)
  })
})
