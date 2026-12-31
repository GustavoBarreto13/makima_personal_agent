// O relógio do foco em tela inteira, no endereço `/foco`: o disco ocupa tudo e o tempo aparece em números gigantes.
// Serve para ficar aberto na tela enquanto a pessoa trabalha. Um toque começa; o resto fica escondido até ela querer.
// O Timer conta para trás, até um fim. O Cronômetro conta para cima, para a pessoa saber quanto tempo leva em alguma coisa.

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import '../design'
import { Button, Chip, ConfirmHost, ErrorState, IconButton, Input, LoadingState, OverlayRootContext, SegmentedControl, ToastHost } from '../design'
import { readJSON } from '../design/core/ports'
import { useTheme } from '../design/headless/useTheme'
import { webStorage } from '../design/headless/web'
import { setTimerPrefs, timerPrefs, useTimerPrefs } from '../focusBell/prefs'
import { isNativeApp } from '../native/nativeAuth'
import { FocusCancelModal, focusName, FocusStartModal, lockPhone, SoundButton, useFocusClock } from '../pages/kaguya/components/FocusSession'
import { TimeDial } from '../pages/kaguya/components/TimeDial'
import { useFocusRun } from '../pages/kaguya/components/useFocusRun'
import { kaguyaApi } from '../pages/kaguya/api'
import { fmtMinutes } from '../pages/kaguya/lib/taskView'
import type { FocusSession, TimedThing } from '../pages/kaguya/types'
import { DEFAULT_PREFS, type HomePrefs } from '../pages/makima/lib'
import { useFullScreen, useScreenOn } from './screen'
import { TurnDial } from './TurnDial'
import '../pages/kaguya/kaguya.css'
import './foco.css'

/** Atalhos, em minutos. Qualquer outro tempo sai girando o disco. */
const CHOICES = [15, 25, 50]
/** Foco longo pede pausa maior. */
const pauseFor = (min: number) => (min >= 50 ? 10 : 5)

