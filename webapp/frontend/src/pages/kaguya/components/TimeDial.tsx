// O disco do foco: a cor que sobra é o tempo que falta (spec 111). Só desenha: quem conta o tempo é `useFocusClock`.
// Fica escondido do leitor de tela porque o tempo sempre aparece escrito ao lado.

import { useTimerPrefs } from '../../../focusBell/prefs'
import { at, DIAL_MIN, slicePath, slices } from '../lib/focusDial'

/** Medidas do desenho. No relógio em tela inteira os números encolhem, para a cor ocupar mais. */
const SMALL = { radius: 74, tick: 77, minute: 80, five: 83, text: 92 }
const GIANT = { radius: 86, tick: 87.5, minute: 89, five: 90.5, text: 95.5 }
const MARKS = Array.from({ length: DIAL_MIN }, (_, min) => min)

/** `giant` = para a tela inteira. `left` = minutos que faltam. `numbers` mostra a escala em volta; sem ela, o disco cabe em lugares pequenos. */
export function TimeDial({ left, phase, numbers = false, giant = false }: { left: number; phase: 'foco' | 'pausa'; numbers?: boolean; giant?: boolean }) {
  const { rainbow } = useTimerPrefs()
  // A pausa é sempre verde: dá para saber em que fase está sem ler.
  const plain = phase === 'pausa' ? 'var(--ds-success)' : rainbow ? undefined : 'var(--ds-accent)'
  const shown = Math.min(DIAL_MIN, Math.max(0, left))
  const m = giant ? GIANT : SMALL
  // No relógio gigante o ponteiro acompanha o dedo na segunda volta; o disco continua cheio.
  const [x, y] = at(giant ? Math.max(0, left) : shown, m.radius)
  return (
    <svg className="kn-dial" data-giant={giant || undefined} viewBox={numbers ? '0 0 200 200' : '22 22 156 156'} aria-hidden="true">
      <circle className="kn-dial-bg" cx="100" cy="100" r={m.radius} />
      {slices(left, plain).map((s) => <path key={s.from} d={slicePath(s, m.radius)} fill={s.color} />)}
      {numbers && MARKS.map((min) => {
        const big = min % 5 === 0
        const [a, b] = [at(min, m.tick), at(min, big ? m.five : m.minute)]
        const [tx, ty] = at(min, m.text)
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
