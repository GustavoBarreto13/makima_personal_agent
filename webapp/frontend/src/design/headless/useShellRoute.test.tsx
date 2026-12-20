// @vitest-environment jsdom
// useShellRoute: subcaminho limpo, fallback do #hash antigo, goto sem #hash e Voltar/Avançar.

import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { pathFor, subFromPath, useShellRoute } from './useShellRoute'

afterEach(cleanup)

/** Sonda: mostra o subcaminho e a URL atual, e expõe botões de navegação. */
function Probe() {
  const { sub, goto } = useShellRoute('/frieren')
  const loc = useLocation()
  const nav = useNavigate()
  return (
    <div>
      <span data-testid="sub">{sub}</span>
      <span data-testid="url">{loc.pathname + loc.search + loc.hash}</span>
      <button onClick={() => goto('diario')}>diario</button>
      <button onClick={() => goto('')}>inicio</button>
      <button onClick={() => goto('livro/9', true)}>trocar</button>
      <button onClick={() => nav(-1)}>voltar</button>
    </div>
  )
}

const renderAt = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><Probe /></MemoryRouter>)

describe('helpers puros', () => {
  it('subFromPath extrai o subcaminho relativo ao agente', () => {
    expect(subFromPath('/frieren/livro/12', '/frieren')).toBe('livro/12')
    expect(subFromPath('/frieren', '/frieren')).toBe('')
    expect(subFromPath('/frieren/', '/frieren')).toBe('')
    expect(subFromPath('/frierenx/a', '/frieren')).toBe('')
    expect(subFromPath('/outro', '/frieren')).toBe('')
  })
  it('pathFor monta o caminho limpo', () => {
    expect(pathFor('/frieren', 'livro/12')).toBe('/frieren/livro/12')
    expect(pathFor('/frieren/', '#diario')).toBe('/frieren/diario')
    expect(pathFor('/frieren', '')).toBe('/frieren')
    expect(pathFor('/', 'conversar')).toBe('/conversar')
  })
})

describe('useShellRoute', () => {
  it('lê o subcaminho do path limpo', () => {
    renderAt('/frieren/livro/12')
    expect(screen.getByTestId('sub').textContent).toBe('livro/12')
  })

  it('na raiz do agente o subcaminho é vazio', () => {
    renderAt('/frieren')
    expect(screen.getByTestId('sub').textContent).toBe('')
  })

  it('converte #hash antigo em path limpo, preservando a query', async () => {
    renderAt('/frieren?x=1#livro/12')
    expect(screen.getByTestId('sub').textContent).toBe('livro/12')
    await waitFor(() => expect(screen.getByTestId('url').textContent).toBe('/frieren/livro/12?x=1'))
  })

  it('preserva ações transitórias vindas do hash (compartilhar/<busca>)', async () => {
    renderAt('/frieren#compartilhar/duna')
    expect(screen.getByTestId('sub').textContent).toBe('compartilhar/duna')
    await waitFor(() => expect(screen.getByTestId('url').textContent).toBe('/frieren/compartilhar/duna'))
  })

  it('goto navega para path limpo e nunca escreve #hash', async () => {
    const user = userEvent.setup()
    renderAt('/frieren')
    await user.click(screen.getByRole('button', { name: 'diario' }))
    expect(screen.getByTestId('url').textContent).toBe('/frieren/diario')
    expect(screen.getByTestId('sub').textContent).toBe('diario')
    await user.click(screen.getByRole('button', { name: 'inicio' }))
    expect(screen.getByTestId('url').textContent).toBe('/frieren')
  })

  it('Voltar volta para a tela anterior; replace não empilha', async () => {
    const user = userEvent.setup()
    renderAt('/frieren')
    await user.click(screen.getByRole('button', { name: 'diario' }))
    await user.click(screen.getByRole('button', { name: 'trocar' })) // replace: /frieren/livro/9 no lugar do diário
    expect(screen.getByTestId('url').textContent).toBe('/frieren/livro/9')
    await user.click(screen.getByRole('button', { name: 'voltar' }))
    expect(screen.getByTestId('url').textContent).toBe('/frieren')
  })

  it('não empilha entrada repetida quando já está na tela', async () => {
    const user = userEvent.setup()
    renderAt('/frieren/diario')
    await user.click(screen.getByRole('button', { name: 'diario' }))
    await user.click(screen.getByRole('button', { name: 'voltar' })) // sem entrada anterior: continua na mesma
    expect(screen.getByTestId('url').textContent).toBe('/frieren/diario')
  })
})
