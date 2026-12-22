// @vitest-environment jsdom
// Cards do baralho: ligar e desligar, filtrar, selecionar como no computador, agir em lote e desfazer.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { cardsApi, type CardRow } from './api/cardsApi'
import DeckCardsScreen from './DeckCardsScreen'
import { __resetUndo } from './undo'

type Card = CardRow & { progress: number }
let db: Card[]
let past: Map<number, Card[]>
let revision: number
const BASE = 'did:1'
const match = (q: string) => {
  expect(q.startsWith(BASE)).toBe(true)
  const text = [...q.matchAll(/"([^"]+)"/g)].map(m => m[1])
  return db.filter(c => (!/ is:suspended/.test(q) || c.queue === 'suspended') && (!/-is:suspended/.test(q) || c.queue !== 'suspended') && text.every(w => c.sort_field.includes(w)))
}
/** Cria `n` cards; os de `off` já começam desativados. */
const fill = (n: number, off: number[] = []) => { db = Array.from({ length: n }, (_, i) => ({ card_id: i + 1, note_id: 100 + i + 1, template_ord: 0, deck_id: 1, deck_name: 'Japonês',
  queue: off.includes(i + 1) ? 'suspended' : 'review', due_at: '2026-12-25T12:00:00Z', flag: 0, lapses: 0, sort_field: `palavra ${i + 1}`, tags: [], notetype_name: 'Básico', progress: 5 })) }

beforeAll(() => { mockLayoutApis(); mockMatchMedia() })
beforeEach(() => {
  fill(8, [3]); past = new Map(); revision = 0
  vi.spyOn(cardsApi, 'decks').mockResolvedValue({ decks: [{ id: 1, name: 'Japonês', card_count: 8, new_count: 0, learning_count: 0, review_due_count: 0 }] })
  vi.spyOn(cardsApi, 'browser').mockImplementation(async ({ q, limit, offset }) => ({ total: match(q).length, rows: structuredClone(match(q).slice(offset, offset + limit)) }))
  vi.spyOn(cardsApi, 'browserIds').mockImplementation(async ({ q }) => ({ total: match(q).length, ids: match(q).map(c => c.card_id) }))
  vi.spyOn(cardsApi, 'bulk').mockImplementation(async body => {
    const before = structuredClone(db)
    let changed = 0
    for (const c of db.filter(c => body.card_ids!.includes(c.card_id))) {
      if (body.action === 'forget') { c.progress = 0; changed++ }
      if (body.action === 'suspend' && (c.queue === 'suspended') !== body.suspended) { c.queue = body.suspended ? 'suspended' : 'review'; changed++ }
    }
    if (!changed) return { revision_id: null, changed_cards: 0 }
    past.set(++revision, before)
    return { revision_id: revision, changed_cards: changed }
  })
  vi.spyOn(cardsApi, 'undoBulk').mockImplementation(async id => { db = past.get(id)! })
})
afterEach(() => { cleanup(); vi.useRealTimers(); vi.restoreAllMocks(); sessionStorage.clear(); __resetToasts(); __resetUndo() })

const Where = () => <output data-testid="where">{useLocation().pathname}</output>
async function open(path = '/kurisu/cards/baralho/1') {
  render(<MemoryRouter initialEntries={[path]}><ToastHost /><Where /><Routes>
    <Route path="/kurisu/cards/baralho/1" element={<DeckCardsScreen deckId={1} />} /><Route path="*" element={null} />
  </Routes></MemoryRouter>)
  await screen.findByRole('group', { name: 'Ações da seleção' })
}
const box = (n: number) => screen.getByRole<HTMLInputElement>('checkbox', { name: 'Selecionar palavra ' + n })
const active = (n: number) => screen.getByRole<HTMLButtonElement>('switch', { name: 'Ativo: palavra ' + n })
const line = (n: number) => box(n).closest('li')!.querySelector<HTMLElement>('.ds-lrow')!
const marked = () => screen.getAllByRole<HTMLInputElement>('checkbox').filter(b => b.checked).map(b => +b.getAttribute('aria-label')!.split(' ').at(-1)!)
const button = (name: string) => screen.getByRole<HTMLButtonElement>('button', { name })
const press = async (name: string) => { await waitFor(() => expect(button(name).disabled).toBe(false)); fireEvent.click(button(name)) }
const off = () => db.filter(c => c.queue === 'suspended').map(c => c.card_id)
const count = (text: string) => waitFor(() => expect(screen.getByRole('group', { name: 'Ações da seleção' }).textContent).toContain(text))

it('desliga um card, diz o que fez e o Desfazer devolve', async () => {
  await open()
  expect([active(1), active(3)].map(b => b.getAttribute('aria-checked'))).toEqual(['true', 'false'])
  fireEvent.click(active(1))
  await screen.findByText('1 card desativado.')
  expect(off()).toEqual([1, 3])
  await waitFor(() => expect(active(1).getAttribute('aria-checked')).toBe('false'))
  await press('Desfazer desativação')
  await waitFor(() => expect(off()).toEqual([3]))
  await waitFor(() => expect(active(1).getAttribute('aria-checked')).toBe('true'))
})

