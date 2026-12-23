// @vitest-environment jsdom
// NoteEditor (spec 080, T026): monta, o texto sai com debounce e só se mudou, trocar de nota preserva o desfazer,
// `replaceText` não dispara `onChange`, e a cápsula só mostra os botões quando aberta.

import { createRef } from 'react'
import { undo } from '@codemirror/commands'
import { EditorView } from '@codemirror/view'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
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

  it('aplica o exemplo visual apenas quando o Caderno habilita a opção', () => {
    const initialText = '# Nota\n\n> [!EXAMPLE] Uma ideia\n> Corpo'
    const notebook = render(<NoteEditor {...props({ initialText, preview: { ...props().preview, highlightExamples: true } })} />)
    expect(notebook.container.querySelector('.nb-callout-example .nb-callout-label svg')).toBeTruthy()
    expect(notebook.container.querySelector('.nb-callout-label')?.textContent).toBe('Exemplo')
    notebook.unmount()
    const shared = render(<NoteEditor {...props({ initialText })} />)
    expect(shared.container.querySelector('.nb-callout-example')).toBeNull()
    expect(shared.container.querySelector('.nb-callout-label')?.textContent).toBe('Example')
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

describe('cores do texto e do fundo', () => {
  const RED = '<span style="color:#D44C47">'
  const setup = (text: string) => {
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props({ initialText: text })} />)
    return { ref, view: viewOf(container), container }
  }

  it('pinta a seleção no formato do Obsidian e deixa o texto pintado selecionado', () => {
    const { ref, view } = setup('um aviso aqui')
    view.dispatch({ selection: { anchor: 3, head: 8 } })
    act(() => ref.current?.setColor('text', 'red'))
    expect(ref.current?.getText()).toBe(`um ${RED}aviso</span> aqui`)
    const sel = view.state.selection.main
    expect(view.state.sliceDoc(sel.from, sel.to)).toBe('aviso')
  })

  it('com o cursor dentro de um trecho pintado: troca a cor do trecho todo; "Padrão" tira', () => {
    const { ref, view } = setup(`um ${RED}aviso</span> aqui`)
    const inner = `um ${RED}`.length + 2
    view.dispatch({ selection: { anchor: inner } })
    act(() => ref.current?.setColor('text', 'blue'))
    expect(ref.current?.getText()).toBe('um <span style="color:#337EA9">aviso</span> aqui')
    act(() => ref.current?.setColor('text', null))
    expect(ref.current?.getText()).toBe('um aviso aqui')
  })

  it('seleção que pega um trecho pintado junta tudo numa cor só (sem etiquetas cruzadas)', () => {
    const { ref, view } = setup(`ab ${RED}cd</span> ef`)
    view.dispatch({ selection: { anchor: 0, head: view.state.doc.length } })
    act(() => ref.current?.setColor('text', 'green'))
    expect(ref.current?.getText()).toBe('<span style="color:#448361">ab cd ef</span>')
  })

  it('cor do fundo usa <mark>, convive com a cor do texto e o desfazer volta de uma vez', () => {
    const { ref, view } = setup(`x ${RED}oi</span> y`)
    view.dispatch({ selection: { anchor: 2, head: 2 + `${RED}oi</span>`.length } })
    act(() => ref.current?.setColor('bg', 'yellow'))
    expect(ref.current?.getText()).toBe(`x <mark style="background:#FBF3DB">${RED}oi</span></mark> y`)
    undo(view)
    expect(ref.current?.getText()).toBe(`x ${RED}oi</span> y`)
  })

  it('na tela: o texto ganha a classe da cor, as etiquetas somem e o #hex não vira tag', () => {
    const { container, view } = setup(`linha\n\num ${RED}aviso</span> aqui`)
    view.dispatch({ selection: { anchor: 0 } })
    const painted = container.querySelector('.nb-ink-red')
    expect(painted?.textContent).toBe('aviso')
    expect(container.querySelector('.cm-content')?.textContent).not.toContain('<span')
    expect(container.querySelector('.nb-tag')).toBeNull()
  })
})

