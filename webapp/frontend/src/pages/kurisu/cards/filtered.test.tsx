// @vitest-environment jsdom
// Baralho filtrado e estudo personalizado (spec 089, T044): criar, reconstruir, esvaziar, apagar e desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { ConfirmHost, ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { api, ApiError } from '../../../lib/api'
import { cardsApi, type Deck, type Item, type Queue } from './api/cardsApi'
import DecksScreen from './DecksScreen'
import ReviewScreen from './ReviewScreen'
import { __resetUndo, undo } from './undo'

const root = '/api/kurisu/cards'
const deck = (id: number, name: string, more: Partial<Deck> = {}): Deck => ({ id, name, card_count: 10, new_count: 1, learning_count: 0, review_due_count: 2, ...more })
const lent = (more: Partial<Deck> = {}) => deck(9, 'Foco', { is_filtered: true, card_count: 4, filter_query: 'tag:verbo', filter_limit: 50, filter_reschedule: true, ...more })
let decks: Deck[]
let post: ReturnType<typeof vi.fn>
let del: ReturnType<typeof vi.fn>
const sent = (path: string) => post.mock.calls.filter(c => c[0] === root + path).map(c => c[1])

beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  decks = [deck(1, 'Japonês'), deck(2, 'Inglês')]
  vi.spyOn(cardsApi, 'decks').mockImplementation(async () => ({ decks: structuredClone(decks) }))
  vi.spyOn(cardsApi, 'recovery').mockResolvedValue({ options: [], has_backlog: false })
  vi.spyOn(cardsApi, 'proposals').mockResolvedValue({ proposals: [] })
  post = vi.spyOn(api, 'post').mockImplementation(async (path: string, body: unknown) => {
    if (path === root + '/decks/filtered') {
      const { name } = body as { name: string }
      if (!decks.some(d => d.name === name)) decks.push(lent({ name }))
      return { status: 'ok', duplicate: false, cards: 4, revision_id: 70 }
    }
    if (path.endsWith('/rebuild')) return { duplicate: false, cards: 6, returned: 1, revision_id: 71 }
    if (path.endsWith('/empty')) return { duplicate: false, returned: 4, revision_id: 72 }
    return {}
  }) as never
  del = vi.spyOn(api, 'del').mockResolvedValue({ duplicate: false, decks: 1, cards: 0, returned: 4, revision_id: 73 }) as never
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

const open = () => render(<MemoryRouter><ToastHost /><ConfirmHost /><DecksScreen /></MemoryRouter>)
const dialog = async () => within(await screen.findByRole('dialog'))
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
const create = async () => { open(); fireEvent.click(await screen.findByRole('button', { name: 'Estudo personalizado' })); return dialog() }
const manage = async (more?: Partial<Deck>) => { decks.push(lent(more)); open(); fireEvent.click(await screen.findByRole('button', { name: 'Opções de Foco' })); return dialog() }
const click = (d: Awaited<ReturnType<typeof dialog>>, name: string) => fireEvent.click(d.getByRole('button', { name }))
const fill = (d: Awaited<ReturnType<typeof dialog>>, label: string | RegExp, value: string) => fireEvent.change(d.getByLabelText(label), { target: { value } })

it('cria em dois passos com o atalho dos esquecidos, e desfaz', async () => {
  const d = await create()
  click(d, 'Criar baralho')
  await screen.findByText(/“Esquecidos recentes” está pronto, com 4 cards/)
  await closed()
  expect(sent('/decks/filtered')).toEqual([{ name: 'Esquecidos recentes', shortcut: 'forgotten', days: 7, limit: 100, reschedule: true, client_op_id: expect.any(String) }])
  await act(() => undo())
  expect(sent('/decks/undo')).toEqual([{ revision_id: 70 }])
})

