// @vitest-environment jsdom
// O Início da spec 092 pelo shell de verdade: conferir, pagar, desfazer, começar e recomeçar. Dados inventados.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, configure, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'
import { ApiError } from '../../lib/api'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { SETTLE_MS } from './lib/useTapLock'
import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { DATA, inboxItem, resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
// Montar o shell inteiro passa de 1 s numa máquina ocupada: a espera padrão falharia sem haver defeito.
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => { resetApi(api); window.location.hash = '' })
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); setMockWidth(1200) })

const plan = (patch: object) => api.getPlan.mockResolvedValue({ ...DATA.plan, ...patch })
const inbox = (items: object[], total = items.length) => api.getInbox.mockResolvedValue({ items, total, total_valor: 0 })
const mount = () => render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>)
const button = (name: string | RegExp) => screen.findByRole('button', { name })
// A lista ignora toques logo depois de mudar (proteção contra toque duplo).
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, SETTLE_MS + 30)) })
/** Para o relógio durante um toque duplo: numa máquina lenta, o segundo toque chegaria depois da trava e passaria. */
const freeze = async () => { await settle(); const now = Date.now(); const spy = vi.spyOn(Date, 'now').mockReturnValue(now); return () => spy.mockRestore() }

describe('Pra conferir', () => {
  it('mostra 3, diz quantas vêm depois e o que está incluído no livre', async () => {
    plan({ inbox_pendente: 50, inbox_count: 5 }); inbox(['a', 'b', 'c', 'd', 'e'].map((x) => inboxItem(x)))
    mount()
    await button('Tá certo: Loja a')
    expect(screen.getAllByRole('button', { name: /^Tá certo:/ })).toHaveLength(3)
    expect(screen.getByText('Mais 2 depois destas')).toBeTruthy()
    expect(screen.getByText(/Inclui .*50,00 pra conferir/)).toBeTruthy()
  })

  it('"Tudo certo" manda só as visíveis que dá para lançar', async () => {
    inbox([inboxItem('a'), inboxItem('b', { maybe_duplicate_of: { kind: 'transaction', id: 't', name: 'padaria', valor: 10, data: '2026-10-03' } }), inboxItem('c'), inboxItem('d')])
    const user = userEvent.setup(); mount()
    await user.click(await button('Tudo certo nestas 2'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a', 'c'], {})
  })

  it('toque duplo envia uma vez, e o segundo toque não cai na compra seguinte', async () => {
    inbox([inboxItem('a'), inboxItem('b')])
    mount()
    const b = await button('Tá certo: Loja a')
    const release = await freeze()
    fireEvent.click(b); fireEvent.click(b)
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Tá certo: Loja a' })).toBeNull())
    fireEvent.click(screen.getByRole('button', { name: 'Tá certo: Loja b' }))
    expect(api.acceptInbox).toHaveBeenCalledTimes(1)
    release()
    await settle()
    fireEvent.click(screen.getByRole('button', { name: 'Tá certo: Loja b' }))
    expect(api.acceptInbox).toHaveBeenCalledTimes(2)
    await screen.findByText('Lançado: Loja b')
  })

  it('sem internet: a compra continua na lista, com aviso, e o Desfazer anterior também', async () => {
    inbox([inboxItem('a'), inboxItem('b')])
    const user = userEvent.setup(); mount()
    await user.click(await button('Ignorar: Loja a'))
    await screen.findByText('Ignorado: Loja a'); await settle()
    api.acceptInbox.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await user.click(await button('Tá certo: Loja b'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/Nada se perdeu/)
    expect((screen.getByRole('button', { name: 'Tá certo: Loja b' }) as HTMLButtonElement).disabled).toBe(false)
    await user.click(await button('Desfazer'))
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a']))
  })

  it('o Desfazer sobrevive a recarregar a página e a falhar uma vez', async () => {
    inbox([inboxItem('a')])
    const user = userEvent.setup(); mount()
    await user.click(await button('Tá certo: Loja a'))
    await screen.findByText('Lançado: Loja a')
    cleanup(); __resetToasts(); mount()                     // F5: memória da página zerada
    api.restoreInbox.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await user.click(await button('Desfazer'))
    await screen.findByText(/Não deu para desfazer agora/)
    await user.click(await button('Desfazer'))
    await screen.findByText('Desfeito · Lançado: Loja a')
    expect(api.restoreInbox).toHaveBeenCalledTimes(2)
  })

  it('409 ao desfazer uma troca de categoria traz de volta o Desfazer da ação anterior', async () => {
    inbox([inboxItem('a'), inboxItem('b')])
    api.updateInbox.mockResolvedValueOnce({ item: inboxItem('b', { categoria: 'Supermercado' }), antes: { categoria: 'Lazer' } })
    const user = userEvent.setup(); mount()
    await user.click(await button('Ignorar: Loja a'))
    await screen.findByText('Ignorado: Loja a'); await settle()
    await user.click(await button(/^Trocar categoria: Lazer \(Loja b/))
    await user.click(await button('Supermercado'))
    expect(api.updateInbox).toHaveBeenCalledWith('b', { categoria: 'Supermercado' })
    await screen.findByText('Categoria trocada: Loja b')
    api.updateInbox.mockRejectedValueOnce(new ApiError('Esta compra já foi resolvida.', 409))
    await user.click(await button('Desfazer'))
    expect(api.updateInbox).toHaveBeenLastCalledWith('b', { categoria: 'Lazer' })
    await screen.findByText('Esta compra já foi resolvida.')
    await screen.findByText('Ignorado: Loja a')
  })

  it('409 numa linha já resolvida em outro lugar: a lista se atualiza, o aviso fica e o Desfazer anterior também', async () => {
    inbox([inboxItem('a'), inboxItem('b')])
    const user = userEvent.setup(); mount()
    await user.click(await button('Ignorar: Loja a'))
    await screen.findByText('Ignorado: Loja a'); await settle()
    const antes = api.getInbox.mock.calls.length
    api.updateInbox.mockRejectedValueOnce(new ApiError('Essa já foi resolvida.', 409))
    await user.click(await button(/^Trocar categoria: Lazer \(Loja b/))
    await user.click(await button('Supermercado'))
    await screen.findByText('Essa já foi resolvida.')
    await waitFor(() => expect(api.getInbox.mock.calls.length).toBeGreaterThan(antes))
    await button('Desfazer · Ignorado: Loja a')
  })

  it('repetido descoberto ao confirmar: pergunta, e "É outro gasto" força o lançamento', async () => {
    const dup = inboxItem('a', { maybe_duplicate_of: { kind: 'transaction', id: 't', name: 'padaria', valor: 10, data: '2026-10-03' } })
    inbox([inboxItem('a')])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [], needs_confirmation: [dup], failed: [], undo_ids: [] })
    const user = userEvent.setup(); mount()
    await user.click(await button('Tá certo: Loja a'))
    expect(await screen.findByText(/Parece o mesmo que “padaria”/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'É o mesmo: Loja a' })).toBeTruthy()
    await settle()
    await user.click(screen.getByRole('button', { name: 'É outro gasto: Loja a' }))
    expect(api.acceptInbox).toHaveBeenLastCalledWith(['a'], { force_ids: ['a'] })
  })

  it('"não entendi bem" mostra o texto do banco, guarda o que foi digitado e lança depois de completar', async () => {
    const raw = inboxItem('a', { kind: 'nao_entendi', valor: null, merchant: null, raw_text: 'Aviso estranho <b>8,50</b>' })
    inbox([raw]); api.updateInbox.mockResolvedValue({ item: { ...raw, kind: 'gasto', valor: 8.5, merchant: 'Café' }, antes: { kind: 'nao_entendi', valor: null, merchant: null } })
    const user = userEvent.setup(); mount()
    expect(await screen.findByText('Aviso estranho <b>8,50</b>')).toBeTruthy()   // é texto, nunca HTML
    await user.click(await button(/^Completar/))
    await user.type(screen.getByLabelText('Nome'), 'Café')
    inbox([inboxItem('z'), inboxItem('y'), inboxItem('x'), raw])                 // a lista anda e a linha sai da tela
    act(() => { window.dispatchEvent(new Event('online')) })
    await button('Tá certo: Loja z')
    expect(screen.queryByLabelText('Nome')).toBeNull()
    inbox([raw]); act(() => { window.dispatchEvent(new Event('online')) })
    expect((await screen.findByLabelText('Nome') as HTMLInputElement).value).toBe('Café')
    await settle()
    await user.type(screen.getByLabelText('Valor'), '8,50')
    await user.click(await button('Tá certo'))
    await waitFor(() => expect(api.acceptInbox).toHaveBeenCalledWith(['a'], {}))
    expect(api.updateInbox).toHaveBeenCalledWith('a', { kind: 'gasto', valor: 8.5, merchant: 'Café' })
  })

  it('sem cartão nem conta: pede a origem na própria linha, corrige e lança', async () => {
    const semOrigem = inboxItem('a', { card_id: null, origem_nome: null })
    inbox([semOrigem]); api.updateInbox.mockResolvedValue({ item: inboxItem('a'), antes: { card_id: null } })
    const user = userEvent.setup(); mount()
    expect(await screen.findByText(/Falta só dizer de qual cartão/)).toBeTruthy()
    await user.click(await button('Completar: Loja a'))
    await user.click(await button('Tá certo'))
    expect(screen.getByText('Escolha o cartão ou a conta.')).toBeTruthy()
    await user.selectOptions(screen.getByLabelText('Saiu de'), 'card:c1')
    await user.click(await button('Tá certo'))
    await waitFor(() => expect(api.acceptInbox).toHaveBeenCalledWith(['a'], {}))
    expect(api.updateInbox).toHaveBeenCalledWith('a', { card_id: 'c1', account_id: null })
  })

  it('recarga que falha: a lista antiga fica só para consulta e a linha rápida não perde o texto', async () => {
    inbox([inboxItem('a')])
    const user = userEvent.setup(); mount()
    await button('Tá certo: Loja a')
    await user.type(screen.getByLabelText('Lançar um gasto ou entrada em uma linha'), '45 ifood')
    api.getInbox.mockRejectedValue(new Error('x')); api.getPlan.mockRejectedValue(new Error('x'))
    act(() => { window.dispatchEvent(new Event('online')) })
    await screen.findByText(/só para consulta/)
    expect((screen.getByRole('button', { name: 'Tá certo: Loja a' }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByLabelText('Lançar um gasto ou entrada em uma linha') as HTMLInputElement).value).toBe('45 ifood')
  })
})

describe('Próximo vencimento, detalhes e recomeço', () => {
  const internet = { kind: 'conta', id: 's1', name: 'Internet', valor: 97, due: '2026-10-05', status: 'pendente' }
  const luz = { ...internet, id: 's2', name: 'Luz' }

  it('conta já paga pelo aviso, com esta tela aberta há tempo: avisa com calma, atualiza e não oferece Desfazer', async () => {
    const carro = { ...luz, kind: 'emprestimo', id: 'l9', name: 'Carro' }
    plan({ a_pagar: [internet, carro] })
    api.paySubscription.mockImplementationOnce(async () => { plan({ a_pagar: [carro] }); return { status: 'ok', transaction_id: 'tx-9', already: true } })
    api.payDebt.mockImplementationOnce(async () => { plan({ a_pagar: [] }); return { status: 'ok', already: true } })
    const user = userEvent.setup(); mount()
    await user.click(await button('Paguei: Internet'))
    expect(await screen.findByText('Já estava pago')).toBeTruthy()
    await new Promise((r) => setTimeout(r, 450))   // a tela ignora toques enquanto as contas mudam de lugar
    await user.click(await button('Paguei: Carro'))
    await waitFor(() => expect(api.payDebt).toHaveBeenCalledWith(expect.objectContaining({ debt_id: 'l9', vencimento: '2026-10-05' })))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Paguei: Carro' })).toBeNull())
    expect(screen.queryByRole('button', { name: /^Desfazer/ })).toBeNull()
  })

  it('"Paguei" lança num toque, mostra a próxima conta e desfaz', async () => {
    plan({ a_pagar: [internet, luz] })
    api.paySubscription.mockImplementationOnce(async () => { plan({ a_pagar: [luz] }); return { status: 'ok', transaction_id: 'tx-9' } })
    const user = userEvent.setup(); mount()
    await button('Paguei: Internet')
    const release = await freeze()
    await user.dblClick(await button('Paguei: Internet'))
    await button('Paguei: Luz')
    release()
    expect(api.paySubscription).toHaveBeenCalledExactlyOnceWith('s1', { valor: 97, data: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/), vencimento: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/) })
    await user.click(await button('Desfazer'))
    await waitFor(() => expect(api.undoPaySubscription).toHaveBeenCalledWith('s1', 'tx-9'))
  })

  it('estimativa em linguagem simples, aviso de empréstimo e navegação entre meses', async () => {
    plan({ base: 'estimativa', tracking_since: '2026-10-02', loans_fora_do_livre: true })
    const user = userEvent.setup(); mount()
    expect(await screen.findByText(/^Estimativa, contando desde 2 de out\.$/)).toBeTruthy()
    await user.click(await button('Ver detalhes do mês'))
    expect(await screen.findByText(/ainda não desconta as parcelas de empréstimo/)).toBeTruthy()
    plan({ month: '2026-09', is_current: false, renda_total: 1234 })
    await user.click(screen.getByRole('button', { name: 'Mês anterior' }))
    expect(await screen.findByText(/Renda do mês: .*1\.234,00/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Esconder detalhes do mês' })).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Recomeçar de hoje' }))
    await user.click(await button('Desfazer'))
    await waitFor(() => expect(api.undoSetup).toHaveBeenCalledWith('tok-restart'))
  })
})

