// @vitest-environment jsdom
// Pontos da revisão da spec 092 no Início: Desfazer que fica à mão, foco do teclado, toque duplo entre seções e
// a pergunta "parece a sua conta…". Dados inventados.

import { readFileSync } from 'node:fs'
import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { UNDO_WINDOW_MS } from './lib/undo'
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
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, SETTLE_MS + 30)) })
/** Para o relógio durante um toque duplo: numa máquina lenta, o segundo toque chegaria depois da trava e passaria. */
const freeze = async () => { await settle(); const now = Date.now(); const spy = vi.spyOn(Date, 'now').mockReturnValue(now); return () => spy.mockRestore() }
const internet = { kind: 'conta', id: 's1', name: 'Internet', valor: 97, due: '2026-10-05', status: 'pendente' }
const luz = { ...internet, id: 's2', name: 'Luz' }
const dupOf = { kind: 'transaction', id: 't', name: 'padaria', valor: 10, data: '2026-10-03' }
const conta = { id: 'r1', name: 'Internet', valor: 100, due: '2026-10-25' }

/** Ignora a "Loja a" e devolve o usuário simulado: ponto de partida de quase todo teste de Desfazer. */
async function ignoreA() {
  inbox([inboxItem('a')])
  const user = userEvent.setup()
  mount()
  await user.click(await button('Ignorar: Loja a'))
  await screen.findByText('Ignorado: Loja a')
  await settle()
  return user
}

describe('Item 1: o Desfazer continua à mão por 10 minutos', () => {
  it('a linha fica depois que o aviso some, e também ao voltar de outra página', async () => {
    const user = await ignoreA()
    act(() => __resetToasts())                                      // os 15 s do aviso passaram
    await button('Desfazer · Ignorado: Loja a')
    await user.click(screen.getByRole('button', { name: /^Contas/ }))
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Pra conferir' })).toBeNull())
    await user.click(screen.getAllByRole('button', { name: /^Início/ })[0])
    await user.click(await button('Desfazer · Ignorado: Loja a'))
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a']))
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Desfazer · / })).toBeNull())
  })

  it('Ctrl+Z vale mesmo sem o aviso na tela', async () => {
    const user = await ignoreA()
    act(() => __resetToasts())
    await user.keyboard('{Control>}z{/Control}')
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a']))
  })

  it('passados os 10 minutos a linha sai sozinha', async () => {
    const id = Date.now() - UNDO_WINDOW_MS + 2500
    sessionStorage.setItem('nami:desfazer', JSON.stringify([{ id, message: 'Ignorado: Loja a', action: { type: 'inbox', ids: ['a'] } }]))
    mount()
    await button('Desfazer · Ignorado: Loja a')
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Desfazer · / })).toBeNull())
  })

  it('toque duplo na linha desfaz só uma ação', async () => {
    const id = Date.now()
    sessionStorage.setItem('nami:desfazer', JSON.stringify(['a', 'b'].map((x, n) => ({ id: id + n, message: `Ignorado: Loja ${x}`, action: { type: 'inbox', ids: [x] } }))))
    const user = userEvent.setup(); mount()
    await button('Desfazer · Ignorado: Loja b')
    const release = await freeze()
    await user.click(await button('Desfazer · Ignorado: Loja b'))
    await user.click(await button('Desfazer · Ignorado: Loja a'))
    await screen.findByText(/^Desfeito/)
    release()
    expect(api.restoreInbox).toHaveBeenCalledExactlyOnceWith(['b'])
  })
})

it('Item 2: os exemplos do começo não parecem campo preenchido', async () => {
  plan({ needs_setup: true })
  const user = userEvent.setup(); mount()
  expect((await screen.findByLabelText('Dia em que cai') as HTMLInputElement).placeholder).toBe('Ex.: 10')
  await user.click(await button('Pular por agora'))
  await user.click(await button('Pular por agora'))
  expect((await screen.findByLabelText('Final do cartão') as HTMLInputElement).placeholder).toBe('Ex.: 1234')
  expect((screen.getByLabelText('Nome') as HTMLInputElement).placeholder).toBe('Ex.: Nubank')
  expect((screen.getByLabelText('Dia do vencimento') as HTMLInputElement).placeholder).toBe('Ex.: 10')
})

