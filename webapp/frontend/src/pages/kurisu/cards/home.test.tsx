// @vitest-environment jsdom
// Tela inicial dos flashcards: quanto há para hoje, um botão Revisar e o resto guardado em menus.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { ConfirmHost, ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { cardsApi, type Deck } from './api/cardsApi'
import DecksScreen from './DecksScreen'
import { __resetUndo, undo } from './undo'
import { choose } from './menu.testkit'

const deck = (id: number, name: string, today: number, more: Partial<Deck> = {}): Deck =>
  ({ id, name, card_count: 900, new_count: 880, learning_count: 0, review_due_count: 0, today_count: today, ...more })
const answer = (today: number) => ({ today_count: today, decks: [deck(1, 'Japonês', 12), deck(2, 'Japonês::Verbos', 5), deck(3, 'Inglês', 0)] })
beforeAll(() => { mockLayoutApis(); mockMatchMedia() })
beforeEach(() => {
  vi.spyOn(cardsApi, 'decks').mockResolvedValue(answer(12))
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ has_backlog: false, options: [] })
  vi.spyOn(cardsApi, 'proposals').mockResolvedValue({ proposals: [] } as never)
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); __resetToasts(); __resetUndo() })

const Where = () => <output data-testid="where">{useLocation().pathname}</output>
const open = () => render(<MemoryRouter initialEntries={['/kurisu/cards']}><ToastHost /><ConfirmHost /><Where /><DecksScreen /></MemoryRouter>)
const press = async (name: string) => fireEvent.click(await screen.findByRole('button', { name }))
const where = () => screen.getByTestId('where').textContent

it('responde quantos cards há para hoje e leva direto à revisão', async () => {
  open()
  expect(await screen.findByRole('heading', { name: '12 cards para hoje' })).toBeTruthy()
  // O total de cards novos (880) não é cobrança: só aparece o que cabe hoje.
  expect(document.body.textContent).not.toContain('880')
  await press('Revisar')
  expect(where()).toBe('/kurisu/cards/revisar')
})

it('mostra todos os baralhos abertos, cada um com o seu total, Revisar e Cards', async () => {
  open()
  await screen.findByText('Verbos')
  expect(document.querySelector('.kc-tree details')).toBeNull()
  expect(screen.getByText('12 para hoje')).toBeTruthy()
  expect(screen.getByText('5 para hoje')).toBeTruthy()
  expect(screen.getByText('Nada para hoje')).toBeTruthy()
  await press('Revisar Japonês / Verbos')
  expect(where()).toBe('/kurisu/cards/revisar/2')
  await press('Cards de Japonês / Verbos')
  expect(where()).toBe('/kurisu/cards/baralho/2')
})

it('sem nada para hoje, diz isso e não insiste em revisar', async () => {
  vi.mocked(cardsApi.decks).mockResolvedValue(answer(0))
  open()
  await screen.findByRole('heading', { name: 'Nada para revisar hoje' })
  expect(screen.queryByRole('button', { name: 'Revisar' })).toBeNull()
})

it('com revisões acumuladas, o painel de retomada fica no lugar dos botões do topo', async () => {
  vi.mocked(cardsApi.recovery).mockResolvedValue({ has_backlog: true, options: [] })
  open()
  await press('Fila normal')
  expect(where()).toBe('/kurisu/cards/revisar')
  expect(screen.queryByRole('button', { name: 'Revisar' })).toBeNull()
})

it('o resto mora no menu Mais', async () => {
  open()
  await screen.findByText('Verbos')
  expect(screen.queryByText('Exportar')).toBeNull()
  await press('Mais')
  expect(within(screen.getByRole('menu')).getAllByRole('menuitem').map(i => i.textContent)).toEqual(['Novo card', 'Importar', 'Buscar cards', 'Estudo personalizado',
    'Propostas da Kurisu', 'Estatísticas', 'Modelos de card', 'Exportar', 'Verificar coleção'])
})

