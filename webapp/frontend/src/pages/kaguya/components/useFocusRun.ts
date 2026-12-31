// O foco em andamento e o que dá para fazer com ele. Serve às telas que são só o timer: a janela pequena e o relógio grande.
// O tempo é do servidor, então fechar a tela não para nada.

import { useCallback, useEffect, useRef, useState } from 'react'
import { dismissToast, toast } from '../../../design'
import { onFocusMessage } from '../../../focusBell/bell'
import { kaguyaApi } from '../api'
import type { FinishFocusResult, FocusSession } from '../types'
import { toastFocusEnded, togglePause } from './FocusSession'

/** De quanto em quanto tempo confere se outro aparelho mudou a sessão. */
const REFRESH_MS = 15_000
const why = (e: unknown) => (e instanceof Error && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não deu certo agora. Tente de novo.')

export function useFocusRun() {
  /** `undefined` = ainda carregando; `null` = nenhum foco em andamento. */
  const [session, setSession] = useState<FocusSession | null>()
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)

  /** O aviso "Foco começou". Some quando o foco termina: o Desfazer dele já não serviria. */
  const started = useRef(0)

  const load = useCallback(async () => {
    try { setSession(await kaguyaApi.focus.active()); setFailed(false) } catch { setFailed(true) }
  }, [])
  useEffect(() => {
    void load()
    const now = () => void load()
    const timer = setInterval(now, REFRESH_MS)
    window.addEventListener('focus', now)
    // Mudou em outra parte da página ou em outra janela: não espera os 15 segundos.
    const leave = onFocusMessage((m) => { if (m === 'changed') now() })
    return () => { clearInterval(timer); window.removeEventListener('focus', now); leave() }
  }, [load])

  const run = async (action: () => Promise<void>) => {
    if (busy) return // toque duplo
    setBusy(true)
    try { await action() } catch (e) { toast(why(e), { tone: 'error' }); void load() } finally { setBusy(false) }
  }

  return {
    session, setSession, failed, busy, load,
    /** Começa um foco avulso, sem mudar a duração de costume. `onStarted` recebe a sessão criada. */
    start: (focus: number, pause: number, onStarted?: (s: FocusSession) => void) => run(async () => {
      const s = await kaguyaApi.focus.start({ focus_min: focus, break_min: pause, remember: false })
      setSession(s)
      started.current = toast('Foco começou', { undo: () => void run(async () => { await kaguyaApi.focus.discard(s.id); setSession(null) }) })
      onStarted?.(s)
    }),
    pause: (s: FocusSession) => run(async () => { const next = await togglePause(s); if (next) setSession(next) }),
    /** `onDone` recebe a resposta, que pode sugerir registrar o que foi feito. */
    finish: (s: FocusSession, onDone?: (r: FinishFocusResult) => void) => run(async () => {
      const r = await kaguyaApi.focus.finish(s.id)
      setSession(null)
      dismissToast(started.current)
      toastFocusEnded('Sessão concluída.', s.id, r.session.check_in_before, setSession)
      onDone?.(r)
    }),
    /** Depois que a pessoa desistiu, na janela que pergunta o motivo. */
    cancelled: (s: FocusSession) => { dismissToast(started.current); toastFocusEnded('Foco encerrado.', s.id, null, setSession); setSession(null) },
  }
}
