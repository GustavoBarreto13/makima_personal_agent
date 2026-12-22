// @vitest-environment jsdom
// Opções de baralho (spec 089, T034): editar, separar para um baralho, trocar, apagar e desfazer.
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { ConfirmHost, ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type Deck } from './api/cardsApi'
import type { Preset } from './core/presets'
import DecksScreen from './DecksScreen'
import { __resetUndo } from './undo'
import { choose } from './menu.testkit'

const preset = (id: number, name: string, more: Partial<Preset> = {}): Preset => ({
  id, name, new_per_day: 15, reviews_per_day: 200, learning_steps_sec: [60, 600], relearning_steps_sec: [600], desired_retention: 0.9,
  fsrs_weights: [0.2], max_interval_days: 36500, easy_days: [1, 1, 1, 1, 1, 1, 1], bury_new_siblings: true, bury_review_siblings: true,
  bury_interday_learning_siblings: true, leech_threshold: 8, leech_action: 'tag_only', review_sort_order: 'due_asc', new_mix_mode: 'after', autoplay_audio: true, ...more,
})
const deck = (id: number, name: string, preset_id: number): Deck => ({ id, name, preset_id, card_count: 9, new_count: 1, learning_count: 0, review_due_count: 0 })

type Db = { presets: Preset[]; decks: Deck[] }
let db: Db
let past: Db[]
const commit = (change: (db: Db) => void) => { past.push(structuredClone(db)); change(db); return past.length }

beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  db = { presets: [preset(1, 'Padrão'), preset(2, 'Leve', { new_per_day: 3 })], decks: [deck(1, 'Japonês', 1), deck(2, 'Inglês', 1)] }
  past = []
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ has_backlog: false, options: [] })
  vi.spyOn(cardsApi, 'proposals').mockResolvedValue({ proposals: [] })
  vi.spyOn(cardsApi, 'decks').mockImplementation(async () => ({ decks: structuredClone(db.decks) }))
  vi.spyOn(cardsApi, 'presets').mockImplementation(async () => ({ presets: structuredClone(db.presets) }))
  vi.spyOn(cardsApi, 'createPreset').mockImplementation(async body => {
    const made = { ...preset(9, ''), ...body, id: 9 }
    db.presets.push(made)
    return { preset: structuredClone(made) }
  })
  vi.spyOn(cardsApi, 'editPreset').mockImplementation(async (id, changes) => {
    const revision_id = commit(d => { Object.assign(d.presets.find(p => p.id === id)!, changes) })
    return { revision_id, preset: structuredClone(db.presets.find(p => p.id === id)!) }
  })
  vi.spyOn(cardsApi, 'deletePreset').mockImplementation(async id => ({ revision_id: commit(d => { d.presets = d.presets.filter(p => p.id !== id) }) }))
  vi.spyOn(cardsApi, 'editDeck').mockImplementation(async (id, changes) => {
    const revision_id = commit(d => { Object.assign(d.decks.find(x => x.id === id)!, changes) })
    return { revision_id, deck: structuredClone(db.decks.find(d => d.id === id)!) }
  })
  vi.spyOn(cardsApi, 'undoStructure').mockImplementation(async (on, revision) => {
    const old = past[revision - 1]
    if (on === 'presets') db.presets = old.presets
    if (on === 'decks') db.decks = old.decks
  })
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

const press = async (name: string | RegExp) => { const b = await screen.findByRole<HTMLButtonElement>('button', { name }); await waitFor(() => expect(b.disabled).toBe(false)); fireEvent.click(b) }
const button = (name: string) => screen.findByRole<HTMLButtonElement>('button', { name })
const field = (label: string) => screen.findByLabelText<HTMLInputElement>(label)
const type = async (label: string, value: string) => fireEvent.change(await field(label), { target: { value } })
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
async function open() {
  render(<MemoryRouter initialEntries={['/kurisu/cards']}><ToastHost /><ConfirmHost /><DecksScreen /></MemoryRouter>)
  await choose('Opções de Japonês', 'Opções do baralho')
  await field('Novos por dia')
}

