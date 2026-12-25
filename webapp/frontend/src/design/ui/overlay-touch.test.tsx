// @vitest-environment jsdom
// Camadas no celular: arrastar a folha para fechar, foco sem abrir o teclado, folha acima do teclado e painel que
// não trava a página (Sheet modal={false}).

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { mockLayoutApis } from '../test-utils'
import { ConfirmHost, HelpTerm, Modal, Sheet } from './index'

/** matchMedia simulado: `coarse` liga `(pointer: coarse)` (celular/tablet). */
function mockMedia(coarse: boolean) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    configurable: true,
    value: (query: string) => ({
      matches: coarse && query.includes('pointer: coarse'),
      media: query, onchange: null, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {}, dispatchEvent: () => false,
    }),
  })
}

/** Um gesto de arrastar com o dedo: apertar, mover e soltar. */
function drag(handle: Element, from: number, to: number, axis: 'y' | 'x' = 'y') {
  const at = (v: number) => (axis === 'y' ? { clientY: v } : { clientX: v })
  fireEvent.pointerDown(handle, { pointerId: 1, pointerType: 'touch', ...at(from) })
  fireEvent.pointerMove(handle, { pointerId: 1, pointerType: 'touch', ...at((from + to) / 2) })
  fireEvent.pointerMove(handle, { pointerId: 1, pointerType: 'touch', ...at(to) })
  fireEvent.pointerUp(handle, { pointerId: 1, pointerType: 'touch', ...at(to) })
}

/** O jsdom não mede nada: dá um tamanho à folha para a regra dos 25% fazer sentido. */
function size(el: Element, h: number, w = 400) {
  Object.defineProperty(el, 'offsetHeight', { configurable: true, value: h })
  Object.defineProperty(el, 'offsetWidth', { configurable: true, value: w })
}

beforeAll(() => { mockLayoutApis() })
beforeEach(() => mockMedia(false))
afterEach(() => { cleanup(); vi.restoreAllMocks() })

describe('arrastar para fechar', () => {
  it('puxar a folha para baixo além de 25% fecha', async () => {
    const onClose = vi.fn()
    render(<Modal title="Editar" onClose={onClose}><p>corpo</p></Modal>)
    size(screen.getByRole('dialog'), 400)
    drag(document.querySelector('.ds-grab') as Element, 100, 260)
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1))
  })

  it('um puxão curto e devagar volta ao lugar e não fecha', async () => {
    const onClose = vi.fn()
    render(<Modal title="Editar" onClose={onClose}><p>corpo</p></Modal>)
    size(screen.getByRole('dialog'), 400)
    drag(document.querySelector('.ds-m-h') as Element, 100, 130)
    await new Promise((r) => setTimeout(r, 30))
    expect(onClose).not.toHaveBeenCalled()
  })

  it('o X do cabeçalho continua sendo um botão (não inicia o arrasto)', () => {
    const onClose = vi.fn()
    render(<Modal title="Editar" onClose={onClose}><p>corpo</p></Modal>)
    size(screen.getByRole('dialog'), 400)
    drag(screen.getByRole('button', { name: 'Fechar' }), 100, 300)
    expect(onClose).not.toHaveBeenCalled()
  })

  it('o mouse não arrasta a folha', () => {
    const onClose = vi.fn()
    render(<Modal title="Editar" onClose={onClose}><p>corpo</p></Modal>)
    size(screen.getByRole('dialog'), 400)
    const grab = document.querySelector('.ds-grab') as Element
    fireEvent.pointerDown(grab, { pointerId: 1, pointerType: 'mouse', clientY: 100 })
    fireEvent.pointerMove(grab, { pointerId: 1, pointerType: 'mouse', clientY: 300 })
    fireEvent.pointerUp(grab, { pointerId: 1, pointerType: 'mouse', clientY: 300 })
    expect(onClose).not.toHaveBeenCalled()
  })

  it('com alterações pendentes, arrastar pede confirmação; cancelar devolve a folha', async () => {
    const onClose = vi.fn()
    render(<><Modal title="Editar" onClose={onClose} dirty><p>corpo</p></Modal><ConfirmHost /></>)
    const dialog = screen.getByRole('dialog', { name: 'Editar' })
    size(dialog, 400)
    drag(document.querySelector('.ds-grab') as Element, 100, 300)
    expect(await screen.findByText('Descartar alterações?')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    await new Promise((r) => setTimeout(r, 30))
    expect(onClose).not.toHaveBeenCalled()
    expect(dialog.dataset.swiped).toBeUndefined()
  })

  it('o painel lateral fecha ao ser arrastado para a direita', async () => {
    const onClose = vi.fn()
    render(<Sheet title="Preferências" onClose={onClose}><p>corpo</p></Sheet>)
    size(screen.getByRole('dialog'), 600, 400)
    drag(document.querySelector('.ds-m-h') as Element, 100, 260, 'x')
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1))
  })
})

