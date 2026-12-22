// @vitest-environment jsdom
// Slider do Design System: rótulo ligado ao campo, valor formatado e mudança pelo teclado/arraste.

import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { Slider } from './form'

describe('Slider', () => {
  it('mostra o rótulo, o valor formatado e as pontas, e avisa a mudança como número', () => {
    const onChange = vi.fn()
    render(<Slider label="Largura do texto" value={68} min={45} max={110} onChange={onChange} format={(v) => `${v} letras`} ends={['Mais margem', 'Mais largo']} />)
    const range = screen.getByLabelText('Largura do texto') as HTMLInputElement
    expect(range.type).toBe('range')
    expect(range.getAttribute('aria-valuetext')).toBe('68 letras')
    expect(screen.getByText('Mais margem')).toBeTruthy()
    fireEvent.change(range, { target: { value: '80' } })
    expect(onChange).toHaveBeenCalledWith(80)
  })

  it('magnético: na mão segue o dedo e avisa só passos inteiros; solto, volta ao passo', () => {
    const onChange = vi.fn()
    render(<Slider label="Lembrar" magnetic value={90} min={70} max={99} onChange={onChange} />)
    const range = screen.getByLabelText('Lembrar') as HTMLInputElement
    fireEvent.pointerDown(range)
    fireEvent.change(range, { target: { value: '90.3' } })
    expect(onChange).not.toHaveBeenCalled()
    expect(range.value).toBe('90.3')
    fireEvent.change(range, { target: { value: '91.6' } })
    expect(onChange).toHaveBeenCalledExactlyOnceWith(92)
    fireEvent.pointerUp(range)
    expect(range.value).toBe('90')
    // Pelo teclado, um passo por vez.
    fireEvent.change(range, { target: { value: '89' } })
    expect(onChange).toHaveBeenLastCalledWith(89)
  })
})
