// O vigia do foco: um por janela, na raiz do site, para o sinal tocar em qualquer tela (spec 111).
// Também guarda o foco em andamento para o botão do topo. No app Android ele não toca: quem toca lá é o alarme do sistema, que funciona até com o app fechado.

import { useCallback, useEffect, useState } from 'react'
import { dismissToast, toast } from '../design'
import { isNativeApp } from '../native/nativeAuth'
import { kaguyaApi } from '../pages/kaguya/api'
import type { FocusSession } from '../pages/kaguya/types'
import { endsOf, LATE_MS, onFocusMessage, playBell, prepareBell, ringOnce, stopBell } from './bell'
import { setLiveFocus } from './live'
import { timerPrefs, type End } from './prefs'

const SAY: Record<End, string> = { foco: 'O foco acabou.', pausa: 'A pausa acabou.' }
/** Um pouco antes do fim, confere se outro aparelho mudou o foco. */
const CHECK_MS = 5_000
/** O aviso escrito dura mais que o som. */
const SHOWN_MS = 45_000

let shown = 0
function say(end: End, action?: { label: string; run: () => void }) {
  dismissToast(shown)
  shown = toast(SAY[end], { duration: SHOWN_MS, action, onClose: stopBell })
}

async function ring(session: FocusSession, end: End, at: number): Promise<void> {
  if (!timerPrefs().sound) { say(end); return }
  say(end, { label: 'Parar', run: stopBell })
  if (await ringOnce(`${session.id}:${end}:${at}`, end) !== 'blocked') return
  // O toque neste botão é a permissão que o navegador pede.
  say(end, { label: 'Ativar som', run: () => void playBell(end).catch(() => toast('O som não tocou neste navegador.', { tone: 'error' })) })
}

export function FocusBell() {
  const [session, setSession] = useState<FocusSession | null>(null)
  const load = useCallback(async () => {
    // Sem resposta, valem as horas que já estavam marcadas.
    try { const s = await kaguyaApi.focus.active(); setSession(s); setLiveFocus(s) } catch { /* tenta de novo na próxima mudança */ }
  }, [])
  const off = isNativeApp()

  useEffect(() => {
    const back = () => { if (document.visibilityState === 'visible') void load() }
    void load()
    document.addEventListener('visibilitychange', back)
    window.addEventListener('focus', back)
    const leave = onFocusMessage((m) => { if (m === 'changed') void load(); else dismissToast(shown) })
    return () => { document.removeEventListener('visibilitychange', back); window.removeEventListener('focus', back); leave() }
  }, [load])

  // Um cronômetro por fim. Um único `setTimeout` não é atrasado em aba escondida, ao contrário de um que se repete.
  useEffect(() => {
    if (off || !session) return
    const now = Date.now()
    const timers = endsOf(session, now).flatMap(({ end, at }) => {
      prepareBell(end)
      const wait = at - now
      const fire = setTimeout(() => { if (Date.now() - at < LATE_MS) void ring(session, end, at) }, wait)
      return wait > CHECK_MS ? [fire, setTimeout(() => void load(), wait - CHECK_MS)] : [fire]
    })
    return () => timers.forEach(clearTimeout)
  }, [load, off, session])

  return null
}
