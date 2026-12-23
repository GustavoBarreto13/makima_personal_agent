// @vitest-environment jsdom
// Navegador de cards (spec 089, T043): buscar, selecionar, agir em massa e desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { ApiError } from '../../../lib/api'
import { cardsApi, type BulkBody, type CardRow, type NoteRow } from './api/cardsApi'
import BrowserScreen from './BrowserScreen'
import { __resetUndo, undo } from './undo'

type Card = CardRow & { gone?: boolean }
const card = (id: number, more: Partial<Card> = {}): Card => ({ card_id: id, note_id: 100 + id, template_ord: 0, deck_id: 1, deck_name: 'Japonês', queue: 'review',
  due_at: '2026-12-25T12:00:00Z', flag: 0, lapses: 0, sort_field: 'palavra ' + id, tags: [], notetype_name: 'Básico',
  reps: 3, front: 'palavra ' + id, back: 'verso', card_type: 'Card 1', kind: 'review' as const, due_order: 1, interval_days: 4, stability: 5, difficulty: 6, retrievability: 0.9, created_at: '2026-12-01T12:00:00Z', updated_at: '2026-12-02T12:00:00Z', ...more })
let db: Card[]
let past: Map<number, Card[]>
let ops: Map<string, number>
let revision: number
const commit = (change: () => void) => { past.set(++revision, structuredClone(db)); change(); return revision }
const match = (q: string) => db.filter(c => !c.gone && (!q || (q === 'card:Kana' ? c.card_type === 'Kana' : q === 'is:suspended' ? c.queue === 'suspended' : q === 'deck:Japonês' ? c.deck_id === 1 : c.sort_field.includes(q))))
const notes = (list: Card[]): NoteRow[] => [...new Set(list.map(c => c.note_id))].map(id => {
  const mine = list.filter(c => c.note_id === id)
  return { note_id: id, sort_field: mine[0].sort_field, tags: mine[0].tags, notetype_name: 'Básico', card_count: mine.length, card_ids: mine.map(c => c.card_id), deck_names: ['Japonês'] }
})
const aimed = (b: BulkBody) => db.filter(c => !c.gone && ('card_ids' in b && b.card_ids ? b.card_ids.includes(c.card_id) : b.note_ids!.includes(c.note_id)))