describe('Item 3: o foco volta para o lugar lógico', () => {
  it('depois de trocar a categoria, volta para o botão de trocar', async () => {
    inbox([inboxItem('a')])
    api.updateInbox.mockResolvedValue({ item: inboxItem('a', { categoria: 'Supermercado' }), antes: { categoria: 'Lazer' } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/))
    await user.click(await button('Supermercado'))
    const trocar = await button(/^Trocar categoria: Supermercado/)
    await waitFor(() => expect(document.activeElement).toBe(trocar))
  })

  it('abrir e fechar o formulário leva o foco junto', async () => {
    inbox([inboxItem('a', { kind: 'nao_entendi', valor: null, merchant: null, raw_text: 'x' })])
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Completar/))
    expect(document.activeElement?.closest('form')).toBeTruthy()
    await user.click(await button('Fechar'))
    expect(document.activeElement).toBe(await button(/^Completar/))
  })

  it('depois de "Paguei", vai para o próximo vencimento; sem outro, segue para "Lançar"', async () => {
    plan({ a_pagar: [internet, luz] })
    api.paySubscription.mockImplementation(async (id: string) => { plan({ a_pagar: id === 's1' ? [luz] : [] }); return { status: 'ok', transaction_id: 'tx-9' } })
    const user = userEvent.setup(); mount()
    await user.click(await button('Paguei: Internet'))
    await button('Paguei: Luz')
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('group', { name: 'Próximo vencimento' })))
    await settle()
    await user.click(await button('Paguei: Luz'))
    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Próximo vencimento' })).toBeNull())
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Lançar' })))
  })
})

it('Item 4: categoria desabilitada tem cara de desabilitada, e só onde foi pedido', async () => {
  const style = document.createElement('style')
  style.textContent = readFileSync('src/design/ui/components.css', 'utf8').split('\n').filter((l) => l.startsWith('.ds-chip') && l.includes(':disabled')).join('\n')
  document.head.append(style)
  inbox([inboxItem('a')])
  api.updateInbox.mockReturnValue(new Promise(() => undefined))     // servidor pensando
  const user = userEvent.setup(); mount()
  await user.click(await button(/^Trocar categoria: Lazer/))
  await user.click(await button('Supermercado'))
  expect(getComputedStyle(await button('Supermercado')).opacity).toBe('0.5')
  const outro = document.createElement('button')                    // chip de outra tela: continua como era
  outro.className = 'ds-chip'; outro.disabled = true
  document.body.append(outro)
  expect(getComputedStyle(outro).opacity).not.toBe('0.5')
  outro.remove(); style.remove()
})

it('Item 5: as setas de mês ficam só com o que muda com elas', async () => {
  plan({ a_pagar: [internet] })
  const user = userEvent.setup(); mount()
  await user.click(await button('Ver detalhes do mês'))
  const bloco = (await button('Mês anterior')).closest('[role="group"]') as HTMLElement
  expect(within(bloco).getByRole('heading', { name: 'Pra onde foi' })).toBeTruthy()
  expect(within(bloco).queryByRole('heading', { name: 'A pagar' })).toBeNull()
  expect(within(bloco).queryByRole('heading', { name: 'Últimos lançamentos' })).toBeNull()
})

it('Item 6: fechar o aviso no ✕ vale também depois de recarregar; a linha continua oferecendo', async () => {
  const user = await ignoreA()
  await user.click(await button('Fechar aviso'))
  cleanup(); __resetToasts(); mount()                               // F5
  await button('Desfazer · Ignorado: Loja a')
  expect(screen.queryByRole('button', { name: 'Desfazer' })).toBeNull()
})

