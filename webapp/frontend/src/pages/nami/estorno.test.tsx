// @vitest-environment jsdom
// Estorno de compra parcelada em "Pra conferir" (spec 092): a pergunta, a escolha entre compras iguais, os erros e o
// Desfazer. Dados inventados, maybe_installment_refund é uma lista, ou null.

import { ShellRouter } from '../../design/test-router'
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, configure, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { mockLayoutApis, mockMatchMedia, setMockWidth } from '../../design/test-utils'
import { __resetToasts } from '../../design/headless/toast'

vi.mock('./namiApi', async () => ({ namiApi: (await import('./testApi')).makeApi() }))
vi.mock('../komi/komiApi', () => ({ komiApi: { search: vi.fn(async () => ({ matches: [] })), create: vi.fn() } }))

import { SETTLE_MS } from './lib/useTapLock'
import { NamiShell } from './NamiShell'
import { namiApi } from './namiApi'
import { inboxItem, resetApi, type TestApi } from './testApi'

const api = namiApi as unknown as TestApi
configure({ asyncUtilTimeout: 5000 })
vi.setConfig({ testTimeout: 30_000 })

beforeAll(() => { mockMatchMedia(false); mockLayoutApis() })
beforeEach(() => { resetApi(api); window.location.hash = '' })
afterEach(() => { cleanup(); __resetToasts(); localStorage.clear(); sessionStorage.clear(); setMockWidth(1200) })

const inbox = (items: object[]) => api.getInbox.mockResolvedValue({ items, total: items.length, total_valor: 0 })
const mount = () => { const user = userEvent.setup(); render(<ShellRouter base="/nami"><NamiShell /></ShellRouter>); return user }
const button = (name: string | RegExp) => screen.findByRole('button', { name })
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, SETTLE_MS + 30)) })

// Compras sempre do ano atual: de outro ano, a tela escreve o ano junto da data. Não congele o `Date` aqui, o useTapLock mede tempo com ele.
const ano = new Date().getFullYear()
const compra = { id: 'g1', name: 'Magazine', total_valor: 600, num_parcelas: 12, first_due: `${ano}-09-20`, parcelas_cobradas: 1, valor_cobrado: 50, parcelas_futuras: 11, valor_futuro: 550 }
const outra = { ...compra, id: 'g2', first_due: `${ano}-07-05`, parcelas_cobradas: 3, valor_cobrado: 150, parcelas_futuras: 9, valor_futuro: 450 }
const dupOf = { kind: 'inbox', id: 'z', name: 'Magazine', valor: 600, data: '2026-10-03' }
const estorno = (id: string, options: object[] | null = [compra], patch: object = {}) =>
  inboxItem(id, { kind: 'estorno', valor: 600, maybe_installment_refund: options, ...patch })

