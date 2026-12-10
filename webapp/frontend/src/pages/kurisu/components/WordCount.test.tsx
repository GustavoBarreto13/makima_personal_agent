// @vitest-environment jsdom
// Contador e meta do dia: texto, anel só com meta, e a comemoração só quando a meta é batida durante a escrita.
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { WordCount } from './WordCount'

afterEach(cleanup)

describe('WordCount', () => {
  it('mostra as palavras da nota e as de hoje; sem meta, sem anel', () => {
    const { container } = render(<WordCount words={1234} today={412} goal={0} />)
    expect(screen.getByText(/1\.234 palavras · hoje \+412/)).toBeTruthy()
    expect(container.querySelector('.kr-ring')).toBeNull()
  })

  it('com meta: o anel aparece e diz quanto falta; batida, avisa', () => {
    const { container, rerender } = render(<WordCount words={10} today={150} goal={300} />)
    expect(screen.getByText(/hoje \+150 de 300/)).toBeTruthy()
    expect(container.querySelector('.kr-ring')).toBeTruthy()
    rerender(<WordCount words={10} today={320} goal={300} />)
    expect(screen.getByText(/meta do dia batida/)).toBeTruthy()
    // passou de baixo para cima da meta durante a escrita: comemora
    expect(container.querySelector('.kr-ring.is-cheer')).toBeTruthy()
    // o leitor de tela ouve só a meta batida (a contagem em si não é anunciada a cada gravação)
    expect(container.querySelector('[aria-live]')?.textContent).toBe('Meta do dia batida')
  })

  it('a contagem não é anunciada ao leitor de tela enquanto se escreve', () => {
    const { container } = render(<WordCount words={10} today={120} goal={300} />)
    expect(container.querySelector('.kr-count')?.getAttribute('aria-live')).toBeNull()
    expect(container.querySelector('[aria-live]')?.textContent).toBe('')
  })

  it('abrir a tela com a meta já batida não comemora de novo', () => {
    const { container } = render(<WordCount words={10} today={500} goal={300} />)
    expect(container.querySelector('.kr-ring.is-cheer')).toBeNull()
  })

  it('enquanto o total de hoje não chegou, mostra só as palavras da nota', () => {
    render(<WordCount words={1} today={null} goal={300} />)
    expect(screen.getByText('1 palavra')).toBeTruthy()
  })
})
