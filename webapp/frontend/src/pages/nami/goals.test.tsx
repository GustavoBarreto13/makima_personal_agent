// @vitest-environment jsdom
// Metas (spec 092, US 5) pelo shell de verdade: só o que perde dinheiro ou o Desfazer se quebrar. Dados inventados.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { ApiError } from '../../lib/api'
import { todayISO } from '../../design/core/format'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))
vi.mock('./goalsApi', async (original) => ({
  ...(await original<typeof import('./goalsApi')>()),
  goalsApi: Object.fromEntries(['list', 'get', 'create', 'update', 'save', 'use', 'restorePurchase', 'take', 'archive', 'celebrated', 'undo'].map((k) => [k, vi.fn()])),
}))

import { NamiShell } from './NamiShell'
import { goalsApi, type Goal } from './goalsApi'
import { namiApi } from './namiApi'
import { DATA, resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
const goals = goalsApi as unknown as TestApi
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

const goal = (patch: Partial<Goal> = {}): Goal => ({
  id: 'g1', tipo: 'juntar', name: 'Viagem', icon: 'trip', valor: 6000, data_alvo: '2027-07-01', valor_semanal: null, trip_id: null, guardado: 1500, usado: 0, falta: 4500,
  pct: 25, situacao: 'andando', comemorar: false, arquivada: false, sugestao_semana: 160, por_semana: 160, por_mes: 693.34, cabe_por_semana: 300, cabe: true,
  data_estimada: '2027-07-04', saidas: null, compra: null, divida: null, ...patch,
})
const show = (g: Goal, extra: object = {}) => {
  goals.list.mockResolvedValue({ metas: [g], sobra: { valor: 1300, por_semana: 300, origem: 'historico', meses: 3 }, livre_semana: 400, livre_mes: 1700 })
  goals.get.mockResolvedValue({ meta: g, movimentos: [], orcamento_viagem: null, ...extra })
}
const done = { undo_token: 't1', message: '', meta: goal() }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  resetApi(api)
  for (const f of Object.values(goals)) f.mockReset().mockResolvedValue(done)
  goals.undo.mockResolvedValue({ changed: true })
  goals.celebrated.mockResolvedValue({ primeira: true })
  show(goal())
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); setMockWidth(1200) })

const open = (hash: string) => { window.location.hash = hash; const user = userEvent.setup(); render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>); return user }
const button = (name: string | RegExp) => screen.findByRole('button', { name })

describe('Metas', () => {
  it('criar com a internet falhando reenvia o mesmo pedido, e desfazer volta para a lista', async () => {
    goals.create.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    const user = open('metas')
    await user.click(await button('Nova meta'))
    await user.type(await screen.findByLabelText('Nome'), 'Moto')
    await user.type(screen.getByLabelText('Quanto'), '900')
    await user.click(await button('Criar meta'))
    await screen.findByRole('alert')
    await user.click(await button('Criar meta'))
    await screen.findByRole('heading', { name: /Viagem/ })
    const [first, second] = goals.create.mock.calls.map((c) => c[0])
    expect(second).toEqual(first)
    expect(second).toMatchObject({ name: 'Moto', valor: 900 })
    // A meta desfeita não existe mais: ficar no detalhe dela seria uma tela sem saída.
    goals.get.mockRejectedValue(new ApiError('Não achei essa meta.', 404))
    await user.click((await screen.findAllByRole('button', { name: /Desfazer/ }))[0])
    expect(await button('Nova meta')).toBeTruthy()
    expect(goals.undo).toHaveBeenCalledExactlyOnceWith('t1')
  })

  it('Desfazer recusado porque o dinheiro já saiu explica e continua disponível', async () => {
    goals.undo.mockRejectedValue(new ApiError('Esse dinheiro já saiu da meta. Desfaça antes a retirada de R$ 160,00 do dia 25/12.', 409))
    const user = open('metas')
    await user.click(await button(/Viagem/))
    await user.click(await button(/^Separei/))
    await user.click((await screen.findAllByRole('button', { name: /Desfazer/ }))[0])
    expect(await screen.findByText(/Desfaça antes a retirada/)).toBeTruthy()
    await waitFor(() => expect(JSON.parse(sessionStorage.getItem('nami:desfazer') ?? '[]')).toHaveLength(1))
  })

  it('excluir do extrato a compra de uma meta: o Desfazer traz a mesma compra, sem criar outra', async () => {
    api.listTransactions.mockResolvedValue({ transactions: [{ id: 'tx9', name: 'Notebook', valor: 700, tipo: 'Despesa', categoria: 'Inbox', conta: 'Itaú', data: todayISO(), source: 'meta' }], total: 700, count: 1, has_more: false })
    goals.restorePurchase.mockResolvedValue({ changed: true })
    const user = open('lancamentos')
    await user.click(await button(/Notebook/))
    await user.click(await button(/^Excluir/))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Excluir' }))
    await user.click((await screen.findAllByRole('button', { name: /Desfazer/ }))[0])
    await waitFor(() => expect(goals.restorePurchase).toHaveBeenCalledExactlyOnceWith('tx9'))
    expect(api.createTransaction).not.toHaveBeenCalled()
  })

})

describe('Início', () => {
  it('"Separei" não grava em dobro: toque duplo envia um, e reenviar depois da falha usa o mesmo pedido', async () => {
    api.getPlan.mockResolvedValue({ ...DATA.plan, metas_semana: [{ id: 'g1', name: 'Viagem', icon: 'trip', valor: 50 }] })
    let fail: (e: Error) => void = () => undefined
    goals.save.mockImplementationOnce(() => new Promise((_, reject) => { fail = reject }))
    const user = open('')
    await user.dblClick(await button(/^Separei/))
    // A resposta só chega depois do segundo toque, como na internet de verdade.
    expect(goals.save).toHaveBeenCalledTimes(1)
    fail(new ApiError('fora do ar', 503))
    await screen.findByRole('alert')
    await user.click(await button(/^Separei/))
    await waitFor(() => expect(goals.save).toHaveBeenCalledTimes(2))
    expect(goals.save.mock.calls[1]).toEqual(goals.save.mock.calls[0])
    expect((await screen.findAllByRole('button', { name: /Desfazer/ })).length).toBeGreaterThan(0)
  })
})
