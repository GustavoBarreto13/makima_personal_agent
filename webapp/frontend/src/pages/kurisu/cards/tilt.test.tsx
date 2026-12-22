// @vitest-environment jsdom
// O card inclina com o mouse também quando ele passa sobre o texto, que mora num iframe isolado.
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeAll, beforeEach, expect, it, vi } from 'vitest'
import { mockLayoutApis, mockMatchMedia } from '../../../design/test-utils'
import { cardsApi, type Item, type Queue } from './api/cardsApi'
import * as overdrive from './overdrive'
import ReviewScreen from './ReviewScreen'
import { __resetUndo } from './undo'

const buttons = Object.fromEntries([1, 2, 3, 4].map(n => [n, { interval_days: n, label: n + ' d', due_at: '2026-12-23T10:00:00-03:00' }])) as unknown as Item['buttons']
const item = {
  card_id: 7, note_id: 11, deck_id: 1, deck_name: 'Japonês', kind: 'new', template_ord: 0, notetype_id: 1,
  autoplay_audio: false, tags: [], fields: { A: 'olá', B: 'oi' }, kurisu_notes: null,
  notetype: { id: 1, kind: 'standard', name: 'Básico', css: '', lang: null, qfmt: '{{A}}', afmt: '{{B}}' },
  card: { stability: 2, difficulty: 3, reps: 1, lapses: 0, flag: 0, last_review_at: null, due_at: null, interval_days: 1, queue: 'review' },
  buttons, buttons_2: buttons, buttons_4: buttons,
} as Item
const queue = { items: [item], counts: {}, total_available: 1, show_intervals: true, mode: 'normal',
  sound_fx_enabled: false, two_button_mode: false, low_energy_batch_size: 5 } as Queue

beforeAll(() => { mockLayoutApis(); mockMatchMedia() })
beforeEach(() => { vi.spyOn(cardsApi, 'queue').mockResolvedValue(queue) })
afterEach(() => { cleanup(); vi.restoreAllMocks(); sessionStorage.clear(); __resetUndo() })

/** Abre a revisão e devolve quem fala pelo canal privado do card (`port`) e pela janela (`outside`). */
async function open() {
  render(<MemoryRouter><ReviewScreen mode="normal" /></MemoryRouter>)
  const frame = await screen.findByTitle<HTMLIFrameElement>('Frente do card')
  const channel = { postMessage: vi.fn(), close: vi.fn(), onmessage: (_: unknown) => {} }
  const outside = (data: unknown, ports: unknown[] = []) => {
    const event = new MessageEvent('message', { source: frame.contentWindow, origin: 'null', data })
    Object.defineProperty(event, 'ports', { value: ports })
    act(() => { window.dispatchEvent(event) })
  }
  outside({ type: 'ready', value: frame.srcdoc.match(/type:'ready',value:'([^']+)'/)?.[1] }, [channel])
  const sheet = document.querySelector<HTMLElement>('.kc-sheet')!
  // A moldura começa em (100, 50) e mede 200 x 100; o texto fica 20 px para dentro e 30 px abaixo.
  vi.spyOn(sheet, 'getBoundingClientRect').mockReturnValue({ left: 100, top: 50, width: 200, height: 100 } as DOMRect)
  Object.defineProperties(frame, { offsetLeft: { value: 20 }, offsetTop: { value: 30 } })
  return { sheet, outside, port: (data: unknown) => act(() => channel.onmessage({ data })) }
}
const light = (el: HTMLElement) => el.style.getPropertyValue('--kc-light')

it('o mouse sobre o texto inclina o card, sem pulo entre a moldura e o texto', async () => {
  const { sheet, port, outside } = await open()
  outside({ type: 'mouse', x: 80, y: 20 }) // pela janela, onde o modelo escreve, não vale
  expect(light(sheet)).toBe('')
  // O mesmo ponto da tela (200, 100) dá a mesma luz, venha do texto ou da moldura.
  port({ type: 'mouse', x: 80, y: 20 })
  expect(light(sheet)).toBe('50%')
  fireEvent.pointerMove(sheet, { pointerType: 'mouse', clientX: 200, clientY: 100 })
  expect(light(sheet)).toBe('50%')
  port({ type: 'mouse', x: 'x', y: 20 })
  expect(light(sheet)).toBe('50%')
})

it('não se mexe enquanto a resposta está sendo salva', async () => {
  vi.spyOn(cardsApi, 'review').mockReturnValue(new Promise(() => {}))
  vi.spyOn(overdrive, 'reward').mockReturnValue(new Promise(() => {}))
  const { sheet, port } = await open()
  fireEvent.click(screen.getByText('Mostrar resposta'))
  fireEvent.click(await screen.findByRole('button', { name: /Bom/ }))
  port({ type: 'mouse', x: 80, y: 20 })
  expect(light(sheet)).toBe('')
})

it('sair do texto direto para fora endireita o card, mesmo com um aviso atrasado; ir para a moldura, não', async () => {
  const reset = vi.spyOn(overdrive, 'resetTilt')
  const { sheet, port } = await open()
  fireEvent.pointerEnter(sheet, { pointerType: 'mouse' })
  port({ type: 'mouse', x: 80, y: 20 })
  port({ type: 'mouse', out: true })
  expect(reset).not.toHaveBeenCalled() // ainda sobre a moldura
  fireEvent.pointerLeave(sheet, { pointerType: 'mouse' })
  reset.mockClear()
  port({ type: 'mouse', x: 90, y: 20 }) // aviso que chegou depois da saída
  port({ type: 'mouse', out: true })
  expect(reset).toHaveBeenCalledTimes(1)
})
