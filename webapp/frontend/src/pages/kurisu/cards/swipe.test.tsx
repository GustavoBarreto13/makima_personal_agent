// @vitest-environment jsdom
// Arrastar o card para responder (spec 089, T052): direção, distância, desligar, Desfazer e gestos que não respondem.
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../../../design'
import { __resetToasts } from '../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { cardsApi, type Item, type Queue } from './api/cardsApi'
import * as overdrive from './overdrive'
import ReviewScreen from './ReviewScreen'
import { __resetUndo } from './undo'

const buttons = { '1': { label: '1 min', interval_days: 0 }, '3': { label: '4 dias', interval_days: 4 } }
const item: Item = {
  card_id: 7, note_id: 11, deck_id: 1, deck_name: 'Japonês', kind: 'new', template_ord: 0, notetype_id: 1,
  autoplay_audio: false, tags: [], fields: { A: 'olá', B: 'oi' }, kurisu_notes: null,
  notetype: { id: 1, kind: 'standard', name: 'Básico', css: '', lang: null, qfmt: '{{A}}', afmt: '{{B}}' },
  card: { stability: 2, difficulty: 3, reps: 1, lapses: 0, flag: 0, last_review_at: null, due_at: null, interval_days: 1, queue: 'review' },
  buttons, buttons_2: buttons, buttons_4: buttons,
}
const queue: Queue = { items: [item, { ...item, card_id: 8 }], counts: {}, total_available: 2, show_intervals: true, mode: 'normal',
  sound_fx_enabled: false, two_button_mode: false, low_energy_batch_size: 5 }
let review: ReturnType<typeof vi.spyOn>

beforeAll(() => { mockLayoutApis(); mockMatchMedia() })
beforeEach(() => {
  vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue)
  review = vi.spyOn(cardsApi, 'review').mockResolvedValue({ card: item.card } as never)
  vi.spyOn(overdrive, 'reward').mockResolvedValue()
})
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); sessionStorage.clear(); localStorage.clear(); __resetToasts(); __resetUndo() })

async function open(back = true) {
  render(<MemoryRouter><ToastHost /><ReviewScreen mode="normal" /></MemoryRouter>)
  await screen.findByTitle('Frente do card')
  if (back) fireEvent.click(screen.getByText('Mostrar resposta'))
}
const sheet = () => document.querySelector<HTMLElement>('.kc-sheet')!
const at = (x: number, y = 0, pointerType = 'touch') => ({ screenX: x, screenY: y, pointerId: 1, isPrimary: true, pointerType })
function hold(x: number, y = 0, type = 'touch') {
  fireEvent.pointerDown(sheet(), at(0, 0, type))
  fireEvent.pointerMove(sheet(), at(x, y, type))
}
function swipe(x: number, y = 0, type = 'touch') {
  hold(x, y, type)
  fireEvent.pointerUp(sheet(), at(x, y, type))
}

