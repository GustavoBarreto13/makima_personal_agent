// @vitest-environment jsdom
// Rotas reais da Mai: a tela vem da URL (/mai/diario), o menu troca a URL e o compartilhamento abre o adicionar.

import { MemoryRouter, useLocation } from 'react-router-dom'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'

// Toda chamada à API falha: o teste olha só a navegação (cada tela trata o erro sozinha).
vi.mock('./maiApi', () => ({
  maiApi: new Proxy({}, { get: () => () => Promise.reject(new Error('sem rede')) }),
}))

import { MaiShell } from './MaiShell'

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(cleanup)

/** Mostra a URL atual do roteador. */
function Where() {
  const l = useLocation()
  return <span data-testid="where">{l.pathname + l.search + l.hash}</span>
}

const open = (entry: string) => render(<MemoryRouter initialEntries={[entry]}><Where /><MaiShell /></MemoryRouter>)
const activeItem = () => document.querySelector('.nav-item.active')?.textContent ?? ''

describe('MaiShell com URL limpa', () => {
  it.each([
    ['/mai', 'Início'],
    ['/mai/catalogo', 'Catálogo'],
    ['/mai/catalogo/assistindo', 'Catálogo'],
    ['/mai/diario', 'Diário'],
    ['/mai/watchlist', 'Watchlist'],
    ['/mai/proximos', 'Próximos'],
    ['/mai/estatisticas', 'Stats'],
  ])('%s marca %s no menu', async (entry, label) => {
    open(entry)
    await waitFor(() => expect(activeItem()).toContain(label))
  })

  it('o menu troca a URL', async () => {
    const user = userEvent.setup()
    open('/mai')
    await user.click(screen.getByRole('button', { name: /Diário/ }))
    expect(screen.getByTestId('where').textContent).toBe('/mai/diario')
    await user.click(screen.getByRole('button', { name: /Catálogo/ }))
    expect(screen.getByTestId('where').textContent).toBe('/mai/catalogo')
  })

  it('/mai/compartilhar/<busca> abre o adicionar e volta para /mai', async () => {
    open('/mai/compartilhar/the-bear')
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/mai'))
  })

  it('#compartilhar/<busca> antigo vira /mai', async () => {
    open('/mai#compartilhar/the-bear')
    await waitFor(() => expect(screen.getByTestId('where').textContent).toBe('/mai'))
  })
})