it('desligar uma linha não perde o que estava selecionado', async () => {
  await open()
  fireEvent.click(box(5)); fireEvent.click(box(6))
  fireEvent.click(active(1))
  await screen.findByText('1 card desativado.')
  await waitFor(() => expect(box(1).disabled).toBe(false))
  expect(marked()).toEqual([5, 6])
})

it('filtra por ativos e desativados e busca por texto, tratado como texto', async () => {
  await open()
  fireEvent.click(screen.getByText('Desativados'))
  await waitFor(() => expect(screen.getAllByRole('switch')).toHaveLength(1))
  fireEvent.click(screen.getByText('Ativos'))
  await waitFor(() => expect(screen.getAllByRole('switch')).toHaveLength(7))
  fireEvent.change(screen.getByRole('searchbox'), { target: { value: 'palavra 4' } })
  await waitFor(() => expect(screen.getAllByRole('switch')).toHaveLength(1))
  expect(vi.mocked(cardsApi.browser).mock.lastCall![0].q).toBe('did:1 -is:suspended "palavra" "4"')
})

it('Shift + clique marca o intervalo nos dois sentidos e pode mudar de lado', async () => {
  await open()
  fireEvent.click(box(4))
  fireEvent.click(box(6), { shiftKey: true })
  expect(marked()).toEqual([4, 5, 6])
  fireEvent.click(box(2), { shiftKey: true })
  expect(marked()).toEqual([2, 3, 4])
  // Na linha funciona igual, e não abre o editor.
  fireEvent.click(line(8), { ctrlKey: true })
  fireEvent.click(line(7), { shiftKey: true })
  expect(marked()).toEqual([2, 3, 4, 7, 8])
  fireEvent.click(line(3), { metaKey: true })
  expect(marked()).toEqual([2, 4, 7, 8])
  expect(screen.getByTestId('where').textContent).toBe('/kurisu/cards/baralho/1')
})

it('com filtro, o intervalo só pega o que aparece na lista', async () => {
  await open('/kurisu/cards/baralho/1?mostrar=ativos')
  fireEvent.click(box(2))
  fireEvent.click(box(5), { shiftKey: true })
  await press('Desativar')
  await screen.findByText('3 cards desativados.')
  expect(vi.mocked(cardsApi.bulk).mock.lastCall![0].card_ids).toEqual([2, 4, 5])
})

it('um intervalo que passa por linhas ainda não carregadas pega todas', async () => {
  fill(400)
  vi.mocked(cardsApi.browser).mockImplementation(async ({ q, limit, offset }) => ({ total: match(q).length,
    // A segunda página não chega: só a lista de ids sabe quem está ali.
    rows: offset === 100 ? await new Promise<never>(() => {}) : structuredClone(match(q).slice(offset, offset + limit)) }))
  await open()
  fireEvent.click(box(1))
  const range = HTMLElement.prototype.getBoundingClientRect
  try {
    HTMLElement.prototype.getBoundingClientRect = function () { return { top: this.matches('.kc-hits') ? -210 * 64 : 0 } as DOMRect }
    fireEvent.scroll(window)
    await waitFor(() => box(215))
    fireEvent.click(box(215), { shiftKey: true })
    await count('215 selecionados')
  } finally { HTMLElement.prototype.getBoundingClientRect = range }
})

it('se os cards mudaram em outro lugar, o intervalo não marca os errados: avisa e recarrega', async () => {
  fill(400)
  vi.mocked(cardsApi.browser).mockImplementation(async ({ q, limit, offset }) => ({ total: match(q).length,
    rows: offset === 100 ? await new Promise<never>(() => {}) : structuredClone(match(q).slice(offset, offset + limit)) }))
  await open()
  fireEvent.click(box(1))
  const range = HTMLElement.prototype.getBoundingClientRect
  try {
    HTMLElement.prototype.getBoundingClientRect = function () { return { top: this.matches('.kc-hits') ? -210 * 64 : 0 } as DOMRect }
    fireEvent.scroll(window)
    await waitFor(() => box(215))
    db = db.filter(c => c.card_id !== 50) // apagado em outro aparelho: tudo depois dele sobe uma linha
    const before = vi.mocked(cardsApi.browser).mock.calls.length
    fireEvent.click(box(215), { shiftKey: true })
    await screen.findByText('A lista mudou em outro lugar. Atualizei; marque o intervalo de novo.')
    expect(vi.mocked(cardsApi.browser).mock.calls.length).toBeGreaterThan(before)
    await count('1 selecionado')
  } finally { HTMLElement.prototype.getBoundingClientRect = range }
})