describe('foco e teclado', () => {
  it('no toque, abrir o modal NÃO foca o campo de texto (o teclado não abre sozinho)', () => {
    mockMedia(true)
    render(<Modal title="Editar" onClose={() => {}}><input aria-label="campo" /></Modal>)
    const dialog = screen.getByRole('dialog')
    expect(document.activeElement).toBe(dialog)
    expect(document.activeElement).not.toBe(screen.getByLabelText('campo'))
  })

  it('no toque, um data-autofocus explícito continua recebendo o foco', () => {
    mockMedia(true)
    render(<Modal title="Editar" onClose={() => {}}><input aria-label="campo" data-autofocus /></Modal>)
    expect(document.activeElement).toBe(screen.getByLabelText('campo'))
  })

  it('no mouse, o foco continua indo ao primeiro item', () => {
    render(<Modal title="Editar" onClose={() => {}}><input aria-label="campo" /></Modal>)
    expect(screen.getByRole('dialog').contains(document.activeElement)).toBe(true)
    expect(document.activeElement).not.toBe(screen.getByRole('dialog'))
  })

  it('a folha sobe acima do teclado (--ds-kb)', () => {
    Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
    const listeners: Array<() => void> = []
    Object.defineProperty(window, 'visualViewport', {
      configurable: true,
      value: { height: 500, offsetTop: 0, addEventListener: (_: string, fn: () => void) => listeners.push(fn), removeEventListener: () => {} },
    })
    render(<Modal title="Editar" onClose={() => {}}><input aria-label="campo" /></Modal>)
    expect((document.querySelector('.ds-ov') as HTMLElement).style.getPropertyValue('--ds-kb')).toBe('300px')
    Object.defineProperty(window, 'visualViewport', { configurable: true, value: undefined })
  })
})

describe('Sheet que não trava a página', () => {
  it('modal={false}: sem véu e sem prender o foco; o X e o Esc (com o foco nele) fecham', async () => {
    const onClose = vi.fn()
    const outside = document.createElement('button')
    document.body.appendChild(outside)
    outside.focus()
    render(<Sheet title="Preferências" modal={false} onClose={onClose}><input aria-label="campo" /></Sheet>)
    expect(document.querySelector('.ds-ov-s')).toBeNull()
    expect(document.querySelector('.ds-ov')?.getAttribute('data-modeless')).toBe('true')
    expect(screen.getByRole('dialog').getAttribute('aria-modal')).toBe('false')
    // o foco não foi roubado
    expect(document.activeElement).toBe(outside)
    // Esc com o foco fora do painel é da página, não dele
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(onClose).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Fechar' }))
    await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1))
    outside.remove()
  })

  it('por padrão continua modal: com véu e aria-modal', () => {
    render(<Sheet title="Preferências" onClose={() => {}}><p>x</p></Sheet>)
    expect(document.querySelector('.ds-ov-s')).not.toBeNull()
    expect(screen.getByRole('dialog').getAttribute('aria-modal')).toBe('true')
  })
})

describe('palavra explicada', () => {
  it('dentro de um modal, o Esc fecha só a explicação e devolve o foco à palavra', async () => {
    const onClose = vi.fn()
    render(<Modal title="Cartão" onClose={onClose}><HelpTerm title="Rotativo" text="Dívida com juros altos.">rotativo</HelpTerm></Modal>)
    const word = screen.getByRole('button', { name: /^rotativo/ })
    fireEvent.click(word)
    expect(document.activeElement).toBe(screen.getByRole('dialog', { name: 'Rotativo' }))
    fireEvent.keyDown(document.activeElement!, { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Rotativo' })).toBeNull())
    expect(document.activeElement).toBe(word)
    expect(onClose).not.toHaveBeenCalled()
  })
})
