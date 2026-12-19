// @vitest-environment jsdom
// Testes da tela da Maomao (spec 084): registro em poucos toques, tom sem culpa e sem meta de água.
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { MaomaoShell } from './MaomaoShell'

const http = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn() }))
vi.mock('../../lib/api', () => ({
  api: http,
  authFetch: vi.fn(),
  apiUrl: (p: string) => p,
}))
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

const day = (over = {}) => ({
  day: '2026-12-18',
  daily_state: { gut_state: 'estavel' },
  violet_context: { available: false, emotions: [] },
  suggestions: { hide_heavy: false, highlight_rescue: false },
  meals: [],
  blocks_nourished: 0,
  symptoms: [],
  supplements: [{ id: 1, name: 'Vitamina D', dose_note: '', reminder_time: null, taken: false }],
  hydration: { total_ml: 1600, bottles: 2, label: '1,6 L' },
  ...over,
})

function show(hash = '', data = day()) {
  http.get.mockImplementation(async (path: string) => {
    if (path.includes('/bottles')) return { bottles: [{ id: 7, name: 'Grande', volume_ml: 1000 }] }
    if (path.includes('/week')) return { days: [] }
    if (path.includes('/symptoms')) return { symptoms: [] }
    return data
  })
  http.post.mockResolvedValue({ status: 'ok' })
  http.put.mockResolvedValue({ status: 'ok' })
  render(
    <MemoryRouter initialEntries={['/maomao' + hash]}>
      <MaomaoShell />
    </MemoryRouter>,
  )
  return userEvent.setup()
}

it('mostra os 4 blocos e o total de água sem meta nem porcentagem', async () => {
  show()
  expect(await screen.findByText('Café da manhã')).toBeTruthy()
  expect(screen.getByText('Janta')).toBeTruthy()
  expect(screen.getByText('hoje: 1,6 L')).toBeTruthy()
  // Nada de linguagem de cobrança na tela.
  expect(document.body.textContent).not.toMatch(/meta|sequência|streak|falhou|esqueceu|%/i)
})

it('registra uma garrafa inteira com 1 toque', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Grande 1,0 L/ }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith('/api/maomao/hydration', expect.objectContaining({ bottle_id: 7, quantity: 1 })),
  )
})

it('marca o suplemento como tomado em 1 toque', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Vitamina D/ }))
  await waitFor(() => expect(http.post).toHaveBeenCalledWith('/api/maomao/supplements/1/toggle', expect.anything()))
})

it('troca a fase do intestino e adapta a mensagem do dia', async () => {
  show('', day({ daily_state: { gut_state: 'crise' }, suggestions: { hide_heavy: true, highlight_rescue: true } }))
  expect(await screen.findByText(/Poucas garfadas já são cuidado/)).toBeTruthy()
})

it('registra uma refeição com poucas garfadas e conta como cuidado', async () => {
  const user = show()
  await user.click(await screen.findByText('Almoço'))
  await user.click(await screen.findByRole('button', { name: 'Só umas garfadas' }))
  await user.click(screen.getByRole('button', { name: 'Salvar' }))
  await waitFor(() =>
    expect(http.post).toHaveBeenCalledWith(
      '/api/maomao/meals',
      expect.objectContaining({ block: 'almoco', portion_eaten: 'poucas_garfadas' }),
    ),
  )
})

it('o sintoma não pede vínculo com refeição e só salva com algo marcado', async () => {
  const user = show()
  await user.click(await screen.findByRole('button', { name: /Registrar sintoma/ }))
  const salvar = await screen.findByRole('button', { name: 'Salvar' })
  expect((salvar as HTMLButtonElement).disabled).toBe(true)
  // O formulário de sintoma não tem escolha de bloco/prato: não há vínculo com refeição.
  const dialog = within(await screen.findByRole('dialog'))
  expect(dialog.queryByText('Qual bloco?')).toBeNull()
  expect(dialog.queryByText('O que era?')).toBeNull()
})