describe('Item 7: completar e lançar é um Desfazer só', () => {
  const raw = inboxItem('a', { kind: 'nao_entendi', valor: null, merchant: null, raw_text: 'Aviso estranho' })
  const ANTES = { kind: 'nao_entendi', valor: null, merchant: null, categoria: 'Lazer' }
  const complete = async (user: ReturnType<typeof userEvent.setup>) => {
    await user.click(await button(/^Completar/))
    await user.type(screen.getByLabelText('Nome'), 'Café')
    await user.type(screen.getByLabelText('Valor'), '8,50')
    await user.click(await button('Tá certo'))
  }
  beforeEach(() => { inbox([raw]); api.updateInbox.mockResolvedValue({ item: { ...raw, kind: 'gasto', valor: 8.5, merchant: 'Café', categoria: 'Comer Fora' }, antes: ANTES }) })

  it('volta ao "Não entendi bem" original de uma vez', async () => {
    const user = userEvent.setup(); mount()
    await complete(user)
    await button('Desfazer · Lançado: Café'); await settle()
    await user.click(await button('Desfazer · Lançado: Café'))
    await waitFor(() => expect(api.updateInbox).toHaveBeenLastCalledWith('a', ANTES))
    expect(api.restoreInbox).toHaveBeenCalledWith(['a'])
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Desfazer · / })).toBeNull())
  })

  it('se o lançamento falhar, dá para desfazer só a correção', async () => {
    api.acceptInbox.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    const user = userEvent.setup(); mount()
    await complete(user)
    await screen.findByRole('alert')
    await button('Desfazer · Corrigido: Café'); await settle()
    await user.click(await button('Desfazer · Corrigido: Café'))
    await waitFor(() => expect(api.updateInbox).toHaveBeenLastCalledWith('a', ANTES))
    expect(api.restoreInbox).not.toHaveBeenCalled()
  })
})

it('Item 8: a linha diz que "Paguei" usa o valor esperado', async () => {
  plan({ a_pagar: [internet] }); mount()
  const section = (await screen.findByRole('heading', { name: 'Próximo vencimento' })).closest('section') as HTMLElement
  expect(within(section).getByText(/valor esperado/)).toBeTruthy()
})

it('Item 9: a lista encolhe e o segundo toque não cai na seção que subiu', async () => {
  plan({ a_pagar: [internet] }); inbox([inboxItem('a')])
  api.acceptInbox.mockImplementationOnce(async () => { inbox([]); return { accepted: [{ id: 'a', transaction_id: 'tx' }], needs_confirmation: [], failed: [], undo_ids: ['a'] } })
  const user = userEvent.setup(); mount()
  await button('Tá certo: Loja a')
  const release = await freeze()
  await user.click(await button('Tá certo: Loja a'))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Tá certo: Loja a' })).toBeNull())
  await user.click(screen.getByRole('button', { name: 'Paguei: Internet' }))
  await user.click(screen.getByRole('button', { name: 'Ver detalhes do mês' }))
  expect(api.paySubscription).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Ver detalhes do mês' })).toBeTruthy()
  release()
  await settle()
  await user.click(screen.getByRole('button', { name: 'Paguei: Internet' }))
  expect(api.paySubscription).toHaveBeenCalledTimes(1)
})