it('arrastar para a direita responde Bom, para a esquerda responde Errei, e a revisão tem Desfazer', async () => {
  const undone = vi.spyOn(cardsApi, 'undo').mockResolvedValue({})
  await open()
  swipe(150)
  await screen.findByText('Revisão registrada.')
  expect(review.mock.calls[0][0]).toMatchObject({ card_id: 7, rating: 3 })
  fireEvent.click(screen.getByText('Mostrar resposta'))
  swipe(-150)
  await waitFor(() => expect(review).toHaveBeenCalledTimes(2))
  expect(review.mock.calls[1][0]).toMatchObject({ card_id: 8, rating: 1 })
  await waitFor(() => expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Desfazer resposta' }).disabled).toBe(false))
  fireEvent.click(screen.getByRole('button', { name: 'Desfazer resposta' }))
  await waitFor(() => expect(undone).toHaveBeenCalledWith(8, (review.mock.calls[1][0] as { client_rev_id: string }).client_rev_id))
})

it('mostra a resposta antes de soltar; voltar o dedo desiste e o card volta ao lugar', async () => {
  const back = vi.spyOn(overdrive, 'resetCard')
  await open()
  hold(150)
  // O card sai pela direita: o texto fica do lado esquerdo dele, que continua na tela.
  expect(screen.getByText(/Solte: Bom/).getAttribute('data-aim')).toBe('right')
  fireEvent.pointerMove(sheet(), at(20))
  expect(screen.queryByText(/Solte:/)).toBeNull()
  fireEvent.pointerUp(sheet(), at(20))
  expect(back).toHaveBeenCalledTimes(1)
  expect(review).not.toHaveBeenCalled()
})

it('não responde na frente, na rolagem vertical, com mouse nem quando o gesto é interrompido', async () => {
  await open(false)
  swipe(150)
  fireEvent.click(screen.getByText('Mostrar resposta'))
  swipe(60, 300)
  swipe(150, 0, 'mouse')
  hold(150)
  fireEvent.pointerCancel(sheet(), at(150))
  await act(async () => {})
  expect(review).not.toHaveBeenCalled()
})

it('arrastar por cima de um controle do card não responde', async () => {
  await open()
  const control = document.createElement('button')
  sheet().append(control)
  fireEvent.pointerDown(control, at(0))
  fireEvent.pointerMove(control, at(150))
  fireEvent.pointerUp(control, at(150))
  expect(review).not.toHaveBeenCalled()
})

it('dá para encurtar ou desligar em Ações, e a escolha fica guardada no aparelho', async () => {
  await open()
  swipe(80)
  expect(review).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Ações'))
  fireEvent.click(screen.getByRole('button', { name: 'Desligado' }))
  swipe(300)
  expect(review).not.toHaveBeenCalled()
  cleanup()
  await open()
  swipe(300)
  expect(review).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('Ações'))
  fireEvent.click(screen.getByRole('button', { name: 'Curto' }))
  swipe(80)
  await waitFor(() => expect(review).toHaveBeenCalledTimes(1))
})

it('o arrasto feito dentro do iframe chega pelo canal privado; pela janela, onde o modelo escreve, não vale', async () => {
  await open()
  const frame = screen.getByTitle('Verso do card') as HTMLIFrameElement
  const port = { postMessage: vi.fn(), close: vi.fn(), onmessage: (_: unknown) => {} }
  const send = (data: unknown, ports: unknown[] = []) => {
    const event = new MessageEvent('message', { source: frame.contentWindow, origin: 'null', data })
    Object.defineProperty(event, 'ports', { value: ports })
    act(() => { window.dispatchEvent(event) })
  }
  send({ type: 'ready', value: frame.srcdoc.match(/type:'ready',value:'([^']+)'/)?.[1] }, [port])
  const steps = [['start', 0], ['move', 150], ['end', 150]].map(([phase, x]) => ({ type: 'swipe', phase, x, y: 0 }))
  steps.forEach(step => send(step))
  expect(review).not.toHaveBeenCalled()
  steps.forEach(data => act(() => port.onmessage({ data })))
  await waitFor(() => expect(review).toHaveBeenCalledTimes(1))
})

it('com zoom de pinça, arrastar serve para ler: não responde e libera o movimento lateral no card e no iframe', async () => {
  const view = Object.assign(new EventTarget(), { scale: 1 })
  vi.stubGlobal('visualViewport', view)
  const zoom = (scale: number) => act(() => { view.scale = scale; view.dispatchEvent(new Event('resize')) })
  await open()
  const frame = screen.getByTitle('Verso do card') as HTMLIFrameElement
  const port = { postMessage: vi.fn(), close: vi.fn(), onmessage: (_: unknown) => {} }
  const ready = new MessageEvent('message', { source: frame.contentWindow, origin: 'null',
    data: { type: 'ready', value: frame.srcdoc.match(/type:'ready',value:'([^']+)'/)?.[1] } })
  Object.defineProperty(ready, 'ports', { value: [port] })
  act(() => { window.dispatchEvent(ready) })
  zoom(2)
  swipe(300)
  expect(review).not.toHaveBeenCalled()
  expect(sheet().hasAttribute('data-zoomed')).toBe(true)
  expect(port.postMessage).toHaveBeenLastCalledWith({ type: 'zoom', value: true })
  zoom(1)
  expect(sheet().hasAttribute('data-zoomed')).toBe(false)
  expect(port.postMessage).toHaveBeenLastCalledWith({ type: 'zoom', value: false })
  swipe(300)
  await waitFor(() => expect(review).toHaveBeenCalledTimes(1))
})