it.each([
  ['etiqueta', 'Por etiqueta', { name: 'Etiqueta jlpt / n5', shortcut: 'tag', tag: 'jlpt::n5' }],
  ['novos', 'Novos extras', { name: 'Novos extras', shortcut: 'extra_new', deck_id: 2 }],
  ['busca', 'Por busca', { name: 'Minha busca', query: 'prop:lapses>=3' }],
])('cada atalho envia só o que é dele (%s)', async (what, chip, body) => {
  const d = await create()
  click(d, chip)
  if (what === 'etiqueta') fill(d, 'Etiqueta', 'jlpt::n5')
  if (what === 'novos') fill(d, 'Baralho', '2')
  if (what === 'busca') fill(d, 'Busca', 'prop:lapses>=3')
  fireEvent.click(d.getByRole('switch', { name: 'Atualizar as datas de revisão' }))
  click(d, 'Criar baralho')
  await closed()
  expect(sent('/decks/filtered')).toEqual([{ ...body, limit: 100, reschedule: false, client_op_id: expect.any(String) }])
})

it('campo que falta avisa e não envia; nome e limite moram em Mais opções', async () => {
  const d = await create()
  click(d, 'Por etiqueta')
  click(d, 'Criar baralho')
  await d.findByText('Escreva a etiqueta.')
  click(d, 'Por busca')
  fill(d, 'Busca', 'deck:"Jap')
  fill(d, 'Nome', 'A::B')
  fill(d, 'Máximo de cards', '0')
  click(d, 'Criar baralho')
  await d.findByText('Faltou fechar as aspas.')
  expect(d.getByText('O nome não pode ter “::”.')).toBeTruthy()
  expect(d.getByText('Use um número de 1 a 9999.')).toBeTruthy()
  expect(d.getByLabelText('Nome').closest('details')!.open).toBe(true)
  expect(post).not.toHaveBeenCalled()
})

it('o nome sugerido não repete um baralho; a recusa do servidor aparece na janela', async () => {
  decks.push(lent({ name: 'Esquecidos recentes' }))
  const d = await create()
  expect(d.getByLabelText<HTMLInputElement>('Nome').value).toBe('Esquecidos recentes 2')
  post.mockRejectedValueOnce(new ApiError('Já existe um baralho com esse nome.', 400))
  click(d, 'Criar baralho')
  await d.findByText('Já existe um baralho com esse nome.')
  expect(d.getByLabelText('Nome').closest('details')!.open).toBe(true)
})

it('criação sem resposta: tentar de novo repete o mesmo pedido, mesmo com a lista já atualizada', async () => {
  const d = await create()
  const real = post.getMockImplementation() as (...args: unknown[]) => Promise<unknown>
  post.mockImplementationOnce(async (...args: unknown[]) => { await real(...args); throw new TypeError('rede') })
  click(d, 'Criar baralho')
  await d.findByText(/A resposta não chegou/)
  await waitFor(() => expect(cardsApi.decks).toHaveBeenCalledTimes(2))
  await screen.findByRole('button', { name: 'Opções de Esquecidos recentes', hidden: true })
  click(d, 'Criar baralho')
  await closed()
  const [first, second] = sent('/decks/filtered')
  expect(second).toEqual(first)
  await act(() => undo())
  expect(sent('/decks/undo')).toEqual([{ revision_id: 70 }])
  expect(screen.queryByRole('button', { name: /Desfazer/ })).toBeNull()
})

it('nenhum card entrou: diz isso sem tratar como erro', async () => {
  const d = await create()
  post.mockResolvedValueOnce({ duplicate: false, cards: 0, revision_id: 70 })
  click(d, 'Criar baralho')
  await screen.findByText(/nenhum card combina agora/)
})

it('a lista mostra o filtrado com os cards emprestados e o modo treino', async () => {
  decks.push(lent({ filter_reschedule: false }))
  open()
  await screen.findByText('Filtrado · 4 cards · só treino')
})

it('reconstrói enviando só o que mudou, e desfaz', async () => {
  const d = await manage()
  expect(d.getByLabelText<HTMLInputElement>('Busca').value).toBe('tag:verbo')
  fill(d, 'Máximo de cards', '80')
  click(d, 'Reconstruir')
  await screen.findByText('“Foco” foi reconstruído, com 6 cards.')
  expect(sent('/decks/9/rebuild')).toEqual([{ limit: 80 }])
  await act(() => undo())
  expect(sent('/decks/undo')).toEqual([{ revision_id: 71 }])
})

