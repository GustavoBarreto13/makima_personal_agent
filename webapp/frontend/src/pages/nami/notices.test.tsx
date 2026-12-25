// @vitest-environment jsdom
// Avisos da Nami: escolher dia e hora do aviso da semana, o leitor do banco e o "Corrigir" que vem do aviso.

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { ApiError } from '../../lib/api'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('./ritualApi', () => ({ ritualApi: { getReview: vi.fn(), setReview: vi.fn(), getPayment: vi.fn() } }))
vi.mock('../../native/bankReader', () => ({ bankReaderStatus: vi.fn(), setBankReader: vi.fn(), openBankReaderSettings: vi.fn(async () => {}), clearRefusedNotices: vi.fn() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { bankReaderStatus, clearRefusedNotices, openBankReaderSettings, setBankReader } from '../../native/bankReader'
import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { ritualApi } from './ritualApi'
import { resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
const ritual = vi.mocked(ritualApi)
const status = vi.mocked(bankReaderStatus)
const setOn = vi.mocked(setBankReader)
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

const reader = (x = {}) => ({ on: false, permission: false, pending: 0, lastSentAt: 0, ...x })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => {
  resetApi(api); vi.clearAllMocks()
  ritual.getReview.mockResolvedValue({ on: true, dow: 6, time: '19:00' })
  status.mockResolvedValue(null)
})
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); window.location.hash = ''; setMockWidth(1200) })

const open = (tela: string) => { window.location.hash = tela; render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>); return userEvent.setup() }

describe('aviso da semana', () => {
  it('mostra o padrão, grava a mudança e o Desfazer devolve pelo recibo', async () => {
    ritual.setReview.mockResolvedValue({ on: true, dow: 4, time: '19:00', undo_token: 't1' })
    const user = open('avisos')
    const dia = await screen.findByLabelText('Dia da semana')
    expect((dia as HTMLSelectElement).value).toBe('6')
    await user.selectOptions(dia, 'Sexta')
    expect(ritual.setReview).toHaveBeenCalledWith({ dow: 4 })
    await user.click(await screen.findByRole('button', { name: /desfazer/i }))
    await waitFor(() => expect(api.undoSetup).toHaveBeenCalledWith('t1'))
  })

  it('sem rede, avisa e não finge que salvou', async () => {
    ritual.setReview.mockRejectedValue(new TypeError('Failed to fetch'))
    const user = open('avisos')
    await user.click(await screen.findByRole('switch', { name: 'Aviso da semana' }))
    expect(await screen.findByText('Não deu para salvar agora. Tente de novo.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /desfazer/i })).toBeNull()
  })
})

describe('compras do banco', () => {
  it('no site só explica; não há botão de ligar', async () => {
    open('avisos')
    expect(await screen.findByText(/Funciona no app do celular/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Ligar' })).toBeNull()
  })

  it('ligar sem permissão leva à lista do Android e a tela mostra o que falta', async () => {
    status.mockResolvedValue(reader()); setOn.mockResolvedValue(reader({ on: true }))
    const user = open('avisos')
    await user.click(await screen.findByRole('button', { name: 'Ligar' }))
    expect(openBankReaderSettings).toHaveBeenCalled()
    expect(await screen.findByText('Falta autorizar')).toBeTruthy()
    // Voltou das configurações com a permissão dada: o estado é relido do aparelho.
    status.mockResolvedValue(reader({ on: true, permission: true }))
    document.dispatchEvent(new Event('visibilitychange'))
    expect(await screen.findByText('Lendo')).toBeTruthy()
  })

  it('desligar com compra esperando pergunta antes, porque não tem volta', async () => {
    status.mockResolvedValue(reader({ on: true, permission: true, pending: 2 })); setOn.mockResolvedValue(reader({ permission: true }))
    const user = open('avisos')
    await user.click(await screen.findByRole('button', { name: 'Desligar' }))
    expect(await screen.findByText(/2 compras ainda não foram enviadas/)).toBeTruthy()
    expect(setOn).not.toHaveBeenCalled()
    // Confirmou: as compras foram apagadas, então não há Desfazer a oferecer.
    await user.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Desligar' }))
    expect(await screen.findByText('Leitura desligada')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
  })

  it('desligar sem nada esperando tem Desfazer de verdade', async () => {
    status.mockResolvedValue(reader({ on: true, permission: true })); setOn.mockResolvedValue(reader({ permission: true }))
    const user = open('avisos')
    await user.click(await screen.findByRole('button', { name: 'Desligar' }))
    await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
    expect(setOn.mock.calls).toEqual([[false], [true]])
  })

  it('aviso que o servidor não aceitou aparece para lançar à mão, no máximo 3', async () => {
    status.mockResolvedValue(reader({ on: true, permission: true, refused: ['Compra A', 'Compra B', 'Compra C', 'Compra D'] }))
    vi.mocked(clearRefusedNotices).mockResolvedValue(reader({ on: true, permission: true, refused: [] }))
    const user = open('avisos')
    expect(await screen.findByText(/4 avisos do banco não entraram/)).toBeTruthy()
    expect(screen.queryByText('Compra C')).toBeTruthy()
    expect(screen.queryByText('Compra D')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Já lancei' }))
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Já lancei' }))
    await waitFor(() => expect(screen.queryByText('Compra A')).toBeNull())
  })
})

describe('corrigir pelo aviso', () => {
  it('abre o lançamento em edição', async () => {
    ritual.getPayment.mockResolvedValue({ transaction: { id: 'tx9', name: 'Luz (pago)', valor: 287, tipo: 'Despesa', categoria: 'Moradia', conta: 'Itaú', data: '2026-12-27' } as never })
    open('corrigir/tx9')
    expect(await screen.findByDisplayValue('Luz (pago)')).toBeTruthy()
    expect(ritual.getPayment).toHaveBeenCalledWith('tx9')
  })

  it('lançamento que sumiu explica em português', async () => {
    ritual.getPayment.mockRejectedValue(new ApiError('Esse lançamento não existe mais.', 404))
    open('corrigir/sumiu')
    expect(await screen.findByText('Esse lançamento não existe mais.')).toBeTruthy()
  })
})