describe('uma compra parcelada', () => {
  it('pergunta dizendo o que vai acontecer; "É essa" cancela e o Desfazer vale pela linha', async () => {
    inbox([estorno('a')])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [{ id: 'a', transaction_id: 'tx' }], needs_confirmation: [], failed: [], undo_ids: ['a~1'] })
    const user = mount()
    expect(await screen.findByText(/^Parece o estorno de “Magazine”, .*600,00 em 12x, com a 1ª parcela em 20 de set\.$/)).toBeTruthy()
    expect(screen.getByText(/^Se for, a Nami cancela as 11 parcelas que faltam e devolve os .*50,00 já cobrados\.$/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: /^Tá certo/ })).toBeNull()
    await user.click(await button('É essa: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { installment_refund_ids: { a: 'g1' } })
    await button('Desfazer · Parcelas canceladas: Loja a'); await settle()
    await user.click(await button('Desfazer · Parcelas canceladas: Loja a'))
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a~1']))
  })

  it('nada cobrado ainda e só uma parcela faltando: o texto acompanha, e lançamento vazio também se desfaz', async () => {
    inbox([estorno('a', [{ ...compra, parcelas_cobradas: 0, valor_cobrado: 0, parcelas_futuras: 1 }])])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [{ id: 'a', transaction_id: null }], needs_confirmation: [], failed: [], undo_ids: ['a~1'] })
    const user = mount()
    expect(await screen.findByText('Se for, a Nami cancela a parcela que falta. Nada foi cobrado ainda.')).toBeTruthy()
    await user.click(await button('É essa: Loja a'))
    await button('Desfazer · Parcelas canceladas: Loja a')
    act(() => { __resetToasts(); (document.activeElement as HTMLElement).blur() })
    await user.keyboard('{Control>}z{/Control}')
    await waitFor(() => expect(api.restoreInbox).toHaveBeenCalledWith(['a~1']))
  })

  it('"Não é" lança como estorno comum, e Ignorar continua', async () => {
    inbox([estorno('a'), estorno('b')])
    const user = mount()
    await user.click(await button('Não é: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { force_ids: ['a'] })
    await button('Desfazer · Lançado: Loja a'); await settle()
    await user.click(await button('Ignorar: Loja b'))
    expect(api.ignoreInbox).toHaveBeenCalledExactlyOnceWith(['b'])
  })

  it('"Tudo certo" não conta as que têm essa pergunta', async () => {
    inbox([inboxItem('a'), estorno('b'), inboxItem('c')])
    const user = mount()
    await user.click(await button('Tudo certo nestas 2'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a', 'c'], {})
  })

  it('pergunta descoberta só ao confirmar aparece no lugar do "Tá certo"', async () => {
    inbox([estorno('a', null)])
    api.acceptInbox.mockResolvedValueOnce({ accepted: [], needs_confirmation: [estorno('a')], failed: [], undo_ids: [] })
    const user = mount()
    await user.click(await button('Tá certo: Loja a'))
    await button('É essa: Loja a')
    expect(screen.queryByRole('button', { name: 'Tá certo: Loja a' })).toBeNull()
  })
})

describe('duas compras iguais', () => {
  it('ficam recolhidas; cada uma mostra data e parcelas, e o toque duplo não escolhe pela pessoa', async () => {
    inbox([estorno('a', [compra, outra])])
    const user = mount()
    expect(await screen.findByText('Parece o estorno de uma destas 2 compras iguais em “Magazine”.')).toBeTruthy()
    expect(screen.queryByText(/1ª parcela em/)).toBeNull()
    await user.dblClick(await button('Escolher qual: Loja a'))
    expect(api.acceptInbox).not.toHaveBeenCalled()
    await settle()
    const list = within(screen.getByRole('group', { name: 'Qual compra foi estornada em Loja a' }))
    expect(list.getAllByRole('button').map((b) => b.textContent)).toEqual([
      expect.stringMatching(/1ª parcela em 20 de set · 12x.*Cancela 11 parcelas e devolve .*50,00/),
      expect.stringMatching(/1ª parcela em 5 de jul · 12x.*Cancela 9 parcelas e devolve .*150,00/),
    ])
    await user.click(list.getAllByRole('button')[1])
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { installment_refund_ids: { a: 'g2' } })
  })

  it('dá para voltar sem escolher', async () => {
    inbox([estorno('a', [compra, outra])])
    const user = mount()
    await user.click(await button('Escolher qual: Loja a')); await settle()
    await user.click(await button('Voltar: Loja a'))
    await button('Escolher qual: Loja a')
    expect(screen.queryByText(/1ª parcela em/)).toBeNull()
  })
})

describe('repetido junto com parcelado', () => {
  it('pergunta primeiro pelo repetido e manda as duas respostas juntas', async () => {
    inbox([estorno('a', [compra], { maybe_duplicate_of: dupOf })])
    const user = mount()
    await button('É o mesmo: Loja a')
    expect(screen.queryByText(/Parece o estorno de/)).toBeNull()
    await user.click(await button('É outro estorno: Loja a'))
    expect(api.acceptInbox).not.toHaveBeenCalled()
    await settle()
    await user.click(await button('É essa: Loja a'))
    expect(api.acceptInbox).toHaveBeenCalledExactlyOnceWith(['a'], { force_ids: ['a'], installment_refund_ids: { a: 'g1' } })
  })

  it('completar o cartão revela o parcelado: pergunta antes de lançar', async () => {
    const semCartao = estorno('a', null, { maybe_duplicate_of: dupOf, card_id: null })
    inbox([semCartao])
    api.updateInbox.mockImplementation(async () => { const item = estorno('a', [compra], { maybe_duplicate_of: dupOf }); inbox([item]); return { item, antes: { card_id: null } } })
    const user = mount()
    await user.click(await button('É outro estorno: Loja a'))
    await user.selectOptions(await screen.findByLabelText('Entrou em'), 'card:c1'); await settle()
    await user.click(await button('Tá certo'))
    await button('É essa: Loja a')
    expect(api.acceptInbox).not.toHaveBeenCalled()
  })
})

it('compra que já não vale: mostra o motivo, atualiza a pergunta e deixa lançar como estorno comum', async () => {
  const message = 'Essa compra parcelada não está mais ativa neste cartão. Dá para lançar como estorno comum.'
  inbox([estorno('a', null)])
  // A pergunta nasceu na hora de confirmar; depois da falha, o servidor já não a manda mais.
  api.acceptInbox.mockResolvedValueOnce({ accepted: [], needs_confirmation: [estorno('a')], failed: [], undo_ids: [] })
    .mockResolvedValueOnce({ accepted: [], needs_confirmation: [], failed: [{ id: 'a', message }], undo_ids: [] })
  const user = mount()
  await user.click(await button('Tá certo: Loja a')); await button('É essa: Loja a'); await settle()
  await user.click(await button('É essa: Loja a'))
  expect((await screen.findByRole('alert')).textContent).toBe(message)
  await button('Tá certo: Loja a')
  expect(screen.queryByRole('button', { name: /^Desfazer/ })).toBeNull()
  await settle()
  await user.click(await button('Tá certo: Loja a'))
  expect(api.acceptInbox).toHaveBeenLastCalledWith(['a'], {})
})
