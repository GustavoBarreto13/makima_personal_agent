// O relógio do foco em tela inteira, no endereço `/foco`: o disco ocupa tudo e o tempo aparece em números gigantes.
// Serve para ficar aberto na tela enquanto a pessoa trabalha. Um toque começa; o resto fica escondido até ela querer.

import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import '../design'
import { Button, Chip, ConfirmHost, ErrorState, IconButton, LoadingState, OverlayRootContext, ToastHost } from '../design'
import { readJSON } from '../design/core/ports'
import { useTheme } from '../design/headless/useTheme'
import { webStorage } from '../design/headless/web'
import { setTimerPrefs, timerPrefs, useTimerPrefs } from '../focusBell/prefs'
import { isNativeApp } from '../native/nativeAuth'
import { FocusCancelModal, focusName, FocusStartModal, lockPhone, SoundButton, useFocusClock } from '../pages/kaguya/components/FocusSession'
import { TimeDial } from '../pages/kaguya/components/TimeDial'
import { useFocusRun } from '../pages/kaguya/components/useFocusRun'
import type { FocusSession } from '../pages/kaguya/types'
import { DEFAULT_PREFS, type HomePrefs } from '../pages/makima/lib'
import { useFullScreen, useScreenOn } from './screen'
import '../pages/kaguya/kaguya.css'
import './foco.css'

/** Foco e pausa, em minutos. Outros tempos ficam em "Mais opções". */
const CHOICES = [[15, 5], [25, 5], [50, 10]] as const

export function FocusScreen() {
  useTheme() // claro ou escuro, como no resto do site
  const navigate = useNavigate()
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const full = useFullScreen()
  const { lock } = useTimerPrefs()
  const focus = useFocusRun()
  const { session, busy } = focus
  const [choice, setChoice] = useState<(typeof CHOICES)[number]>(CHOICES[1])
  const [more, setMore] = useState(false)
  const [quitting, setQuitting] = useState<number | null>(null) // minutos focados, enquanto pergunta o motivo
  const [suggest, setSuggest] = useState<{ label: string; href: string }>()
  useScreenOn(!!session && !session.paused_at)
  useEffect(() => { document.title = 'Foco · Makima' }, [])

  // Aberta direto por um atalho, não há tela anterior: vai para o Hoje.
  const leave = () => {
    full.exit()
    if (((window.history.state as { idx?: number } | null)?.idx ?? 0) > 0) navigate(-1)
    else navigate('/', { replace: true })
  }

  return (
    <div className="ds-frame" data-agent="kaguya">
      <div ref={setRoot} className="ds-app fo-app">
        <OverlayRootContext.Provider value={root}>
          <header className="fo-top">
            <IconButton icon="back" label="Voltar" size={20} onClick={leave} />
            <h1 className="ds-sr-only">Foco</h1>
            <SoundButton size={20} />
            {full.can && <IconButton icon={full.on ? 'zen-exit' : 'zen'} label={full.on ? 'Sair da tela cheia' : 'Tela cheia'} size={20} onClick={full.toggle} />}
          </header>
          {session ? (
            <Running session={session} busy={busy} onPause={() => void focus.pause(session)}
              onFinish={() => void focus.finish(session, (r) => setSuggest(r.suggest))} onQuit={setQuitting} />
          ) : session === undefined ? (
            <main className="fo-wait">{focus.failed ? <ErrorState onRetry={() => void focus.load()} /> : <LoadingState variant="stat" count={1} />}</main>
          ) : (
            <Face left={choice[0]} phase="foco" time={`${choice[0]}:00`}>
              <div className="fo-row" role="group" aria-label="Quanto tempo?">
                {CHOICES.map((c) => <Chip key={c[0]} on={c === choice} aria-pressed={c === choice} onClick={() => setChoice(c)}>{c[0]} min</Chip>)}
                {isNativeApp() && <Chip on={lock} aria-pressed={lock} onClick={() => setTimerPrefs({ lock: !lock })}>Travar o celular</Chip>}
              </div>
              <div className="fo-row">
                <Button variant="primary" icon="play" disabled={busy}
                  onClick={() => { setSuggest(undefined); void focus.start(choice[0], choice[1], (s) => { if (isNativeApp() && timerPrefs().lock) void lockPhone(s) }) }}>Começar</Button>
                <Button variant="ghost" onClick={() => setMore(true)}>Mais opções</Button>
              </div>
              {suggest && <Button size="sm" onClick={() => navigate(suggest.href)}>{suggest.label}</Button>}
            </Face>
          )}
          {more && <FocusStartModal onClose={() => setMore(false)} onStarted={() => { setSuggest(undefined); void focus.load() }} />}
          {session && quitting !== null && <FocusCancelModal sessionId={session.id} elapsedMin={quitting} onClose={() => setQuitting(null)} onCancelled={() => { setQuitting(null); focus.cancelled(session) }} />}
          <ToastHost />
          <ConfirmHost />
        </OverlayRootContext.Provider>
      </div>
    </div>
  )
}

function Running({ session, busy, onPause, onFinish, onQuit }: { session: FocusSession; busy: boolean; onPause: () => void; onFinish: () => void; onQuit: (min: number) => void }) {
  const t = useFocusClock(session)
  // Quem pediu para o Hoje esconder os detalhes não quer o nome da tarefa em letra grande.
  const [hide] = useState(() => readJSON<HomePrefs>(webStorage, 'ds:prefs:makima', DEFAULT_PREFS).discreet)
  return (
    <Face left={t.left} phase={t.phase} time={t.time} label={t.label} name={hide || !(session.task_id || session.habit_id || session.activity) ? undefined : focusName(session)}>
      <div className="fo-row">
        <Button variant="primary" icon={session.paused_at ? 'play' : 'pause'} disabled={busy} onClick={onPause}>{session.paused_at ? 'Retomar' : 'Pausar'}</Button>
        <Button icon="check" disabled={busy} onClick={onFinish}>Concluir</Button>
        {isNativeApp() && t.phase === 'foco' && <IconButton icon="blocked" label="Travar o celular neste foco" size={20} onClick={() => void lockPhone(session)} />}
        {/* Na pausa a árvore já é da pessoa: não há do que desistir. */}
        {t.phase === 'foco' && <IconButton icon="close" label="Desistir" size={20} disabled={busy} onClick={() => onQuit(t.elapsedMin)} />}
      </div>
    </Face>
  )
}

/** O disco de um lado e o tempo do outro; em pé, um embaixo do outro. Sem `label`, o foco ainda não começou. */
function Face({ left, phase, time, label, name, children }: { left: number; phase: 'foco' | 'pausa'; time: string; label?: string; name?: string; children: ReactNode }) {
  return (
    <main className="fo-face">
      <TimeDial left={left} phase={phase} numbers giant />
      <div className="fo-side">
        {label && <p className="fo-label">{label}</p>}
        {/* A letra encolhe quando o tempo tem mais algarismos (120:00), para nunca passar da coluna. */}
        <b className="fo-clock ds-num" style={{ '--fo-chars': time.length } as CSSProperties} role="timer" aria-label={label ? `${label}: ${time} restantes` : `${time} de foco`}>{time}</b>
        {name && <p className="fo-name">{name}</p>}
        {children}
      </div>
    </main>
  )
}
