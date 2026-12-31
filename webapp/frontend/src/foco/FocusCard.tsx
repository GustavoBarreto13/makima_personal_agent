// O botão grande do foco no Hoje: a faixa inteira é o toque, e abre o relógio em tela cheia (`/foco`).
// Com um foco em andamento, mostra quanto falta no lugar do nome.

import { Icon } from '../design'
import { useLiveFocus } from '../focusBell/live'
import { useTimerPrefs } from '../focusBell/prefs'
import { useFocusClock } from '../pages/kaguya/components/FocusSession'
import { TimeDial } from '../pages/kaguya/components/TimeDial'
import type { FocusSession } from '../pages/kaguya/types'
import './foco.css'

export function FocusCard({ go }: { go: (href: string) => void }) {
  const session = useLiveFocus()
  const open = () => go('/foco')
  return session ? <Counting key={session.id} session={session} onOpen={open} /> : <Idle onOpen={open} />
}

// Parado, o disco mostra o último tempo usado: o mesmo em que o relógio gigante vai abrir.
function Idle({ onOpen }: { onOpen: () => void }) {
  const { minutes } = useTimerPrefs()
  return <Card left={minutes} phase="foco" title="Foco" text="Abrir o relógio gigante" onOpen={onOpen} />
}

function Counting({ session, onOpen }: { session: FocusSession; onOpen: () => void }) {
  const t = useFocusClock(session)
  if (t.left === 0) return <Idle onOpen={onOpen} /> // acabou, e o servidor ainda vai confirmar
  return <Card left={t.left} phase={t.phase} title={t.time} text={`${t.label} · abrir o relógio`} onOpen={onOpen} />
}

function Card({ left, phase, title, text, onOpen }: { left: number; phase: 'foco' | 'pausa'; title: string; text: string; onOpen: () => void }) {
  return (
    <button type="button" className="fo-card" onClick={onOpen}>
      <TimeDial left={left} phase={phase} />
      <span><b className="ds-num">{title}</b><small>{text}</small></span>
      <Icon name="right" size={24} />
    </button>
  )
}
