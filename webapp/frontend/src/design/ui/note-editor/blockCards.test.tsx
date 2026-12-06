// @vitest-environment jsdom
// Cartões dos agentes no editor (spec 080, fatia 7): aparecem como bloco, ↑/↓ movem em UM dispatch (um desfazer),
// editar chama o modal da tela, o cursor dentro volta ao Markdown cru e sem a prop `cards` o bloco fica como texto.

import { createRef } from 'react'
import { undo } from '@codemirror/commands'
import { EditorView } from '@codemirror/view'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render } from '@testing-library/react'
import { mockLayoutApis, mockMatchMedia } from '../../test-utils'
import { NoteEditor, type NoteEditorHandle, type NoteEditorProps } from './index'

const CARD = '> [!marcacoes] Marcações\n> > [!QUOTE|rosa] Pág. 27\n> > Linha 1\n>\n> > [!QUOTE]\n> > Sem página'
const NOTA = `# Dune\n\nAntes.\n\n${CARD}\n\nDepois.\n\nFim.\n`

const props = (over: Partial<NoteEditorProps> = {}): NoteEditorProps => ({
  noteId: 'a',
  initialText: NOTA,
  onChange: vi.fn(),
  data: { notes: async () => [], tags: async () => [], people: async () => [], agents: () => [], refs: async () => [] },
  preview: { resolveNote: () => null, onOpenNote: vi.fn(), onTag: vi.fn(), onOpenLink: vi.fn() },
  cards: { onEdit: vi.fn() },
  ...over,
} as NoteEditorProps)

const viewOf = (container: HTMLElement): EditorView => {
  const view = EditorView.findFromDOM(container.querySelector('.cm-editor') as HTMLElement)
  if (!view) throw new Error('editor não montou')
  return view
}

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => cleanup())

describe('cartões dos agentes no editor', () => {
  it('o bloco vira um cartão com título, contagem e prévia; o texto continua sendo Markdown', () => {
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props()} />)
    const card = container.querySelector('.nb-card')
    expect(card?.getAttribute('data-key')).toBe('marcacoes')
    expect(card?.textContent).toContain('Marcações')
    expect(card?.textContent).toContain('2 marcações')
    expect(card?.textContent).toContain('p. 27 · Linha 1')
    expect(ref.current?.getText()).toBe(NOTA)
  })

  it('sem a prop `cards` o bloco não vira cartão', () => {
    const { container } = render(<NoteEditor {...props({ cards: undefined })} />)
    expect(container.querySelector('.nb-card')).toBeNull()
  })

  it('↓ move o cartão para depois do bloco seguinte, ↑ volta; cada passo é um desfazer', () => {
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props()} />)
    const view = viewOf(container)
    fireEvent.click(container.querySelector('.nb-card-down') as HTMLElement)
    expect(ref.current?.getText()).toBe(`# Dune\n\nAntes.\n\nDepois.\n\n${CARD}\n\nFim.\n`)
    undo(view)
    expect(ref.current?.getText()).toBe(NOTA)
    fireEvent.click(container.querySelector('.nb-card-up') as HTMLElement)
    expect(ref.current?.getText()).toBe(`# Dune\n\n${CARD}\n\nAntes.\n\nDepois.\n\nFim.\n`)
  })

  it('o último passo para baixo leva ao fim, e ali o ↓ fica desligado', () => {
    const ref = createRef<NoteEditorHandle>()
    const { container } = render(<NoteEditor ref={ref} {...props()} />)
    fireEvent.click(container.querySelector('.nb-card-down') as HTMLElement)
    fireEvent.click(container.querySelector('.nb-card-down') as HTMLElement)
    expect(ref.current?.getText()).toBe(`# Dune\n\nAntes.\n\nDepois.\n\nFim.\n\n${CARD}\n`)
    expect((container.querySelector('.nb-card-down') as HTMLButtonElement).disabled).toBe(true)
  })

  it('Editar entrega o tipo e o conteúdo de dentro (sem o `> ` externo)', () => {
    const onEdit = vi.fn()
    const { container } = render(<NoteEditor {...props({ cards: { onEdit } })} />)
    fireEvent.click(container.querySelector('.nb-card-edit') as HTMLElement)
    expect(onEdit).toHaveBeenCalledWith('marcacoes', '> [!QUOTE|rosa] Pág. 27\n> Linha 1\n\n> [!QUOTE]\n> Sem página')
  })

  it('replaceCard troca só o cartão; o resto da nota fica igual', () => {
    const ref = createRef<NoteEditorHandle>()
    render(<NoteEditor ref={ref} {...props()} />)
    expect(ref.current?.replaceCard('marcacoes', '> [!QUOTE]\n> Nova')).toBe(true)
    expect(ref.current?.getText()).toBe('# Dune\n\nAntes.\n\n> [!marcacoes] Marcações\n> > [!QUOTE]\n> > Nova\n\nDepois.\n\nFim.\n')
    expect(ref.current?.replaceCard('sessoes', 'x')).toBe(false)
  })

  it('o cursor dentro do cartão mostra o Markdown cru (sem widget)', () => {
    const { container } = render(<NoteEditor {...props()} />)
    const view = viewOf(container)
    view.dispatch({ selection: { anchor: NOTA.indexOf('> [!marcacoes]') + 3 } })
    expect(container.querySelector('.nb-card')).toBeNull()
    expect(container.querySelector('.nb-card-rawline')).not.toBeNull()
  })
})
