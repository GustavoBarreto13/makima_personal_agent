// @vitest-environment jsdom
import { useState } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { closeTab, emptyTabs, moveTab, openTab, reopenTab } from '../lib/tabs'
import { documentTabId, TabStrip, type DocumentTab } from './TabStrip'

const documents: DocumentTab[] = [
  { id: 'a', title: 'Primeiros Passos', kind: 'text' },
  { id: 'b', title: 'Código', kind: 'code', attention: 'conflict' },
  { id: 'c', title: 'Desenho', kind: 'drawing' },
]
afterEach(cleanup)

function Harness() {
  const [state, setState] = useState(() => documents.map(tab => tab.id).reduce(openTab, emptyTabs()))
  return <>
    <TabStrip tabs={state.ids.map(id => documents.find(tab => tab.id === id)!)} active={state.active}
      idPrefix="ab" panelId="documento" onActivate={id => setState(s => openTab(s, id))}
      onClose={id => setState(s => closeTab(s, id))} onMove={(id, index) => setState(s => moveTab(s, id, index))}
      onReopen={state.closed.length ? () => setState(reopenTab) : undefined} />
    {state.active && <article role="tabpanel" id="documento" aria-labelledby={documentTabId('ab', state.active)} />}
  </>
}

describe('faixa de abas do Caderno', () => {
  it('navega com setas/Home/End, ativa com Enter e preserva atalhos do navegador', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const drawing = screen.getByRole('tab', { name: 'Desenho, desenho', selected: true })
    drawing.focus()
    await user.keyboard('{ArrowRight}')
    const text = screen.getByRole('tab', { name: 'Primeiros Passos, texto' })
    expect(document.activeElement).toBe(text)
    expect(drawing.getAttribute('aria-selected')).toBe('true')
    await user.keyboard('{End}{Home}{ArrowRight}{Enter}')
    const code = screen.getByRole('tab', { name: 'Código, código, Conflito de edição', selected: true })
    expect(document.activeElement).toBe(code)
    expect(screen.getByRole('tabpanel').getAttribute('aria-labelledby')).toBe(code.id)
    expect(fireEvent.keyDown(code, { key: 'w', ctrlKey: true })).toBe(true)
  })

  it('fecha pelo teclado, foca a vizinha e reabre na posição anterior', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    await user.click(screen.getByRole('tab', { name: 'Código, código, Conflito de edição' }))
    await user.keyboard('{Delete}')
    const drawing = screen.getByRole('tab', { name: 'Desenho, desenho', selected: true })
    expect(document.activeElement).toBe(drawing)
    await user.click(screen.getByRole('button', { name: 'Reabrir aba fechada' }))
    expect(screen.getAllByRole('tab').map(tab => tab.id)).toEqual(['ab-a', 'ab-b', 'ab-c'])
    expect(screen.getByRole('tab', { name: 'Código, código, Conflito de edição', selected: true })).toBeTruthy()
  })

  it('reordena com Alt+setas sem perder foco ou ativar outra nota', async () => {
    const user = userEvent.setup()
    render(<Harness />)
    const drawing = screen.getByRole('tab', { name: 'Desenho, desenho', selected: true })
    drawing.focus()
    await user.keyboard('{Alt>}{ArrowLeft}{/Alt}')
    expect(screen.getAllByRole('tab').map(tab => tab.id)).toEqual(['ab-a', 'ab-c', 'ab-b'])
    expect(document.activeElement).toBe(drawing)
  })

  it('delega fechar separadamente da ativação e admite estado vazio', () => {
    const onClose = vi.fn()
    const onActivate = vi.fn()
    const { rerender } = render(<TabStrip tabs={[documents[0]]} active="a" onClose={onClose} onActivate={onActivate} />)
    fireEvent.click(screen.getByRole('button', { name: 'Fechar Primeiros Passos' }))
    expect(onClose).toHaveBeenCalledWith('a')
    expect(onActivate).not.toHaveBeenCalled()
    rerender(<TabStrip tabs={[]} active={null} onClose={onClose} onActivate={onActivate} />)
    expect(screen.queryByRole('tablist')).toBeNull()
  })
})