describe('Começo em 3 passos', () => {
  it('salário no quinto dia útil: já vem o 5 e vai ao servidor sem dia fixo', async () => {
    plan({ needs_setup: true })
    const user = userEvent.setup(); mount()
    await user.type(await screen.findByLabelText('Valor'), '5000')
    await user.click(screen.getByRole('button', { name: 'Dia útil' }))
    await user.click(screen.getByRole('button', { name: 'Continuar' }))
    await user.click(await button('Pular por agora')); await user.click(await button('Pular por agora'))
    await waitFor(() => expect(api.saveSetup).toHaveBeenCalledTimes(1))
    expect(api.saveSetup.mock.calls[0][0].renda).toEqual({ valor: 5000, dia_util: 5 })
  })

  it('guarda o que foi digitado ao voltar e ao falhar, e grava tudo uma vez só', async () => {
    plan({ needs_setup: true })
    const user = userEvent.setup(); mount()
    await screen.findByRole('heading', { name: 'Quanto entra por mês?' })
    await user.click(screen.getByRole('button', { name: 'Continuar' }))
    expect(screen.getByText(/Ponha um valor aproximado/)).toBeTruthy()
    await user.type(screen.getByLabelText('Valor'), '5000'); await user.type(screen.getByLabelText('Dia em que cai'), '5')
    await user.click(screen.getByRole('button', { name: 'Continuar' }))
    await user.click(await button('Luz'))
    const card = within(screen.getByRole('group', { name: 'Luz' }))
    await user.type(card.getByLabelText('Valor'), '150'); await user.type(card.getByLabelText('Vence no dia'), '12')
    await user.click(screen.getByRole('button', { name: 'Voltar' }))
    expect((screen.getByLabelText('Dia em que cai') as HTMLInputElement).value).toBe('5')
    cleanup(); mount()                                      // recarregar a página também não apaga
    await user.click(await button('Continuar'))
    expect((within(screen.getByRole('group', { name: 'Luz' })).getByLabelText('Vence no dia') as HTMLInputElement).value).toBe('12')
    await user.click(screen.getByRole('button', { name: 'Continuar' }))
    api.saveSetup.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await user.click(await button('Pular por agora'))
    expect((await screen.findByRole('alert')).textContent).toMatch(/continua aqui/)
    plan({ needs_setup: false })
    await user.dblClick(screen.getByRole('button', { name: 'Pular por agora' }))
    await screen.findByText('Tudo pronto')
    expect(api.saveSetup).toHaveBeenCalledTimes(2)
    expect(api.saveSetup).toHaveBeenLastCalledWith({ renda: { valor: 5000, dia: 5 }, saldo: null, contas: [{ name: 'Luz', categoria: 'Moradia', valor: 150, dia: 12, aproximado: true }], cartoes: [] })
    await user.click(await button('Desfazer'))
    await waitFor(() => expect(api.undoSetup).toHaveBeenCalledWith('tok-setup'))
  })

  it('pular os três passos só dispensa o assistente', async () => {
    plan({ needs_setup: true })
    const user = userEvent.setup(); mount()
    for (let i = 0; i < 3; i++) await user.click(await button('Pular por agora'))
    await waitFor(() => expect(api.skipSetup).toHaveBeenCalledTimes(1))
    expect(api.saveSetup).not.toHaveBeenCalled()
  })
  it('pular o passo 1 não joga fora o saldo digitado', async () => {
    plan({ needs_setup: true })
    const user = userEvent.setup(); mount()
    await user.type(await screen.findByLabelText(/^Quanto tem na conta hoje/), '1200')
    for (let i = 0; i < 3; i++) await user.click(await button('Pular por agora'))
    await waitFor(() => expect(api.saveSetup).toHaveBeenCalledExactlyOnceWith({ renda: null, saldo: 1200, contas: [], cartoes: [] }))
    expect(api.skipSetup).not.toHaveBeenCalled()
  })

  it('aberto pela pessoa: depois de concluir e desfazer, reabre no passo 1 com tudo preenchido', async () => {
    plan({ renda_total: 0 })
    const user = userEvent.setup(); mount()
    await user.click(await button('Dizer quanto entra por mês'))
    await user.type(await screen.findByLabelText('Valor'), '5000'); await user.type(screen.getByLabelText('Dia em que cai'), '5')
    await user.click(await button('Continuar'))
    for (let i = 0; i < 2; i++) await user.click(await button('Pular por agora'))
    await user.click(await button('Desfazer'))                // o assistente já saiu da tela
    await waitFor(() => expect(api.undoSetup).toHaveBeenCalledWith('tok-setup'))
    await settle()
    await user.click(await button('Dizer quanto entra por mês'))
    await screen.findByRole('heading', { name: 'Quanto entra por mês?' })
    expect((screen.getByLabelText('Dia em que cai') as HTMLInputElement).value).toBe('5')
  })
})