it('Desativar todos mostra quantos, confirma antes, e um Desfazer volta tudo', async () => {
  vi.spyOn(cardsApi, 'browser').mockImplementation(async ({ q }) => ({ total: q.includes('-is:') ? 7 : 2, rows: [] }))
  const ids = vi.spyOn(cardsApi, 'browserIds').mockResolvedValue({ total: 7, ids: [1, 2, 3, 4, 5, 6, 7] })
  const bulk = vi.spyOn(cardsApi, 'bulk').mockResolvedValue({ revision_id: 9, changed_cards: 7 })
  const undo = vi.spyOn(cardsApi, 'undoBulk').mockResolvedValue({})
  open()
  await press('Opções de Japonês')
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Desativar todos (7 cards)' }))
  const ask = await screen.findByRole('alertdialog')
  expect(ask.textContent).toContain('7 cards')
  expect(bulk).not.toHaveBeenCalled()
  await act(async () => { fireEvent.click(within(ask).getByRole('button', { name: 'Desativar todos' })) })
  await screen.findByText('7 cards desativados.')
  expect(ids.mock.calls[0][0].q).toBe('did:1 -is:suspended')
  expect(bulk.mock.calls[0][0]).toMatchObject({ action: 'suspend', suspended: true, card_ids: [1, 2, 3, 4, 5, 6, 7] })
  await press('Desfazer desativação')
  await waitFor(() => expect(undo).toHaveBeenCalledWith(9))
})

it('Reativar todos age só nos desativados e não pede confirmação', async () => {
  vi.spyOn(cardsApi, 'browser').mockImplementation(async ({ q }) => ({ total: q.includes('-is:') ? 7 : 2, rows: [] }))
  const ids = vi.spyOn(cardsApi, 'browserIds').mockResolvedValue({ total: 2, ids: [8, 9] })
  const bulk = vi.spyOn(cardsApi, 'bulk').mockResolvedValue({ revision_id: 9, changed_cards: 2 })
  open()
  await press('Opções de Japonês')
  fireEvent.click(await screen.findByRole('menuitem', { name: 'Reativar todos (2 cards)' }))
  await screen.findByText('2 cards reativados.')
  expect(ids.mock.calls[0][0].q).toBe('did:1 is:suspended')
  expect(bulk.mock.calls[0][0]).toMatchObject({ suspended: false, card_ids: [8, 9] })
})

it('Apagar baralho avisa tudo o que vai junto, só apaga depois do sim, e o Desfazer traz de volta', async () => {
  const del = vi.spyOn(cardsApi, 'deleteDeck').mockResolvedValue({ duplicate: false, revision_id: 30, cards: 1800 })
  const back = vi.spyOn(cardsApi, 'undoStructure').mockResolvedValue({})
  open()
  await choose('Opções de Japonês', 'Apagar baralho')
  let ask = await screen.findByRole('alertdialog')
  // 900 cards do baralho e 900 do que está dentro dele.
  expect(ask.textContent).toMatch(/1\.?800 cards e 1 baralho de dentro/)
  await act(async () => { fireEvent.click(within(ask).getByRole('button', { name: 'Cancelar' })) })
  expect(del).not.toHaveBeenCalled()
  await choose('Opções de Japonês', 'Apagar baralho')
  ask = await screen.findByRole('alertdialog')
  await act(async () => { fireEvent.click(within(ask).getByRole('button', { name: 'Apagar baralho' })) })
  await screen.findByText('“Japonês” foi apagado.')
  expect(del).toHaveBeenCalledExactlyOnceWith(1)
  await act(() => undo())
  expect(back).toHaveBeenCalledWith('decks', 30)
})

it('Apagar baralho sem resposta: o Desfazer descobre se apagou e reverte', async () => {
  const del = vi.spyOn(cardsApi, 'deleteDeck').mockRejectedValueOnce(new TypeError('rede')).mockResolvedValue({ duplicate: true, revision_id: 30 })
  const back = vi.spyOn(cardsApi, 'undoStructure').mockResolvedValue({})
  open()
  await choose('Opções de Inglês', 'Apagar baralho')
  const ask = await screen.findByRole('alertdialog')
  await act(async () => { fireEvent.click(within(ask).getByRole('button', { name: 'Apagar baralho' })) })
  await screen.findByText(/A resposta não chegou/)
  await act(() => undo())
  expect(del).toHaveBeenCalledTimes(2)
  expect(back).toHaveBeenCalledWith('decks', 30)
})
