// @vitest-environment jsdom
// Movimento v2: TextReveal (acessível e com escalonamento limitado), Collapse, Swap e saída animada (useExit).

import { useRef } from 'react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { axe } from 'vitest-axe'
import { mockLayoutApis, mockMatchMedia } from '../test-utils'
import { Collapse, Swap, TextReveal } from '../index'
import { motionMs, useExit } from '../headless/motion'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); vi.useRealTimers() })

describe('TextReveal', () => {
  it('leitor de tela lê o título inteiro; as palavras animadas ficam escondidas dele', async () => {
    const { container } = render(<TextReveal as="h1" text="Seu ano em treino" />)
    const h = screen.getByRole('heading', { name: 'Seu ano em treino' })
    const words = h.querySelectorAll('.ds-trv-w')
    expect(words).toHaveLength(4)
    words.forEach((w) => expect(w.getAttribute('aria-hidden')).toBe('true'))
    expect((await axe(container)).violations).toEqual([])
  })

  it('escalonamento para em 7 passos (7 × 40 ms < 300 ms)', () => {
    render(<TextReveal text="um dois três quatro cinco seis sete oito nove dez" />)
    const steps = [...document.querySelectorAll<HTMLElement>('.ds-trv-w')].map((w) => Number(w.style.getPropertyValue('--ds-i')))
    expect(steps.slice(0, 8)).toEqual([0, 1, 2, 3, 4, 5, 6, 7])
    expect(Math.max(...steps)).toBe(7)
  })
})

describe('Collapse e Swap', () => {
  it('Collapse fechado fica inerte (fora do Tab) e aberto expõe o conteúdo', () => {
    const { rerender } = render(<Collapse open={false}><button type="button">Dentro</button></Collapse>)
    const root = document.querySelector('.ds-collapse')!
    expect(root.getAttribute('data-open')).toBe('false')
    expect(root.hasAttribute('inert')).toBe(true)
    rerender(<Collapse open><button type="button">Dentro</button></Collapse>)
    expect(root.getAttribute('data-open')).toBe('true')
    expect(root.hasAttribute('inert')).toBe(false)
  })

  it('Swap remonta o conteúdo quando a chave muda', () => {
    const { rerender } = render(<Swap k={1}>1</Swap>)
    const first = document.querySelector('.ds-swap')
    rerender(<Swap k={2}>2</Swap>)
    expect(document.querySelector('.ds-swap')).not.toBe(first)
    expect(document.querySelector('.ds-swap')?.textContent).toBe('2')
  })
})

function Closer({ onDone }: { onDone: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const { closing, close } = useExit(ref, onDone)
  return <div ref={ref} data-closing={closing ? '1' : '0'}><button type="button" onClick={close}>Fechar</button></div>
}

describe('useExit', () => {
  it('sem CSS de movimento (ou com movimento desligado) fecha na hora', () => {
    const done = vi.fn()
    render(<Closer onDone={done} />)
    fireEvent.click(screen.getByText('Fechar'))
    expect(done).toHaveBeenCalledTimes(1)
  })

  it('com duração no token: liga closing e só chama onDone depois dela (uma vez)', () => {
    vi.useFakeTimers()
    const done = vi.fn()
    const { container } = render(<Closer onDone={done} />)
    const el = container.firstElementChild as HTMLElement
    el.style.setProperty('--ds-dur-quick', '150ms')
    fireEvent.click(screen.getByText('Fechar'))
    fireEvent.click(screen.getByText('Fechar'))
    expect(el.getAttribute('data-closing')).toBe('1')
    expect(done).not.toHaveBeenCalled()
    act(() => { vi.advanceTimersByTime(150) })
    expect(done).toHaveBeenCalledTimes(1)
  })

  it('motionMs: 0 dentro de [data-ds-motion="off"]; lê ms e s', () => {
    const wrap = document.createElement('div')
    const el = document.createElement('div')
    wrap.appendChild(el)
    document.body.appendChild(wrap)
    el.style.setProperty('--ds-dur-fast', '0.25s')
    expect(motionMs(el, 'dur-fast')).toBe(250)
    wrap.setAttribute('data-ds-motion', 'off')
    expect(motionMs(el, 'dur-fast')).toBe(0)
    wrap.remove()
  })
})
