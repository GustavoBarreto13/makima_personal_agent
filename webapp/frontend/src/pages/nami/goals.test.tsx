// @vitest-environment jsdom
// Metas (spec 092, US 5) pelo shell de verdade, com a API simulada: criar, separar, desfazer, as duas saídas,
// dívida, comemoração única e o "Separei" do Início. Dados inventados.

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
import { dayOf, goalLine } from './lib/goals'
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
  it('vazia explica e tem um botão; criar leva ao detalhe e tem Desfazer', async () => {
    goals.list.mockResolvedValue({ metas: [], sobra: {}, livre_semana: 0, livre_mes: 0 })
    const user = open('metas')
    await user.click(await button('Criar uma meta'))
    const form = await screen.findByRole('dialog', { name: 'Nova meta' })
    await user.click(within(form).getByRole('button', { name: 'Criar meta' }))
    expect(within(form).getByRole('alert').textContent).toMatch(/nome/)
    await user.type(within(form).getByLabelText('Nome'), 'Viagem')
    await user.type(within(form).getByLabelText('Quanto'), '6000')
    await user.click(within(form).getByRole('button', { name: 'Criar meta' }))
    await waitFor(() => expect(goals.create).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ tipo: 'juntar', name: 'Viagem', valor: 6000, data_alvo: null, request_id: expect.any(String) })))
    expect(await screen.findByRole('heading', { name: /Viagem/ })).toBeTruthy()
    goals.get.mockRejectedValue(new ApiError('Não achei essa meta.', 404))
    await user.click((await screen.findAllByRole('button', { name: /Desfazer/ }))[0])
    await waitFor(() => expect(goals.undo).toHaveBeenCalledExactlyOnceWith('t1'))
    expect(await button('Criar uma meta')).toBeTruthy()
  })

  it('erro ao criar mantém o que foi digitado e reenvia o mesmo pedido', async () => {
    goals.create.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    const user = open('metas')
    await user.click(await button('Nova meta'))
    await user.type(await screen.findByLabelText('Nome'), 'Moto')
    await user.type(screen.getByLabelText('Quanto'), '900')
    await user.click(await button('Criar meta'))
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect((screen.getByLabelText('Nome') as HTMLInputElement).value).toBe('Moto')
    await user.click(await button('Criar meta'))
    await waitFor(() => expect(goals.create).toHaveBeenCalledTimes(2))
    expect(goals.create.mock.calls[0][0].request_id).toBe(goals.create.mock.calls[1][0].request_id)
  })

  it('mostra 3 e recolhe as outras', async () => {
    goals.list.mockResolvedValue({ metas: ['a', 'b', 'c', 'd'].map((id) => goal({ id, name: `Meta ${id}` })), sobra: {}, livre_semana: 0, livre_mes: 0 })
    open('metas')
    expect(await button('Ver as outras (1)')).toBeTruthy()
  })

  it('não cabe: duas saídas, e a nova data vale com um toque', async () => {
    show(goal({ cabe: false, cabe_por_semana: 90, saidas: { nova_data: { data: '2027-12-05', por_semana: 90 }, valor_necessario: { data: '2027-07-01', por_semana: 160 } } }))
    const user = open('metas')
    await user.click(await button(/Viagem/))
    await user.click(await button(/^Mudar para/))
    await waitFor(() => expect(goals.update).toHaveBeenCalledExactlyOnceWith('g1', { data_alvo: '2027-12-05' }))
    expect(screen.getByText(/Ou manter a data/)).toBeTruthy()
    cleanup()
    show(goal({ cabe: false, cabe_por_semana: 0, saidas: { nova_data: null, valor_necessario: { data: '2027-07-01', por_semana: 160 } } }))
    const again = open('metas')
    await again.click(await button(/Viagem/))
    await again.click(await button('Mudar o valor'))
    expect(await screen.findByRole('dialog', { name: 'Editar meta' })).toBeTruthy()
  })

  it('dívida: dois caminhos, sem "Separei", e comemora só quem o servidor disse que foi o primeiro', async () => {
    const divida = { tipo: 'cartao', id: 'c1', name: 'Nubank', existe: true, saldo: 5000, pagando_hoje: 500, caminhos: { opcoes: [{ por_mes: 500, quita: true, mes: '2027-12', meses: 12, juros: 900 }, { por_mes: 750, quita: true, mes: '2027-07', meses: 7, juros: 400 }], economia: 500 } }
    show(goal({ tipo: 'divida', name: 'Quitar Nubank', divida, sugestao_semana: 0, por_semana: 0 }))
    const user = open('metas')
    await user.click(await button(/Quitar Nubank/))
    expect(await screen.findByText(/acaba em julho de 2027/i)).toBeTruthy()
    expect(screen.getByText(/economiza .*500,00/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Separ/ })).toBeNull()
    cleanup()
    goals.celebrated.mockResolvedValue({ primeira: false })
    show(goal({ tipo: 'divida', divida: { ...divida, saldo: 0, caminhos: null }, situacao: 'pronta', comemorar: true }))
    await open('metas').click(await button(/Viagem/))
    await waitFor(() => expect(goals.celebrated).toHaveBeenCalledWith('g1'))
    expect(screen.queryByText(/você chegou lá!/)).toBeNull()
  })

  it('sem data, pergunta quanto por semana; com data, o campo some', async () => {
    const user = open('metas')
    await user.click(await button('Nova meta'))
    await user.type(await screen.findByLabelText('Nome'), 'Moto')
    await user.type(screen.getByLabelText('Quanto'), '900')
    await user.type(screen.getByLabelText('Quanto por semana? (opcional)'), '50')
    await user.click(await button('Criar meta'))
    await waitFor(() => expect(goals.create).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ valor_semanal: 50, data_alvo: null })))
    cleanup()
    const again = open('metas')
    await again.click(await button(/Viagem/))
    await again.click(await button('Editar'))
    await screen.findByRole('dialog', { name: 'Editar meta' })
    expect(screen.queryByLabelText('Quanto por semana? (opcional)')).toBeNull()
    await again.click(await button('Tirar a data'))
    expect(screen.getByLabelText('Quanto por semana? (opcional)')).toBeTruthy()
  })

  it('"Usei o dinheiro" manda gasto e retirada juntos, com a conta de sempre', async () => {
    show(goal({ guardado: 6000, falta: 0, pct: 100, situacao: 'pronta', sugestao_semana: 0 }))
    const user = open('metas')
    await user.click(await button(/Viagem/))
    await user.click(await button('Usei o dinheiro'))
    const form = await screen.findByRole('dialog', { name: 'Usei o dinheiro da meta' })
    expect((within(form).getByLabelText('Saiu de') as HTMLSelectElement).selectedOptions[0].text).toBe('Itaú')
    await user.click(within(form).getByRole('button', { name: 'Lançar compra' }))
    await waitFor(() => expect(goals.use).toHaveBeenCalledExactlyOnceWith('g1', { valor: 6000, conta: 'Itaú', encerrar: true, request_id: expect.any(String) }))
    expect(goals.take).not.toHaveBeenCalled()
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

  it('data que passou só pergunta por outra, sem falar em atraso', () => {
    const line = goalLine(goal({ situacao: 'escolher_data' }), String)
    expect(line).toBe('Vamos escolher uma nova data?')
    expect(goalLine(goal({ situacao: 'sem_ritmo' }), String)).toBe('Separe quando der')
    expect(dayOf('2027-08-15', '2026-12-25')).toBe('15 de ago. de 2027'.replace('.', ''))
    expect(dayOf('2026-12-30', '2026-12-25')).toBe('30 de dez.')
  })
})

