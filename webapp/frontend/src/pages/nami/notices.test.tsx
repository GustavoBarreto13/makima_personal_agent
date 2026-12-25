// @vitest-environment jsdom
// Avisos da Nami: escolher dia e hora do aviso da semana, o leitor do banco e o "Corrigir" que vem do aviso.

import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ShellRouter } from '../../design/test-router'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('./ritualApi', () => ({ ritualApi: { getReview: vi.fn(), setReview: vi.fn(), getPayment: vi.fn() } }))
vi.mock('../../native/bankReader', () => ({ bankReaderStatus: vi.fn(), setBankReader: vi.fn(), openBankReaderSettings: vi.fn(async () => {}), dismissRefusedNotice: vi.fn(), restoreRefusedNotice: vi.fn() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { bankReaderStatus, dismissRefusedNotice, restoreRefusedNotice, setBankReader } from '../../native/bankReader'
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

it('mudar o aviso: o Desfazer devolve pelo recibo; sem rede, não finge que salvou', async () => {
  ritual.setReview.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue({ on: true, dow: 4, time: '19:00', undo_token: 't1' })
  const user = open('avisos')
  const dia = await screen.findByLabelText('Dia da semana')
  await user.selectOptions(dia, 'Sexta')
  expect(await screen.findByText('Não deu para salvar agora. Tente de novo.')).toBeTruthy()
  expect(screen.queryByRole('button', { name: /desfazer/i })).toBeNull()
  await user.selectOptions(screen.getByLabelText('Dia da semana'), 'Sexta')
  await user.click(await screen.findByRole('button', { name: /desfazer/i }))
  await waitFor(() => expect(api.undoSetup).toHaveBeenCalledWith('t1'))
})

it('desligar o leitor: apagar compras pergunta antes e não promete Desfazer; sem nada na fila, desfaz de verdade', async () => {
  status.mockResolvedValue(reader({ on: true, permission: true, pending: 2 }))
  setOn.mockResolvedValueOnce(reader({ permission: true })).mockResolvedValue(reader({ on: true, permission: true }))
  const user = open('avisos')
  await user.click(await screen.findByRole('button', { name: 'Desligar' }))
  const pergunta = await screen.findByRole('alertdialog')
  expect(pergunta.textContent).toContain('2 compras ainda não foram enviadas')
  expect(setOn).not.toHaveBeenCalled()
  await user.click(within(pergunta).getByRole('button', { name: 'Desligar' }))
  await user.click(await screen.findByRole('button', { name: 'Ligar' }))          // desligou; e não havia Desfazer a oferecer
  expect(setOn.mock.calls).toEqual([[false], [true]])
  setOn.mockResolvedValueOnce(reader({ permission: true }))
  await user.click(await screen.findByRole('button', { name: 'Desligar' }))
  await user.click((await screen.findAllByRole('button', { name: 'Desfazer' })).at(-1)!)
  await waitFor(() => expect(setOn.mock.calls.at(-1)).toEqual([true]))
})

it('compra não aceita: "Já lancei" tira só aquela, a escondida aparece, e o Desfazer traz de volta', async () => {
  const todas = ['A', 'B', 'C', 'D'].map((x) => ({ id: x, text: `Compra ${x}` }))
  let fora: string[] = []
  const agora = () => reader({ on: true, permission: true, refused: todas.filter((r) => !fora.includes(r.id)) })
  status.mockImplementation(async () => agora())
  vi.mocked(dismissRefusedNotice).mockImplementation(async (id) => { fora = [...fora, id]; return agora() })
  vi.mocked(restoreRefusedNotice).mockImplementation(async (id) => { fora = fora.filter((x) => x !== id); return agora() })
  const vistas = () => screen.queryAllByText(/^Compra [A-D]$/).map((e) => e.textContent)
  const user = open('avisos')
  await user.click(await screen.findByRole('button', { name: 'Já lancei: Compra B' }))
  await waitFor(() => expect(vistas()).toEqual(['Compra A', 'Compra C', 'Compra D']))
  await user.click(await screen.findByRole('button', { name: 'Desfazer' }))
  await waitFor(() => expect(vistas()).toEqual(['Compra A', 'Compra B', 'Compra C']))
})
