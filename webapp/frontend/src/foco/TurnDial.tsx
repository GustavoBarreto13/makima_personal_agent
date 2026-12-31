// O disco que se gira com o dedo ou o mouse para escolher o tempo, como um timer de cozinha. No teclado, as setas fazem o mesmo.
// Ele só informa o tempo escolhido; quem guarda é a tela.

import { useRef, type KeyboardEvent, type PointerEvent } from 'react'
import { TimeDial } from '../pages/kaguya/components/TimeDial'
import { minuteAt, turned } from '../pages/kaguya/lib/focusDial'

/** O máximo que o disco alcança: três voltas. Mais do que isso, só digitando em "Mais opções". */
export const MAX_MIN = 180
/** Quanto o dedo precisa andar para valer como giro. Menos que isso é um toque. */
const SLOP_PX = 6
const KEYS: Record<string, number> = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 5, PageDown: -5 }

export function TurnDial({ left, phase = 'foco', disabled, tap, onTurn, onDone }: {
  /** Minutos que o disco mostra. */
  left: number
  phase?: 'foco' | 'pausa'
  disabled?: boolean
  /** Um toque na borda já leva o tempo para lá. Desligado com o foco correndo: um esbarrão não pode mudar nada. */
  tap?: boolean
  /** O tempo durante o giro, em minutos com fração. */
  onTurn: (left: number) => void
  /** Soltou. */
  onDone?: () => void
}) {
  const drag = useRef<{ x: number; y: number; minute: number; value: number; moved: boolean } | null>(null)
  const clamp = (min: number) => Math.min(MAX_MIN, Math.max(1, min))

  /** Minuto debaixo do dedo. Perto do centro qualquer tremida daria meia volta, então ali não há minuto. */
  const under = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect()
    const [dx, dy] = [e.clientX - r.x - r.width / 2, e.clientY - r.y - r.height / 2]
    return Math.hypot(dx, dy) < r.width * 0.07 ? undefined : minuteAt(dx, dy)
  }
  const down = (e: PointerEvent<HTMLDivElement>) => {
    const minute = under(e)
    if (disabled || drag.current || e.button !== 0 || minute === undefined) return
    e.currentTarget.setPointerCapture(e.pointerId) // o dedo pode sair do disco sem perder o giro
    drag.current = { x: e.clientX, y: e.clientY, minute, value: left, moved: false }
  }
  const move = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    const minute = d && under(e)
    if (!d || minute === undefined || minute === null) return
    if (!d.moved && Math.hypot(e.clientX - d.x, e.clientY - d.y) < SLOP_PX) return
    d.moved = true
    d.value = clamp(d.value + turned(d.minute, minute))
    d.minute = minute
    onTurn(d.value)
  }
  const up = () => {
    const d = drag.current
    drag.current = null
    if (!d) return
    if (d.moved) onDone?.()
    else if (tap) onTurn(clamp(Math.round(d.minute) || 60)) // o alto do disco é a hora cheia
  }
  const key = (e: KeyboardEvent) => {
    const step = KEYS[e.key]
    if (!step || disabled) return
    e.preventDefault()
    onTurn(clamp(left + step))
  }

  const shown = Math.max(1, Math.ceil(left))
  return (
    <div className="fo-turn" role="slider" tabIndex={0} aria-label="Tempo do foco" aria-valuemin={1} aria-valuemax={Math.max(MAX_MIN, shown)} aria-valuenow={shown}
      aria-valuetext={`${shown} minutos`} aria-disabled={disabled || undefined}
      onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key} onKeyUp={(e) => { if (KEYS[e.key]) onDone?.() }}>
      <TimeDial left={left} phase={phase} numbers giant />
    </div>
  )
}