it('mostra o essencial, recolhe o avançado e diz para quem mais vale', async () => {
  await open()
  expect(screen.getByText('Avançado').closest('details')!.open).toBe(false)
  expect(screen.getByText('Também vale para Inglês.')).toBeTruthy()
})

it('salva só o que mudou e desfaz pelo histórico', async () => {
  await open()
  await type('Novos por dia', '5')
  await type('Quanto você quer lembrar', '85')
  await type('Passos ao aprender', '5m 1d')
  await type('Domingo', '0')
  fireEvent.click(screen.getByLabelText('Tocar o áudio sozinho'))
  await press('Salvar')
  await closed()
  expect(cardsApi.editPreset).toHaveBeenCalledExactlyOnceWith(1, { new_per_day: 5, desired_retention: 0.85, learning_steps_sec: [300, 86400],
    easy_days: [1, 1, 1, 1, 1, 1, 0], autoplay_audio: false })
  expect(cardsApi.editDeck).not.toHaveBeenCalled()
  await press('Desfazer opções')
  await waitFor(() => expect(db.presets[0].new_per_day).toBe(15))
})

it('valor inválido no avançado abre a seção e explica', async () => {
  await open()
  await type('Passos ao aprender', 'dez')
  await press('Salvar')
  expect(await screen.findByText(/Escreva como 1m 10m 1d/)).toBeTruthy()
  expect(screen.getByText('Avançado').closest('details')!.open).toBe(true)
  expect(cardsApi.editPreset).not.toHaveBeenCalled()
})

it('separa opções só para o baralho, e um Desfazer volta tudo', async () => {
  await open()
  await type('Novos por dia', '4')
  await type('Opções usadas', '0')
  await press('Salvar')
  await closed()
  expect(db.presets.find(p => p.id === 9)).toMatchObject({ name: 'Japonês', new_per_day: 4, fsrs_weights: [0.2] })
  expect(db.presets[0].new_per_day).toBe(15)
  expect(db.decks.map(d => d.preset_id)).toEqual([9, 1])
  await press('Desfazer opções')
  await waitFor(() => expect(db.presets).toHaveLength(2))
  expect(db.decks[0].preset_id).toBe(1)
})

it('falha no meio: o que foi salvo já se desfaz, e tentar de novo não cria outra', async () => {
  vi.mocked(cardsApi.editDeck).mockRejectedValueOnce(new TypeError('Failed to fetch'))
  await open()
  await type('Opções usadas', '0')
  await press('Salvar')
  expect((await screen.findByRole('alert')).textContent).toMatch(/tentar de novo/)
  expect(await screen.findByText('Uma parte das opções foi salva.')).toBeTruthy()
  await press('Salvar')
  await closed()
  expect(cardsApi.createPreset).toHaveBeenCalledOnce()
  expect(db.decks[0].preset_id).toBe(9)
})

it('criação com resposta perdida é aproveitada', async () => {
  vi.mocked(cardsApi.createPreset).mockImplementationOnce(async body => { db.presets.push({ ...preset(9, ''), ...body, id: 9 }); throw new TypeError('Failed to fetch') })
  await open()
  await type('Opções usadas', '0')
  await press('Salvar')
  await screen.findByRole('alert')
  await press('Salvar')
  await closed()
  expect(cardsApi.createPreset).toHaveBeenCalledOnce()
  expect(db.decks[0].preset_id).toBe(9)
})

it('mudança em outro lugar avisa antes de passar por cima', async () => {
  await open()
  db.presets[0] = { ...db.presets[0], new_per_day: 30, reviews_per_day: 50 }
  await type('Novos por dia', '5')
  await press('Salvar')
  expect((await screen.findByRole('alert')).textContent).toMatch(/Também mudou em outro lugar: Novos por dia/)
  expect(cardsApi.editPreset).not.toHaveBeenCalled()
  expect((await field('Revisões por dia')).value).toBe('50')
  await press('Salvar')
  await closed()
  expect(db.presets[0]).toMatchObject({ new_per_day: 5, reviews_per_day: 50 })
})