describe('Início', () => {
  const metas = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `g${i}`, name: `Meta ${i}`, icon: 'goal', valor: 50 + i }))

  it('no máximo 3 "Separei"; tocar grava uma vez, com Desfazer, e o livre diz o que ficou fora', async () => {
    api.getPlan.mockResolvedValue({ ...DATA.plan, reservado_metas_semana: 206, metas_separado_mes: 100, metas_semana: metas(4) })
    const user = open('')
    expect(await screen.findByText(/Já descontei .*306,00 para as metas/)).toBeTruthy()
    expect(screen.getAllByRole('button', { name: /^Separei/ })).toHaveLength(3)
    await user.dblClick(await button(/para Meta 1$/))
    await waitFor(() => expect(goals.save).toHaveBeenCalledExactlyOnceWith('g1', 51, expect.any(String)))
    expect((await screen.findAllByRole('button', { name: /Desfazer/ })).length).toBeGreaterThan(0)
  })

  it('os detalhes do mês mostram a parte das metas separada do que ainda vai sair', async () => {
    api.getPlan.mockResolvedValue({ ...DATA.plan, metas_mes: { guardado: 306, saiu: 90 } })
    const user = open('')
    await user.click(await button('Ver detalhes do mês'))
    expect((await screen.findByText('Para as metas', { exact: false, selector: 'li' })).textContent).toMatch(/306,00/)
    expect(screen.getByText(/mais .*90,00 que vieram das metas/)).toBeTruthy()
  })

  it('falha de rede avisa e reenvia o mesmo pedido; sem metas, nada aparece', async () => {
    api.getPlan.mockResolvedValue({ ...DATA.plan, metas_semana: metas(1) })
    goals.save.mockRejectedValueOnce(new ApiError('fora do ar', 503))
    const user = open('')
    await user.click(await button(/^Separei/))
    expect(await screen.findByRole('alert')).toBeTruthy()
    await user.click(await button(/^Separei/))
    await waitFor(() => expect(goals.save).toHaveBeenCalledTimes(2))
    expect(goals.save.mock.calls[0][2]).toBe(goals.save.mock.calls[1][2])
    cleanup()
    api.getPlan.mockResolvedValue(DATA.plan)
    open('')
    await screen.findByText(/Livre esta semana/)
    expect(screen.queryByText('Metas desta semana')).toBeNull()
  })
})