describe('Novo: "Parece a sua conta…"', () => {
  it('"É essa" liga à recorrência, e o Desfazer devolve o undo_ids inteiro, sem interpretar', async () => {
    inbox([inboxItem('a', { maybe_recurrence: conta })])
    api.acceptInbox.mockResolvedValue({ accepted: [{ id: 'a', transaction_id: 'tx' }], needs_confirmation: [], failed: [], undo_ids: ['a|r1|2026-10-25'] })
    const user = userEvent.setup(); mount()
    expect(await screen.findByText(/^Parece a sua conta Internet, .*100,00, vence dia 25\.$/)).toBeTruthy()
    await user.click(await button('É essa: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { recurrence_ids: { a: 'r1' } })
    await button('Desfazer · Lançado: Loja a'); await settle()
    await user.click(await button('Desfazer · Lançado: Loja a'))
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a|r1|2026-10-25']))
  })

  it('entrada fala no masculino, e "É outro" lança separado', async () => {
    inbox([inboxItem('a', { kind: 'entrada', maybe_recurrence: { ...conta, name: 'Salário', valor: 5000 } })])
    const user = userEvent.setup(); mount()
    expect(await screen.findByText(/^Parece o seu Salário, .*5\.000,00/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'É esse: Loja a' })).toBeTruthy()
    await user.click(await button('É outro: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { force_ids: ['a'] })
  })

  it('a que parece conta fixa também pode ser ignorada, com Desfazer (FR-088)', async () => {
    inbox([inboxItem('a', { maybe_recurrence: conta })])
    const user = userEvent.setup(); mount()
    await user.click(await button('Ignorar: Loja a'))
    expect(api.ignoreInbox).toHaveBeenCalledExactlyOnceWith(['a'])
    expect(api.acceptInbox).not.toHaveBeenCalled()
    await button('Desfazer · Ignorado: Loja a')
  })

  it('"Tudo certo" pula a que tem pergunta', async () => {
    inbox([inboxItem('a'), inboxItem('b', { maybe_recurrence: conta }), inboxItem('c')])
    const user = userEvent.setup(); mount()
    await user.click(await button('Tudo certo nestas 2'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a', 'c'], {})
  })

  it('pergunta primeiro pelo repetido; "É outro gasto" leva à segunda pergunta sem lançar', async () => {
    inbox([inboxItem('a', { maybe_duplicate_of: dupOf, maybe_recurrence: conta })])
    const user = userEvent.setup(); mount()
    await user.click(await button('É outro gasto: Loja a'))
    expect(api.acceptInbox).not.toHaveBeenCalled()
    await settle()
    await user.click(await button('É essa: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { force_ids: ['a'], recurrence_ids: { a: 'r1' } })
  })

  it('descoberta só na hora de confirmar: pergunta, e o toque duplo não responde pela pessoa', async () => {
    inbox([inboxItem('a')])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [], needs_confirmation: [inboxItem('a', { maybe_recurrence: conta })], failed: [], undo_ids: [] })
    const user = userEvent.setup(); mount()
    await button('Tá certo: Loja a')
    const release = await freeze()
    await user.click(await button('Tá certo: Loja a'))
    await user.click(await button('É essa: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledTimes(1)
    release()
    await settle()
    await user.click(await button('É essa: Loja a'))
    expect(api.acceptInbox).toHaveBeenLastCalledWith(['a'], { recurrence_ids: { a: 'r1' } })
  })
})

describe('Desfazer da edição usa o "antes" que o servidor devolve', () => {
  it('cartão → conta → Desfazer: o cartão volta e a conta sai', async () => {
    const naConta = inboxItem('a', { card_id: null, account_id: 'a1', origem_nome: 'Itaú' })
    const antes = { card_id: 'c1', account_id: null }
    inbox([inboxItem('a')])
    api.updateInbox.mockImplementationOnce(async () => { inbox([naConta]); return { item: naConta, antes } })
      .mockImplementationOnce(async () => { inbox([inboxItem('a')]); return { item: inboxItem('a'), antes: { card_id: null, account_id: 'a1' } } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/))
    await user.click(await button('Corrigir outra coisa'))
    await user.selectOptions(screen.getByLabelText('Saiu de'), 'account:a1')
    await user.click(within(screen.getByRole('group', { name: 'Pra conferir' })).getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByText(/^Itaú · /)).toBeTruthy()
    await settle()
    await user.click(await button('Desfazer · Corrigido: Loja a'))
    await waitFor(() => expect(api.updateInbox).toHaveBeenLastCalledWith('a', antes))
    expect(await screen.findByText(/^Nubank · /)).toBeTruthy()
  })

  it('o servidor mudou mais do que foi enviado: tudo volta', async () => {
    const antes = { categoria: 'Lazer', card_id: 'c1' }
    inbox([inboxItem('a')])
    api.updateInbox.mockResolvedValue({ item: inboxItem('a', { categoria: 'Supermercado' }), antes })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/))
    await user.click(await button('Supermercado')); await button(/^Desfazer · /); await settle()
    await user.click(await button('Desfazer · Categoria trocada: Loja a'))
    await waitFor(() => expect(api.updateInbox).toHaveBeenLastCalledWith('a', antes))
  })

  it('nada mudou de verdade: não oferece um Desfazer vazio', async () => {
    inbox([inboxItem('a')])
    api.updateInbox.mockResolvedValue({ item: inboxItem('a'), antes: {} })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/))
    await user.click(await button('Supermercado'))
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Supermercado' })).toBeNull())
    expect(screen.queryByRole('button', { name: /^Desfazer/ })).toBeNull()
  })
})

describe('categoria antes de confirmar', () => {
  /** Os botões de categoria à vista no painel aberto da "Loja a". */
  const chips = () => within(screen.getByRole('group', { name: 'Categoria de Loja a' })).getAllByRole('button').filter((b) => b.hasAttribute('aria-pressed'))

  it('mostra poucas; "Ver todas" traz o resto, e uma fora das mais usadas é escolhida num toque', async () => {
    inbox([inboxItem('a')])
    api.updateInbox.mockResolvedValue({ item: inboxItem('a', { categoria: 'Educacao' }), antes: { categoria: 'Lazer' } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/))
    await button('Supermercado')
    expect(screen.queryByRole('button', { name: 'Educação' })).toBeNull()
    const all = await button('Ver todas')
    const release = await freeze()
    await user.click(all)
    await user.click(await button('Educação'))                       // segundo toque de um toque duplo: a lista cresceu sob o dedo
    expect(api.updateInbox).not.toHaveBeenCalled()
    release(); await settle()
    await user.click(await button('Educação'))
    expect(api.updateInbox).toHaveBeenCalledExactlyOnceWith('a', { categoria: 'Educacao' })
    await button(/^Trocar categoria: Educação/)
    await button('Desfazer · Categoria trocada: Loja a')
  })

  it('a categoria atual aparece marcada mesmo fora das mais usadas, sem passar de 6', async () => {
    api.getTopCategories.mockResolvedValue({ items: ['Comer Fora', 'Supermercado', 'Lazer', 'Moradia', 'Pet', 'Viagem'] })
    inbox([inboxItem('a', { categoria: 'Educacao' })])
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Educação/))
    await button('Comer Fora')
    expect(chips()).toHaveLength(6)
    expect(chips().filter((b) => b.getAttribute('aria-pressed') === 'true').map((b) => b.textContent)).toEqual(['Educação'])
  })

  it('o formulário também tem categoria, e só manda o que mudou', async () => {
    const raw = inboxItem('a', { kind: 'nao_entendi', valor: null, merchant: null, categoria: 'Inbox', categoria_origem: 'nenhuma', raw_text: 'Aviso' })
    inbox([raw]); api.updateInbox.mockResolvedValue({ item: inboxItem('a'), antes: { valor: null } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Completar/))
    await user.type(screen.getByLabelText('Valor'), '8,50'); await user.type(screen.getByLabelText('Nome'), 'Curso')
    await user.selectOptions(screen.getByLabelText('Categoria'), 'Educação')
    // Passar por "Entrada" não apaga a escolha; lá só existe uma categoria, então o campo some.
    await user.click(screen.getByRole('button', { name: 'Entrada' }))
    expect(screen.queryByLabelText('Categoria')).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Gasto' }))
    await user.click(await button('Tá certo'))
    await waitFor(() => expect(api.updateInbox).toHaveBeenCalledWith('a', { kind: 'gasto', valor: 8.5, merchant: 'Curso', categoria: 'Educacao' }))
  })

  it('categoria trocada pelo botão vale mais que a de um formulário fechado sem salvar', async () => {
    inbox([inboxItem('a')])
    api.updateInbox.mockResolvedValue({ item: inboxItem('a', { categoria: 'Supermercado' }), antes: { categoria: 'Lazer' } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/)); await user.click(await button('Corrigir outra coisa'))
    await user.selectOptions(screen.getByLabelText('Categoria'), 'Moradia'); await user.click(await button('Fechar'))
    await user.click(await button(/^Trocar categoria: Lazer/)); await user.click(await button('Supermercado'))
    await button(/^Trocar categoria: Supermercado/); await settle()
    await user.click(await button(/^Trocar categoria: Supermercado/)); await user.click(await button('Corrigir outra coisa'))
    expect((screen.getByLabelText('Categoria') as HTMLSelectElement).value).toBe('Supermercado')
  })

  it('entrada só tem uma categoria: o botão abre direto a correção', async () => {
    inbox([inboxItem('a', { kind: 'entrada', categoria: 'Receita', card_id: null, account_id: 'a1', origem_nome: 'Itaú' })])
    const user = userEvent.setup(); mount()
    await user.click(await button('Corrigir: Receita (Loja a)'))
    expect(await screen.findByLabelText('Entrou em')).toBeTruthy()
  })
})

describe('entrada cai numa conta', () => {
  const options = (label: string) => [...(screen.getByLabelText(label) as HTMLSelectElement).options].map((o) => o.textContent)

  it('virar "Entrada" tira os cartões da lista; voltar para "Gasto" devolve o cartão', async () => {
    inbox([inboxItem('a')])
    api.updateInbox.mockResolvedValue({ item: inboxItem('a', { kind: 'entrada', card_id: null, account_id: 'a2' }), antes: { kind: 'gasto', card_id: 'c1', account_id: null } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria/)); await user.click(await button('Corrigir outra coisa'))
    expect(options('Saiu de')).toContain('Nubank')
    await user.click(screen.getByRole('button', { name: 'Entrada' }))
    expect(options('Entrou em')).toEqual(['Escolha a conta', 'Itaú', 'NuConta'])
    await user.click(within(screen.getByRole('group', { name: 'Pra conferir' })).getByRole('button', { name: 'Salvar' }))
    expect(screen.getByText('Escolha a conta.')).toBeTruthy()
    expect(api.updateInbox).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Gasto' }))
    expect((screen.getByLabelText('Saiu de') as HTMLSelectElement).value).toBe('card:c1')
    await user.click(screen.getByRole('button', { name: 'Estorno' }))                // estorno volta para o cartão
    expect(options('Entrou em')).toContain('Nubank')
    await user.click(screen.getByRole('button', { name: 'Entrada' }))
    await user.selectOptions(screen.getByLabelText('Entrou em'), 'account:a2')
    await user.click(within(screen.getByRole('group', { name: 'Pra conferir' })).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(api.updateInbox).toHaveBeenCalledWith('a', { kind: 'entrada', card_id: null, account_id: 'a2' }))
  })

  it('sem conta cadastrada: orienta e cadastra ali mesmo, sem perder o que foi digitado', async () => {
    api.getAccounts.mockResolvedValue({ accounts: [] }); api.getCards.mockResolvedValue({ cards: [] })
    inbox([inboxItem('a', { kind: 'nao_entendi', valor: null, merchant: null, card_id: null, raw_text: 'Aviso' })])
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Completar/))
    await user.type(screen.getByLabelText('Nome'), 'Venda')
    await user.click(screen.getByRole('button', { name: 'Entrada' }))
    const form = within(screen.getByRole('group', { name: 'Pra conferir' }))
    expect(form.getByText('Cadastre a conta em que o dinheiro entrou.')).toBeTruthy()
    await user.click(form.getByRole('button', { name: 'Cadastrar conta' }))
    const modal = within(await screen.findByRole('dialog'))
    await user.type(modal.getByLabelText('Nome'), 'Itaú')
    api.getAccounts.mockResolvedValue({ accounts: DATA.accounts })
    await user.click(modal.getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    await waitFor(() => expect(options('Entrou em')).toContain('Itaú'))
    expect((screen.getByLabelText('Nome') as HTMLInputElement).value).toBe('Venda')
  })
})

