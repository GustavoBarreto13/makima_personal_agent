// @vitest-environment jsdom
// Botão "Aparência" da barra da nota: popover no computador, folha de baixo (sem véu) no celular.

import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { DEFAULT_PREFS } from '../context'
import { AppearanceButton } from './Appearance'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1024 }) })

describe('AppearanceButton', () => {
  it('no computador abre um popover preso ao botão', () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1280 })
    const { container } = render(<AppearanceButton prefs={DEFAULT_PREFS} setPrefs={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Aparência do texto' }))
    const pop = screen.getByRole('dialog', { name: 'Aparência do texto' })
    expect(pop.hasAttribute('data-sheet')).toBe(false)
    expect(container.contains(pop)).toBe(true)
  })

  it('no celular vira uma folha de baixo, fora do botão, com X para fechar', () => {
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 390 })
    const { container } = render(<AppearanceButton prefs={DEFAULT_PREFS} setPrefs={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Aparência do texto' }))
    const pop = screen.getByRole('dialog', { name: 'Aparência do texto' })
    expect(pop.getAttribute('data-sheet')).toBe('true')
    expect(container.contains(pop)).toBe(false) // vai por portal: não fica presa (nem cortada) pela barra da nota
    expect(document.querySelector('.ds-ov-s')).toBeNull() // sem véu: o texto atrás continua à vista
    fireEvent.click(screen.getAllByRole('button', { name: 'Fechar' })[0])
  })
})

describe('Desfazer da aparência', () => {
  it('um arraste inteiro cria uma única inversa que pode ser usada após recarregar', () => {
    let stored: typeof DEFAULT_PREFS = { ...DEFAULT_PREFS, leading: 1.75 }
    const persist = vi.fn((patch: Partial<typeof DEFAULT_PREFS>) => { stored = { ...stored, ...patch } })
    const view = render(<AppearanceButton prefs={stored} setPrefs={persist} />)
    fireEvent.click(screen.getByRole('button', { name: 'Aparência do texto' }))
    const slider = screen.getByRole('slider', { name: 'Espaço entre linhas' })
    fireEvent.pointerDown(slider, { pointerId: 1 })
    fireEvent.change(slider, { target: { value: '1.8' } })
    view.rerender(<AppearanceButton prefs={stored} setPrefs={persist} />)
    fireEvent.change(slider, { target: { value: '1.9' } })
    view.rerender(<AppearanceButton prefs={stored} setPrefs={persist} />)
    fireEvent.pointerUp(slider, { pointerId: 1 })
    expect(stored).toMatchObject({ leading: 1.9, appearanceUndo: { leading: 1.75 } })
    expect(persist.mock.calls).toEqual([[{ leading: 1.8, appearanceUndo: { leading: 1.75 } }], [{ leading: 1.9 }]])

    view.unmount()
    stored = JSON.parse(JSON.stringify(stored))
    render(<AppearanceButton prefs={stored} setPrefs={persist} />)
    fireEvent.click(screen.getByRole('button', { name: 'Aparência do texto' }))
    fireEvent.click(screen.getByRole('button', { name: 'Desfazer' }))
    expect(stored).toMatchObject({ leading: 1.75, appearanceUndo: null })
  })

  it('restaura o conjunto novo, inclusive tipografia inteligente', () => {
    const setPrefs = vi.fn()
    render(<AppearanceButton prefs={{ ...DEFAULT_PREFS, smartTypography: false, font: 'serif', textSize: 22 }} setPrefs={setPrefs} />)
    fireEvent.click(screen.getByRole('button', { name: 'Aparência do texto' }))
    fireEvent.click(screen.getByRole('button', { name: 'Voltar ao padrão' }))
    expect(setPrefs).toHaveBeenCalledWith({
      font: 'sans', textSize: null, leading: null, measure: 100, smartTypography: true,
      appearanceUndo: { font: 'serif', textSize: 22, smartTypography: false },
    })
  })
})
