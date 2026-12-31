// O atalho do foco no topo de toda tela: um toque abre o relógio grande. Com um foco em andamento, mostra quanto falta.

import { useNavigate } from 'react-router-dom'
import { Button, IconButton } from '../design'
import { useLiveFocus } from '../focusBell/live'
import { useFocusClock } from '../pages/kaguya/components/FocusSession'
import type { FocusSession } from '../pages/kaguya/types'

export function FocusButton() {
  const session = useLiveFocus()
  const navigate = useNavigate()
  const open = () => navigate('/foco')
  return session ? <Counting key={session.id} session={session} onOpen={open} /> : <Idle onOpen={open} />
}

const Idle = ({ onOpen }: { onOpen: () => void }) => <IconButton icon="focus" label="Abrir o relógio do foco" onClick={onOpen} />

function Counting({ session, onOpen }: { session: FocusSession; onOpen: () => void }) {
  const t = useFocusClock(session)
  if (t.left === 0) return <Idle onOpen={onOpen} /> // acabou, e o servidor ainda vai confirmar
  return <Button size="sm" icon="focus" className="fo-pill ds-num" aria-label={`${t.label}: ${t.time} restantes. Abrir o relógio do foco`} title="Abrir o relógio do foco" onClick={onOpen}>{t.time}</Button>
}
