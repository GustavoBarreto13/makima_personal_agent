// @vitest-environment jsdom
// Entradas da Nami na tela (spec 092, US 2, 9 e 11): boleto, conta que chegou, antigas e importação. Dados inventados.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, configure, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { ApiError } from '../../lib/api'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))
vi.mock('./entradasApi', () => ({
  entradasApi: Object.fromEntries(['get', 'editBoleto', 'acceptBoleto', 'ignoreBoleto', 'undoBoleto', 'undo', 'ignoreOld', 'importar', 'savedBoletos', 'downloadPdf'].map((k) => [k, vi.fn()])),
}))

import { SETTLE_MS } from './lib/useTapLock'
import { entradasApi } from './entradasApi'
import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { DATA, inboxItem, resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
const ent = entradasApi as unknown as Record<keyof typeof entradasApi, ReturnType<typeof vi.fn>>
configure({ asyncUtilTimeout: 15_000 })
vi.setConfig({ testTimeout: 60_000 })

const BOLETO = { id: 'b1', cobrador: 'Condomínio Sol', valor: 287.45, vencimento: '2026-12-28', saude: 'nao', conta_fixa: null, tem_pdf: true, aviso: null }
const entradas = (patch: object) => ent.get.mockResolvedValue({ boletos: [], boletos_total: 0, drive_ligado: true, contas: [], ...patch })
const RESULT = { novas: 12, talvez: 0, ja_estavam: 30, fora: 3, fora_motivos: { fatura: 2, ilegivel: 1 }, pagamentos: { quantos: 0, total: 0, conta: null, abateu: 0 }, corrigidas: [], amostra: [{ nome: 'Padaria', valor: 8.5, data: '2026-12-20', kind: 'gasto' }], aviso: 'A soma não bate.', undo_token: null }

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => { resetApi(api); Object.values(ent).forEach((f) => f.mockReset()); ent.savedBoletos.mockResolvedValue({ items: [] }); entradas({}); window.location.hash = '' })
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); setMockWidth(1200) })

const mount = (hash = '') => { window.location.hash = hash; return render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>) }
const click = async (name: string | RegExp) => {
  const b = await screen.findByRole('button', { name })
  await new Promise((r) => setTimeout(r, SETTLE_MS + 30))
  fireEvent.click(b)
}
const inbox = (n: number, total = n) => api.getInbox.mockResolvedValue({ items: Array.from({ length: n }, (_, i) => inboxItem(`i${i}`)), total, total_valor: 0 })

it('boleto: só sai no toque, sobrevive à falta de internet e tudo tem Desfazer', async () => {
  inbox(5); entradas({ boletos: [{ ...BOLETO, valor: null }], boletos_total: 1 })
  mount()
  // Corrigir: o Desfazer devolve também o que estava em branco.
  ent.editBoleto.mockResolvedValue({ item: { ...BOLETO, cobrador: 'Sol Novo' }, antes: { cobrador: 'Condomínio Sol', valor: null } })
  await click('Corrigir Condomínio Sol')
  fireEvent.change(screen.getByLabelText('Quem cobra'), { target: { value: 'Sol Novo' } })
  await click('Salvar: Condomínio Sol')
  await screen.findAllByText('Corrigido: Sol Novo')
  await click(/desfazer/i)
  await waitFor(() => expect(ent.editBoleto).toHaveBeenLastCalledWith('b1', { cobrador: 'Condomínio Sol', valor: null }))
  // Sem internet o boleto fica na tela; na segunda tentativa, cria e desfaz.
  expect(ent.acceptBoleto).not.toHaveBeenCalled()
  ent.acceptBoleto.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue({ message: 'Lembrete criado.', undo_id: 'b1~1' })
  ent.undoBoleto.mockResolvedValue({ changed: true })
  await click(/^Criar lembrete/)
  await screen.findByText(/Nada se perdeu/)
  entradas({})
  await click(/^Criar lembrete/)
  await screen.findAllByText(/Lembrete criado/)
  await click(/desfazer/i)
  await waitFor(() => expect(ent.undoBoleto).toHaveBeenCalledWith('b1~1'))
})