describe('possível repetida também se corrige antes de responder', () => {
  it('troca a categoria com a pergunta à vista e só depois diz que é outro gasto', async () => {
    const dup = inboxItem('a', { maybe_duplicate_of: dupOf })
    inbox([dup]); api.updateInbox.mockResolvedValue({ item: { ...dup, categoria: 'Supermercado' }, antes: { categoria: 'Lazer' } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/)); await user.click(await button('Supermercado'))
    await button(/^Trocar categoria: Supermercado/)
    expect(screen.getByText(/Parece o mesmo que “padaria”/)).toBeTruthy()
    expect(api.acceptInbox).not.toHaveBeenCalled()
    await settle()
    await user.click(await button('É outro gasto: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { force_ids: ['a'] })
  })

  it('sem origem: corrigir só salva e volta à pergunta, sem lançar', async () => {
    const dup = inboxItem('a', { maybe_duplicate_of: dupOf, card_id: null, origem_nome: null })
    inbox([dup]); api.updateInbox.mockResolvedValue({ item: { ...dup, card_id: 'c1', origem_nome: 'Nubank' }, antes: { card_id: null } })
    const user = userEvent.setup(); mount()
    await user.click(await button(/^Trocar categoria: Lazer/)); await user.click(await button('Corrigir outra coisa'))
    await user.selectOptions(screen.getByLabelText('Saiu de'), 'card:c1')
    await user.click(within(screen.getByRole('group', { name: 'Pra conferir' })).getByRole('button', { name: 'Salvar' }))
    await waitFor(() => expect(document.activeElement?.textContent).toMatch(/Parece o mesmo que/))
    expect(api.acceptInbox).not.toHaveBeenCalled()
  })

  it('pergunta descoberta ao confirmar some se a correção mostra que não é repetida', async () => {
    inbox([inboxItem('a')])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [], needs_confirmation: [inboxItem('a', { maybe_duplicate_of: dupOf })], failed: [], undo_ids: [] })
    api.updateInbox.mockResolvedValue({ item: inboxItem('a', { valor: 25 }), antes: { valor: 10 } })
    const user = userEvent.setup(); mount()
    await user.click(await button('Tá certo: Loja a')); await screen.findByText(/Parece o mesmo que/); await settle()
    await user.click(await button(/^Trocar categoria: Lazer/)); await user.click(await button('Corrigir outra coisa'))
    await user.clear(screen.getByLabelText('Valor')); await user.type(screen.getByLabelText('Valor'), '25')
    await user.click(within(screen.getByRole('group', { name: 'Pra conferir' })).getByRole('button', { name: 'Salvar' }))
    await button('Tá certo: Loja a')
    expect(screen.queryByText(/Parece o mesmo que/)).toBeNull()
  })
})

