// O disco do foco: a cor que sobra é o tempo que falta (spec 111). Só desenha: quem conta o tempo é `useFocusClock`.
// Fica escondido do leitor de tela porque o tempo sempre aparece escrito ao lado.

import { useTimerPrefs } from '../../../focusBell/prefs'
import { at, DIAL_MIN, slicePath, slices } from '../lib/focusDial'

const RADIUS = 74
const MARKS = Array.from({ length: DIAL_MIN }, (_, min) => min)

/** `left` = minutos que faltam. `numbers` mostra a escala em volta; sem ela, o disco cabe em lugares pequenos. */
export function TimeDial({ left, phase, numbers = false }: { left: number; phase: 'foco' | 'pausa'; numbers?: boolean }) {
  const { rainbow } = useTimerPrefs()
  // A pausa é sempre verde: dá para saber em que fase está sem ler.
  const plain = phase === 'pausa' ? 'var(--ds-success)' : rainbow ? undefined : 'var(--ds-accent)'
  const shown = Math.min(DIAL_MIN, Math.max(0, left))
  const [x, y] = at(shown, RADIUS)
  return (
    <svg className="kn-dial" viewBox={numbers ? '0 0 200 200' : '22 22 156 156'} aria-hidden="true">
      <circle className="kn-dial-bg" cx="100" cy="100" r={RADIUS} />
      {slices(left, plain).map((s) => <path key={s.from} d={slicePath(s, RADIUS)} fill={s.color} />)}
      {numbers && MARKS.map((min) => {
        const big = min % 5 === 0
        const [a, b] = [at(min, 77), at(min, big ? 83 : 80)]
        const [tx, ty] = at(min, 92)
        return (
          <g key={min}>
            <line className="kn-dial-mark" x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} strokeWidth={big ? 1.5 : 0.7} />
            {big && <text x={tx} y={ty} textAnchor="middle" dominantBaseline="central">{min}</text>}
          </g>
        )
      })}
      <line className="kn-dial-hand" x1="100" y1="100" x2={x} y2={y} />
      <circle className="kn-dial-hub" cx="100" cy="100" r="7" />
    </svg>
  )
}