let bulk: ReturnType<typeof vi.fn>
let list: ReturnType<typeof vi.fn>
const WIDTH = window.innerWidth
beforeAll(() => { mockLayoutApis(); mockMatchMedia(false) })
beforeEach(() => {
  db = [card(1), card(2), card(3, { note_id: 102, template_ord: 1 }), card(4, { flag: 2 })]
  past = new Map(); ops = new Map(); revision = 0
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [[1, 'Japonês'], [2, 'Inglês']].map(([id, name]) => ({ id: +id, name: String(name), card_count: 1, new_count: 0, learning_count: 0, review_due_count: 0 })) })
  list = vi.spyOn(cardsApi, 'browser').mockImplementation(async ({ q, mode, limit, offset }) => {
    if (q.startsWith('nada:')) throw new ApiError('Filtro desconhecido: nada:', 400)
    const all = mode === 'notes' ? notes(match(q)) : match(q)
    return { total: all.length, rows: structuredClone(all.slice(offset, offset + limit)) }
  }) as never
  vi.spyOn(cardsApi, 'browserIds').mockImplementation(async ({ q, mode }) => {
    const ids = mode === 'notes' ? notes(match(q)).map(n => n.note_id) : match(q).map(c => c.card_id)
    return { total: ids.length, ids }
  })
  bulk = vi.spyOn(cardsApi, 'bulk').mockImplementation(async body => {
    const direct = aimed(body)
    // Apagar vale para a nota inteira, mesmo com card_ids.
    const hit = body.action === 'delete' ? db.filter(c => !c.gone && direct.some(d => d.note_id === c.note_id)) : direct
    if (!body.approved) return { cards: hit.length, notes: new Set(hit.map(c => c.note_id)).size, ignored: 0 } as never
    const known = ops.get(body.client_op_id!)
    if (known) return { revision_id: known, avisos: [] } as never
    const revision_id = commit(() => hit.forEach(c => {
      if (body.action === 'move_deck') Object.assign(c, { deck_id: 'deck_id' in body ? body.deck_id : 9, deck_name: 'Inglês' })
      if (body.action === 'suspend') c.queue = body.suspended ? 'suspended' : 'review'
      if (body.action === 'set_flag') c.flag = body.flag
      if (body.action === 'delete') db.filter(x => x.note_id === c.note_id).forEach(x => { x.gone = true })
      if (body.action === 'tags') db.filter(x => x.note_id === c.note_id).forEach(x => { x.tags = [...new Set([...x.tags, ...body.add ?? []])].filter(t => !body.remove?.includes(t)) })
    }))
    ops.set(body.client_op_id!, revision_id)
    return { revision_id, avisos: [] } as never
  }) as never
  vi.spyOn(cardsApi, 'undoBulk').mockImplementation(async id => { db = structuredClone(past.get(id)!); return {} })
  vi.spyOn(cardsApi, 'facets').mockImplementation(async () => ({ total: db.length, today: [], flags: [], decks: [], untagged: null,
    states: [{ key: 'new', query: 'is:new', count: 1 }], tags: [{ name: 'JLPT::N5', query: 'tag:JLPT::N5', count: 2 }],
    notetypes: [{ name: 'Básico', query: 'note:Básico', count: 4, cards: [{ name: 'Card 1', query: 'card:1', count: 3 }, { name: 'Kana', query: 'card:Kana', count: 1 }] }] }))
})
afterEach(() => { cleanup(); window.innerWidth = WIDTH; vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

function Where() { const l = useLocation(); return <output data-testid="url">{decodeURIComponent(l.pathname + l.search)}</output> }
const url = () => screen.getByTestId('url').textContent
const open = (path = '/kurisu/cards/navegar') => render(<MemoryRouter initialEntries={[path]}><ToastHost /><Where /><BrowserScreen /></MemoryRouter>)
const pickAllButton = () => (screen.queryByRole('checkbox', { name: 'Selecionar todos' }) ?? screen.getByRole('button', { name: 'Selecionar todos' })) as HTMLButtonElement
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
const tick = async (name: string | RegExp) => fireEvent.click(await screen.findByRole('checkbox', { name }))
const box = () => screen.getByRole<HTMLInputElement>('combobox', { name: 'Buscar cards' })
const type = (value: string) => { box().focus(); fireEvent.change(box(), { target: { value } }); box().setSelectionRange(value.length, value.length); fireEvent.select(box()) }
const dialog = async () => within(await screen.findByRole('dialog'))
const go = async (name: string | RegExp) => { const b = (await dialog()).getByRole<HTMLButtonElement>('button', { name }); await waitFor(() => expect(b.disabled).toBe(false)); fireEvent.click(b) }
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
/** Desativa a seleção assim que a barra libera. */
const off = async () => { const b = () => screen.getByRole<HTMLButtonElement>('button', { name: 'Desativar' }); await waitFor(() => expect(b().disabled).toBe(false)); fireEvent.click(b()) }
const bar = () => screen.queryByRole('group', { name: 'Ações da seleção' })

it('lista, busca com Enter e guarda a busca no endereço', async () => {
  open()
  await screen.findByText('4 cards')
  type('palavra 2')
  fireEvent.keyDown(box(), { key: 'Enter' })
  await screen.findByText('1 card')
  expect(url()).toMatch(/q=palavra[ +]2/)
})

it('busca pela metade não vai ao servidor; recusa do servidor explica e mantém a lista', async () => {
  open()
  await screen.findByText('4 cards')
  const calls = list.mock.calls.length
  type('deck:"Jap')
  fireEvent.keyDown(box(), { key: 'Enter' })
  await screen.findByText(/fechar as aspas/)
  expect(list.mock.calls.length).toBe(calls)
  type('nada:x')
  fireEvent.keyDown(box(), { key: 'Enter' })
  await screen.findByText(/Filtro desconhecido/)
  expect(screen.getByText('palavra 1')).toBeTruthy()
})

it('sugere baralho pelo teclado', async () => {
  open()
  await screen.findByText('4 cards')
  type('deck:jap')
  expect(within(await screen.findByRole('listbox')).getAllByRole('option').map(o => o.textContent)).toEqual(['Japonês'])
  fireEvent.keyDown(box(), { key: 'ArrowDown' }); fireEvent.keyDown(box(), { key: 'Enter' })
  expect(box().value).toBe('deck:Japonês ')
  expect(screen.queryByRole('listbox')).toBeNull()
})

it('a árvore de filtros mostra os tipos de card e soma ao endereço', async () => {
  window.innerWidth = 1440
  db[3].card_type = 'Kana'
  open()
  fireEvent.click(await screen.findByRole('button', { name: /^Kana/ }))
  await screen.findByText('1 card')
  expect(url()).toContain('tipo=card:Kana')
  fireEvent.click(screen.getByRole('button', { name: 'Etiquetas' }))
  fireEvent.click(screen.getByRole('button', { name: 'Abrir JLPT' }))
  expect(screen.getByRole('button', { name: /^N5/ }).textContent).toBe('N52')
  press('Tirar o filtro Kana')
  await screen.findByText('4 cards')
})

it('mostra o conteúdo, ordena pelo cabeçalho e lembra as colunas', async () => {
  db[0] = card(1, { front: 'あ', back: 'a', card_type: 'Hiragana', kind: 'new', due_order: 72 })
  open()
  const line = (await screen.findByRole('button', { name: 'Abrir あ' })).closest('[role=row]')!
  expect(line.textContent).toContain('あaHiraganaNovo #72')
  press('Tipo de card')
  await waitFor(() => expect(list.mock.lastCall![0]).toMatchObject({ sort: 'card_type', order: 'asc' }))
  press('Tipo de card')
  await waitFor(() => expect(list.mock.lastCall![0]).toMatchObject({ sort: 'card_type', order: 'desc' }))
  expect(screen.queryByRole('button', { name: 'Frente' })).toBeNull() // frente não ordena
  press('Colunas')
  fireEvent.click((await dialog()).getByRole('button', { name: 'Chance de lembrar' }))
  cleanup(); open()
  await screen.findByRole('columnheader', { name: 'Chance de lembrar' })
  // Em Notas o servidor não ordena por tipo de card: volta à ordem padrão.
  press('Notas')
  await waitFor(() => expect(list.mock.lastCall![0]).toMatchObject({ mode: 'notes', sort: 'sort_field' }))
})

it('cria um subbaralho e move; um Desfazer devolve tudo e diz quando o baralho ficou', async () => {
  open()
  await tick(/palavra 1/)
  press('Mover')
  const d = await dialog()
  fireEvent.change(d.getByLabelText('Baralho'), { target: { value: '-1' } })
  await go('Mover')
  await d.findByText('Dê um nome ao subbaralho.')
  fireEvent.change(d.getByLabelText('Nome do subbaralho'), { target: { value: 'Katakana' } })
  await go('Mover')
  await screen.findByText('1 card foi para Japonês / Katakana.')
  expect(bulk.mock.calls.at(-1)![0]).toMatchObject({ action: 'move_deck', new_deck_name: 'Katakana', parent_id: 1, card_ids: [1] })
  vi.mocked(cardsApi.undoBulk).mockResolvedValueOnce({ deck_removed: false })
  await act(() => undo())
  await screen.findByText(/o subbaralho ficou/)
})

it('no painel, salvar duas vezes seguidas não dá conflito e o card continua aberto; as setas trocam de card', async () => {
  window.innerWidth = 1440
  let version = 1
  const note = (id: number, text: string) => ({ id, notetype_id: 1, fields: { Frente: text, Verso: 'v', Extra: 'x', Dica: 'd' }, tags: [], kurisu_notes: null, version: String(version), cards: [{ id: id - 100, deck_id: 1, template_ord: 0 }] })
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [{ id: 1, name: 'Básico', kind: 'standard', lang: null, css: '', sort_field_idx: 0, fields: ['Frente', 'Verso', 'Extra', 'Dica'].map(name => ({ name })), templates: [{ ord: 0, name: 'Card 1', qfmt: '{{Frente}}', afmt: '{{Verso}}' }] }] })
  vi.spyOn(cardsApi, 'note').mockImplementation(async id => ({ note: note(id, 'texto ' + id) }))
  vi.spyOn(cardsApi, 'duplicates').mockResolvedValue({ duplicates: [] })
  const update = vi.spyOn(cardsApi, 'updateNote').mockImplementation(async (id, body) => {
    if (body.base_version !== String(version)) throw new ApiError('mudou', 409)
    version++
    return { duplicate: false, note: note(id, body.fields!.Frente), revision_id: version }
  })
  open()
  fireEvent.click(await screen.findByRole('button', { name: 'Abrir palavra 1' }))
  const front = await screen.findByLabelText<HTMLTextAreaElement>('Frente')
  expect(screen.getByLabelText('Dica').closest('details')).toBeNull() // todos os campos abertos
  for (const [i, text] of ['um', 'dois'].entries()) {
    fireEvent.change(front, { target: { value: text } })
    press('Salvar')
    await waitFor(() => expect(update).toHaveBeenCalledTimes(i + 1))
    await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Salvar' }).disabled).toBe(true))
  }
  expect(version).toBe(3)
  expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Card aberto' })) // salvar não solta o foco
  expect(screen.queryByRole('alert')).toBeNull()
  expect(screen.getByLabelText<HTMLTextAreaElement>('Frente').value).toBe('dois')
  fireEvent.keyDown(document.body, { key: 'ArrowDown' })
  await waitFor(() => expect(url()).toContain('editar=102&card=2'))
  screen.getByRole('button', { name: 'Próximo card' }).focus()
  press('Próximo card')
  await waitFor(() => expect(url()).toContain('editar=102&card=3'))
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Próximo card' }))
  fireEvent.keyDown(document.body, { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('region', { name: 'Card aberto' })).toBeNull())
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Abrir palavra 3' })) // fechar volta para a linha
})

