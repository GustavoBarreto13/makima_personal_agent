// O foco em andamento e o que dá para fazer com ele. Serve às telas que são só o timer: a janela pequena e o relógio grande.
// O tempo é do servidor, então fechar a tela não para nada.

import { useCallback, useEffect, useRef, useState } from 'react'
import { dismissToast, toast } from '../../../design'
import { onFocusMessage } from '../../../focusBell/bell'
import { kaguyaApi } from '../api'
import type { FinishFocusResult, FocusSession } from '../types'
import { endedText, toastFocusEnded, togglePause } from './FocusSession'

/** Quanto tempo o aviso da mudança de tempo fica na tela. */
const NOTE_MS = 6_000
/** De quanto em quanto tempo confere se outro aparelho mudou a sessão. */
const REFRESH_MS = 15_000
// `TypeError` é o navegador sem internet, e a mensagem dele vem em inglês.
const why = (e: unknown) => (e instanceof Error && !(e instanceof TypeError) && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não deu certo agora. Tente de novo.')

export function useFocusRun() {
  /** `undefined` = ainda carregando; `null` = nenhum foco em andamento. */
  const [session, setSession] = useState<FocusSession | null>()
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState(false)

  /** Avisos do foco em andamento ("Foco começou", mudança de tempo). Somem quando ele termina: o Desfazer deles já não serviria. */
  const notes = useRef<number[]>([])
  /** O aviso da mudança de tempo que está na tela, com a duração de antes dela e a hora em que ele some. */
  const resized = useRef<{ note: number; from: number; until: number } | null>(null)
  const clearNotes = () => { notes.current.forEach(dismissToast); notes.current = [] }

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
      notes.current.push(toast('Foco começou', { undo: () => void run(async () => { await kaguyaApi.focus.discard(s.id); setSession(null) }) }))
      onStarted?.(s)
    }),
    /** Liga o cronômetro, que conta para cima. `name` = o que a pessoa vai fazer, se ela quiser dizer. */
    startUp: (name: string, onStarted?: () => void) => run(async () => {
      const s = await kaguyaApi.focus.start({ count_up: true, activity: name ? { kind: 'free', ref: name } : null })
      setSession(s)
      notes.current.push(toast('Cronômetro ligado', { undo: () => void run(async () => { await kaguyaApi.focus.discard(s.id); setSession(null) }) }))
      onStarted?.()
    }),
    /** Joga fora a contagem do cronômetro. Não pergunta motivo: parar de medir não é desistir de nada. */
    dropUp: (s: FocusSession, onBack?: () => void) => run(async () => {
      await kaguyaApi.focus.cancel(s.id)
      setSession(null)
      clearNotes()
      toastFocusEnded('Contagem descartada.', s.id, null, (old) => { setSession(old); onBack?.() })
    }),
    pause: (s: FocusSession) => run(async () => { const next = await togglePause(s); if (next) setSession(next) }),
    /**
     * Troca a duração total do foco em andamento. Vários ajustes seguidos dividem um aviso só, para não cobrir o disco: o
     * Desfazer volta ao tempo de antes do primeiro. Se ele falhar, continua na tela para tentar de novo.
     */
    setDuration: (s: FocusSession, min: number) => run(async () => {
      const next = await kaguyaApi.focus.setDuration(s.id, min)
      const shown = resized.current && Date.now() < resized.current.until ? resized.current : null
      const from = shown?.from ?? s.duration_planned_min
      setSession(next)
      if (shown) dismissToast(shown.note)
      const forget = () => { resized.current = null }
      const back = () => {
        forget()
        void kaguyaApi.focus.setDuration(s.id, from).then(
          (old) => { setSession(old); toast('O tempo voltou ao que era.') },
          (e) => { notes.current.push(toast(why(e), { tone: 'error', undo: back })) },
        )
      }
      const note = toast('Tempo do foco alterado', { duration: NOTE_MS, undo: back, onClose: forget })
      resized.current = { note, from, until: Date.now() + NOTE_MS }
      notes.current.push(note)
    }),
    /** `onDone` recebe a resposta, que pode sugerir registrar o que foi feito. */
    finish: (s: FocusSession, onDone?: (r: FinishFocusResult) => void) => run(async () => {
      const r = await kaguyaApi.focus.finish(s.id)
      setSession(null)
      clearNotes()
      toastFocusEnded(endedText(s, r.session.duration_focused_min), s.id, r.session.check_in_before, setSession)
      onDone?.(r)
    }),
    /** Depois que a pessoa desistiu, na janela que pergunta o motivo. */
    cancelled: (s: FocusSession) => { clearNotes(); toastFocusEnded('Foco encerrado.', s.id, null, setSession); setSession(null) },
  }
}
