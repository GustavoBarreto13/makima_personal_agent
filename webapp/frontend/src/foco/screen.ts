// A tela do aparelho enquanto o relógio está aberto: tela cheia no computador e tela sempre acesa durante o foco.

import { useCallback, useEffect, useState } from 'react'
import { keepScreenOn } from '../native/focusNotice'
import { isNativeApp } from '../native/nativeAuth'

/** Tela cheia do navegador. `can` é falso onde ela não existe, ou no app, que já ocupa a tela toda. */
export function useFullScreen() {
  const [on, setOn] = useState(() => !!document.fullscreenElement)
  useEffect(() => {
    const read = () => setOn(!!document.fullscreenElement)
    document.addEventListener('fullscreenchange', read)
    return () => document.removeEventListener('fullscreenchange', read)
  }, [])
  const exit = useCallback(() => { if (document.fullscreenElement) void document.exitFullscreen().catch(() => {}) }, [])
  const toggle = useCallback(() => {
    if (document.fullscreenElement) exit()
    else void document.documentElement.requestFullscreen().catch(() => {})
  }, [exit])
  return { can: !isNativeApp() && !!document.fullscreenEnabled, on, toggle, exit }
}

/** Não deixa a tela apagar enquanto `on`. Se o aparelho recusar (bateria fraca), o foco segue igual. */
export function useScreenOn(on: boolean): void {
  useEffect(() => {
    if (!on) return
    if (isNativeApp()) { keepScreenOn(true); return () => keepScreenOn(false) }
    let held: WakeLockSentinel | undefined
    let over = false
    // O navegador solta o pedido quando a aba some; ao voltar, é preciso pedir de novo.
    const ask = () => {
      if (document.visibilityState !== 'visible') return
      void navigator.wakeLock?.request('screen').then((w) => { if (over) void w.release(); else held = w }, () => {})
    }
    ask()
    document.addEventListener('visibilitychange', ask)
    return () => { over = true; document.removeEventListener('visibilitychange', ask); void held?.release().catch(() => {}) }
  }, [on])
}