it('recibo antigo: o servidor não desfaz, e a tela não diz que desfez', async () => {
  const user = await ignoreA()
  api.restoreInbox.mockResolvedValue({ restored: [] })
  await user.click(await button('Desfazer · Ignorado: Loja a'))
  await screen.findByText(/já mudou em outro lugar/)
  expect(screen.queryByText(/^Desfeito/)).toBeNull()
  await waitFor(() => expect(screen.queryByRole('button', { name: /^Desfazer · / })).toBeNull())
})

describe('a linha e o Ctrl+Z são sempre da última ação', () => {
  const older = () => sessionStorage.setItem('nami:desfazer', JSON.stringify([{ id: Date.now() - 1000, message: 'Ignorado: Loja a', action: { type: 'inbox', ids: ['a'] } }]))
  const ctrlZ = async (user: ReturnType<typeof userEvent.setup>) => {
    act(() => { __resetToasts(); (document.activeElement as HTMLElement).blur() })   // o aviso já saiu; foco fora do campo
    await user.keyboard('{Control>}z{/Control}')
  }
  const quick = async (user: ReturnType<typeof userEvent.setup>) => user.type(await screen.findByLabelText('Lançar um gasto ou entrada em uma linha'), '45 ifood @nubank{Enter}')

  it('lançou pela linha rápida: desfaz esse lançamento, não a ação anterior', async () => {
    older(); api.createTransaction.mockResolvedValue({ id: 'tx-7' })
    const user = userEvent.setup(); mount()
    await quick(user)
    await button(/^Desfazer · Gasto de .*45,00/)
    await ctrlZ(user)
    await waitFor(() => expect(api.deleteTransaction).toHaveBeenCalledWith('tx-7'))
    expect(api.restoreInbox).not.toHaveBeenCalled()
  })

  it('lançou sem internet (na fila do aparelho): o Ctrl+Z não faz nada, e a linha segue com a ação anterior', async () => {
    older(); api.createTransaction.mockResolvedValue({ id: '' })
    const user = userEvent.setup(); mount()
    await quick(user)
    await screen.findByText(/salvo no aparelho/)
    await ctrlZ(user)
    expect(api.restoreInbox).not.toHaveBeenCalled()
    await user.click(await button('Desfazer · Ignorado: Loja a'))
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a']))
  })

  it('ação sem Desfazer que falhou não desliga o Ctrl+Z', async () => {
    older(); window.location.hash = '#lista-compras'
    const user = userEvent.setup(); mount()
    api.updateShoppingItem.mockRejectedValueOnce(new Error('offline'))
    await user.click(await button('Colocar Arroz no carrinho'))
    await screen.findByText('Não foi possível marcar o item.')
    await ctrlZ(user)
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a']))
  })

  it('ação sem Desfazer que deu certo desliga só o Ctrl+Z', async () => {
    older(); window.location.hash = '#lista-compras'
    const user = userEvent.setup(); mount()
    await user.click(await button('Colocar Arroz no carrinho'))
    await screen.findByText(/2 de 2 no carrinho/)
    await ctrlZ(user)
    expect(api.restoreInbox).not.toHaveBeenCalled()
    await user.click(screen.getAllByRole('button', { name: /^Início/ })[0])
    await button('Desfazer · Ignorado: Loja a')
  })
})

