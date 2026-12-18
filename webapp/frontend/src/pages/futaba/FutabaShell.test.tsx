// @vitest-environment jsdom
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { FutabaShell } from './FutabaShell'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('../../lib/api', () => ({ api: http }))
beforeAll(() => {
  mockMatchMedia(false)
  mockLayoutApis()
})
afterEach(() => {
  cleanup()
  __resetToasts()
  localStorage.clear()
  vi.clearAllMocks()
})

const game = {
  id: 'g1',
  title: 'Hades',
  status: 'jogando',
  total_minutes: 95,
  platform_played: 'steam',
  genres: null,
  tags: null,
}
function show(hash = '', games = [game]) {
  http.get.mockImplementation(async () => ({
    games,
    hero: game,
    game,
    jogando: null,
    continuo: null,
    favorites: null,
    recent_logs: null,
    play_logs: null,
    vault_items: null,
  }))
  http.post.mockResolvedValue({ status: 'ok' })
  render(
    <MemoryRouter initialEntries={['/games' + hash]}>
      <FutabaShell />
    </MemoryRouter>,
  )
  return userEvent.setup()
}
it('registra uma sessão sem abrir o modal para uma correspondência exata', async () => {
  const user = show()
  await user.type(await screen.findByLabelText('Registro rápido'), 'Hades 2h30 @steam{Enter}')
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith(
      '/api/games/logs',
      expect.objectContaining({ game_id: 'g1', duration_minutes: 150, platform: 'steam' }),
    ),
  )
  expect(http.post).toHaveBeenCalledTimes(1)
})
it('pede escolha antes de gravar títulos ambíguos', async () => {
  const user = show('', [game, { ...game, id: 'g2' }])
  await user.type(await screen.findByLabelText('Registro rápido'), 'Hades 30min{Enter}')
  expect(await screen.findByRole('dialog')).toBeTruthy()
  expect(http.post).not.toHaveBeenCalled()
})
it('abre a ficha com coleções nulas', async () => {
  show('#jogo/g1')
  expect(await screen.findByText('1h 35min de jogo', { exact: false })).toBeTruthy()
})
it('recebe um compartilhamento sem adicionar automaticamente', async () => {
  show('#compartilhar/Final%20Fantasy')
  expect(await screen.findByDisplayValue('Final Fantasy')).toBeTruthy()
  expect(http.post).not.toHaveBeenCalled()
})
