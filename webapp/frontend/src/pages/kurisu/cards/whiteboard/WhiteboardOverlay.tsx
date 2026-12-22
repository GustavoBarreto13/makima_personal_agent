// Quadro branco por cima do card, para praticar kanji com dedo, caneta ou mouse (spec 089 T051).

import { useCallback, useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { Button, IconButton, SegmentedControl, toast } from '../../../../design'
import { watchTheme } from '../watchTheme'
import { addStroke, clearBoard, openBoard, redoStroke, undoStroke, useBoard, type Point, type Stroke } from './board'
import './whiteboard.css'

export interface WhiteboardOverlayProps {
  /** Identifica o card: o desenho é mantido enquanto este valor não mudar. */
  cardKey: string | number
  /** Chamado pelo botão Fechar e pela tecla Esc; quem usa o componente deve desmontá-lo. */
  onClose: () => void
}

// Espessuras em pixels da tela.
const WIDTHS = { fino: 3, medio: 6, grosso: 12 }
type Thickness = keyof typeof WIDTHS
// A espessura escolhida vale para os próximos cards também.
let lastThickness: Thickness = 'medio'

/** Desenha todos os traços no canvas, do zero. */
function paint(canvas: HTMLCanvasElement, strokes: Stroke[]) {
  const ctx = canvas.getContext('2d')
  if (!ctx) return
  const { width, height } = canvas.getBoundingClientRect()
  // Telas de alta densidade precisam de mais pixels internos para o traço não ficar borrado.
  const ratio = window.devicePixelRatio || 1
  const w = Math.round(width * ratio)
  const h = Math.round(height * ratio)
  // Mudar o tamanho interno apaga o canvas, por isso só quando é preciso.
  if (canvas.width !== w) canvas.width = w
  if (canvas.height !== h) canvas.height = h
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
  ctx.clearRect(0, 0, width, height)
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  // A cor vem do CSS (token do Design System), então acompanha o tema claro/escuro.
  ctx.strokeStyle = getComputedStyle(canvas).color
  for (const stroke of strokes) {
    const [first, ...rest] = stroke.points
    ctx.lineWidth = stroke.width
    ctx.beginPath()
    ctx.moveTo(first[0] * width, first[1] * width)
    // Um toque sem movimento vira um ponto: a linha termina onde começou.
    for (const [x, y] of rest.length ? rest : [first]) ctx.lineTo(x * width, y * width)
    ctx.stroke()
  }
}

/** Posição do ponteiro em relação ao canvas. */
function pointAt(e: PointerEvent<HTMLCanvasElement>): Point {
  const box = e.currentTarget.getBoundingClientRect()
  const size = box.width || 1
  return [(e.clientX - box.left) / size, (e.clientY - box.top) / size]
}

export function WhiteboardOverlay({ cardKey, onClose }: WhiteboardOverlayProps) {
  const board = useBoard()
  const [thickness, setThickness] = useState<Thickness>(lastThickness)
  const root = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  // Traço que está sendo feito agora (ainda fora do histórico).
  const drawing = useRef<{ id: number; type: string; stroke: Stroke } | null>(null)
  // Enquanto a memória ainda é de outro card, não mostra nada dele.
  const current = board.cardKey === cardKey
  const strokes = current ? board.present : []
  const strokesRef = useRef(strokes)
  strokesRef.current = strokes

  const redraw = useCallback(() => {
    if (!canvas.current) return
    const live = drawing.current?.stroke
    paint(canvas.current, live ? [...strokesRef.current, live] : strokesRef.current)
  }, [])

  useLayoutEffect(() => {
    openBoard(cardKey)
    drawing.current = null
  }, [cardKey])
  useLayoutEffect(redraw, [redraw, strokes])

  // Redesenha quando o quadro muda de tamanho (girar o celular) ou o tema troca.
  useEffect(() => {
    const element = canvas.current!
    const resize = new ResizeObserver(redraw)
    resize.observe(element)
    const stopTheme = watchTheme(element, redraw)
    return () => { resize.disconnect(); stopTheme() }
  }, [redraw])

  // Leva o foco para o quadro e devolve ao botão anterior ao fechar.
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null
    root.current?.focus()
    return () => before?.focus()
  }, [])

  useEffect(() => {
    function keydown(e: KeyboardEvent) {
      if (e.defaultPrevented) return
      // Outra janela por cima (confirmação, painel) cuida das próprias teclas.
      const layer = e.target instanceof Element ? e.target.closest('[role="dialog"],[role="alertdialog"]') : null
      if (layer && layer !== root.current) return
      const pressed = e.key.toLowerCase()
      const ctrl = e.ctrlKey || e.metaKey
      const run = pressed === 'escape' ? onClose
        : ctrl && pressed === 'z' ? (e.shiftKey ? redoStroke : undoStroke)
          : ctrl && pressed === 'y' ? redoStroke
            : null
      if (!run) return
      e.preventDefault()
      // Impede que o mesmo Ctrl+Z desfaça também a avaliação do card ou um aviso.
      e.stopImmediatePropagation()
      run()
    }
    window.addEventListener('keydown', keydown, true)
    return () => window.removeEventListener('keydown', keydown, true)
  }, [onClose])

  function start(e: PointerEvent<HTMLCanvasElement>) {
    // Botão direito ou do meio do mouse não desenha.
    if (e.button !== 0) return
    // Um traço por vez; a exceção é a caneta, que toma o lugar do toque acidental da palma.
    if (drawing.current && !(e.pointerType === 'pen' && drawing.current.type === 'touch')) return
    e.preventDefault()
    // Continua recebendo o movimento mesmo se o dedo sair do quadro.
    e.currentTarget.setPointerCapture?.(e.pointerId)
    drawing.current = { id: e.pointerId, type: e.pointerType, stroke: { width: WIDTHS[thickness], points: [pointAt(e)] } }
    redraw()
  }
  function move(e: PointerEvent<HTMLCanvasElement>) {
    if (drawing.current?.id !== e.pointerId) return
    drawing.current.stroke.points.push(pointAt(e))
    redraw()
  }
  function end(e: PointerEvent<HTMLCanvasElement>) {
    if (drawing.current?.id !== e.pointerId) return
    const { stroke } = drawing.current
    drawing.current = null
    addStroke(stroke)
  }

  function clear() {
    const restore = clearBoard()
    toast('Quadro limpo', { undo: restore })
  }

  return (
    // role="dialog" também avisa os atalhos da revisão para ficarem quietos enquanto se desenha.
    <div ref={root} className="kc-board" role="dialog" aria-modal="false" aria-label="Quadro para praticar" tabIndex={-1}>
      {/* A barra vem antes do desenho: fica no topo e acompanha a rolagem quando a resposta é longa. */}
      <div className="kc-board-bar">
        <Button size="sm" icon="undo" disabled={!current || !board.past.length} onClick={undoStroke}>Desfazer</Button>
        <Button size="sm" disabled={!current || !board.future.length} onClick={redoStroke}>Refazer</Button>
        <Button size="sm" icon="delete" disabled={!strokes.length} onClick={clear}>Limpar</Button>
        <SegmentedControl label="Espessura do traço" value={thickness}
          options={[{ value: 'fino', label: 'Fino' }, { value: 'medio', label: 'Médio' }, { value: 'grosso', label: 'Grosso' }]}
          onChange={value => { lastThickness = value; setThickness(value) }} />
        <IconButton icon="close" label="Fechar quadro" onClick={onClose} />
      </div>
      <canvas ref={canvas} className="kc-board-canvas" role="img" aria-label="Área de desenho: use o dedo, a caneta ou o mouse"
        onPointerDown={start} onPointerMove={move} onPointerUp={end} onPointerCancel={end} />
    </div>
  )
}
