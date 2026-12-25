// @vitest-environment jsdom
// Entradas da Nami na tela (spec 092, US 2, 9 e 11): boleto, conta que chegou, antigas e importação. Dados inventados.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, configure, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { todayISO } from '../../design/core/format'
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
import { leftOut, summary } from './screens/Import'
import { DATA, inboxItem, resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
const ent = entradasApi as unknown as Record<keyof typeof entradasApi, ReturnType<typeof vi.fn>>
configure({ asyncUtilTimeout: 15_000 })
vi.setConfig({ testTimeout: 60_000 })

const BOLETO = { id: 'b1', cobrador: 'Condomínio Sol', valor: 287.45, vencimento: '2026-12-28', saude: 'nao', conta_fixa: null, tem_pdf: true, aviso: null }
const entradas = (patch: object) => ent.get.mockResolvedValue({ boletos: [], boletos_total: 0, drive_ligado: true, contas: [], ...patch })
const RESULT = { novas: 12, talvez: 0, ja_estavam: 30, fora: 3, fora_motivos: { fatura: 2, ilegivel: 1 }, amostra: [{ nome: 'Padaria', valor: 8.5, data: '2026-12-20', kind: 'gasto' }], undo_token: null }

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

describe('Boletos em Pra conferir', () => {
  it('ocupa um dos três lugares, cria o lembrete só no toque e desfaz', async () => {
    inbox(5); entradas({ boletos: [BOLETO], boletos_total: 1 })
    ent.acceptBoleto.mockResolvedValue({ message: 'Lembrete criado para 28/12.', undo_id: 'b1~1' })
    ent.undoBoleto.mockResolvedValue({ changed: true })
    mount()
    await screen.findByText('Condomínio Sol')
    expect(screen.getAllByRole('button', { name: /^Tá certo:/ })).toHaveLength(2)
    expect(ent.acceptBoleto).not.toHaveBeenCalled()
    entradas({})
    await click('Criar lembrete: Condomínio Sol')
    await screen.findAllByText(/Lembrete criado para 28\/12/)
    await click(/desfazer/i)
    await waitFor(() => expect(ent.undoBoleto).toHaveBeenCalledWith('b1~1'))
  })

  it('sem vencimento, pede para completar antes de lembrar', async () => {
    entradas({ boletos: [{ ...BOLETO, vencimento: null, valor: null }], boletos_total: 1 })
    mount()
    expect(screen.queryByLabelText('Quem cobra')).toBeNull()
    await click('Completar: Condomínio Sol')
    await click('Salvar: Condomínio Sol')
    expect(await screen.findByText('Falta dizer quando vence.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Criar lembrete/ })).toBeNull()
  })

  it('na dúvida de saúde avisa e deixa corrigir com um toque', async () => {
    entradas({ boletos: [{ ...BOLETO, saude: 'duvida', aviso: 'Pode ser de saúde, então o PDF fica só na Makima.' }], boletos_total: 1 })
    ent.editBoleto.mockResolvedValue({ item: BOLETO, antes: { saude: 'duvida' } })
    mount()
    await screen.findByText(/Pode ser de saúde/)
    await click('não é de saúde')
    await waitFor(() => expect(ent.editBoleto).toHaveBeenCalledWith('b1', { saude: 'nao' }))
    expect(await screen.findByText(/pode ir para a sua pasta do Drive/)).toBeTruthy()
    // A resposta tem o Desfazer dela, e ele devolve a dúvida.
    await screen.findAllByText('Não é de saúde: Condomínio Sol')
    await click(/desfazer/i)
    await waitFor(() => expect(ent.editBoleto).toHaveBeenLastCalledWith('b1', { saude: 'duvida' }))
  })

  it('corrigir oferece Desfazer e devolve também o que estava em branco', async () => {
    entradas({ boletos: [{ ...BOLETO, valor: null }], boletos_total: 1 })
    ent.editBoleto.mockResolvedValue({ item: { ...BOLETO, cobrador: 'Sol Novo' }, antes: { cobrador: 'Condomínio Sol', valor: null } })
    mount()
    await click('Corrigir Condomínio Sol')
    fireEvent.change(screen.getByLabelText('Quem cobra'), { target: { value: 'Sol Novo' } })
    await click('Salvar: Condomínio Sol')
    await screen.findAllByText('Corrigido: Sol Novo')
    await click(/desfazer/i)
    await waitFor(() => expect(ent.editBoleto).toHaveBeenLastCalledWith('b1', { cobrador: 'Condomínio Sol', valor: null }))
  })

  it('boleto de conta fixa também pergunta se é de saúde', async () => {
    entradas({ boletos: [{ ...BOLETO, saude: 'duvida', aviso: 'Pode ser de saúde, então o PDF fica só na Makima.', conta_fixa: { id: 's1', name: 'Plano' } }], boletos_total: 1 })
    mount()
    expect(await screen.findByRole('button', { name: 'não é de saúde' })).toBeTruthy()
  })

  it('com o Drive desligado, não promete o Drive', async () => {
    entradas({ boletos: [BOLETO], boletos_total: 1, drive_ligado: false })
    mount()
    await screen.findByRole('button', { name: 'Criar lembrete: Condomínio Sol' })
    expect(screen.queryByText(/Drive/)).toBeNull()
  })

  it('sem internet, o boleto fica e a linha explica', async () => {
    entradas({ boletos: [BOLETO], boletos_total: 1 })
    ent.acceptBoleto.mockRejectedValue(new TypeError('Failed to fetch'))
    mount()
    await click('Criar lembrete: Condomínio Sol')
    expect(await screen.findByText(/Nada se perdeu/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Criar lembrete: Condomínio Sol' })).toBeTruthy()
  })

  it('se a busca de boletos falhar, as compras continuam funcionando', async () => {
    inbox(1); ent.get.mockRejectedValue(new Error('x'))
    mount()
    expect(await screen.findByRole('button', { name: /^Tá certo:/ })).toBeTruthy()
  })
})

describe('Conta que chegou e pendências antigas', () => {
  it('mostra cada conta com o mês certo', async () => {
    const mes = todayISO().slice(0, 7)
    entradas({ contas: [{ name: 'Luz', valor: 100, mes, undo_token: 't1' }, { name: 'Água', valor: 50, mes: '2030-01', undo_token: 't2' }] })
    mount()
    expect(await screen.findByText(/Luz veio .*100,00 neste mês/)).toBeTruthy()
    expect(screen.getByText(/Água veio .*50,00 em janeiro/)).toBeTruthy()
  })

  it('editar a conta fixa mostra o valor de sempre, não o deste mês', async () => {
    api.getRecurringStatus.mockResolvedValue({ ...DATA.recurring, items: [{ ...DATA.recurring.items[2], valor: 287.45, valor_cadastrado: 250 }] })
    mount('recorrentes')
    fireEvent.click(await screen.findByRole('button', { name: /Editar Internet/ }))
    expect((await screen.findByLabelText('Valor esperado') as HTMLInputElement).value).toBe('250,00')
  })

  it('diz o valor deste mês e volta ao de antes', async () => {
    entradas({ contas: [{ name: 'Luz', valor: 287.45, mes: '2026-12', undo_token: 't1' }] })
    ent.undo.mockResolvedValue({ changed: true, message: 'Luz voltou ao valor de antes.' })
    mount()
    await screen.findByText(/Luz veio .*287,45/)
    await click('Voltar Luz ao valor de antes')
    await waitFor(() => expect(ent.undo).toHaveBeenCalledWith('t1'))
  })

  it('com poucas na fila não oferece "ignorar as mais antigas"; com muitas, ignora e desfaz', async () => {
    inbox(5); mount()
    await screen.findAllByRole('button', { name: /^Tá certo:/ })
    expect(screen.queryByRole('button', { name: 'Ignorar as mais antigas' })).toBeNull()
    cleanup()
    inbox(6, 40); ent.ignoreOld.mockResolvedValue({ ignored: 28, undo_token: 'old' }); ent.undo.mockResolvedValue({ changed: true, message: '' })
    mount()
    await click('Ignorar as mais antigas')
    await click('30 dias')
    await screen.findAllByText('28 antigas ignoradas')
    await click(/desfazer/i)
    await waitFor(() => expect(ent.undo).toHaveBeenCalledWith('old'))
  })
})

describe('Importar fatura', () => {
  const choose = async () => {
    const field = await screen.findByLabelText('Arquivo do banco')
    fireEvent.change(field, { target: { files: [new File(['x'], 'fatura.csv')] } })
  }
  const from = async () => {
    fireEvent.change(await screen.findByLabelText('De onde é?'), { target: { value: 'card_id:c1' } })
  }

  it('mostra a prévia antes de gravar e oferece desfazer', async () => {
    ent.importar.mockResolvedValueOnce(RESULT).mockResolvedValueOnce({ ...RESULT, undo_token: 'imp' })
    mount('importar')
    await choose(); await from()
    await click('Ver o que vai entrar')
    expect(await screen.findByText('12 novas, 30 já estavam')).toBeTruthy()
    expect(ent.importar).toHaveBeenLastCalledWith(expect.any(File), { card_id: 'c1' }, false)
    await click('Pôr em Pra conferir')
    await screen.findByText(/^Pronto: 12 novas/)
    expect(ent.importar).toHaveBeenLastCalledWith(expect.any(File), { card_id: 'c1' }, true)
    ent.undo.mockResolvedValue({ changed: true, message: '' })
    await click(/desfazer/i)
    await waitFor(() => expect(ent.undo).toHaveBeenCalledWith('imp'))
  })

  it('arquivo errado mostra a mensagem do servidor e nada segue', async () => {
    ent.importar.mockRejectedValue(new ApiError('Não achei lançamentos neste arquivo.', 400))
    mount('importar')
    await choose(); await from()
    await click('Ver o que vai entrar')
    expect(await screen.findByText('Não achei lançamentos neste arquivo.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Pôr em Pra conferir' })).toBeNull()
  })

  it('tudo repetido não oferece gravar', async () => {
    ent.importar.mockResolvedValue({ ...RESULT, novas: 0, amostra: [] })
    mount('importar')
    await choose(); await from()
    await click('Ver o que vai entrar')
    expect(await screen.findByText('Tudo isso já estava na Nami.')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Pôr em Pra conferir' })).toBeNull()
  })

  it('mostra os boletos guardados e baixa o PDF; se falhar, explica', async () => {
    ent.savedBoletos.mockResolvedValue({ items: [BOLETO] })
    ent.downloadPdf.mockRejectedValueOnce(new TypeError('Failed to fetch')).mockResolvedValue(undefined)
    mount('importar')
    await click('Baixar o PDF: Condomínio Sol')
    expect(await screen.findByText(/Não consegui abrir o PDF/)).toBeTruthy()
    await click('Baixar o PDF: Condomínio Sol')
    await waitFor(() => expect(ent.downloadPdf).toHaveBeenCalledTimes(2))
  })

  it('diz por que cada linha ficou de fora', () => {
    expect(leftOut(RESULT)).toBe('2 pagamentos da fatura, 1 linha que não entendi')
    expect(leftOut({ fora_motivos: { propria: 1 } })).toBe('1 transferência sua')
  })

  it('escreve o resumo no singular e no plural', () => {
    expect(summary({ ...RESULT, novas: 1, ja_estavam: 1, talvez: 1 } as never)).toBe('1 nova, 1 já estava, 1 talvez seja repetida')
    expect(summary({ ...RESULT, ja_estavam: 0 } as never)).toBe('12 novas')
  })
})
