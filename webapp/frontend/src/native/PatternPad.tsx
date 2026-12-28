// Padrão de pontos: desenhar com o dedo, ou tocar um ponto por vez (teclado, leitor de tela, mão que treme).

import { useRef, useState, type PointerEvent } from 'react'

const DOTS = Array.from({ length: 9 }, (_, i) => ({ id: String(i + 1), x: 50 + (i % 3) * 100, y: 50 + Math.floor(i / 3) * 100 }))
/** Distância do centro que conta como "passou pelo ponto", no desenho de 300 × 300. */
const REACH = 34

export function PatternPad({ value, disabled, onChange, onEnd }: {
  /** Pontos já escolhidos, na ordem ("15963"). */
  value: string
  disabled?: boolean
  onChange: (value: string) => void
  /** Levantou o dedo depois de desenhar. Quem toca ponto a ponto confirma pelo botão. */
  onEnd: (value: string) => void
}) {
  const svg = useRef<SVGSVGElement>(null)
  const drawing = useRef<{ value: string; moved: boolean } | null>(null)
  const [finger, setFinger] = useState<{ x: number; y: number } | null>(null)

  const at = (e: PointerEvent) => {
    const box = svg.current!.getBoundingClientRect()
    return { x: ((e.clientX - box.left) / box.width) * 300, y: ((e.clientY - box.top) / box.height) * 300 }
  }
  const touch = (p: { x: number; y: number }) => {
    const now = drawing.current!
    const hit = DOTS.find((d) => Math.hypot(d.x - p.x, d.y - p.y) < REACH && !now.value.includes(d.id))
    if (!hit) return
    const last = DOTS.find((d) => d.id === now.value.at(-1))
    // O ponto do meio de uma linha reta entra junto, como no Android.
    const middle = last && DOTS.find((d) => d.x === (last.x + hit.x) / 2 && d.y === (last.y + hit.y) / 2 && !now.value.includes(d.id))
    now.value += (middle?.id ?? '') + hit.id
    onChange(now.value)
  }
  const down = (e: PointerEvent) => {
    if (disabled) return
    const p = at(e)
    // Tocar num ponto continua o que já foi escolhido. Arrastar começa um desenho novo.
    drawing.current = { value: '', moved: false }
    svg.current!.setPointerCapture?.(e.pointerId)
    setFinger(p)
  }
  const move = (e: PointerEvent) => {
    const now = drawing.current
    if (!now) return
    const p = at(e)
    if (!now.moved && finger && Math.hypot(p.x - finger.x, p.y - finger.y) > 14) { now.moved = true; onChange(''); touch(finger) }
    if (now.moved) { setFinger(p); touch(p) }
  }
  const up = (e: PointerEvent) => {
    const now = drawing.current
    drawing.current = null
    setFinger(null)
    if (!now) return
    if (now.moved) return onEnd(now.value)
    const p = at(e)
    const hit = DOTS.find((d) => Math.hypot(d.x - p.x, d.y - p.y) < 50)
    if (hit) pick(hit.id)
  }
  const pick = (id: string) => { if (!disabled) onChange(value.includes(id) ? value.slice(0, value.indexOf(id)) : value + id) }

  const chosen = [...value].map((id) => DOTS[Number(id) - 1])
  const line = [...chosen, ...(finger && drawing.current?.moved ? [finger] : [])].map((p) => `${p.x},${p.y}`).join(' ')
  return (
    <svg ref={svg} viewBox="0 0 300 300" className="lk-pattern" role="group" aria-label="Padrão de pontos" data-off={disabled || undefined}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => { drawing.current = null; setFinger(null) }}>
      <polyline points={line} />
      {DOTS.map((d) => (
        <g key={d.id} role="button" tabIndex={disabled ? -1 : 0} aria-pressed={value.includes(d.id)} aria-label={`Ponto ${d.id}`}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(d.id) } }}
          // O leitor de tela manda só o clique, sem os eventos do dedo.
          onClick={(e) => { if (e.detail === 0) pick(d.id) }}>
          <circle cx={d.x} cy={d.y} r={REACH} className="lk-reach" />
          <circle cx={d.x} cy={d.y} r={value.includes(d.id) ? 14 : 9} className="lk-dot" />
        </g>
      ))}
    </svg>
  )
}
