// @vitest-environment jsdom
// NoteEditor (spec 080, T026): monta, o texto sai com debounce e só se mudou, trocar de nota preserva o desfazer,
// `replaceText` não dispara `onChange`, e a cápsula só mostra os botões quando aberta.

import { createRef } from 'react'
import { undo } from '@codemirror/commands'
import { EditorView } from '@codemirror/view'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../test-utils'
import { FormatBar, NoteEditor, type NoteEditorHandle, type NoteEditorProps } from './index'

const props = (over: Partial<NoteEditorProps> = {}): NoteEditorProps => ({
  noteId: 'a',
  initialText: '# Título\n\ntexto',
  onChange: vi.fn(),
  data: { notes: async () => [], tags: async () => [], people: async () => [], agents: () => [], refs: async () => [] },
  preview: { resolveNote: () => null, onOpenNote: vi.fn(), onTag: vi.fn(), onOpenLink: vi.fn() },
  debounceMs: 600,
  ...over,
} as NoteEditorProps)

const viewOf = (container: HTMLElement): EditorView => {
  const view = EditorView.findFromDOM(container.querySelector('.cm-editor') as HTMLElement)
  if (!view) throw new Error('editor não montou')
  return view
}
const type = (view: EditorView, text: string) => view.dispatch({ changes: { from: view.state.doc.length, insert: text } })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { cleanup(); vi.useRealTimers() })

describe('NoteEditor', () => {
  it('monta com o texto inicial e o expõe pelo handle', () => {
    const ref = createRef<NoteEditorHandle>()
    render(<NoteEditor ref={ref} {...props()} />)
    expect(ref.current?.getText()).toBe('# Título\n\ntexto')
  })

  it('o marcador de id dos agentes (`<!--q:ID-->`) não aparece na linha, mas continua no texto', () => {
    const texto = '# T\n\nfora\n\n> [!QUOTE|rosa] Pág. 4 <!--q:abc-123-->\n> citação\n'
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props({ initialText: texto })} />)
    viewOf(container).dispatch({ selection: { anchor: 0 } })
    expect(container.textContent).not.toContain('<!--q:abc-123-->')
    expect(ref.current?.getText()).toBe(texto)
  })

  it('onChange sai uma vez, só depois do debounce, com o id da nota e o texto final', () => {
    const onChange = vi.fn()
    const { container } = render(<NoteEditor {...props({ onChange })} />)
    const view = viewOf(container)
    type(view, ' a'); type(view, 'b')
    act(() => { vi.advanceTimersByTime(599) })
    expect(onChange).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(2) })
    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange).toHaveBeenCalledWith('a', '# Título\n\ntexto ab')
  })

  it('mover o cursor ou selecionar não é edição: nada sai', () => {
    const onChange = vi.fn()
    const { container } = render(<NoteEditor {...props({ onChange })} />)
    viewOf(container).dispatch({ selection: { anchor: 2, head: 5 } })
    act(() => { vi.advanceTimersByTime(700) })
    expect(onChange).not.toHaveBeenCalled()
  })

  it('trocar de nota guarda o estado da anterior: o desfazer sobrevive à volta', () => {
    const ref = createRef<NoteEditorHandle>()
    const { container, rerender } = render(<NoteEditor ref={ref} {...props()} />)
    type(viewOf(container), ' editado')
    rerender(<NoteEditor ref={ref} {...props({ noteId: 'b', initialText: 'outra nota' })} />)
    expect(ref.current?.getText()).toBe('outra nota')
    // volta para a primeira com o texto que ela tinha ao sair
    rerender(<NoteEditor ref={ref} {...props({ noteId: 'a', initialText: '# Título\n\ntexto editado' })} />)
    expect(ref.current?.getText()).toBe('# Título\n\ntexto editado')
    undo(viewOf(container))
    expect(ref.current?.getText()).toBe('# Título\n\ntexto')
  })

  it('replaceText troca o texto sem disparar onChange', () => {
    const onChange = vi.fn()
    const ref = createRef<NoteEditorHandle>()
    render(<NoteEditor ref={ref} {...props({ onChange })} />)
    act(() => ref.current?.replaceText('versão restaurada'))
    act(() => { vi.advanceTimersByTime(700) })
    expect(ref.current?.getText()).toBe('versão restaurada')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('format aplica o comando na seleção', () => {
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props({ initialText: 'oi' })} />)
    viewOf(container).dispatch({ selection: { anchor: 0, head: 2 } })
    act(() => ref.current?.format('bold'))
    expect(ref.current?.getText()).toBe('**oi**')
  })
})

describe('FormatBar', () => {
  it('recolhida só tem o botão de abrir; aberta mostra os comandos e Esc recolhe', async () => {
    vi.useRealTimers()
    const onFormat = vi.fn(); const onToggle = vi.fn()
    const { rerender } = render(<FormatBar open={false} onToggle={onToggle} onFormat={onFormat} />)
    expect(screen.queryByRole('button', { name: /Negrito/ })).toBeNull()
    rerender(<FormatBar open onToggle={onToggle} onFormat={onFormat} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: /Negrito/ }))
    expect(onFormat).toHaveBeenCalledWith('bold')
    await user.keyboard('{Escape}')
    screen.getByRole('toolbar').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    expect(onToggle).toHaveBeenCalled()
  })
})