type Mode = 'timer' | 'up'
const MODES: { value: Mode; label: string }[] = [{ value: 'timer', label: 'Timer' }, { value: 'up', label: 'Cronômetro' }]
/** O tempo em que o cronômetro parou. Fica na tela, porque um aviso some antes de a pessoa olhar. */
interface Took { time: string; left: number; name?: string }
/** Quem pediu para o Hoje esconder os detalhes não quer nomes em letra grande. */
const discreet = () => readJSON<HomePrefs>(webStorage, 'ds:prefs:makima', DEFAULT_PREFS).discreet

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
  const [mode, setMode] = useState<Mode>('timer')
  const [took, setTook] = useState<Took>()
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
            {/* O cronômetro não tem fim, então não tem som. */}
            {!(session ? session.count_up : mode === 'up') && <SoundButton size={20} />}
            {full.can && <IconButton icon={full.on ? 'zen-exit' : 'zen'} label={full.on ? 'Sair da tela cheia' : 'Tela cheia'} size={20} onClick={full.toggle} />}
          </header>
          {session ? (
            <Running key={session.id} session={session} busy={busy} onDuration={(min) => focus.setDuration(session, min)} onPause={() => void focus.pause(session)}
              onFinish={(now) => void focus.finish(session, (r) => { setSuggest(r.suggest); if (session.count_up) { setTook(now); setMode('up') } })}
              onQuit={(min) => { if (session.count_up) { setMode('up'); setTook(undefined); void focus.dropUp(session) } else setQuitting(min) }} />
          ) : session === undefined ? (
            <main className="fo-wait">{focus.failed ? <ErrorState onRetry={() => void focus.load()} /> : <LoadingState variant="stat" count={1} />}</main>
          ) : mode === 'up' ? (
            <Stopwatch busy={busy} took={took} onMode={setMode} onAgain={() => { setTook(undefined); setSuggest(undefined) }}
              onStart={(name) => { setSuggest(undefined); void focus.startUp(name, () => setTook(undefined)) }}>
              {suggest && <Button size="sm" onClick={() => navigate(suggest.href)}>{suggest.label}</Button>}
            </Stopwatch>
          ) : (
            <Face time={`${choice}:00`} dial={<TurnDial left={choice} disabled={busy} tap onTurn={(min) => setTurned(Math.round(min))} />}>
              <SegmentedControl className="fo-mode" label="Como contar" value={mode} onChange={setMode} options={MODES} />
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

function Running({ session, busy, onDuration, onPause, onFinish, onQuit }: { session: FocusSession; busy: boolean; onDuration: (min: number) => Promise<void>; onPause: () => void; /** Recebe o tempo mostrado na hora do toque. */ onFinish: (now: Took) => void; onQuit: (min: number) => void }) {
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
  const [hide] = useState(discreet)
  const name = hide || !(session.task_id || session.habit_id || session.activity) ? undefined : focusName(session)
  // O disco do cronômetro só mostra: não há duração para mudar girando.
  const dial = t.up ? <TimeDial left={t.left} phase="foco" numbers giant /> : <TurnDial left={t.left} phase={t.phase} disabled={busy || t.phase === 'pausa'} onTurn={turn} onDone={drop} />
  return (
    <Face dial={dial} time={t.time} label={t.label} said={t.said} name={name}>
      <div className="fo-row">
        <Button variant="primary" icon={session.paused_at ? 'play' : 'pause'} disabled={busy} onClick={onPause}>{session.paused_at ? 'Retomar' : 'Pausar'}</Button>
        <Button icon="check" disabled={busy} onClick={() => onFinish({ time: t.time, left: t.left, name })}>Concluir</Button>
        {isNativeApp() && !t.up && t.phase === 'foco' && <IconButton icon="blocked" label="Travar o celular neste foco" size={20} onClick={() => void lockPhone(session)} />}
        {/* Na pausa a árvore já é da pessoa: não há do que desistir. */}
        {t.phase === 'foco' && <IconButton icon="close" label={t.up ? 'Descartar' : 'Desistir'} size={20} disabled={busy} onClick={() => onQuit(t.elapsedMin)} />}
      </div>
    </Face>
  )
}

/** O cronômetro parado: o nome é opcional, e o que já foi medido aparece como "quanto costuma levar", sem comparar nada. */
function Stopwatch({ busy, took, onMode, onAgain, onStart, children }: { busy: boolean; took?: Took; onMode: (m: Mode) => void; /** Volta ao zero, para medir de novo. */ onAgain: () => void; onStart: (name: string) => void; children?: ReactNode }) {
  const [name, setName] = useState('')
  const [past, setPast] = useState<TimedThing[]>([])
  // Sem resposta, a lista só não aparece: dá para cronometrar do mesmo jeito.
  useEffect(() => { if (!discreet()) kaguyaApi.focus.timed().then(setPast, () => {}) }, [took])
  const start = () => { if (!busy) onStart(name.trim()) }
  const dial = <TimeDial left={took?.left ?? 0} phase="foco" numbers giant />
  // Acabou de concluir: só a resposta, sem formulário em volta.
  if (took) return (
    <Face time={took.time} label="Levou" said={`Levou ${took.time}`} name={took.name} dial={dial}>
      <div className="fo-row"><Button icon="refresh" onClick={onAgain}>Medir outra coisa</Button>{children}</div>
    </Face>
  )
  return (
    <Face time="00:00" said="Cronômetro zerado" dial={dial}>
      <SegmentedControl className="fo-mode" label="Como contar" value="up" onChange={onMode} options={MODES} />
      <Input className="fo-what" aria-label="O que você vai fazer? (opcional)" placeholder="O que você vai fazer? (opcional)" maxLength={100} value={name}
        onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) start() }} />
      {past.length > 0 && (
        <div className="fo-past" role="group" aria-label="Quanto você costuma levar">
          <p className="fo-hint">Quanto você costuma levar</p>
          <div className="fo-row">
            {past.map((p) => <Chip key={p.name} on={p.name === name} aria-pressed={p.name === name} onClick={() => setName(p.name)}><span className="fo-past-name">{p.name}</span> {fmtMinutes(p.minutes)}</Chip>)}
          </div>
        </div>
      )}
      <div className="fo-row"><Button variant="primary" icon="play" disabled={busy} onClick={start}>Começar</Button>{children}</div>
    </Face>
  )
}

/** O disco de um lado e o tempo do outro; em pé, um embaixo do outro. Sem `label`, o foco ainda não começou. */
function Face({ dial, time, label, said, name, children }: { dial: ReactNode; time: string; label?: string; /** O que o leitor de tela diz. */ said?: string; name?: string; children: ReactNode }) {
  return (
    <main className="fo-face">
      {dial}
      <div className="fo-side">
        {label && <p className="fo-label">{label}</p>}
        {/* A letra encolhe quando o tempo tem mais algarismos (120:00), para nunca passar da coluna. */}
        <b className="fo-clock ds-num" style={{ '--fo-chars': time.length } as CSSProperties} role="timer" aria-label={said ?? `${time} de foco`}>{time}</b>
        {name && <p className="fo-name">{name}</p>}
        {children}
      </div>
    </main>
  )
}