describe('Menu enxuto (FR-026)', () => {
  const menu = () => screen.getByRole('navigation', { name: 'Seções' })
  // `inert` = recolhido: fora da vista, do Tab e do leitor de tela.
  const names = () => within(menu()).getAllByRole('button').filter((b) => !b.closest('[inert]')).map((b) => b.getAttribute('title'))

  it('o menu mostra só Início, Lançamentos, Cartões, Metas e Mais; "Mais" abre as outras telas', async () => {
    const user = userEvent.setup(); mount()
    await screen.findByRole('region', { name: 'Livre esta semana' })
    expect(names()).toEqual(['Início', 'Lançamentos', 'Cartões', 'Metas', 'Mais'])
    await user.click(within(menu()).getByRole('button', { name: 'Mais' }))
    expect(names()).toEqual(['Início', 'Lançamentos', 'Cartões', 'Metas', 'Mais', 'Minhas dívidas', 'Recorrentes', 'Resumo', 'Contas', 'Parcelamentos', 'Empréstimos', 'Orçamentos', 'Lista de compras', 'Minhas regras', 'Importar fatura', 'Avisos', 'Como funciona'])
    await user.click(within(menu()).getByRole('button', { name: 'Contas' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Contas' })).toBeTruthy()
  })

  it('link direto para uma tela de "Mais" abre o grupo e marca onde a pessoa está', async () => {
    window.location.hash = '#orcamentos'
    mount()
    expect(await screen.findByRole('heading', { level: 1, name: 'Orçamentos' })).toBeTruthy()
    expect(within(menu()).getByRole('button', { name: 'Orçamentos' }).getAttribute('aria-current')).toBe('page')
  })

  it('no tablet, "Mais" abre um menu ao lado com ícone e nome, anda com as setas e devolve o foco', async () => {
    setMockWidth(800)
    const user = userEvent.setup(); mount()
    await screen.findByRole('region', { name: 'Livre esta semana' })
    const more = within(menu()).getByRole('button', { name: 'Mais' })
    await user.click(more)
    const pop = screen.getByRole('menu', { name: 'Mais telas' })
    const items = within(pop).getAllByRole('menuitem')
    expect(items.map((b) => b.textContent)).toEqual(['Minhas dívidas', 'Recorrentes', 'Resumo', 'Contas', 'Parcelamentos', 'Empréstimos', 'Orçamentos', 'Lista de compras', 'Minhas regras', 'Importar fatura', 'Avisos', 'Como funciona'])
    expect(menu().contains(pop)).toBe(false)                 // fora da barra estreita, que cortaria o menu
    expect(document.activeElement).toBe(items[0])
    await user.keyboard('{ArrowUp}')
    expect(document.activeElement).toBe(items.at(-1))            // dá a volta
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('menu', { name: 'Mais telas' })).toBeNull())
    expect(document.activeElement).toBe(more)
    await user.click(more)
    await user.click(screen.getByRole('menuitem', { name: 'Contas' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Contas' })).toBeTruthy()
    expect(within(menu()).getByRole('button', { name: 'Mais' }).getAttribute('aria-current')).toBe('page')
  })

  it('no celular, todas as telas estão na faixa do topo, com as quatro principais primeiro', async () => {
    setMockWidth(390)
    mount()
    const strip = await screen.findByRole('navigation', { name: 'Seções: Nami' })
    const names = within(strip).getAllByRole('button').map((b) => b.textContent)
    expect(names.slice(0, 4)).toEqual(['Início', 'Lançamentos', 'Cartões', 'Metas'])
    expect(names).toContain('Empréstimos')
  })
})
