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
