// @vitest-environment jsdom
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { FutabaShell } from './FutabaShell'
import { addDaysISO } from '../../design/core/format'
import { today } from './games'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), patch: vi.fn(), del: vi.fn() }))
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
function show(hash = '', games = [game], home = {}) {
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
    ...home,
  }))
  for (const write of [http.post, http.patch, http.del]) write.mockResolvedValue({ status: 'ok' })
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
it('acolhe uma jogoteca vazia sem indicadores', async () => {
  show('#inicio', [], { hero: null, counts: null })
  expect(await screen.findByText('Sua jogoteca começa aqui')).toBeTruthy()
  expect(screen.queryByText('Tempo · 7 dias')).toBeNull()
})
it('aceita coleções e métricas nulas', async () => {
  show('', [game], { counts: null, logs: null, kpis: null, upcoming_releases: null })
  expect(await screen.findByText('Continue Hades')).toBeTruthy()
  expect(screen.getByText('Diário indisponível')).toBeTruthy()
  expect(screen.getByText('1 em andamento · 0 zerados')).toBeTruthy()
})
it('mantém o destaque na grade e sorteia só quando solicitado', async () => {
  const user = show('', [game, { ...game, id: 'g2', title: 'Gris', status: 'backlog' }], {
    jogando: [{ ...game, hltb_main_hours: 10 }],
    recent_logs: [{ id: 'l', game_id: 'g1', duration_minutes: 45 }],
    upcoming_releases: [{ ...game, release_date: '2027-02-08' }],
  })
  expect(await screen.findByRole('progressbar')).toBeTruthy()
  expect(screen.getByText('fev')).toBeTruthy()
  expect(screen.getByText('45min')).toBeTruthy()
  expect(screen.queryByText('Jogar agora')).toBeNull()
  await user.click(screen.getByText('Sortear'))
  expect(screen.getByText('Jogar agora')).toBeTruthy()
  await user.click(screen.getByText('Fechar'))
  expect(screen.queryByText('Jogar agora')).toBeNull()
})
it('mostra a semana anterior sem sinal de queda e oferece favoritos pelo DS', async () => {
  show('', [game], { logs: [{ played_date: addDaysISO(today(), -8), duration_minutes: 90 }] })
  expect(await screen.findByText('Semana anterior: 1h 30min')).toBeTruthy()
  expect(http.get).toHaveBeenCalledWith('/api/games/logs?limit=200')
  expect(screen.getByRole('button', { name: 'Escolher até quatro favoritos' }).classList.contains('ds-btn')).toBe(true)
})

it('distingue os oito status do acervo e mantém a mensagem calma sem sessões', async () => {
  show('', [game], {
    logs: [],
    counts: { jogando: 1, continuo: 1, backlog: 1, zerado: 1, pausado: 1, abandonado: 1, wishlist: 1, biblioteca: 1 },
  })
  expect(await screen.findByText('Quando quiser, registre uma sessão.')).toBeTruthy()
  const slices = document.querySelectorAll<HTMLElement>('.ft-bar i')
  expect(Array.from(slices, (slice) => slice.style.background)).toEqual(
    ['accent', 'chart-6', 'chart-3', 'chart-1', 'chart-7', 'chart-4', 'chart-5', 'chart-8'].map(
      (tone) => `var(--ds-${tone})`,
    ),
  )
})

it('salva a edição de um jogo com capa enviada do aparelho e ainda recusa endereço inválido', async () => {
  // A capa enviada fica num caminho do próprio servidor; o campo de endereço recusava e o botão Salvar não fazia nada.
  const user = show('#jogo/g1', [game], { game: { ...game, manual_minutes: 0, cover_url: '/media/games/g1/cover?v=1' } })
  await user.click(await screen.findByRole('button', { name: 'Editar' }))
  const title = await screen.findByLabelText('Título')
  await user.clear(title)
  await user.type(title, 'Hades II')
  const cover = screen.getByLabelText<HTMLInputElement>('Capa')
  await user.clear(cover)
  await user.type(cover, 'capa.jpg')
  await user.click(screen.getByRole('button', { name: 'Salvar alterações' }))
  expect(http.patch).not.toHaveBeenCalled()
  expect(cover.closest('details')!.open).toBe(true) // o erro fica à vista
  await user.clear(cover)
  await user.type(cover, '/media/games/g1/cover?v=1')
  await user.click(screen.getByRole('button', { name: 'Salvar alterações' }))
  await waitFor(() => expect(http.patch).toHaveBeenCalledWith('/api/games/g1', { title: 'Hades II' }))
})

it('desfaz a exclusão de um link do Cofre', async () => {
  const user = show('#jogo/g1', [game], { vault_items: [{ id: 'v1', title: 'Mapa', url: 'https://x.dev' }] })
  await user.click(await screen.findByRole('tab', { name: /Cofre/ }))
  await user.click(await screen.findByRole('button', { name: 'Excluir link' }))
  await user.click(await screen.findByRole('button', { name: /Desfazer/ }))
  expect(http.del.mock.calls[0][0]).toBe('/api/games/vault/v1')
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/games/vault/v1/restore', {}))
})

it('desfaz com o que o servidor anotou, tenta de novo se falhar e, sem internet, cancela o envio guardado', async () => {
  const user = show('#jogo/g1')
  const undo = { path: '/g1/undo', changes: { game: { liked: [false, true] } }, mark: null }
  http.patch.mockResolvedValueOnce({ status: 'ok', undo })
  await user.click(await screen.findByRole('button', { name: 'Curtir' }))
  http.post.mockRejectedValueOnce(new Error('Sem internet'))
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await screen.findByText('Sem internet')
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await screen.findByText('Desfeito')
  expect(http.post.mock.calls).toEqual(Array(2).fill(['/api/games/g1/undo', { steps: [undo] }]))
  // Sem internet, a resposta inventada traz só o número provisório: é ele que diz à fila qual envio cancelar.
  http.patch.mockResolvedValueOnce({ status: 'ok', queued: true, undo: { tmp: -1 } })
  await user.click(screen.getByRole('button', { name: 'Curtir' }))
  await screen.findByText('Curtido')
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await waitFor(() => expect(http.post.mock.lastCall![1]).toEqual({ steps: [expect.objectContaining({ tmp: -1 })] }))
})