it('Selecionar todos alcança o que não está na tela, e um só Desfazer volta tudo exatamente como era', async () => {
  fill(400, [3, 250])
  await open()
  await press('Selecionar todos')
  await count('400 selecionados')
  await press('Desativar')
  await screen.findByText('398 cards desativados. 2 já estavam assim.')
  expect(off()).toHaveLength(400)
  expect(vi.mocked(cardsApi.bulk)).toHaveBeenCalledTimes(1)
  await count('Marque os cards')
  await press('Desfazer desativação')
  await waitFor(() => expect(off()).toEqual([3, 250]))
})

it('Esquecer progresso e Reativar também têm Desfazer', async () => {
  await open()
  fireEvent.click(box(1)); fireEvent.click(box(3))
  await press('Esquecer progresso')
  await screen.findByText('2 cards recomeçam do zero.')
  expect(off()).toEqual([3])
  await press('Desfazer esquecimento')
  await waitFor(() => expect(db.every(c => c.progress === 5)).toBe(true))
  await waitFor(() => expect(box(3).disabled).toBe(false))
  fireEvent.click(box(3))
  await press('Reativar')
  await screen.findByText('1 card reativado.')
  await press('Desfazer reativação')
  await waitFor(() => expect(off()).toEqual([3]))
})

it('teclado: Ctrl+A marca todos, Esc limpa, Shift + setas estende e encolhe; no campo de busca as teclas são dele', async () => {
  await open()
  fireEvent.keyDown(screen.getByRole('searchbox'), { key: 'a', ctrlKey: true })
  expect(marked()).toEqual([])
  fireEvent.keyDown(document.body, { key: 'a', ctrlKey: true })
  await count('8 selecionados')
  fireEvent.keyDown(document.body, { key: 'Escape' })
  expect(marked()).toEqual([])
  fireEvent.click(box(4)); box(4).focus()
  fireEvent.keyDown(document.activeElement!, { key: 'ArrowDown', shiftKey: true })
  fireEvent.keyDown(document.activeElement!, { key: 'ArrowDown', shiftKey: true })
  expect(marked()).toEqual([4, 5, 6])
  expect(document.activeElement).toBe(box(6))
  for (let i = 0; i < 3; i++) fireEvent.keyDown(document.activeElement!, { key: 'ArrowUp', shiftKey: true })
  expect(marked()).toEqual([3, 4])
})

it('no celular, segurar um card entra na seleção e "Até aqui" marca o intervalo', async () => {
  await open()
  vi.useFakeTimers()
  fireEvent.pointerDown(line(2), { pointerType: 'touch' })
  act(() => { vi.advanceTimersByTime(500) })
  vi.useRealTimers()
  fireEvent.pointerUp(line(2), { pointerType: 'touch' }); fireEvent.click(line(2))
  expect(marked()).toEqual([2])
  fireEvent.click(button('Até aqui: palavra 5'))
  expect(marked()).toEqual([2, 3, 4, 5])
  fireEvent.pointerDown(line(3), { pointerType: 'touch' }); fireEvent.click(line(3)) // no modo, tocar desmarca
  expect(marked()).toEqual([2, 4, 5])
  await press('Limpar')
  expect(screen.queryByText('Até aqui')).toBeNull()
})

it('rolar com o dedo não seleciona, e tocar no card abre o editor', async () => {
  await open()
  vi.useFakeTimers()
  fireEvent.pointerDown(line(2), { pointerType: 'touch', clientY: 0 })
  fireEvent.pointerMove(line(2), { pointerType: 'touch', clientY: 40 })
  act(() => { vi.advanceTimersByTime(500) })
  vi.useRealTimers()
  expect(marked()).toEqual([])
  fireEvent.click(line(2))
  expect(screen.getByTestId('where').textContent).toBe('/kurisu/cards/nota/102')
})

it('uma recarga que falha não tira o Desfazer nem a lista', async () => {
  await open()
  vi.mocked(cardsApi.browser).mockRejectedValue(new Error())
  fireEvent.click(active(1))
  await screen.findByText('A lista não atualizou. Esta é a anterior.')
  await press('Desfazer desativação')
  await waitFor(() => expect(off()).toEqual([3]))
})

it('resposta perdida avisa, mantém a seleção e deixa o Desfazer pronto', async () => {
  await open()
  const real = vi.mocked(cardsApi.bulk).getMockImplementation()!
  vi.mocked(cardsApi.bulk).mockImplementationOnce(async body => { await real(body); throw new TypeError('rede') })
  fireEvent.click(box(1)); fireEvent.click(box(2))
  await press('Desativar')
  await screen.findByText(/A resposta não chegou/)
  await waitFor(() => expect(box(1).disabled).toBe(false))
  expect(marked()).toEqual([1, 2])
  expect(button('Desfazer desativação').disabled).toBe(false)
})
