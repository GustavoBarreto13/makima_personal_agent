// @vitest-environment jsdom
// Quadro de prática de kanji sobre o card (spec 089 T051).
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { ToastHost } from '../../../../design'
import { __resetToasts, undoLast } from '../../../../design/headless/toast'
import { mockLayoutApis, mockMatchMedia } from '../../../../design/test-utils'
import { __resetBoard } from './board'
import { WhiteboardOverlay } from './WhiteboardOverlay'

// O jsdom não desenha: este canvas falso só anota o que o componente mandou desenhar.
let paths: { points: number[][]; width: number }[] = []
const ctx = {
  lineWidth: 0,
  setTransform: () => {},
  clearRect: () => { paths = [] },
  beginPath: () => { paths.push({ points: [], width: ctx.lineWidth }) },
  moveTo: (x: number, y: number) => { paths.at(-1)!.points.push([x, y]) },
  lineTo: (x: number, y: number) => { paths.at(-1)!.points.push([x, y]) },
  stroke: () => { paths.at(-1)!.width = ctx.lineWidth },
}

beforeEach(() => {
  mockMatchMedia()
  mockLayoutApis()
  paths = []
  __resetBoard()
  __resetToasts()
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(ctx as never)
  vi.spyOn(HTMLCanvasElement.prototype, 'getBoundingClientRect')
    .mockReturnValue({ left: 10, top: 20, width: 200, height: 200 } as DOMRect)
})
afterEach(() => { cleanup(); vi.restoreAllMocks() })

function setup(cardKey = 1) {
  const onClose = vi.fn()
  const view = render(<><WhiteboardOverlay cardKey={cardKey} onClose={onClose} /><ToastHost /></>)
  return { ...view, onClose }
}
const canvas = () => screen.getByRole('img', { name: /desenho/i })
// Evento de ponteiro montado à mão (o jsdom não tem PointerEvent completo).
function pointer(type: string, x: number, y: number, more: { pointerId?: number; pointerType?: string; button?: number } = {}) {
  const e = new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: more.button ?? 0 })
  Object.defineProperties(e, { pointerId: { value: more.pointerId ?? 1 }, pointerType: { value: more.pointerType ?? 'mouse' } })
  fireEvent(canvas(), e)
}
function draw(x = 20, pointerType = 'mouse') {
  pointer('pointerdown', x, 30, { pointerType })
  pointer('pointermove', x + 30, 60, { pointerType })
  pointer('pointerup', x + 30, 60, { pointerType })
}
const button = (name: RegExp) => screen.getByRole('button', { name })
const key = (k: string, more: object = {}) => fireEvent.keyDown(window, { key: k, ...more })

it.each(['mouse', 'touch', 'pen'])('desenha um traço com %s nas coordenadas do canvas', type => {
  setup()
  draw(20, type)
  expect(paths).toHaveLength(1)
  expect(paths[0].points[0]).toEqual([10, 10])
  expect(paths[0].points.at(-1)).toEqual([40, 40])
})

it('ignora botão direito e um segundo dedo durante o traço', () => {
  setup()
  pointer('pointerdown', 20, 30, { button: 2 })
  expect(paths).toHaveLength(0)
  pointer('pointerdown', 20, 30, { pointerType: 'touch' })
  pointer('pointerdown', 90, 90, { pointerId: 2, pointerType: 'touch' })
  pointer('pointerup', 20, 30, { pointerType: 'touch' })
  expect(paths).toHaveLength(1)
})

it('a caneta toma o lugar do toque da palma da mão', () => {
  setup()
  pointer('pointerdown', 100, 100, { pointerType: 'touch' })
  pointer('pointerdown', 20, 30, { pointerId: 2, pointerType: 'pen' })
  pointer('pointerup', 20, 30, { pointerId: 2, pointerType: 'pen' })
  expect(paths).toHaveLength(1)
  expect(paths[0].points[0]).toEqual([10, 10])
})

