// Tela de bloqueio do app Android.
//
// Ao abrir o app (e ao voltar depois de um tempo em segundo plano) cobrimos tudo com esta tela e pedimos a digital, o rosto
// ou o código da Makima (spec 100). O conteúdo de baixo fica montado (só coberto), então nada que estava aberto se perde.

import { useCallback, useEffect, useRef, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { App as CapApp } from '@capacitor/app'
import { isNativeApp } from './nativeAuth'
import { shouldLock } from './appLockRules'
import { routeAgent } from './privacy'
import { isAsking, isProtected, openArea, setAppLocked } from './protection'
import { setVaultLocked } from '../offline/boot'
import { LockFrame, Unlock } from './Unlock'

/** Cobre o app e pede a trava. Renderiza nada no site. */
export function AppLock() {
  const native = isNativeApp()
  const [locked, setLocked] = useState(native) // abre bloqueado: nada aparece antes do desbloqueio
  const backgroundedAt = useRef<number | null>(null)
  const { pathname } = useLocation()
  const here = useRef(pathname)
  here.current = pathname

  // Volta do segundo plano: bloqueia se ficou fora tempo suficiente.
  useEffect(() => {
    if (!native) return
    const sub = CapApp.addListener('appStateChange', ({ isActive }) => {
      if (isAsking()) return // o próprio pedido da digital alterna o estado do app
      const now = Date.now()
      if (!isActive) { backgroundedAt.current = now; return }
      const since = backgroundedAt.current
      backgroundedAt.current = null // cada ida ao segundo plano vale uma única vez
      if (shouldLock({ backgroundedAt: since, now })) { setAppLocked(true); setVaultLocked(true); setLocked(true) }
    })
    return () => { void sub.then((h) => h.remove()) }
  }, [native])

  const open = useCallback(() => {
    // A área que já está na tela abre junto: seria a mesma trava, duas vezes seguidas.
    const agent = routeAgent(here.current)
    if (agent && isProtected(agent)) openArea(agent)
    setAppLocked(false)
    setVaultLocked(false)
    setLocked(false)
  }, [])

  if (!native || !locked) return null
  return <LockFrame label="Makima bloqueada"><Unlock title="Makima bloqueada" onOpen={open} /></LockFrame>
}
