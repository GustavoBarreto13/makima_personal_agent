// @vitest-environment jsdom
// Barra de baixo ligada às rotas: cinco itens, lugar marcado certo e página inicial escolhida em Preferências.

import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { BrowserRouter, useLocation } from 'react-router-dom'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { AppShell } from './design'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from './design/test-utils'
import { MobileBar, StartPage } from './MobileBar'
import { QuickProvider } from './quick/QuickProvider'

vi.mock('./pages/avisos/components/NotificationBell', () => ({ NotificationBell: () => null }))
beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
afterEach(() => { cleanup(); localStorage.clear(); setMockWidth(1200); window.history.replaceState(null, '', '/') })

/** Tela mínima: mostra o endereço que o ROTEADOR conhece (não só o da janela). */
function Screen() {
  const { pathname, hash } = useLocation()
  return (
    <AppShell embedded agent={{ id: 'kaguya', name: 'Kaguya', subtitle: '' }} active="a" onNavigate={() => {}} title="Tela"
      primary={{ label: 'Nova', icon: 'add', onClick: () => {} }} onGoAgent={() => {}}
      nav={[{ label: 'Seções', items: [{ id: 'a', label: 'Tela', icon: 'home' }] }]}>
      <output>{pathname + hash}</output>
    </AppShell>
  )
}
const open = (url: string) => {
  setMockWidth(390)
  window.history.replaceState(null, '', url)
  // Mesma ordem do App.tsx: roteador, página inicial e barra montam juntos.
  render(<BrowserRouter><StartPage /><QuickProvider><MobileBar><Screen /></MobileBar></QuickProvider></BrowserRouter>)
  return within(screen.getByRole('navigation', { name: 'Navegação principal' }))
}

it('abre na página escolhida, e "Hoje" leva de volta ao Hub', async () => {
  localStorage.setItem('ds:prefs:makima', JSON.stringify({ start: 'kaguya' }))
  const bar = open('/')
  expect(screen.getByRole('status').textContent).toBe('/kaguya')
  expect(bar.getAllByRole('button').map((b) => b.textContent)).toEqual(['Hoje', 'Buscar', 'Chat', 'Apps', 'Registrar'])
  expect(bar.getByRole('button', { name: 'Apps' }).getAttribute('aria-current')).toBe('page') // dentro de um agente
  await userEvent.click(bar.getByRole('button', { name: 'Hoje' }))
  expect(screen.getByRole('status').textContent).toBe('/#hoje')
  expect(bar.getByRole('button', { name: 'Hoje' }).getAttribute('aria-current')).toBe('page')
})

it('um link com destino próprio não é trocado pela página inicial', () => {
  localStorage.setItem('ds:prefs:makima', JSON.stringify({ start: 'kaguya' }))
  open('/#conversar/aviso-41')
  expect(screen.getByRole('status').textContent).toBe('/#conversar/aviso-41')
})
