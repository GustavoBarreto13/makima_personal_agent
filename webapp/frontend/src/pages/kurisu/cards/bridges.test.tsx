// @vitest-environment jsdom
// Pontes que viram card (spec 089, T057 e T058): sugestões do Caderno e correção do Tutor, com aprovação e Desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { TutorModal } from '../../violet/components/TutorModal'
import type { TutorAnalysis } from '../../violet/types'
import { cardsApi, type Deck } from './api/cardsApi'
import { SuggestCardsDialog } from './SuggestCardsDialog'
import { __resetUndo, undo } from './undo'

const deck = (id: number, name: string, more: Partial<Deck> = {}): Deck => ({ id, name, card_count: 0, new_count: 0, learning_count: 0, review_due_count: 0, ...more })
const sugestoes = [{ frente: 'O que é foco?', verso: 'Treino.' }, { frente: 'O que é <b>pausa</b>?', verso: 'Descanso.' }]
const analysis: TutorAnalysis = { id: 3, bullet_id: 42, language: 'en', original_text: 'I go yesterday', corrected_text: 'I went yesterday', natural_rewrite: 'I went there yesterday',
  errors: [], concepts_used_correctly: [], summary: 'Bom.', score: 80, created_at: '2026-12-22T10:00:00Z' }
const lost = () => new TypeError('Failed to fetch')

beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [deck(9, 'Filtrado', { is_filtered: true }), deck(1, 'Estudo::Foco'), deck(2, 'Inglês')] })
  vi.spyOn(cardsApi, 'suggest').mockResolvedValue({ note_title: 'Foco', sugestoes })
  vi.spyOn(cardsApi, 'bridge').mockResolvedValue({ duplicate: false, lote_id: 'L1' })
  vi.spyOn(cardsApi, 'undoBridge').mockResolvedValue({})
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

const button = (name: string | RegExp) => screen.findByRole<HTMLButtonElement>('button', { name })
const press = async (name: string | RegExp) => { const b = await button(name); await waitFor(() => expect(b.disabled).toBe(false)); fireEvent.click(b) }
const suggest = () => { const onClose = vi.fn(); render(<><ToastHost /><SuggestCardsDialog noteId="n1" onClose={onClose} /></>); return onClose }
const tutor = (more: Partial<TutorAnalysis> = {}) => render(<><ToastHost /><TutorModal analysis={{ ...analysis, ...more }} onClose={vi.fn()} /></>)

it('Caderno: nada é gravado antes de aprovar, vai só o marcado, e desfaz', async () => {
  const onClose = suggest()
  expect(await screen.findByText('O que é <b>pausa</b>?')).toBeTruthy() // texto puro, nunca HTML
  expect(cardsApi.bridge).not.toHaveBeenCalled()
  expect(screen.queryByRole('option', { name: 'Filtrado' })).toBeNull()
  fireEvent.click(screen.getByRole('checkbox', { name: /pausa/ }))
  fireEvent.change(screen.getByLabelText('Baralho'), { target: { value: '2' } })
  await press('Criar 1 card')
  await waitFor(() => expect(onClose).toHaveBeenCalled())
  expect(cardsApi.bridge).toHaveBeenCalledExactlyOnceWith({ do: 'note', noteId: 'n1', body: { deck_id: 2, cards: [sugestoes[0]], client_op_id: expect.any(String) } })
  await act(() => undo())
  expect(cardsApi.undoBridge).toHaveBeenCalledExactlyOnceWith({ lote_id: 'L1' })
})

it('Caderno: sem nada marcado não cria', async () => {
  suggest()
  for (const box of await screen.findAllByRole('checkbox')) fireEvent.click(box)
  expect((await button('Criar cards')).disabled).toBe(true)
})

it('Caderno: o motivo do servidor aparece, e dá para tentar de novo', async () => {
  vi.mocked(cardsApi.suggest).mockRejectedValueOnce(new ApiError('A nota está vazia; não há o que virar flashcard.', 400))
  suggest()
  expect(await screen.findByText(/A nota está vazia/)).toBeTruthy()
  await press('Tentar de novo')
  expect(await screen.findByText('O que é foco?')).toBeTruthy()
})

it('Caderno: nenhuma sugestão e nenhum baralho têm explicação', async () => {
  vi.mocked(cardsApi.suggest).mockResolvedValueOnce({ note_title: 'Foco', sugestoes: [] })
  suggest()
  expect(await screen.findByText(/Não achei/)).toBeTruthy()
  cleanup()
  vi.mocked(cardsApi.decks).mockResolvedValueOnce({ decks: [] })
  suggest()
  expect(await screen.findByText(/Crie um baralho/)).toBeTruthy()
  expect((await button('Criar 2 cards')).disabled).toBe(true)
})