it('reconstruir sem efeito não cria um Desfazer a mais', async () => {
  const d = await manage()
  post.mockResolvedValueOnce({ duplicate: true, cards: 4, returned: 0, revision_id: 71 })
  click(d, 'Reconstruir')
  await screen.findByText('Já estava em dia. Nada mudou.')
  expect(screen.queryByRole('button', { name: /Desfazer/ })).toBeNull()
})

it('esvazia, e desfaz', async () => {
  const d = await manage()
  click(d, 'Esvaziar')
  await screen.findByText('“Foco” foi esvaziado. 4 cards voltaram ao baralho de origem.')
  expect(sent('/decks/9/empty')).toHaveLength(1)
  await act(() => undo())
  expect(sent('/decks/undo')).toEqual([{ revision_id: 72 }])
})

it('esvaziar o que já está vazio não cria Desfazer', async () => {
  const d = await manage({ card_count: 0 })
  post.mockResolvedValueOnce({ duplicate: false, returned: 0, revision_id: null })
  click(d, 'Esvaziar')
  await screen.findByText('Já estava vazio. Nada mudou.')
  expect(screen.queryByRole('button', { name: /Desfazer/ })).toBeNull()
})

it('apaga devolvendo os cards, e desfaz', async () => {
  const d = await manage()
  click(d, 'Apagar baralho')
  await screen.findByText('“Foco” foi apagado. 4 cards voltaram ao baralho de origem.')
  expect(del).toHaveBeenCalledWith(root + '/decks/9')
  await act(() => undo())
  expect(sent('/decks/undo')).toEqual([{ revision_id: 73 }])
})

it.each([['Reconstruir', '/decks/9/rebuild', 71], ['Esvaziar', '/decks/9/empty', 72]])('%s sem resposta e Cancelar: o Desfazer repete o pedido e desfaz', async (name, path, revision) => {
  const d = await manage()
  post.mockRejectedValueOnce(new TypeError('rede'))
  click(d, name)
  await d.findByText(/A resposta não chegou/)
  click(d, 'Cancelar')
  await closed()
  await act(() => undo())
  expect(sent(path)).toHaveLength(2)
  expect(sent('/decks/undo')).toEqual([{ revision_id: revision }])
})

it('com mudanças por salvar, Esvaziar e Apagar esperam', async () => {
  const d = await manage()
  fill(d, 'Busca', 'is:new')
  for (const name of ['Esvaziar', 'Apagar baralho']) expect(d.getByRole<HTMLButtonElement>('button', { name }).disabled).toBe(true)
})

const buttons = { '1': { label: '1 min', interval_days: 0 }, '3': { label: '4 dias', interval_days: 4 } }
const item: Item = {
  card_id: 7, note_id: 11, deck_id: 9, deck_name: 'Foco', kind: 'review', template_ord: 0, notetype_id: 1, autoplay_audio: false, tags: [], fields: { A: 'a', B: 'b' }, kurisu_notes: null,
  notetype: { id: 1, kind: 'standard', name: 'Básico', css: '', lang: null, qfmt: '{{A}}', afmt: '{{B}}' },
  card: { stability: 2, difficulty: 3, reps: 1, lapses: 0, flag: 0, last_review_at: null, due_at: null, interval_days: 1, queue: 'review' }, buttons, buttons_2: buttons, buttons_4: buttons,
}
it.each([[false, 0], [true, 1], [undefined, 1]])('intervalos nos botões com reschedule=%s', async (reschedule, shown) => {
  const queue: Queue = { items: [{ ...item, reschedule }], counts: {}, total_available: 1, show_intervals: true, mode: 'normal', sound_fx_enabled: false, two_button_mode: false, low_energy_batch_size: 5 }
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  render(<MemoryRouter><ReviewScreen mode="normal" deckId={9} /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  fireEvent.click(screen.getByRole('button', { name: 'Mostrar resposta' }))
  await screen.findByRole('button', { name: /^Bom/ })
  expect(screen.queryAllByText('4 dias')).toHaveLength(shown)
  expect(screen.queryAllByText(/Só treino/)).toHaveLength(1 - shown)
})
