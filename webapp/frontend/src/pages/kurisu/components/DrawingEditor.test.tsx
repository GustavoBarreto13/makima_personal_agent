// @vitest-environment jsdom
// Nota de desenho: o canvas ocupa a coluna; a tela cheia MUDA O CANVAS DE LUGAR no DOM (sem remontar o Excalidraw) e o
// Esc só sai dela quando o Excalidraw não está usando a tecla.

import { useEffect, useRef } from 'react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { DRAWING_HEADER, emptyDrawing } from '../lib/excalidrawMd'

// O Excalidraw de verdade é pesado e precisa de canvas; aqui entra um canvas falso que conta quantas vezes montou.
const mounts = vi.fn()
vi.mock('./ExcalidrawCanvas', () => ({
  default: function Fake({ onChange, onToggleFull, full }: { onChange: (e: unknown[], s: Record<string, unknown>) => void; onToggleFull: () => void; full: boolean }) {
    // Como o de verdade: ao abrir, avisa com os elementos já completados por ele.
    const first = useRef(onChange)
    useEffect(() => { mounts(); first.current([{ id: 'x', type: 'line', version: 2 }], {}) }, [])
    return (
      // Como o de verdade: todo Esc é consumido aqui, mesmo sem nada para cancelar.
      <div data-testid="canvas" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation() } }}>
        <button onClick={onToggleFull}>{full ? 'sair' : 'cheia'}</button>
        <button onClick={() => onChange([], { selectedElementIds: { a: true } })}>selecionar</button>
        <button onClick={() => onChange([], { selectedElementIds: {} })}>soltar</button>
        <button onClick={() => onChange([{ id: 'r', type: 'rectangle' }], {})}>desenhar</button>
      </div>
    )
  },
}))

import { DrawingEditor } from './DrawingEditor'

const md = `${DRAWING_HEADER}# Excalidraw Data\n\n%%\n## Drawing\n\`\`\`json\n${JSON.stringify(emptyDrawing())}\n\`\`\`\n%%\n`

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); mounts.mockClear() })

function setup(full: boolean, onFullChange = vi.fn()) {
  const view = render(<DrawingEditor noteId="d1" md={md} onChange={vi.fn()} full={full} onFullChange={onFullChange} />)
  return { ...view, onFullChange }
}