it('depois de uma ação em lote o foco vai para a lista, e não se perde', async () => {
  open()
  await tick(/palavra 1/)
  screen.getByRole('button', { name: 'Desativar' }).focus()
  await off()
  await waitFor(() => expect(document.activeElement).toBe(screen.getByRole('region', { name: 'Lista de cards' })))
})

it('sem largura para os três, o card aberto manda os filtros para a gaveta', async () => {
  window.innerWidth = 1280
  open()
  await screen.findByRole('button', { name: 'Tipos de card' })
  fireEvent.click(screen.getByRole('button', { name: 'Abrir palavra 1' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Tipos de card' })).toBeNull())
  press('Filtros')
  expect((await dialog()).getByRole('button', { name: 'Tipos de card' })).toBeTruthy()
})

it('move os selecionados e desfaz', async () => {
  open()
  await tick(/palavra 1/); await tick(/palavra 4/)
  expect(within(bar()!).getByText('2 selecionados')).toBeTruthy()
  press('Mover')
  fireEvent.change((await dialog()).getByLabelText('Baralho'), { target: { value: '2' } })
  await go('Mover')
  await screen.findByText('2 cards foram para Inglês.')
  await closed()
  expect(bulk.mock.calls.at(-1)![0]).toMatchObject({ action: 'move_deck', deck_id: 2, card_ids: [1, 4], approved: true })
  expect(db.map(c => c.deck_id)).toEqual([2, 1, 1, 2])
  expect(bar()).toBeTruthy()
  await act(() => undo())
  expect(db.map(c => c.deck_id)).toEqual([1, 1, 1, 1])
})

it('o que saiu da busca sai também da seleção', async () => {
  open('/kurisu/cards/navegar?q=deck:Japon%C3%AAs')
  await tick(/palavra 1/)
  press('Mover')
  fireEvent.change((await dialog()).getByLabelText('Baralho'), { target: { value: '2' } })
  await go('Mover')
  await waitFor(() => expect(bar()).toBeNull())
  await screen.findByText('3 cards')
})

it('etiqueta a nota inteira, dizendo isso antes', async () => {
  open()
  await tick(/palavra 2/)
  press('Etiquetas')
  const d = await dialog()
  await d.findByText(/nota inteira/)
  const input = d.getByLabelText('Acrescentar')
  fireEvent.change(input, { target: { value: 'verbo' } }); fireEvent.keyDown(input, { key: 'Enter' })
  await go('Salvar etiquetas')
  await screen.findByText('Etiquetas atualizadas em 1 nota.')
  expect(db[2].tags).toEqual(['verbo'])
  await act(() => undo())
  expect(db[1].tags).toEqual([])
})

it('rede caiu ao desativar: tentar de novo repete o mesmo pedido e o Desfazer vale', async () => {
  open()
  await tick(/palavra 1/)
  const real = bulk.getMockImplementation() as (body: BulkBody) => Promise<unknown>
  bulk.mockImplementationOnce(async (body: BulkBody) => { await real(body); throw new TypeError('rede') })
  await off()
  await screen.findByText(/A resposta não chegou/)
  await off()
  await screen.findByText('1 card desativado.')
  expect(approved()[1]).toEqual(approved()[0])
  await act(() => undo())
  expect(db[0].queue).toBe('review')
})

it('sinaliza e o Desfazer devolve a bandeira de cada um', async () => {
  open()
  await tick(/palavra 1/); await tick(/palavra 4/)
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Bandeira' }))
  fireEvent.click((await dialog()).getByRole('button', { name: 'Bandeira 5' }))
  await go('Aplicar')
  await screen.findByText('Bandeira 5 em 2 cards.')
  expect(db.map(c => c.flag)).toEqual([5, 0, 0, 5])
  await act(() => undo())
  expect(db.map(c => c.flag)).toEqual([0, 0, 0, 2])
})

const startDelete = () => { press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Apagar' })) }
const approved = () => bulk.mock.calls.map(c => c[0] as BulkBody).filter(b => b.approved)

it('apagar conta a nota inteira antes, vai em um pedido só e volta com um Desfazer', async () => {
  open()
  await tick(/palavra 2/)
  startDelete()
  await (await dialog()).findByText(/^1 nota, com 2 cards\./)
  expect(approved()).toHaveLength(0)
  await go('Apagar')
  await screen.findByText('1 nota apagada, com 2 cards.')
  expect(approved()).toHaveLength(1)
  expect(approved()[0]).toMatchObject({ action: 'delete', card_ids: [2] })
  expect(db.map(c => !!c.gone)).toEqual([false, true, true, false])
  await act(() => undo())
  expect(cardsApi.undoBulk).toHaveBeenCalledTimes(1)
  expect(db.every(c => !c.gone)).toBe(true)
  await screen.findByText('4 cards')
})

it('sem a contagem, Apagar espera; contar de novo libera', async () => {
  open()
  await tick(/palavra 1/)
  bulk.mockRejectedValueOnce(new TypeError('rede'))
  startDelete()
  const d = await dialog()
  const retry = await d.findByRole('button', { name: 'Contar de novo' })
  expect(d.getByRole<HTMLButtonElement>('button', { name: 'Apagar' }).disabled).toBe(true)
  fireEvent.click(retry)
  await d.findByText(/^1 nota, com 1 card\./)
  expect(d.getByRole<HTMLButtonElement>('button', { name: 'Apagar' }).disabled).toBe(false)
})

it('Desfazer recusado explica, e a ação anterior continua desfazível', async () => {
  open()
  for (const name of [/palavra 1/, /palavra 4/]) {
    await tick(name)
    await off()
    await waitFor(() => expect(bar()).toBeNull())
  }
  vi.mocked(cardsApi.undoBulk).mockRejectedValueOnce(new ApiError('Algo dessa seleção mudou depois da ação; não é seguro desfazer.', 409))
  await act(() => undo())
  await screen.findByText(/mudou depois da ação/)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Desfazer desativação' }).disabled).toBe(false)
})

it('em Notas, a ação vai pelos cards das notas e a bandeira fica para o modo Cards', async () => {
  open()
  await screen.findByText('4 cards')
  press('Notas')
  await screen.findByText('3 notas')
  await tick(/palavra 2/)
  press('Mais ações')
  expect(screen.queryByRole('menuitem', { name: 'Bandeira' })).toBeNull()
  await off()
  await screen.findByText('2 cards desativados.')
  expect(bulk.mock.calls.at(-1)![0]).toMatchObject({ card_ids: [2, 3] })
})

it('com milhares de cards, só desenha os que cabem e busca por página', async () => {
  db = Array.from({ length: 20000 }, (_, i) => card(i + 1))
  open()
  await screen.findByText('20.000 cards')
  expect(screen.getAllByRole('checkbox').length).toBeLessThan(80)
  expect(list).toHaveBeenCalledTimes(1)
  fireEvent.click(pickAllButton())
  await waitFor(() => expect(within(bar()!).getByText('20.000 selecionados')).toBeTruthy())
})

it('mais de 200: apaga tudo de uma vez, também depois de desmarcar alguns', async () => {
  db = Array.from({ length: 300 }, (_, i) => card(i + 1))
  open()
  await screen.findByText('300 cards')
  fireEvent.click(pickAllButton())
  await waitFor(() => expect(within(bar()!).getByText('300 selecionados')).toBeTruthy())
  await tick('Selecionar palavra 1')
  startDelete()
  await (await dialog()).findByText(/^299 notas, com 299 cards\./)
  await go('Apagar')
  await screen.findByText('299 notas apagadas, com 299 cards.')
  expect(approved()).toHaveLength(1)
  expect(db.filter(c => !c.gone).map(c => c.card_id)).toEqual([1])
  await act(() => undo())
  expect(db.every(c => !c.gone)).toBe(true)
})

it('mais de 200: bandeira em um pedido só, e o Desfazer devolve a de cada um', async () => {
  db = Array.from({ length: 300 }, (_, i) => card(i + 1, { flag: i % 3 }))
  open()
  await screen.findByText('300 cards')
  fireEvent.click(pickAllButton())
  await waitFor(() => expect(within(bar()!).getByText('300 selecionados')).toBeTruthy())
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Bandeira' }))
  fireEvent.click((await dialog()).getByRole('button', { name: 'Sem bandeira' }))
  await go('Aplicar')
  await screen.findByText('Sem bandeira em 300 cards.')
  expect(approved()).toHaveLength(1)
  expect(approved()[0]).toMatchObject({ action: 'set_flag', flag: 0 })
  await act(() => undo())
  expect(db.map(c => c.flag)).toEqual(Array.from({ length: 300 }, (_, i) => i % 3))
})

it('Shift seleciona o intervalo; abrir o card mantém a seleção', async () => {
  open()
  await tick(/palavra 1/)
  fireEvent.click(screen.getByRole('checkbox', { name: /palavra 3/ }), { shiftKey: true })
  expect(within(bar()!).getByText('3 selecionados')).toBeTruthy()
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [] })
  vi.spyOn(cardsApi, 'note').mockRejectedValue(new ApiError('x', 404))
  press('Abrir palavra 1')
  expect(url()).toContain('editar=101')
  fireEvent.click((await screen.findAllByRole('button', { name: 'Voltar' }))[0])
  await waitFor(() => expect(within(bar()!).getByText('3 selecionados')).toBeTruthy())
})

it('erro ao abrir oferece tentar de novo', async () => {
  list.mockRejectedValueOnce(new TypeError('rede'))
  open()
  await screen.findByText('Não foi possível abrir os cards')
  press(/Tentar/)
  await screen.findByText('4 cards')
})

/** Segura a próxima resposta até `release`; ela sai com o que valia no momento do pedido. */
function hold(target: ReturnType<typeof vi.fn>) {
  const real = target.getMockImplementation() as (...args: unknown[]) => Promise<unknown>
  let release!: () => void
  const gate = new Promise<void>(r => { release = r })
  target.mockImplementationOnce(async (...args) => { const answer = await real(...args); await gate; return answer })
  return () => act(async () => { release(); await gate })
}
const search = (q: string) => { type(q); fireEvent.keyDown(box(), { key: 'Enter' }) }
const boxes = () => screen.getAllByRole<HTMLInputElement>('checkbox')


it.each([['cards', 'browserIds'], ['notas', 'browserIds']] as const)('Selecionar todos atrasado não marca fora da busca nova (%s)', async (what, call) => {
  db = Array.from({ length: 150 }, (_, i) => card(i + 1))
  open()
  await screen.findByText('150 cards')
  if (what === 'notas') { press('Notas'); await screen.findByText('150 notas') }
  const release = hold(vi.mocked(cardsApi[call]) as never)
  fireEvent.click(pickAllButton())
  search('palavra 14')
  await screen.findByText(/^1\d? (cards|notas)$/)
  await release()
  expect(bar()).toBeNull()
  expect(boxes().every(b => !b.checked && !b.disabled)).toBe(true)
})

it('Limpar seleção cancela um Selecionar todos em andamento', async () => {
  open()
  await tick(/palavra 1/)
  const release = hold(vi.mocked(cardsApi.browserIds) as never)
  fireEvent.click(pickAllButton())
  press('Limpar seleção')
  await release()
  expect(bar()).toBeNull()
})

it('trocar para Notas com a carga falhando: a lista anterior não é selecionável', async () => {
  open()
  await screen.findByText('4 cards')
  list.mockRejectedValueOnce(new TypeError('rede'))
  press('Notas')
  await screen.findByText(/A lista não atualizou/)
  expect(screen.getByText('4 cards')).toBeTruthy()
  expect(boxes().every(b => b.disabled)).toBe(true)
  expect(pickAllButton().disabled).toBe(true)
  press('Tentar de novo')
  await screen.findByText('3 notas')
  expect(boxes().every(b => !b.disabled)).toBe(true)
})

it('busca recusada: a lista anterior fica, sem poder marcar', async () => {
  open()
  await screen.findByText('4 cards')
  search('nada:x')
  await screen.findByText(/Filtro desconhecido/)
  expect(boxes().every(b => b.disabled)).toBe(true)
  expect(pickAllButton().disabled).toBe(true)
})

it.each([['marcando a nota', false], ['com Selecionar todos', true]])('em Notas, só muda os cards que bateram com a busca (%s)', async (_, all) => {
  open('/kurisu/cards/navegar?q=palavra 2')
  await screen.findByText('1 card')
  press('Notas')
  await screen.findByText('1 nota')
  if (all) fireEvent.click(pickAllButton())
  else await tick(/palavra 2/)
  await waitFor(() => expect(bar()).toBeTruthy())
  await off()
  await screen.findByText('1 card desativado.')
  expect(db.map(c => c.queue)).toEqual(['review', 'suspended', 'review', 'review'])
})

it('em Notas, Selecionar todos com muitas notas também leva só os cards da busca', async () => {
  db = Array.from({ length: 1200 }, (_, i) => [card(i + 1), card(5000 + i, { note_id: 101 + i, sort_field: 'outro' })]).flat()
  open('/kurisu/cards/navegar?q=palavra')
  await screen.findByText('1.200 cards')
  press('Notas')
  await screen.findByText('1.200 notas')
  fireEvent.click(pickAllButton())
  await waitFor(() => expect(within(bar()!).getByText('1.200 notas selecionadas')).toBeTruthy())
  await off()
  await screen.findByText('1.200 cards desativados.')
  expect(db.filter(c => c.queue === 'suspended').every(c => c.card_id <= 1200)).toBe(true)
})

it.each([['apagar', 'Desfazer exclusão'], ['bandeira', 'Desfazer bandeiras']])('%s sem resposta: repetir usa o mesmo pedido; Cancelar mantém o Desfazer', async (what, label) => {
  open()
  await tick(/palavra 4/)
  if (what === 'apagar') { startDelete(); await (await dialog()).findByText(/^1 nota/) }
  else { press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Bandeira' })); await (await dialog()).findByText(/1 card de/); fireEvent.click((await dialog()).getByRole('button', { name: 'Bandeira 5' })) }
  const real = bulk.getMockImplementation() as (body: BulkBody) => Promise<unknown>
  const lose = async (body: BulkBody) => { await real(body); throw new TypeError('rede') }
  bulk.mockImplementationOnce(lose).mockImplementationOnce(lose)
  const submit = what === 'apagar' ? 'Apagar' : 'Aplicar'
  await go(submit)
  await (await dialog()).findByRole('alert')
  await go(submit)
  await waitFor(() => expect(approved()).toHaveLength(2))
  await (await dialog()).findByRole('alert')
  expect(approved()[1]).toEqual(approved()[0])
  await go('Cancelar')
  await closed()
  expect(what === 'apagar' ? db[3].gone : db[3].flag === 5).toBe(true)
  press(label)
  await screen.findByText('Desfeito.')
  expect(db[3]).toMatchObject({ flag: 2 })
  expect(!!db[3].gone).toBe(false)
})
