// @vitest-environment jsdom
// O guia no app (spec 092, US 8) pelo shell de verdade: o passeio não se repete, dá para pular e para rever, e quem já
// usa a Nami não é interrompido. Texto e aparência são conferidos no navegador.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))
vi.mock('./guideApi', () => ({ guideApi: { get: vi.fn(), tourSeen: vi.fn() } }))

import { guideApi } from './guideApi'
import { TOUR } from './lib/guide'
import { SETTLE_MS } from './lib/useTapLock'
import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { DATA, resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
const guide = guideApi as unknown as TestApi
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  resetApi(api)
  window.location.hash = ''
  // O servidor de mentira lembra da marca, como o de verdade.
  let seen = false
  guide.get.mockReset().mockImplementation(async () => ({ tour_visto: seen }))
  guide.tourSeen.mockReset().mockImplementation(async () => { seen = true; return { tour_visto: true } })
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear() })

const mount = () => { const user = userEvent.setup(); render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>); return user }
const button = (name: string | RegExp) => screen.findByRole('button', { name })
const tour = () => screen.queryByRole('dialog', { name: TOUR[0].title })
const invite = () => screen.queryByRole('region', { name: 'Passeio pela Nami' })

/** Faz o começo pela tela: só a renda, e pula o resto. */
const setup = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.type(await screen.findByLabelText('Valor'), '5000')
  await user.type(screen.getByLabelText('Dia em que cai'), '5')
  await user.click(screen.getByRole('button', { name: 'Continuar' }))
  await user.click(await button('Pular por agora'))
  api.getPlan.mockResolvedValue({ ...DATA.plan, needs_setup: false })
  await user.click(await button('Pular por agora'))
}

describe('Passeio', () => {
  it('abre depois do começo, dá para pular, e não volta nem refazendo o começo; rever fica em "Como funciona"', async () => {
    api.getPlan.mockResolvedValue({ ...DATA.plan, needs_setup: true })
    let user = mount()
    await setup(user)
    await waitFor(() => expect(tour()).toBeTruthy())
    await user.click(screen.getByRole('button', { name: 'Pular' }))
    await waitFor(() => expect(tour()).toBeNull())
    expect(invite()).toBeNull()

    // Outra visita, com o começo desfeito e feito de novo.
    cleanup(); __resetToasts(); sessionStorage.clear()
    api.getPlan.mockResolvedValue({ ...DATA.plan, needs_setup: true })
    user = mount()
    await setup(user)
    await screen.findByRole('region', { name: 'Livre esta semana' })
    expect(tour()).toBeNull()
    expect(invite()).toBeNull()

    // O Início ignora toques logo depois de mudar (proteção contra toque duplo).
    await act(async () => { await new Promise((r) => setTimeout(r, SETTLE_MS + 30)) })
    await user.click(screen.getAllByRole('button', { name: 'Como funciona' }).at(-1)!)
    await user.click(await button('Ver o passeio'))
    await waitFor(() => expect(tour()).toBeTruthy())
    for (let i = 1; i < TOUR.length; i++) await user.click(screen.getByRole('button', { name: 'Próximo' }))
    await user.click(screen.getByRole('button', { name: 'Começar' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })

  it('quem já usa a Nami vê só um convite, numa visita só', async () => {
    mount()
    await waitFor(() => expect(invite()).toBeTruthy())
    expect(tour()).toBeNull()
    cleanup(); mount()
    await screen.findByRole('region', { name: 'Livre esta semana' })
    await waitFor(() => expect(guide.get).toHaveBeenCalledTimes(2))
    expect(invite()).toBeNull()
  })

  it('sem resposta do servidor, nada aparece sozinho', async () => {
    guide.get.mockRejectedValue(new TypeError('Failed to fetch'))
    mount()
    await screen.findByRole('region', { name: 'Livre esta semana' })
    expect(invite()).toBeNull()
    expect(tour()).toBeNull()
  })
})

describe('Como funciona', () => {
  it('abre na parte da tela atual, e o botão leva até o lugar', async () => {
    window.location.hash = 'metas'
    const user = mount()
    const menu = within(await screen.findByRole('navigation', { name: 'Seções' }))
    await user.click(menu.getByRole('button', { name: 'Mais' }))
    await user.click(menu.getByRole('button', { name: 'Como funciona' }))
    await screen.findByRole('heading', { name: 'Metas', level: 3 })
    await user.click(screen.getByRole('button', { name: 'Todas as partes' }))
    await user.click(screen.getByRole('button', { name: 'Recomeçar de hoje' }))
    await user.click(await button('Ir para Recomeçar'))
    // Os detalhes do mês abrem sozinhos e o foco chega no título.
    await waitFor(() => expect(document.activeElement?.id).toBe('nm-recomecar'))
    expect(screen.queryByRole('dialog')).toBeNull()
  })
})
