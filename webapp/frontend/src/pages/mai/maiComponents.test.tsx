// @vitest-environment jsdom
// Testes dos componentes de nota e status da Mai (séries) e dos utilitários de pôster do maiApi.

import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { RateInput, Stars } from './components/Stars'
import { StatusChip, STATUS_LABELS } from './components/StatusChip'
import { posterPalette, posterUrl } from './maiApi'

afterEach(cleanup)

describe('Stars', () => {
  it('sempre desenha 5 estrelas', () => {
    const { container } = render(<Stars rating={3} />)
    expect(container.querySelectorAll('.stars > span')).toHaveLength(5)
  })

  it('mostra o número com uma casa decimal só quando pedido', () => {
    render(<Stars rating={4.5} showNum />)
    expect(screen.getByText('4.5')).toBeTruthy()
    cleanup()
    render(<Stars rating={4.5} />)
    expect(screen.queryByText('4.5')).toBeNull()
  })

  it('nota com meia estrela gera exatamente uma estrela cortada ao meio', () => {
    const { container } = render(<Stars rating={2.5} />)
    expect(container.querySelectorAll('[style*="clip-path"]')).toHaveLength(1)
    cleanup()
    expect(render(<Stars rating={3} />).container.querySelectorAll('[style*="clip-path"]')).toHaveLength(0)
  })

  it('aplica a classe do tamanho', () => {
    expect(render(<Stars rating={1} size="lg" />).container.querySelector('.stars.lg')).not.toBeNull()
  })
})

describe('RateInput', () => {
  const metades = (c: HTMLElement) => c.querySelectorAll('.rate-half')

  it('tem duas zonas de clique por estrela (esquerda = meia nota, direita = nota cheia)', () => {
    const { container } = render(<RateInput value={null} onChange={() => {}} />)
    expect(metades(container)).toHaveLength(10)
  })

  it('clicar na metade esquerda da 3ª estrela dá 2.5, e na direita dá 3', () => {
    const aoMudar = vi.fn()
    const { container } = render(<RateInput value={null} onChange={aoMudar} />)
    fireEvent.click(metades(container)[4])      // 3ª estrela, esquerda
    fireEvent.click(metades(container)[5])      // 3ª estrela, direita
    expect(aoMudar.mock.calls).toEqual([[2.5], [3]])
  })

  it('clicar na nota que já está selecionada remove a nota', () => {
    const aoMudar = vi.fn()
    const { container } = render(<RateInput value={3} onChange={aoMudar} />)
    fireEvent.click(metades(container)[5])
    expect(aoMudar).toHaveBeenCalledWith(null)
  })

  it('o botão × limpa a nota e só aparece quando há nota', () => {
    const aoMudar = vi.fn()
    render(<RateInput value={4} onChange={aoMudar} />)
    expect(screen.getByText('4.0')).toBeTruthy()
    fireEvent.click(screen.getByText('×'))
    expect(aoMudar).toHaveBeenCalledWith(null)
    cleanup()
    render(<RateInput value={null} onChange={() => {}} />)
    expect(screen.queryByText('×')).toBeNull()
  })
})

describe('StatusChip', () => {
  it('sem onSelect é só um rótulo (não é botão)', () => {
    render(<StatusChip status="assistindo" />)
    expect(screen.getByText('Assistindo')).toBeTruthy()
    expect(screen.queryByRole('button')).toBeNull()
  })

  it('tem rótulo em português para os 5 status', () => {
    expect(Object.keys(STATUS_LABELS).sort()).toEqual(['abandonada', 'assistindo', 'concluida', 'pausada', 'quero_assistir'])
  })

  it('com onSelect abre o menu, escolhe um status e fecha', () => {
    const aoEscolher = vi.fn()
    render(<StatusChip status="assistindo" onSelect={aoEscolher} />)
    fireEvent.click(screen.getByRole('button', { name: /Assistindo/ }))
    expect(screen.getAllByRole('option')).toHaveLength(5)
    fireEvent.click(screen.getByRole('option', { name: /Concluída/ }))
    expect(aoEscolher).toHaveBeenCalledWith('concluida')
    expect(screen.queryByRole('listbox')).toBeNull()
  })

  it('Esc fecha o menu sem escolher nada', () => {
    const aoEscolher = vi.fn()
    render(<StatusChip status="pausada" onSelect={aoEscolher} />)
    fireEvent.click(screen.getByRole('button'))
    expect(screen.getByRole('listbox')).toBeTruthy()
    fireEvent.keyDown(document, { key: 'Escape' })
    expect(screen.queryByRole('listbox')).toBeNull()
    expect(aoEscolher).not.toHaveBeenCalled()
  })

  it('marca o status atual como selecionado no menu', () => {
    render(<StatusChip status="pausada" onSelect={() => {}} />)
    fireEvent.click(screen.getByRole('button'))
    expect(screen.getByRole('option', { name: /Pausada/ }).getAttribute('aria-selected')).toBe('true')
  })
})

describe('utilitários de pôster', () => {
  it('a paleta é estável: o mesmo título sempre recebe a mesma cor', () => {
    expect(posterPalette('Dark')).toBe(posterPalette('Dark'))
  })

  it('títulos diferentes podem cair em paletas diferentes e a paleta é sempre uma das 12', () => {
    const paletas = new Set(['Dark', 'Severance', 'The Wire', 'Lost', 'Fargo', 'Chernobyl'].map(posterPalette))
    expect(paletas.size).toBeGreaterThan(1)
    expect(paletas.size).toBeLessThanOrEqual(12)
  })

  it('posterUrl devolve a URL ou null', () => {
    expect(posterUrl({ poster_url: 'http://x/p.jpg' })).toBe('http://x/p.jpg')
    expect(posterUrl({ poster_url: null })).toBeNull()
  })
})
