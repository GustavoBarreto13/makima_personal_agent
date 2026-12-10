// Rodapé discreto da nota, na mesa (fora da folha): palavras da nota e quantas foram escritas hoje. Com uma meta do
// dia (preferência), um anel pequeno enche até ela; ao bater a meta durante a escrita, o anel comemora uma vez só.

import { useEffect, useRef, useState } from 'react'
import { fmtNumber } from '../../../design/core/format'

interface Props {
  /** Palavras da nota aberta. */
  words: number
  /** Palavras escritas hoje em todas as notas; `null` enquanto não chegou do servidor. */
  today: number | null
  /** Meta do dia (0 = sem meta). */
  goal: number
}

// Raio e circunferência do anel (SVG 18×18, traço de 2,5).
const R = 7
const C = 2 * Math.PI * R

export function WordCount({ words, today, goal }: Props) {
  const done = goal > 0 && today !== null && today >= goal
  // Comemora só quando a meta é batida AGORA (estava abaixo e passou), nunca ao abrir a tela com ela já batida.
  const was = useRef<boolean | null>(null)
  const [cheer, setCheer] = useState(false)
  useEffect(() => {
    if (today === null) return
    if (was.current === false && done) setCheer(true)
    was.current = done
  }, [done, today])

  const pct = goal > 0 && today !== null ? Math.min(1, today / goal) : 0
  const todayText = today === null ? '' : ` · hoje +${fmtNumber(today)}`
  const goalText = goal > 0 && today !== null ? (done ? ' · meta do dia batida' : ` de ${fmtNumber(goal)}`) : ''
  return (
    <p className="kr-count" data-done={done ? 'true' : 'false'}>
      {goal > 0 && today !== null && (
        <svg className={`kr-ring${cheer ? ' is-cheer' : ''}`} width="18" height="18" viewBox="0 0 18 18" aria-hidden="true" onAnimationEnd={() => setCheer(false)}>
          {/* girado -90° para o anel começar a encher do topo (no SVG, para a animação de escala não desfazer o giro) */}
          <g transform="rotate(-90 9 9)">
            <circle className="kr-ring-bg" cx="9" cy="9" r={R} />
            <circle className="kr-ring-fg" cx="9" cy="9" r={R} strokeDasharray={C} strokeDashoffset={C * (1 - pct)} />
          </g>
        </svg>
      )}
      <span>{fmtNumber(words)} {words === 1 ? 'palavra' : 'palavras'}{todayText}{goalText}</span>
      {/* leitor de tela: avisa só quando a meta é batida agora (a contagem muda a cada gravação e viraria falatório) */}
      <span className="ds-sr-only" aria-live="polite">{cheer ? 'Meta do dia batida' : ''}</span>
    </p>
  )
}