it('importar: só grava depois da prévia, erro do servidor não grava e o arquivo inteiro se desfaz', async () => {
  ent.importar.mockRejectedValueOnce(new ApiError('Não achei lançamentos neste arquivo.', 400)).mockResolvedValueOnce(RESULT).mockResolvedValueOnce({ ...RESULT, undo_token: 'imp' })
  ent.undo.mockResolvedValue({ changed: true, message: '' })
  mount('importar')
  fireEvent.change(await screen.findByLabelText('Arquivo do banco'), { target: { files: [new File(['x'], 'fatura.csv')] } })
  fireEvent.change(await screen.findByLabelText('De onde é?'), { target: { value: 'card_id:c1' } })
  await click('Ver o que vai entrar')
  await screen.findByText('Não achei lançamentos neste arquivo.')
  expect(screen.queryByRole('button', { name: 'Pôr em Pra conferir' })).toBeNull()
  await click('Ver o que vai entrar')
  await screen.findByText('A soma não bate.')      // leitura duvidosa avisa antes de gravar
  await screen.findByRole('button', { name: 'Pôr em Pra conferir' })
  expect(ent.importar.mock.calls.every(([, , gravar]) => gravar === false)).toBe(true)
  await click('Pôr em Pra conferir')
  await waitFor(() => expect(ent.importar).toHaveBeenLastCalledWith(expect.any(File), { card_id: 'c1' }, true))
  await click(/desfazer/i)
  await waitFor(() => expect(ent.undo).toHaveBeenCalledWith('imp'))
})

it('importar: valor do e-mail trocado pelo da fatura aparece antes, mesmo quando é só isso que muda', async () => {
  ent.importar.mockResolvedValue({ ...RESULT, novas: 0, amostra: [], aviso: null, corrigidas: [{ nome: 'Stream', antes: 10, depois: 10.6 }] })
  mount('importar')
  fireEvent.change(await screen.findByLabelText('Arquivo do banco'), { target: { files: [new File(['x'], 'fatura.csv')] } })
  fireEvent.change(await screen.findByLabelText('De onde é?'), { target: { value: 'card_id:c1' } })
  await click('Ver o que vai entrar')
  await screen.findByText(/1 compra que veio do e-mail fica com o valor da fatura: Stream, de R\$\s?10,00 para R\$\s?10,60/)
  await click('Registrar')
  await screen.findByText('Pronto: 1 valor corrigido.')
})

it('importar: pagamento da fatura aparece antes e pode ser registrado mesmo sem compra nova', async () => {
  const paid = { ...RESULT, novas: 0, amostra: [], aviso: null, pagamentos: { quantos: 2, total: 900, conta: 'Itaú', abateu: 100 } }
  ent.importar.mockResolvedValueOnce(paid).mockResolvedValueOnce({ ...paid, undo_token: 'pag' })
  ent.undo.mockResolvedValue({ changed: true, message: '' })
  mount('importar')
  fireEvent.change(await screen.findByLabelText('Arquivo do banco'), { target: { files: [new File(['x'], 'fatura.csv')] } })
  fireEvent.change(await screen.findByLabelText('De onde é?'), { target: { value: 'card_id:c1' } })
  await click('Ver o que vai entrar')
  await screen.findByText(/2 pagamentos da fatura: R\$\s?900,00, saindo de Itaú\. Não conta como gasto\. Só R\$\s?100,00 abatem/)
  await click('Registrar')
  await click(/desfazer/i)
  await waitFor(() => expect(ent.undo).toHaveBeenCalledWith('pag'))
})

it('conta com outro valor neste mês: editar e remover com Desfazer usam o valor de sempre', async () => {
  api.getRecurringStatus.mockResolvedValue({ ...DATA.recurring, items: [{ ...DATA.recurring.items[2], valor: 287.45, valor_cadastrado: 250 }] })
  mount('recorrentes')
  await click(/Editar Internet/)
  expect((await screen.findByLabelText('Valor esperado') as HTMLInputElement).value).toBe('250,00')
  await click('Remover')
  const janela = (await screen.findAllByRole('button', { name: 'Remover' })).at(-1)!
  fireEvent.click(janela)
  await click(/desfazer/i)
  await waitFor(() => expect(api.createSubscription).toHaveBeenCalledWith(expect.objectContaining({ valor: 250 })))
})
