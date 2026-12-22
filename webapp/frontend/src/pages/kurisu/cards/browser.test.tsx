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
  due_at: '2026-12-25T12:00:00Z', flag: 0, lapses: 0, sort_field: 'palavra ' + id, tags: [], notetype_name: 'Básico', ...more })
let db: Card[]
let past: Map<number, Card[]>
let ops: Map<string, number>
let revision: number
const commit = (change: () => void) => { past.set(++revision, structuredClone(db)); change(); return revision }
const match = (q: string) => db.filter(c => !c.gone && (!q || (q === 'is:suspended' ? c.queue === 'suspended' : q === 'deck:Japonês' ? c.deck_id === 1 : c.sort_field.includes(q))))
const notes = (list: Card[]): NoteRow[] => [...new Set(list.map(c => c.note_id))].map(id => {
  const mine = list.filter(c => c.note_id === id)
  return { note_id: id, sort_field: mine[0].sort_field, tags: mine[0].tags, notetype_name: 'Básico', card_count: mine.length, card_ids: mine.map(c => c.card_id), deck_names: ['Japonês'] }
})
const aimed = (b: BulkBody) => db.filter(c => !c.gone && ('card_ids' in b && b.card_ids ? b.card_ids.includes(c.card_id) : b.note_ids!.includes(c.note_id)))

let bulk: ReturnType<typeof vi.fn>
let list: ReturnType<typeof vi.fn>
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
      if (body.action === 'move_deck') Object.assign(c, { deck_id: body.deck_id, deck_name: 'Inglês' })
      if (body.action === 'suspend') c.queue = body.suspended ? 'suspended' : 'review'
      if (body.action === 'set_flag') c.flag = body.flag
      if (body.action === 'delete') db.filter(x => x.note_id === c.note_id).forEach(x => { x.gone = true })
      if (body.action === 'tags') db.filter(x => x.note_id === c.note_id).forEach(x => { x.tags = [...new Set([...x.tags, ...body.add ?? []])].filter(t => !body.remove?.includes(t)) })
    }))
    ops.set(body.client_op_id!, revision_id)
    return { revision_id, avisos: [] } as never
  }) as never
  vi.spyOn(cardsApi, 'undoBulk').mockImplementation(async id => { db = structuredClone(past.get(id)!) })
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

function Where() { const l = useLocation(); return <output data-testid="url">{decodeURIComponent(l.pathname + l.search)}</output> }
const url = () => screen.getByTestId('url').textContent
const open = (path = '/kurisu/cards/navegar') => render(<MemoryRouter initialEntries={[path]}><ToastHost /><Where /><BrowserScreen /></MemoryRouter>)
const press = (name: string | RegExp) => fireEvent.click(screen.getByRole('button', { name }))
const tick = async (name: string | RegExp) => fireEvent.click(await screen.findByRole('checkbox', { name }))
const box = () => screen.getByRole<HTMLInputElement>('combobox', { name: 'Buscar cards' })
const type = (value: string) => { box().focus(); fireEvent.change(box(), { target: { value } }); box().setSelectionRange(value.length, value.length); fireEvent.select(box()) }
const dialog = async () => within(await screen.findByRole('dialog'))
const go = async (name: string | RegExp) => { const b = (await dialog()).getByRole<HTMLButtonElement>('button', { name }); await waitFor(() => expect(b.disabled).toBe(false)); fireEvent.click(b) }
const closed = () => waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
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

it('os filtros escrevem a busca', async () => {
  open()
  await screen.findByText('4 cards')
  press('Filtros')
  fireEvent.click((await dialog()).getByRole('button', { name: 'Suspensos' }))
  await waitFor(() => expect(box().value).toBe('is:suspended'))
  await screen.findByText('Nada com essa busca')
})