it('desfaz e refaz traços; um traço novo descarta o refazer', () => {
  setup()
  expect(button(/desfazer/i)).toHaveProperty('disabled', true)
  draw(20)
  draw(80)
  fireEvent.click(button(/desfazer/i))
  expect(paths).toHaveLength(1)
  fireEvent.click(button(/refazer/i))
  expect(paths).toHaveLength(2)
  fireEvent.click(button(/desfazer/i))
  draw(120)
  expect(button(/refazer/i)).toHaveProperty('disabled', true)
})

it('limpar oferece Desfazer no aviso, sem apagar o que foi desenhado depois', () => {
  setup()
  draw(20)
  fireEvent.click(button(/limpar/i))
  expect(paths).toHaveLength(0)
  draw(80)
  act(() => { undoLast() })
  expect(paths).toHaveLength(2)
})

it('limpar também volta pelo botão Desfazer', () => {
  setup()
  draw()
  fireEvent.click(button(/limpar/i))
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /^desfazer$/i }))
  expect(paths).toHaveLength(1)
})

it('escolhe a espessura sem mudar os traços já feitos', () => {
  setup()
  draw(20)
  fireEvent.click(button(/grosso/i))
  draw(80)
  expect(paths[1].width).toBeGreaterThan(paths[0].width)
})

it('fechar e abrir mantém o desenho do mesmo card; outro card começa vazio', () => {
  const first = setup(1)
  draw()
  first.unmount()
  paths = []
  const again = setup(1)
  expect(paths).toHaveLength(1)
  again.unmount()
  paths = []
  setup(2)
  expect(paths).toHaveLength(0)
})

it('atalhos: Ctrl+Z, Ctrl+Shift+Z, Ctrl+Y e Esc, sem vazar para a revisão', () => {
  const { onClose } = setup()
  const outer = vi.fn()
  window.addEventListener('keydown', outer)
  draw()
  key('z', { ctrlKey: true })
  expect(paths).toHaveLength(0)
  key('Z', { ctrlKey: true, shiftKey: true })
  expect(paths).toHaveLength(1)
  key('z', { ctrlKey: true })
  key('y', { ctrlKey: true })
  expect(paths).toHaveLength(1)
  key('Escape')
  expect(onClose).toHaveBeenCalledOnce()
  expect(outer).not.toHaveBeenCalled()
  window.removeEventListener('keydown', outer)
})

it('é um diálogo nomeado, recebe o foco e tem botão de fechar', () => {
  const { onClose } = setup()
  const dialog = screen.getByRole('dialog', { name: /quadro/i })
  expect(document.activeElement).toBe(dialog)
  fireEvent.click(button(/fechar/i))
  expect(onClose).toHaveBeenCalledOnce()
})

// O jsdom não calcula layout: aqui se confere a ordem na tela e as regras do CSS que garantem o resultado.
const css = readFileSync(resolve(process.cwd(), 'src/pages/kurisu/cards/whiteboard/whiteboard.css'), 'utf8')

it('a barra vem antes do desenho e fica presa no topo quando a resposta é longa', () => {
  setup()
  const bar = button(/fechar/i).closest('.kc-board-bar')!
  expect(bar.compareDocumentPosition(canvas()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  expect(css).toMatch(/\.kc-board-bar \{[^}]*position:sticky;top:0/)
})

it('só fica transparente depois de revelar a resposta', () => {
  const selector = css.match(/(\.kc-board-host:has\([^{]+) \.kc-board \{background:transparent\}/)![1]
  const host = (title: string) => {
    const el = document.createElement('div')
    el.className = 'kc-board-host'
    el.innerHTML = `<iframe title="${title}"></iframe>`
    return el
  }
  expect(host('Frente do card').matches(selector)).toBe(false)
  expect(host('Verso do card').matches(selector)).toBe(true)
})