it('apaga opções sem uso, com Desfazer; as em uso nem mostram o botão', async () => {
  await open()
  expect(screen.queryByRole('button', { name: 'Apagar estas opções' })).toBeNull()
  await type('Opções usadas', '2')
  expect((await field('Novos por dia')).value).toBe('3')
  await press('Apagar estas opções')
  await waitFor(() => expect(db.presets).toHaveLength(1))
  fireEvent.click(await waitFor(() => document.querySelector<HTMLButtonElement>('.ds-toast button[title^=Desfazer]')!))
  await waitFor(() => expect(db.presets).toHaveLength(2))
})

it('recusa do servidor aparece com o motivo', async () => {
  vi.mocked(cardsApi.editPreset).mockRejectedValueOnce(new ApiError('Já existe um preset com esse nome.', 400))
  await open()
  await type('Opções usadas', '2')
  await type('Nome', 'Padrão')
  await press('Salvar')
  expect((await screen.findByRole('alert')).textContent).toBe('Já existe um preset com esse nome.')
})

const toastUndo = async () => fireEvent.click(await waitFor(() => document.querySelector<HTMLButtonElement>('.ds-toast button[title^=Desfazer]')!))

it('Desfazer com a janela aberta mantém o que foi digitado e atualiza o resto', async () => {
  await open()
  fireEvent.click(screen.getByText('Avançado'))
  await type('Opções usadas', '2')
  await press('Apagar estas opções')
  await waitFor(async () => expect((await field('Novos por dia')).value).toBe('15'))
  await type('Novos por dia', '33')
  await type('Passos ao aprender', 'dez') // ainda inválido, mas é texto da pessoa
  past.at(-1)!.presets[0].reviews_per_day = 70 // o estado que o Desfazer traz de volta
  await toastUndo()
  expect(await screen.findByRole('option', { name: 'Leve' })).toBeTruthy()
  expect((await field('Novos por dia')).value).toBe('33')
  expect((await field('Passos ao aprender')).value).toBe('dez')
  expect((await field('Revisões por dia')).value).toBe('70')
  expect(screen.getByText('Avançado').closest('details')!.open).toBe(true)
})

it('recarga que falha depois do Desfazer não fecha a janela nem apaga o digitado', async () => {
  await open()
  await type('Opções usadas', '2')
  await press('Apagar estas opções')
  await waitFor(async () => expect((await field('Novos por dia')).value).toBe('15'))
  await type('Novos por dia', '33')
  vi.mocked(cardsApi.decks).mockRejectedValue(new TypeError('Failed to fetch'))
  await toastUndo()
  expect(await screen.findByText(/Não foi possível atualizar a tela/)).toBeTruthy()
  expect((await field('Novos por dia')).value).toBe('33')
})

it('desfazer uma parte já salva mantém os valores como opções novas', async () => {
  vi.mocked(cardsApi.editDeck).mockRejectedValueOnce(new TypeError('Failed to fetch'))
  await open()
  await type('Novos por dia', '4')
  await type('Opções usadas', '0')
  await press('Salvar')
  await screen.findByText('Uma parte das opções foi salva.')
  await toastUndo()
  await waitFor(async () => expect((await field('Opções usadas')).value).toBe('0'))
  expect((await field('Novos por dia')).value).toBe('4')
  await press('Salvar')
  await closed()
  expect(db.presets.find(p => p.id === 9)).toMatchObject({ new_per_day: 4 })
})

// ── ajuste ao histórico e carga prevista (T053) ──
const best = [0.7]
const found = { reviews: 512, required: 400, ready: true as const, improved: true, weights: best, current_weights: [0.2], loss_before: 0.4, loss_after: 0.3 }
function tuning() {
  vi.spyOn(cardsApi, 'optimize').mockResolvedValue(found)
  vi.spyOn(cardsApi, 'applyWeights').mockImplementation(async (id, weights) => {
    const revision_id = commit(d => { d.presets.find(p => p.id === id)!.fsrs_weights = weights })
    return { duplicate: false, revision_id }
  })
}

