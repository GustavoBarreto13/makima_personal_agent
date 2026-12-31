// O relógio do foco em tela inteira, no endereço `/foco`: o disco ocupa tudo e o tempo aparece em números gigantes.
// Serve para ficar aberto na tela enquanto a pessoa trabalha. Um toque começa; o resto fica escondido até ela querer.

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import '../design'
import { Button, Chip, ConfirmHost, ErrorState, IconButton, LoadingState, OverlayRootContext, ToastHost } from '../design'
import { readJSON } from '../design/core/ports'
import { useTheme } from '../design/headless/useTheme'
import { webStorage } from '../design/headless/web'
import { setTimerPrefs, timerPrefs, useTimerPrefs } from '../focusBell/prefs'
import { isNativeApp } from '../native/nativeAuth'
import { FocusCancelModal, focusName, FocusStartModal, lockPhone, SoundButton, useFocusClock } from '../pages/kaguya/components/FocusSession'
import { useFocusRun } from '../pages/kaguya/components/useFocusRun'
import type { FocusSession } from '../pages/kaguya/types'
import { DEFAULT_PREFS, type HomePrefs } from '../pages/makima/lib'
import { useFullScreen, useScreenOn } from './screen'
import { TurnDial } from './TurnDial'
import '../pages/kaguya/kaguya.css'
import './foco.css'

/** Atalhos, em minutos. Qualquer outro tempo sai girando o disco. */
const CHOICES = [15, 25, 50]
/** Foco longo pede pausa maior. */
const pauseFor = (min: number) => (min >= 50 ? 10 : 5)

export function FocusScreen() {
  useTheme() // claro ou escuro, como no resto do site
  const navigate = useNavigate()
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const full = useFullScreen()
  const { lock, minutes } = useTimerPrefs()
  const focus = useFocusRun()
  const { session, busy } = focus
  // O relógio abre no último tempo usado. O que a pessoa gira só passa a valer como "último" quando o foco começa.
  const [turned, setTurned] = useState<number>()
  const choice = turned ?? minutes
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
            <Running key={session.id} session={session} busy={busy} onDuration={(min) => focus.setDuration(session, min)} onPause={() => void focus.pause(session)}
              onFinish={() => void focus.finish(session, (r) => setSuggest(r.suggest))} onQuit={setQuitting} />
          ) : session === undefined ? (
            <main className="fo-wait">{focus.failed ? <ErrorState onRetry={() => void focus.load()} /> : <LoadingState variant="stat" count={1} />}</main>
          ) : (
            <Face time={`${choice}:00`} dial={<TurnDial left={choice} disabled={busy} tap onTurn={(min) => setTurned(Math.round(min))} />}>
              <p className="fo-hint">Gire o relógio para escolher o tempo.</p>
              <div className="fo-row" role="group" aria-label="Quanto tempo?">
                {CHOICES.map((c) => <Chip key={c} on={c === choice} aria-pressed={c === choice} onClick={() => setTurned(c)}>{c} min</Chip>)}
                {isNativeApp() && <Chip on={lock} aria-pressed={lock} onClick={() => setTimerPrefs({ lock: !lock })}>Travar o celular</Chip>}
              </div>
              <div className="fo-row">
                <Button variant="primary" icon="play" disabled={busy}
                  onClick={() => { setSuggest(undefined); void focus.start(choice, pauseFor(choice), (s) => { setTimerPrefs({ minutes: choice }); setTurned(undefined); if (isNativeApp() && timerPrefs().lock) void lockPhone(s) }) }}>Começar</Button>
                <Button variant="ghost" onClick={() => setMore(true)}>Mais opções</Button>
              </div>
              {suggest && <Button size="sm" onClick={() => navigate(suggest.href)}>{suggest.label}</Button>}
            </Face>
          )}
          {more && <FocusStartModal onClose={() => setMore(false)} onStarted={() => { setSuggest(undefined); setTurned(undefined); void focus.load() }} />}
          {session && quitting !== null && <FocusCancelModal sessionId={session.id} elapsedMin={quitting} onClose={() => setQuitting(null)} onCancelled={() => { setQuitting(null); focus.cancelled(session) }} />}
          <ToastHost />
          <ConfirmHost />
        </OverlayRootContext.Provider>
      </div>
    </div>
  )
}

function Running({ session, busy, onDuration, onPause, onFinish, onQuit }: { session: FocusSession; busy: boolean; onDuration: (min: number) => Promise<void>; onPause: () => void; onFinish: () => void; onQuit: (min: number) => void }) {
  // Duração total enquanto a pessoa gira o disco. O relógio já mostra como vai ficar; só grava quando ela solta.
  const [draft, setDraft] = useState<number>()
  const planned = draft ?? session.duration_planned_min
  const t = useFocusClock({ ...session, duration_planned_min: planned })
  const elapsed = planned - t.left // minutos que já passaram; só vale antes da pausa
  // O valor de agora, para quem solta o disco logo depois do último movimento.
  const last = useRef<number | undefined>(undefined)
  const turn = (left: number) => { last.current = Math.max(Math.floor(elapsed) + 1, Math.round(elapsed + left)); setDraft(last.current) }
  const drop = () => {
    const min = last.current
    last.current = undefined
    if (min === undefined || min === session.duration_planned_min) { setDraft(undefined); return }
    void onDuration(min).finally(() => setDraft(undefined))
  }
  // Quem pediu para o Hoje esconder os detalhes não quer o nome da tarefa em letra grande.
  const [hide] = useState(() => readJSON<HomePrefs>(webStorage, 'ds:prefs:makima', DEFAULT_PREFS).discreet)
  return (
    <Face dial={<TurnDial left={t.left} phase={t.phase} disabled={busy || t.phase === 'pausa'} onTurn={turn} onDone={drop} />} time={t.time} label={t.label} name={hide || !(session.task_id || session.habit_id || session.activity) ? undefined : focusName(session)}>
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
function Face({ dial, time, label, name, children }: { dial: ReactNode; time: string; label?: string; name?: string; children: ReactNode }) {
  return (
    <main className="fo-face">
      {dial}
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
