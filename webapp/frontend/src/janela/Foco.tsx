// Foco em janela pequena: a mesma sessão do site e do celular. O tempo é do servidor, então fechar a janela não para nada.

import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { Button, Chip, ErrorState, IconButton, LoadingState, toast } from '../design'
import { kaguyaApi } from '../pages/kaguya/api'
import { FocusCancelModal, toastFocusEnded, togglePause, useFocusClock } from '../pages/kaguya/components/FocusSession'
import { FocusTree } from '../pages/kaguya/components/FocusTree'
import type { FocusSession } from '../pages/kaguya/types'
import '../pages/kaguya/kaguya.css'

/** De quanto em quanto tempo confere se outro aparelho mudou a sessão. */
const REFRESH_MS = 15_000
/** Foco e pausa, em minutos. */
const CHOICES = [[15, 5], [25, 5], [50, 10]] as const
/** Raio do anel, nas unidades do desenho (viewBox de 120). */
const RADIUS = 54
const why = (e: unknown) => (e instanceof Error && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não deu certo agora. Tente de novo.')

/** Anel do tempo: enche conforme o foco anda. `done` vai de 0 a 1. */
function Ring({ done, children }: { done: number; children: ReactNode }) {
  const length = 2 * Math.PI * RADIUS
  return (
    <div className="jn-ring">
      <svg viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r={RADIUS} />
        {/* Com zero, a ponta redonda ainda deixaria um pontinho. */}
        {done > 0 && <circle className="jn-ring-on" cx="60" cy="60" r={RADIUS} strokeDasharray={`${done * length} ${length}`} transform="rotate(-90 60 60)" />}
      </svg>
      <div>{children}</div>
    </div>
  )
}

/** `discreet` = não mostra em que a pessoa está focando (widget da área de trabalho). */
export function Foco({ discreet = false }: { discreet?: boolean }) {
  const [session, setSession] = useState<FocusSession | null>()
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
  const [choice, setChoice] = useState<(typeof CHOICES)[number]>(CHOICES[1])
  const [quitting, setQuitting] = useState(0) // minutos focados, enquanto pergunta o motivo

  const load = useCallback(async () => {
    try { setSession(await kaguyaApi.focus.active()); setFailed(false) } catch { setFailed(true) }
  }, [])
  useEffect(() => {
    void load()
    const timer = setInterval(() => void load(), REFRESH_MS)
    const now = () => void load()
    window.addEventListener('focus', now)
    return () => { clearInterval(timer); window.removeEventListener('focus', now) }
  }, [load])

  const run = async (action: () => Promise<void>) => {
    if (busy) return // toque duplo
    setBusy(true)
    try { await action() } catch (e) { toast(why(e), { tone: 'error' }); void load() } finally { setBusy(false) }
  }
  const start = (focus: number, pause: number) => run(async () => {
    const s = await kaguyaApi.focus.start({ focus_min: focus, break_min: pause, remember: false })
    setSession(s)
    toast('Foco começou', { undo: () => void run(async () => { await kaguyaApi.focus.discard(s.id); setSession(null) }) })
  })

  // Uma falha depois de carregar não tira o relógio da tela.
  if (session === undefined) return failed ? <ErrorState onRetry={() => void load()} /> : <LoadingState variant="stat" count={1} />
  if (!session) {
    return (
      <div className="jn-focus">
        {/* O botão mora dentro do anel: assim cabe na menor altura em que o widget já foi aberto. */}
        <Ring done={0}>
          <b className="jn-clock ds-num">{choice[0]}:00</b>
          <Button variant="primary" icon="play" disabled={busy} onClick={() => void start(choice[0], choice[1])}>Começar</Button>
        </Ring>
        <div className="jn-row" role="group" aria-label="Quanto tempo?">{CHOICES.map((c) => <Chip key={c[0]} on={c === choice} onClick={() => setChoice(c)}>{c[0]} min</Chip>)}</div>
      </div>
    )
  }
  return <>
    <Running session={session} busy={busy} discreet={discreet}
      onPause={() => run(async () => { const s = await togglePause(session); if (s) setSession(s) })}
      onFinish={() => run(async () => { const r = await kaguyaApi.focus.finish(session.id); setSession(null); toastFocusEnded('Sessão concluída.', session.id, r.session.check_in_before, setSession) })}
      onQuit={(min) => setQuitting(min + 1)} />
    {quitting > 0 && <FocusCancelModal sessionId={session.id} elapsedMin={quitting - 1} onClose={() => setQuitting(0)} onCancelled={() => { toastFocusEnded('Foco encerrado.', session.id, null, setSession); setSession(null) }} />}
  </>
}

function Running({ session, busy, discreet, onPause, onFinish, onQuit }: { session: FocusSession; busy: boolean; discreet: boolean; onPause: () => void; onFinish: () => void; onQuit: (min: number) => void }) {
  const t = useFocusClock(session)
  return (
    <div className="jn-focus">
      <Ring done={t.growth}>
        <FocusTree minutes={session.duration_planned_min} outcome={null} growth={t.growth} color={session.project_color ?? undefined} size={36} />
        <b className="jn-clock ds-num" role="timer" aria-label={`${t.label}: ${t.time} restantes`}>{t.time}</b>
        <span>{t.label}</span>
      </Ring>
      {!discreet && <p>{[session.task_title ?? session.habit_name ?? 'Foco avulso', session.project_title].filter(Boolean).join(' · ')}</p>}
      <div className="jn-row">
        <Button variant="primary" icon={session.paused_at ? 'play' : 'pause'} disabled={busy} onClick={onPause}>{session.paused_at ? 'Retomar' : 'Pausar'}</Button>
        <Button icon="check" disabled={busy} onClick={onFinish}>Concluir</Button>
        <IconButton icon="close" label="Desistir" disabled={busy} onClick={() => onQuit(t.elapsedMin)} />
      </div>
    </div>
  )
}
