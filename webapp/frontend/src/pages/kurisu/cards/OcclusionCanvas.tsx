import { useRef, useState } from 'react'
import { boxOf, canResize, cardNumbers, labelRoom, labelSize, moved, placement, resized, shaped, type Drawn, type Shape } from './core/occlusion'

const TAP = 4 // px: menos que isto é um toque, não um arrasto
const SMALLEST = 10 // px: um risco fino não vira máscara
const STEP = 0.01
const shapes = { rect: 'retângulo', ellipse: 'elipse', polygon: 'polígono', text: 'rótulo' }
const arrows: Record<string, [number, number]> = { ArrowLeft: [-STEP, 0], ArrowRight: [STEP, 0], ArrowUp: [0, -STEP], ArrowDown: [0, STEP] }

type Point = [number, number]
type Edit = (masks: Drawn[]) => Drawn[]
interface Gesture { kind: 'draw' | 'move' | 'size'; key?: string; x: number; y: number; from: Point; moved: boolean; edit?: Edit; drawn?: string }
interface Props {
  src: string; masks: Drawn[]; shape: Shape; disabled: boolean
  selected: readonly string[]; onSelect: (keys: string[]) => void
  /** A mudança chega como função: vale sobre o desenho do momento em que o gesto termina. */
  onAdd: (mask: Drawn) => void; onChange: (edit: Edit) => void; onRemove: (keys: string[]) => void
}

/** A imagem com as máscaras. Arrastar no vazio desenha; arrastar uma máscara a move; tocar seleciona. */
export function OcclusionCanvas({ src, masks, shape, disabled, selected, onSelect, onAdd, onChange, onRemove }: Props) {
  const area = useRef<HTMLDivElement>(null)
  const gesture = useRef<Gesture>(undefined)
  const typed = useRef<{ x: number; y: number; w: number; h: number; edit: Edit }>(undefined) // setas ainda pressionadas
  const [live, setLive] = useState<Edit>() // o que o gesto em andamento mostra
  const shown = live ? live(masks) : masks
  const numbers = cardNumbers(shown)
  const targets = (key: string) => selected.includes(key) ? selected : [key]
  const only = (keys: readonly string[], change: (m: Drawn) => Drawn): Edit => list => list.map(m => keys.includes(m.key) ? change(m) : m)
  const toggle = (key: string) => onSelect(selected.includes(key) ? selected.filter(k => k !== key) : [...selected, key])

  function at(e: React.PointerEvent): Point {
    const box = area.current!.getBoundingClientRect()
    return [(e.clientX - box.left) / (box.width || 1), (e.clientY - box.top) / (box.height || 1)]
  }
  function down(e: React.PointerEvent) {
    if (disabled || !e.isPrimary || e.button !== 0) return
    const target = e.target as Element
    const handle = target.closest<HTMLElement>('[data-handle]')
    const key = handle?.dataset.handle ?? target.closest<HTMLElement>('[data-key]')?.dataset.key
    gesture.current = { kind: handle ? 'size' : key ? 'move' : 'draw', key, x: e.clientX, y: e.clientY, from: at(e), moved: false }
    area.current!.setPointerCapture?.(e.pointerId) // o dedo pode passar da borda da imagem
  }
  function move(e: React.PointerEvent) {
    const g = gesture.current
    if (!g || !e.isPrimary || (!g.moved && Math.hypot(e.clientX - g.x, e.clientY - g.y) < TAP)) return
    g.moved = true
    const to = at(e)
    const [dx, dy] = [to[0] - g.from[0], to[1] - g.from[1]]
    if (g.kind === 'draw') {
      g.drawn ??= crypto.randomUUID()
      const mask = { ...shaped(shape, g.from, to), key: g.drawn }
      g.edit = list => [...list, mask]
    } else g.edit = only(g.kind === 'size' ? [g.key!] : targets(g.key!), m => g.kind === 'size' ? resized(m, dx, dy) : moved(m, dx, dy))
    const edit = g.edit
    setLive(() => edit)
  }
  function stop() { gesture.current = undefined; setLive(undefined) }
  function up(e: React.PointerEvent) {
    const g = gesture.current
    if (!g || !e.isPrimary) return
    stop()
    if (!g.moved) {
      if (g.kind === 'move') toggle(g.key!)
      else if (g.kind === 'draw') onSelect([])
    } else if (g.kind !== 'draw') onChange(g.edit!)
    else if (Math.min(Math.abs(e.clientX - g.x), Math.abs(e.clientY - g.y)) >= SMALLEST) onAdd(g.edit!([]).at(-1)!)
  }
  function keydown(e: React.KeyboardEvent, key: string) {
    if (disabled || e.ctrlKey || e.metaKey || e.altKey) return
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); return onRemove([...targets(key)]) }
    const arrow = arrows[e.key]
    if (!arrow) return
    e.preventDefault()
    const { x, y, w, h } = typed.current ?? { x: 0, y: 0, w: 0, h: 0 }
    const sum = e.shiftKey ? { x, y, w: w + arrow[0], h: h + arrow[1] } : { x: x + arrow[0], y: y + arrow[1], w, h }
    const edit = only(targets(key), m => resized(moved(m, sum.x, sum.y), sum.w, sum.h))
    typed.current = { ...sum, edit }
    setLive(() => edit)
  }
  /** Soltar a tecla (ou sair da máscara) conclui a sequência: um Desfazer volta tudo de uma vez. */
  function settle() {
    const edit = typed.current?.edit
    typed.current = undefined
    if (!edit) return
    setLive(undefined)
    onChange(edit)
  }

  return <div className="kc-canvas" role="group" aria-label="Imagem com máscaras" ref={area} aria-disabled={disabled || undefined}
    onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={stop}>
    <img src={src} alt="" draggable={false} />
    <div className="kc-layer">
      {shown.map(m => {
        const number = numbers.get(m.key)
        const on = selected.includes(m.key)
        const box = boxOf(m)
        const clip = m.shape === 'polygon' ? `polygon(${m.points!.map(([x, y]) => `${(x - box.left) / (box.width || 1) * 100}% ${(y - box.top) / (box.height || 1) * 100}%`).join(',')})` : undefined
        return <button type="button" key={m.key} className="kc-mask" data-key={m.key} data-shape={m.shape} aria-pressed={on}
          aria-label={number ? `Máscara ${number}, ${shapes[m.shape]}` : 'Rótulo: ' + m.text} style={{ ...placement(m), ...m.shape === 'text' && { fontSize: labelSize(m), maxWidth: labelRoom(m) } }}
          onClick={e => { if (!e.detail && !disabled) toggle(m.key) }} /* teclado e leitor de tela; o toque chega por onPointerUp */
          onKeyDown={e => keydown(e, m.key)} onKeyUp={settle} onBlur={settle}>
          {number ? <><i style={{ clipPath: clip }} /><b>{number}</b></> : m.text}
        </button>
      })}
      {shown.filter(m => selected.length === 1 && selected[0] === m.key && canResize(m)).map(m => {
        const { left, top, width, height } = boxOf(m)
        return <span key="handle" className="kc-handle" data-handle={m.key} aria-hidden="true" style={{ left: (left + width) * 100 + '%', top: (top + height) * 100 + '%' }} />
      })}
    </div>
  </div>
}