it('move os selecionados e desfaz', async () => {
  open()
  await tick(/palavra 1/); await tick(/palavra 4/)
  expect(within(bar()!).getByText('2 cards')).toBeTruthy()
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

it('rede caiu ao suspender: tentar de novo repete o mesmo pedido e o Desfazer vale', async () => {
  open()
  await tick(/palavra 1/)
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Suspender' }))
  const real = bulk.getMockImplementation() as (body: BulkBody) => Promise<unknown>
  await (await dialog()).findByText(/1 card/)
  bulk.mockImplementationOnce(async (body: BulkBody) => { await real(body); throw new TypeError('rede') })
  await go('Suspender')
  await (await dialog()).findByRole('alert')
  await go('Suspender')
  await screen.findByText('1 card suspenso.')
  const sent = bulk.mock.calls.map(c => c[0]).filter(b => b.approved)
  expect(sent[1]).toEqual(sent[0])
  await act(() => undo())
  expect(db[0].queue).toBe('review')
})

it('sinaliza e o Desfazer devolve a bandeira de cada um', async () => {
  open()
  await tick(/palavra 1/); await tick(/palavra 4/)
  press('Bandeira')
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
    press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Suspender' }))
    await go('Suspender'); await closed()
    press('Limpar seleção')
  }
  vi.mocked(cardsApi.undoBulk).mockRejectedValueOnce(new ApiError('Algo dessa seleção mudou depois da ação; não é seguro desfazer.', 409))
  await act(() => undo())
  await screen.findByText(/mudou depois da ação/)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Desfazer suspensão' }).disabled).toBe(false)
})

it('em Notas, a ação vai pelos cards das notas e a bandeira fica para o modo Cards', async () => {
  open()
  await screen.findByText('4 cards')
  press('Notas')
  await screen.findByText('3 notas')
  await tick(/palavra 2/)
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Bandeira' }).disabled).toBe(true)
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Suspender' }))
  await (await dialog()).findByText(/2 cards/)
  await go('Suspender')
  await screen.findByText('2 cards suspensos.')
  expect(bulk.mock.calls.at(-1)![0]).toMatchObject({ card_ids: [2, 3] })
})

it('com milhares de cards, só desenha os que cabem e busca por página', async () => {
  db = Array.from({ length: 20000 }, (_, i) => card(i + 1))
  open()
  await screen.findByText('20.000 cards')
  expect(screen.getAllByRole('checkbox').length).toBeLessThan(80)
  expect(list).toHaveBeenCalledTimes(1)
  press('Selecionar todos')
  await waitFor(() => expect(within(bar()!).getByText('20.000 cards')).toBeTruthy())
})

it('mais de 200: apaga tudo de uma vez, também depois de desmarcar alguns', async () => {
  db = Array.from({ length: 300 }, (_, i) => card(i + 1))
  open()
  await screen.findByText('300 cards')
  press('Selecionar todos')
  await waitFor(() => expect(within(bar()!).getByText('300 cards')).toBeTruthy())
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
  press('Selecionar todos')
  await waitFor(() => expect(within(bar()!).getByText('300 cards')).toBeTruthy())
  press('Bandeira')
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
  expect(within(bar()!).getByText('3 cards')).toBeTruthy()
  vi.spyOn(cardsApi, 'notetypes').mockResolvedValue({ notetypes: [] })
  vi.spyOn(cardsApi, 'note').mockRejectedValue(new ApiError('x', 404))
  press(/^palavra 1/)
  expect(url()).toContain('editar=101')
  fireEvent.click((await screen.findAllByRole('button', { name: 'Voltar' }))[0])
  await waitFor(() => expect(within(bar()!).getByText('3 cards')).toBeTruthy())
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
const pickAllButton = () => screen.getByRole<HTMLButtonElement>('button', { name: 'Selecionar todos' })

it.each([['cards', 'browserIds'], ['notas', 'browser']] as const)('Selecionar todos atrasado não marca fora da busca nova (%s)', async (what, call) => {
  db = Array.from({ length: 150 }, (_, i) => card(i + 1))
  open()
  await screen.findByText('150 cards')
  if (what === 'notas') { press('Notas'); await screen.findByText('150 notas') }
  const release = hold(vi.mocked(cardsApi[call]) as never)
  press('Selecionar todos')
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
  press('Selecionar todos')
  press('Limpar seleção')
  await release()
  expect(bar()).toBeNull()
})

it('trocar para Notas com a carga falhando: a lista anterior não é selecionável', async () => {
  open()
  await screen.findByText('4 cards')
  list.mockRejectedValueOnce(new TypeError('rede'))
  press('Notas')
  await screen.findByText(/A nova busca não carregou/)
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
  if (all) press('Selecionar todos')
  else await tick(/palavra 2/)
  await waitFor(() => expect(bar()).toBeTruthy())
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Suspender' }))
  await (await dialog()).findByText(/Só entram os cards que estão na busca/)
  await go('Suspender')
  await screen.findByText('1 card suspenso.')
  expect(db.map(c => c.queue)).toEqual(['review', 'suspended', 'review', 'review'])
})

it('em Notas, Selecionar todos com muitas notas também leva só os cards da busca', async () => {
  db = Array.from({ length: 1200 }, (_, i) => [card(i + 1), card(5000 + i, { note_id: 101 + i, sort_field: 'outro' })]).flat()
  open('/kurisu/cards/navegar?q=palavra')
  await screen.findByText('1.200 cards')
  press('Notas')
  await screen.findByText('1.200 notas')
  press('Selecionar todos')
  await waitFor(() => expect(within(bar()!).getByText('1.200 notas')).toBeTruthy())
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Suspender' }))
  await go('Suspender')
  await screen.findByText('1.200 cards suspensos.')
  expect(db.filter(c => c.queue === 'suspended').every(c => c.card_id <= 1200)).toBe(true)
})

it.each([['gravou', true], ['nem chegou', false]])('suspender sem resposta (%s) e Cancelar: o Desfazer continua valendo', async (_, saved) => {
  open()
  await tick(/palavra 1/)
  press('Mais ações'); fireEvent.click(screen.getByRole('menuitem', { name: 'Suspender' }))
  const real = bulk.getMockImplementation() as (body: BulkBody) => Promise<unknown>
  await (await dialog()).findByText(/1 card/)
  bulk.mockImplementationOnce(async (body: BulkBody) => { if (saved) await real(body); throw new TypeError('rede') })
  await go('Suspender')
  await (await dialog()).findByRole('alert')
  await go('Cancelar')
  await closed()
  expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Desfazer suspensão' }).disabled).toBe(false)
  await act(() => undo())
  expect(db[0].queue).toBe('review')
  await screen.findByText('Desfeito.')
})

it.each([['apagar', 'Desfazer exclusão'], ['bandeira', 'Desfazer bandeiras']])('%s sem resposta: repetir usa o mesmo pedido; Cancelar mantém o Desfazer', async (what, label) => {
  open()
  await tick(/palavra 4/)
  if (what === 'apagar') { startDelete(); await (await dialog()).findByText(/^1 nota/) }
  else { press('Bandeira'); await (await dialog()).findByText(/1 card de/); fireEvent.click((await dialog()).getByRole('button', { name: 'Bandeira 5' })) }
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