describe('a mesma conta em "Pra conferir" e no próximo vencimento', () => {
  const daConta = inboxItem('a', { maybe_recurrence: { ...conta, id: 's1' } })

  it('enquanto houver a pergunta, não oferece "Paguei" para ela; resolvida, volta', async () => {
    plan({ a_pagar: [internet, luz] }); inbox([daConta])
    const user = userEvent.setup(); mount()
    await button('É essa: Loja a')
    expect(screen.getByText('Confira acima')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Paguei: Internet' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Outro valor: Internet' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Ver detalhes do mês' }))
    const lista = (await screen.findByRole('heading', { name: 'A pagar' })).closest('section') as HTMLElement
    expect(within(lista).getAllByRole('button', { name: 'Paguei' })).toHaveLength(1)   // só a Luz
    inbox([])
    await user.click(screen.getByRole('button', { name: 'É outra: Loja a' }))
    await button('Paguei: Internet')
  })

  it('vale também quando o servidor só descobre na hora de confirmar', async () => {
    plan({ a_pagar: [internet] }); inbox([inboxItem('a')])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [], needs_confirmation: [daConta], failed: [], undo_ids: [] })
    const user = userEvent.setup(); mount()
    await user.click(await button('Tá certo: Loja a'))
    await screen.findByText('Confira acima')
    expect(screen.queryByRole('button', { name: 'Paguei: Internet' })).toBeNull()
  })

  it('se a pergunta não está entre as 3 visíveis, diz onde ela está', async () => {
    plan({ a_pagar: [internet, luz] }); inbox([inboxItem('b'), inboxItem('c'), inboxItem('d'), daConta])
    const user = userEvent.setup(); mount()
    await screen.findByText('Está em Pra conferir')
    expect(screen.queryByText('Confira acima')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Paguei: Internet' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Ver detalhes do mês' }))
    const lista = (await screen.findByRole('heading', { name: 'A pagar' })).closest('section') as HTMLElement
    expect(within(lista).getByText('Está em Pra conferir')).toBeTruthy()
  })
})

// Todas as formas de aviso da Nami que têm dois-pontos no texto. O prefixo não pode trazer outro.
it.each([
  'Lançado: Café', 'Ignorado: Café', 'Corrigido: Café', 'Categoria trocada: Café', 'Pago: Luz', 'Recebido: Salário', 'Fatura paga: Nubank',
  'Luz: este mês foi pulado', 'Excluído: Café', 'Apagada: TV', 'Removido: Arroz', 'Gasto de R$ 45,00: Café', 'Pronto: contando a partir de hoje',
])('a linha e o "Desfeito" não repetem os dois-pontos: %s', async (message) => {
  sessionStorage.setItem('nami:desfazer', JSON.stringify([{ id: Date.now(), message, action: { type: 'tx-created', id: 't1' } }]))
  const user = userEvent.setup(); mount()
  const line = await button(/^Desfazer ./)
  expect(line.textContent?.split(':')).toHaveLength(2)
  await user.click(line)
  expect((await screen.findByText(/^Desfeito/)).textContent?.split(':')).toHaveLength(2)
})
