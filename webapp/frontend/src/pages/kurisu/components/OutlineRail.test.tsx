// @vitest-environment jsdom
// Sumário na margem: aparece só quando cabe e com 2+ títulos; marca o título na tela; clicar leva ao título.
import { act, cleanup, render, screen } from '@testing-library/react'
import { createRef } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { OutlineItem } from '../../../design/core/notes'
import type { NoteEditorHandle } from '../../../design/ui/note-editor'
import { activeIndex, OutlineRail } from './OutlineRail'

const OUTLINE: OutlineItem[] = [
  { level: 1, text: 'Começo', from: 0 },
  { level: 2, text: 'Meio', from: 50 },
  { level: 3, text: 'Fim', from: 120 },
]

describe('activeIndex', () => {
  it('é o último título que já passou da linha de leitura; antes do primeiro, o primeiro', () => {
    expect(activeIndex([200, 400, 900], 100)).toBe(0)
    expect(activeIndex([-300, 80, 900], 100)).toBe(1)
    expect(activeIndex([-900, -500, -10], 100)).toBe(2)
    expect(activeIndex([null, 50, null], 100)).toBe(1)
  })
})

// A mesa e o texto com larguras controladas: `gap` = espaço entre o fim do texto e a borda da mesa.
function setup(gap: number, outline = OUTLINE) {
  const canvas = document.createElement('div')
  const doc = document.createElement('div')
  doc.className = 'ds-note-doc'
  canvas.append(doc)
  document.body.append(canvas)
  canvas.getBoundingClientRect = () => ({ top: 0, right: 1000, left: 0, bottom: 800, width: 1000, height: 800, x: 0, y: 0, toJSON: () => ({}) })
  doc.getBoundingClientRect = () => ({ top: 0, right: 1000 - gap, left: 200, bottom: 800, width: 800 - gap, height: 800, x: 200, y: 0, toJSON: () => ({}) })
  const canvasRef = { current: canvas }
  const editorRef = createRef<NoteEditorHandle>() as { current: NoteEditorHandle | null }
  const jumpTo = vi.fn()
  editorRef.current = { lineTop: (pos: number) => (pos === 50 ? 60 : pos === 0 ? -200 : 700), jumpTo } as unknown as NoteEditorHandle
  const onShown = vi.fn()
  render(<OutlineRail outline={outline} editorRef={editorRef} canvasRef={canvasRef} onShownChange={onShown} />)
  return { jumpTo, onShown }
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.stubGlobal('requestAnimationFrame', (fn: FrameRequestCallback) => { fn(0); return 1 })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); document.body.innerHTML = '' })

describe('OutlineRail', () => {
  it('com espaço e 2+ títulos: mostra o sumário, marca o título na tela e leva até ele ao clicar', () => {
    const { jumpTo, onShown } = setup(160)
    const nav = screen.getByRole('navigation', { name: 'Sumário da nota' })
    expect(nav).toBeTruthy()
    expect(onShown).toHaveBeenLastCalledWith(true)
    expect(screen.getByRole('button', { name: 'Meio' }).getAttribute('aria-current')).toBe('location')
    act(() => { screen.getByRole('button', { name: 'Fim' }).click() })
    expect(jumpTo).toHaveBeenCalledWith(120)
  })

  it('sem espaço na margem (texto largo, celular) não aparece', () => {
    const { onShown } = setup(30)
    expect(screen.queryByRole('navigation', { name: 'Sumário da nota' })).toBeNull()
    expect(onShown).toHaveBeenLastCalledWith(false)
  })

  it('com um título só não aparece (fica no painel de informações)', () => {
    setup(160, OUTLINE.slice(0, 1))
    expect(screen.queryByRole('navigation', { name: 'Sumário da nota' })).toBeNull()
  })
})
