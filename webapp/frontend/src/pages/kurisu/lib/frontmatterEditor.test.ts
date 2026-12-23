// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { EditorState } from '@codemirror/state'
import { EditorView } from '@codemirror/view'
import { history, redo, undo } from '@codemirror/commands'
import { getSearchQuery, SearchQuery, setSearchQuery } from '@codemirror/search'
import { extractOutline } from '../../../design/core/notes'
import { dispatchFrontmatterEdits, firstBodyPosition, frontmatterProjection, setStructuredProperties } from './frontmatterEditor'
import { editFrontmatter } from './frontmatter'

let view: EditorView | undefined
afterEach(() => { view?.destroy(); view = undefined })

const md = '---\ntermo: segredo\nbloco: |\n  # Escondido\n---\n# Corpo\nsegredo'
function editor(doc = md, eol = '\n') {
  view = new EditorView({ state: EditorState.create({
    doc, extensions: [EditorState.lineSeparator.of(eol), history(), frontmatterProjection],
  }) })
  return view
}

describe('projeção de propriedades', () => {
  it('retira o YAML do DOM sem alterar o documento e mantém o sumário no corpo', () => {
    const cm = editor()
    expect(cm.contentDOM.textContent).toBe('# Corposegredo')
    expect(cm.state.sliceDoc()).toBe(md)
    expect(extractOutline(md).map(item => item.text)).toEqual(['Corpo'])
    cm.dispatch({ effects: setStructuredProperties.of(false) })
    expect(cm.contentDOM.textContent).toContain('termo: segredo')
    expect(cm.state.sliceDoc()).toBe(md)
    expect(undo(cm)).toBe(false)
  })

  it('busca no corpo no modo estruturado e em toda a nota no modo fonte', () => {
    const cm = editor()
    for (const regexp of [false, true]) {
      cm.dispatch({ effects: setSearchQuery.of(new SearchQuery({ search: 'segredo', regexp })) })
      const matches = () => {
        const cursor = getSearchQuery(cm.state).getCursor(cm.state)
        const found: number[] = []
        for (let match = cursor.next(); !match.done; match = cursor.next()) found.push(match.value.from)
        return found
      }
      expect(matches()).toEqual([md.lastIndexOf('segredo')])
      cm.dispatch({ effects: setStructuredProperties.of(false) })
      expect(matches()).toEqual([md.indexOf('segredo'), md.lastIndexOf('segredo')])
      cm.dispatch({ effects: setStructuredProperties.of(true) })
    }
  })

  it('impede seleção e remoção acidental do cabeçalho oculto', () => {
    const cm = editor()
    const end = md.indexOf('# Corpo')
    expect(firstBodyPosition(cm.state)).toBe(end)
    cm.dispatch({ selection: { anchor: 0, head: md.length } })
    expect(cm.state.selection.main.from).toBe(end)
    cm.dispatch({ changes: { from: 0, to: md.length, insert: '' } })
    expect(cm.state.sliceDoc()).toBe(md)
  })

  it('trata um documento composto só por YAML seguido de quebra', () => {
    const cm = editor('---\na: b\n---\n')
    expect(cm.contentDOM.textContent).toBe('')
    cm.dispatch({ changes: { from: firstBodyPosition(cm.state), insert: '# Novo' } })
    expect(cm.contentDOM.textContent).toBe('# Novo')
  })

  it.each(['---\na: 1\n...\n# Título\n\n---\nTexto', '\uFEFF---\na: 1\n---\n# Título'])('não oculta nada quando o limite do cabeçalho é duvidoso: %j', doc => {
    const cm = editor(doc)
    expect(firstBodyPosition(cm.state)).toBe(0)
    expect(cm.contentDOM.textContent).toContain('# Título')
    expect(cm.state.sliceDoc()).toBe(doc)
  })

  // Nota recém-aberta sem cabeçalho: o cursor está em 0, bem onde o bloco novo entra e passa a ficar oculto.
  it('a primeira propriedade de uma nota sem cabeçalho entra no histórico', () => {
    const doc = '# Exemplo\n\ntexto\n'
    const cm = editor(doc)
    dispatchFrontmatterEdits(cm, doc, editFrontmatter(doc, { type: 'add', key: 'autor', value: 'Ana' }))
    const after = cm.state.sliceDoc()
    expect(cm.state.selection.main.head).toBe(firstBodyPosition(cm.state))
    expect(undo(cm)).toBe(true)
    expect(cm.state.sliceDoc()).toBe(doc)
    expect(redo(cm)).toBe(true)
    expect(cm.state.sliceDoc()).toBe(after)
    expect(cm.state.selection.main.head).toBe(firstBodyPosition(cm.state))
  })

  it('separa o primeiro texto do delimitador quando o arquivo terminava ali', () => {
    const cm = editor('---\na: b\n---')
    cm.dispatch({ changes: { from: cm.state.doc.length, insert: '# Novo' } })
    expect(cm.state.sliceDoc()).toBe('---\na: b\n---\n# Novo')
    expect(cm.contentDOM.textContent).toBe('# Novo')
  })

  it('mapeia CRLF, emoji, seleção e desfazer sem juntar a digitação anterior', () => {
    const before = md.replace('segredo', '🌱').replaceAll('\n', '\r\n')
    const cm = editor(before, '\r\n')
    cm.dispatch({ selection: { anchor: cm.state.doc.length } })
    cm.dispatch({ changes: { from: cm.state.doc.length, insert: '!' }, userEvent: 'input.type' })
    cm.dispatch({ selection: { anchor: cm.state.doc.length } })
    const typed = before + '!'
    const edits = editFrontmatter(typed, { type: 'value', key: 'termo', value: '🧭 mapa' })
    dispatchFrontmatterEdits(cm, typed, edits)
    expect(cm.state.sliceDoc()).toBe(typed.replace('🌱', '🧭 mapa'))
    expect(cm.state.selection.main.head).toBe(cm.state.doc.length)
    expect(undo(cm)).toBe(true)
    expect(cm.state.sliceDoc()).toBe(typed)
    expect(undo(cm)).toBe(true)
    expect(cm.state.sliceDoc()).toBe(before)
    expect(() => dispatchFrontmatterEdits(cm, typed, edits)).toThrow('A nota mudou')
  })

  it('preserva quebras mistas quando o editor é configurado com separador LF explícito', () => {
    const before = '---\r\nordem: 4\n---\r\n# Corpo\n🍃\r\n'
    const cm = editor(before)
    expect(cm.state.sliceDoc()).toBe(before)
    const edits = editFrontmatter(before, { type: 'value', key: 'ordem', value: '5' })
    dispatchFrontmatterEdits(cm, before, edits)
    expect(cm.state.sliceDoc()).toBe(before.replace('4', '5'))
  })
})
