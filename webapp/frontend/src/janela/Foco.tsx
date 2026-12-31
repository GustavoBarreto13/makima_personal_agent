// Foco em janela pequena: a mesma sessão do site e do celular. O tempo é do servidor, então fechar a janela não para nada.

import { useState } from 'react'
import { Button, Chip, ErrorState, IconButton, LoadingState } from '../design'
import { FocusCancelModal, focusName, SoundButton, useFocusClock } from '../pages/kaguya/components/FocusSession'
import { TimeDial } from '../pages/kaguya/components/TimeDial'
import { useFocusRun } from '../pages/kaguya/components/useFocusRun'
import type { FocusSession } from '../pages/kaguya/types'
import '../pages/kaguya/kaguya.css'

/** Foco e pausa, em minutos. */
const CHOICES = [[15, 5], [25, 5], [50, 10]] as const

/** `discreet` = não mostra em que a pessoa está focando (widget da área de trabalho). */
export function Foco({ discreet = false }: { discreet?: boolean }) {
  const focus = useFocusRun()
  const { session, busy } = focus
  const [choice, setChoice] = useState<(typeof CHOICES)[number]>(CHOICES[1])
  const [quitting, setQuitting] = useState(0) // minutos focados, enquanto pergunta o motivo

  // Uma falha depois de carregar não tira o relógio da tela.
  if (session === undefined) return focus.failed ? <ErrorState onRetry={() => void focus.load()} /> : <LoadingState variant="stat" count={1} />
  if (!session) {
    return (
      <div className="jn-focus">
        <TimeDial left={choice[0]} phase="foco" numbers />
        <div className="jn-row" role="group" aria-label="Quanto tempo?">{CHOICES.map((c) => <Chip key={c[0]} on={c === choice} onClick={() => setChoice(c)}>{c[0]} min</Chip>)}</div>
        <div className="jn-row">
          <Button variant="primary" icon="play" disabled={busy} onClick={() => void focus.start(choice[0], choice[1])}>Começar</Button>
          <SoundButton />
        </div>
      </div>
    )
  }
  return <>
    <Running session={session} busy={busy} discreet={discreet}
      onPause={() => void focus.pause(session)}
      onFinish={() => void focus.finish(session)}
      onQuit={(min) => (session.count_up ? void focus.dropUp(session) : setQuitting(min + 1))} />
    {quitting > 0 && <FocusCancelModal sessionId={session.id} elapsedMin={quitting - 1} onClose={() => setQuitting(0)} onCancelled={() => focus.cancelled(session)} />}
  </>
}

function Running({ session, busy, discreet, onPause, onFinish, onQuit }: { session: FocusSession; busy: boolean; discreet: boolean; onPause: () => void; onFinish: () => void; onQuit: (min: number) => void }) {
  const t = useFocusClock(session)
  return (
    <div className="jn-focus">
      <TimeDial left={t.left} phase={t.phase} numbers />
      <div className="jn-time">
        <b className="jn-clock ds-num" role="timer" aria-label={t.said}>{t.time}</b>
        <span>{t.label}</span>
        {!t.up && <SoundButton />}
      </div>
      {!discreet && <p>{[focusName(session), session.project_title].filter(Boolean).join(' · ')}</p>}
      <div className="jn-row">
        <Button variant="primary" icon={session.paused_at ? 'play' : 'pause'} disabled={busy} onClick={onPause}>{session.paused_at ? 'Retomar' : 'Pausar'}</Button>
        <Button icon="check" disabled={busy} onClick={onFinish}>Concluir</Button>
        {t.phase === 'foco' && <IconButton icon="close" label={t.up ? 'Descartar' : 'Desistir'} disabled={busy} onClick={() => onQuit(t.elapsedMin)} />}
      </div>
    </div>
  )
}