describe('menu ao selecionar texto', () => {
  const select = (view: EditorView, anchor: number, head: number) => {
    view.focus()
    act(() => { view.dispatch({ selection: { anchor, head }, userEvent: 'select' }) })
  }

  it('selecionar texto (teclado/mouse) abre o menu; os botões agem na seleção', () => {
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props({ initialText: 'um aviso aqui' })} />)
    const view = viewOf(container)
    expect(screen.queryByRole('toolbar', { name: 'Formatar a seleção' })).toBeNull()
    select(view, 3, 8)
    const menu = screen.getByRole('toolbar', { name: 'Formatar a seleção' })
    act(() => { within(menu).getByRole('button', { name: /Negrito/ }).click() })
    expect(ref.current?.getText()).toBe('um **aviso** aqui')
  })

  it('Esc e seleção vazia escondem o menu', () => {
    const { container } = render(<NoteEditor {...props({ initialText: 'um aviso aqui' })} />)
    const view = viewOf(container)
    select(view, 3, 8)
    act(() => { view.contentDOM.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })) })
    expect(screen.queryByRole('toolbar', { name: 'Formatar a seleção' })).toBeNull()
    select(view, 3, 8)
    expect(screen.getByRole('toolbar', { name: 'Formatar a seleção' })).toBeTruthy()
    act(() => { view.dispatch({ selection: { anchor: 4 }, userEvent: 'select' }) })
    expect(screen.queryByRole('toolbar', { name: 'Formatar a seleção' })).toBeNull()
  })

  it('nota nova com o título já selecionado não abre o menu; selectionMenu={false} desliga', () => {
    render(<NoteEditor {...props({ initialText: '# Sem título', autoFocus: 'title' })} />)
    expect(screen.queryByRole('toolbar', { name: 'Formatar a seleção' })).toBeNull()
    cleanup()
    const { container } = render(<NoteEditor {...props({ initialText: 'um aviso', selectionMenu: false })} />)
    select(viewOf(container), 0, 2)
    expect(screen.queryByRole('toolbar', { name: 'Formatar a seleção' })).toBeNull()
  })
})

describe('FormatBar', () => {
  it('com onColor: a paleta abre o menu e escolher uma cor chama onColor; o "A" repete a última cor', async () => {
    vi.useRealTimers()
    const onColor = vi.fn()
    render(<FormatBar open onToggle={vi.fn()} onFormat={vi.fn()} onColor={onColor} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Cores do texto e do fundo' }))
    const menu = screen.getByRole('menu', { name: 'Cores' })
    expect(menu).toBeTruthy()
    await user.click(screen.getByRole('menuitem', { name: 'Cor do fundo: Verde' }))
    expect(onColor).toHaveBeenCalledWith('bg', 'green')
    expect(screen.queryByRole('menu', { name: 'Cores' })).toBeNull()
    await user.click(screen.getByRole('button', { name: /Repetir a cor/ }))
    expect(onColor).toHaveBeenCalledTimes(2)
  })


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

describe('toque para escrever (celular)', () => {
  const coarse = (on: boolean) => Object.defineProperty(window, 'matchMedia', {
    writable: true, configurable: true,
    value: (q: string) => ({ matches: on && q.includes('pointer: coarse'), media: q, onchange: null, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false }),
  })
  afterEach(() => coarse(false))

  it('no toque o texto nasce só para ler: rolar a nota não abre o teclado', () => {
    coarse(true)
    const { container } = render(<NoteEditor {...props()} />)
    expect(viewOf(container).state.facet(EditorView.editable)).toBe(false)
    expect(container.querySelector('.cm-content')?.getAttribute('contenteditable')).toBe('false')
  })

  it('um toque liga a edição e o foco; sair do campo volta a só leitura', () => {
    coarse(true)
    const { container } = render(<NoteEditor {...props()} />)
    const view = viewOf(container)
    fireEvent.click(container.querySelector('.ds-note-editor') as HTMLElement)
    expect(view.state.facet(EditorView.editable)).toBe(true)
    // perdeu o foco (teclado fechado): a edição desliga de novo no próximo ciclo
    view.contentDOM.blur()
    act(() => { vi.runAllTimers() })
    expect(view.state.facet(EditorView.editable)).toBe(false)
  })

  it('o toque num link do texto não liga a edição', () => {
    coarse(true)
    const { container } = render(<NoteEditor {...props()} />)
    const view = viewOf(container)
    const a = document.createElement('a')
    container.querySelector('.ds-note-editor')?.appendChild(a)
    fireEvent.click(a)
    expect(view.state.facet(EditorView.editable)).toBe(false)
  })

  it('com autoFocus (nota nova) a edição já nasce ligada, de propósito', () => {
    coarse(true)
    const { container } = render(<NoteEditor {...props({ autoFocus: true })} />)
    expect(viewOf(container).state.facet(EditorView.editable)).toBe(true)
  })

  it('no mouse o editor é sempre editável', () => {
    const { container } = render(<NoteEditor {...props()} />)
    expect(viewOf(container).state.facet(EditorView.editable)).toBe(true)
  })
})