it('Caderno: resposta perdida já se desfaz, e repetir usa o mesmo pedido', async () => {
  vi.mocked(cardsApi.bridge).mockRejectedValueOnce(lost())
  const onClose = suggest()
  await press('Criar 2 cards')
  expect((await screen.findByRole('alert')).textContent).toMatch(/A resposta não chegou/)
  expect(onClose).not.toHaveBeenCalled()
  await press('Criar 2 cards')
  await waitFor(() => expect(onClose).toHaveBeenCalled())
  const [first, second] = vi.mocked(cardsApi.bridge).mock.calls
  expect(second).toEqual(first)
  await act(() => undo())
  await act(() => undo()) // uma ação só no histórico
  expect(cardsApi.undoBridge).toHaveBeenCalledOnce()
})

it('Caderno: desfazer sem saber a resposta repete o pedido para achar o lote', async () => {
  vi.mocked(cardsApi.bridge).mockRejectedValueOnce(lost())
  suggest()
  await press('Criar 2 cards')
  await screen.findByRole('alert')
  await act(() => undo())
  const [first, second] = vi.mocked(cardsApi.bridge).mock.calls
  expect(second).toEqual(first)
  expect(cardsApi.undoBridge).toHaveBeenCalledWith({ lote_id: 'L1' })
  // Desfeito, criar de novo é um pedido novo.
  await press('Criar 2 cards')
  await waitFor(() => expect(cardsApi.bridge).toHaveBeenCalledTimes(3))
  expect(vi.mocked(cardsApi.bridge).mock.calls[2]).not.toEqual(first)
})

it('Tutor: um clique cria, e o Desfazer leva o baralho criado junto', async () => {
  vi.mocked(cardsApi.bridge).mockResolvedValue({ duplicate: false, lote_id: 'T1', deck_revision_id: 77, avisos: ['Card criado sem áudio: sem voz.'] })
  tutor()
  await press('Criar card')
  expect(cardsApi.bridge).toHaveBeenCalledExactlyOnceWith({ do: 'tutor', bullet_id: 42 })
  expect(await screen.findByText(/Card criado sem áudio/)).toBeTruthy()
  await press('Desfazer card')
  await waitFor(() => expect(cardsApi.undoBridge).toHaveBeenCalledWith({ lote_id: 'T1', deck_revision_id: 77 }))
  await button('Criar card')
})

it('Tutor: correção que já virou card avisa e não empilha o Desfazer', async () => {
  tutor()
  await press('Criar card')
  await button('Desfazer card')
  cleanup()
  vi.mocked(cardsApi.bridge).mockResolvedValue({ duplicate: true, lote_id: 'L1', deck_revision_id: null })
  tutor()
  await press('Criar card')
  expect(await screen.findByText(/já tinha virado card/)).toBeTruthy()
  await act(() => undo())
  await act(() => undo())
  expect(cardsApi.undoBridge).toHaveBeenCalledOnce()
})

it('Tutor: recusa aparece com o motivo; outro idioma não oferece', async () => {
  vi.mocked(cardsApi.bridge).mockRejectedValueOnce(new ApiError('Correção do Tutor não encontrada para este texto.', 404))
  tutor()
  await press('Criar card')
  expect((await screen.findByRole('alert')).textContent).toMatch(/não encontrada/)
  cleanup()
  tutor({ language: 'es' })
  expect(screen.queryByRole('button', { name: 'Criar card' })).toBeNull()
})

it('Tutor: conflito no Desfazer explica e mantém as ações anteriores', async () => {
  vi.mocked(cardsApi.bridge).mockResolvedValueOnce({ duplicate: false, lote_id: 'A' }).mockResolvedValueOnce({ duplicate: false, lote_id: 'B' })
  tutor()
  await press('Criar card')
  await button('Desfazer card')
  cleanup()
  tutor({ bullet_id: 43 })
  await press('Criar card')
  await button('Desfazer card')
  vi.mocked(cardsApi.undoBridge).mockRejectedValueOnce(new ApiError('O card mudou depois.', 409))
  await act(() => undo())
  expect(await screen.findByText('O card mudou depois.')).toBeTruthy()
  await act(() => undo())
  expect(cardsApi.undoBridge).toHaveBeenLastCalledWith({ lote_id: 'A' })
})
