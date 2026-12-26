// Foco em janela pequena: a mesma sessão do site e do celular. O tempo é do servidor, então fechar a janela não para nada.

import { useCallback, useEffect, useState } from 'react'
import { Button, ErrorState, LoadingState, toast } from '../design'
import { kaguyaApi } from '../pages/kaguya/api'
import { FocusCancelModal, toastFocusEnded, togglePause, useFocusClock } from '../pages/kaguya/components/FocusSession'
import { FocusTree } from '../pages/kaguya/components/FocusTree'
import type { FocusSession } from '../pages/kaguya/types'
import '../pages/kaguya/kaguya.css'

/** De quanto em quanto tempo confere se outro aparelho mudou a sessão. */
const REFRESH_MS = 15_000
/** Foco e pausa, em minutos. */
const CHOICES = [[15, 5], [25, 5], [50, 10]] as const
const why = (e: unknown) => (e instanceof Error && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não deu certo agora. Tente de novo.')

/** `discreet` = não mostra em que a pessoa está focando (widget da área de trabalho). */
export function Foco({ discreet = false }: { discreet?: boolean }) {
  const [session, setSession] = useState<FocusSession | null>()
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)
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
        <p>Quanto tempo?</p>
        <div className="jn-row">{CHOICES.map(([f, p]) => <Button key={f} disabled={busy} onClick={() => void start(f, p)}>{f} min</Button>)}</div>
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
      <FocusTree minutes={session.duration_planned_min} outcome={null} growth={t.growth} color={session.project_color ?? undefined} size={72} />
      <span className="ds-mono">{t.label}</span>
      <b className="jn-clock ds-num" role="timer" aria-label={`${t.label}: ${t.time} restantes`}>{t.time}</b>
      {!discreet && <p>{session.task_title ?? session.habit_name ?? 'Foco avulso'}</p>}
      <div className="jn-row">
        <Button variant="primary" icon={session.paused_at ? 'play' : 'pause'} disabled={busy} onClick={onPause}>{session.paused_at ? 'Retomar' : 'Pausar'}</Button>
        <Button icon="check" disabled={busy} onClick={onFinish}>Concluir</Button>
        <Button variant="ghost" disabled={busy} onClick={() => onQuit(t.elapsedMin)}>Desistir</Button>
      </div>
    </div>
  )
}