it('ajuste ao histórico só entra com confirmação, mantém o que foi digitado e desfaz', async () => {
  tuning()
  await open()
  await type('Novos por dia', '33')
  fireEvent.click(screen.getByText('Avançado'))
  await press('Procurar ajuste')
  await press('Aplicar ajuste')
  expect((await screen.findByRole('alertdialog')).textContent).toMatch(/Também vale para Inglês/)
  expect(cardsApi.applyWeights).not.toHaveBeenCalled()
  await press('Aplicar')
  await waitFor(() => expect(cardsApi.applyWeights).toHaveBeenCalledExactlyOnceWith(1, best))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Aplicar ajuste' })).toBeNull())
  expect((await field('Novos por dia')).value).toBe('33')
  await toastUndo()
  await waitFor(() => expect(db.presets[0].fsrs_weights).toEqual([0.2]))
})

it('cancelar a confirmação não grava o ajuste', async () => {
  tuning()
  await open()
  await press('Procurar ajuste')
  await press('Aplicar ajuste')
  await press('Cancelar')
  await button('Aplicar ajuste')
  expect(cardsApi.applyWeights).not.toHaveBeenCalled()
})

it('sem melhora ou com pouco histórico, não oferece aplicar', async () => {
  tuning()
  vi.mocked(cardsApi.optimize).mockResolvedValueOnce({ ...found, improved: false }).mockResolvedValueOnce({ ready: false, reviews: 120, required: 400 })
  await open()
  await press('Procurar ajuste')
  expect(await screen.findByText(/já são as melhores/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Aplicar ajuste' })).toBeNull()
  await press('Procurar ajuste')
  expect(await screen.findByText(/a partir de 400 respostas/)).toBeTruthy()
  expect(screen.queryByRole('button', { name: 'Aplicar ajuste' })).toBeNull()
})

it('ajuste com resposta perdida continua desfazível', async () => {
  tuning()
  vi.mocked(cardsApi.applyWeights).mockRejectedValueOnce(new TypeError('Failed to fetch'))
  await open()
  await press('Procurar ajuste')
  await press('Aplicar ajuste')
  await press('Aplicar')
  expect(await screen.findByText(/pode ter sido feita/)).toBeTruthy()
  await toastUndo()
  await waitFor(() => expect(cardsApi.undoStructure).toHaveBeenCalledWith('presets', 1))
  expect(vi.mocked(cardsApi.applyWeights).mock.calls[1]).toEqual([1, best])
  expect(db.presets[0].fsrs_weights).toEqual([0.2])
})

it('simula a carga por retenção e só muda o controle: gravar continua no Salvar', async () => {
  const row = (retention: number, avg_reviews_per_day: number) => ({ retention, avg_reviews_per_day, avg_minutes_per_day: avg_reviews_per_day / 4 })
  vi.spyOn(cardsApi, 'simulate').mockResolvedValue({ days: 90, cards: 9, new_cards: 0, recommended_retention: 0.8, results: [row(0.8, 12), row(0.9, 20)] })
  await open()
  await press('Simular 90 dias')
  expect(await screen.findByText(/12 cards e 3 min por dia/)).toBeTruthy()
  expect(cardsApi.simulate).toHaveBeenCalledWith(1, [0.8, 0.85, 0.9, 0.95])
  expect((await button('Lembrar 90%: em uso')).disabled).toBe(true)
  await press('Usar 80%')
  expect((await field('Quanto você quer lembrar')).value).toBe('80')
  expect(cardsApi.editPreset).not.toHaveBeenCalled()
  await press('Salvar')
  await closed()
  expect(cardsApi.editPreset).toHaveBeenCalledExactlyOnceWith(1, { desired_retention: 0.8 })
})

it('simulação recusada mostra o motivo', async () => {
  vi.spyOn(cardsApi, 'simulate').mockRejectedValue(new ApiError('Já há um cálculo em andamento. Tente de novo em instantes.', 409))
  await open()
  await press('Simular 90 dias')
  expect((await screen.findByRole('alert')).textContent).toMatch(/Já há um cálculo/)
})