describe('DrawingEditor', () => {
  it('fora da tela cheia o canvas fica dentro da coluna da nota', async () => {
    const { container } = setup(false)
    const canvas = await screen.findByTestId('canvas')
    expect(container.querySelector('.kr-drawing')?.contains(canvas)).toBe(true)
  })

  it('a tela cheia leva o canvas para a raiz do app e volta, sem remontar o Excalidraw', async () => {
    const { container, rerender } = setup(false)
    await screen.findByTestId('canvas')
    const slot = container.querySelector('.kr-drawing') as HTMLElement
    rerender(<DrawingEditor noteId="d1" md={md} onChange={vi.fn()} full onFullChange={vi.fn()} />)
    expect(slot.contains(screen.getByTestId('canvas'))).toBe(false)
    expect(document.body.contains(screen.getByTestId('canvas'))).toBe(true)
    expect(screen.getByTestId('canvas').closest('.kr-drawing-host')?.getAttribute('data-full')).toBe('true')
    rerender(<DrawingEditor noteId="d1" md={md} onChange={vi.fn()} full={false} onFullChange={vi.fn()} />)
    expect(slot.contains(screen.getByTestId('canvas'))).toBe(true)
    expect(mounts).toHaveBeenCalledTimes(1)
  })

  it('o item do menu e o botão de sair pedem a troca da tela cheia', async () => {
    const { onFullChange } = setup(true)
    fireEvent.click(await screen.findByRole('button', { name: 'sair' }))
    expect(onFullChange).toHaveBeenCalledWith(false)
    fireEvent.click(screen.getByRole('button', { name: 'Sair da tela cheia (Esc)' }))
    expect(onFullChange).toHaveBeenCalledTimes(2)
  })

  it('Esc sai da tela cheia quando o Excalidraw não está ocupado', async () => {
    const { onFullChange } = setup(true)
    fireEvent.keyDown(await screen.findByTestId('canvas'), { key: 'Escape' })
    expect(onFullChange).toHaveBeenCalledWith(false)
  })

  it('com algo selecionado o Esc é do Excalidraw (a tela cheia continua)', async () => {
    const { onFullChange } = setup(true)
    fireEvent.click(await screen.findByRole('button', { name: 'selecionar' }))
    fireEvent.keyDown(screen.getByTestId('canvas'), { key: 'Escape' })
    expect(onFullChange).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'soltar' }))
    fireEvent.keyDown(screen.getByTestId('canvas'), { key: 'Escape' })
    expect(onFullChange).toHaveBeenCalledWith(false)
  })

  it('fora da tela cheia o Esc é do modo foco do Caderno, menos com algo selecionado', async () => {
    const onFullChange = vi.fn()
    const onEscape = vi.fn()
    render(<DrawingEditor noteId="d1" md={md} onChange={vi.fn()} full={false} onFullChange={onFullChange} onEscape={onEscape} />)
    fireEvent.click(await screen.findByRole('button', { name: 'selecionar' }))
    fireEvent.keyDown(screen.getByTestId('canvas'), { key: 'Escape' })
    expect(onEscape).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'soltar' }))
    fireEvent.keyDown(screen.getByTestId('canvas'), { key: 'Escape' })
    expect(onEscape).toHaveBeenCalledTimes(1)
    expect(onFullChange).not.toHaveBeenCalled()
  })

  it('trocar de nota antes do atraso grava o traço na nota certa', async () => {
    const onChange = vi.fn()
    const { rerender } = render(<DrawingEditor noteId="d1" md={md} onChange={onChange} full={false} onFullChange={vi.fn()} />)
    fireEvent.click(await screen.findByRole('button', { name: 'desenhar' }))
    expect(onChange).not.toHaveBeenCalled()
    rerender(<DrawingEditor noteId="d2" md={md} onChange={onChange} full={false} onFullChange={vi.fn()} />)
    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange.mock.calls[0][0]).toBe('d1')
  })

  it('abrir para olhar não grava nada', async () => {
    const onChange = vi.fn()
    const { unmount } = render(<DrawingEditor noteId="d1" md={md} onChange={onChange} full={false} onFullChange={vi.fn()} />)
    await screen.findByTestId('canvas')
    unmount()
    expect(onChange).not.toHaveBeenCalled()
  })

  it('letras, Ctrl+Z e teclas já usadas ficam no desenho; Ctrl+K continua sendo do app', async () => {
    const onKey = vi.fn()
    document.addEventListener('keydown', onKey)
    setup(false)
    const canvas = await screen.findByTestId('canvas')
    fireEvent.keyDown(canvas, { key: 'n' })
    fireEvent.keyDown(canvas, { key: '/' })
    fireEvent.keyDown(canvas, { key: 'z', ctrlKey: true })
    expect(onKey).not.toHaveBeenCalled()
    fireEvent.keyDown(canvas, { key: 'k', ctrlKey: true })
    expect(onKey).toHaveBeenCalledTimes(1)
    document.removeEventListener('keydown', onKey)
  })

  it('desenho comprimido não abre em branco nem grava por cima', async () => {
    const onChange = vi.fn()
    render(<DrawingEditor noteId="d1" md={`${DRAWING_HEADER}## Drawing\n\`\`\`compressed-json\nN4Ig\n\`\`\`\n`} onChange={onChange} full={false} onFullChange={vi.fn()} />)
    expect(await screen.findByText('Este desenho não abre aqui')).toBeTruthy()
    expect(screen.queryByTestId('canvas')).toBeNull()
  })
})
