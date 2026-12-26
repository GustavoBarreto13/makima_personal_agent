// O programa do Windows pede para esta janela mostrar uma tela: clique num aviso, Registrar rápido ou mini janela.

import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { parseDeepLink } from '../lib/deepLink'
import { isDesktop } from './desktop'

/** Transforma o pedido em rota. Aceita link `makima://…` conhecido ou caminho do próprio site; o resto é recusado. */
export function desktopRoute(target: unknown): string | null {
  if (typeof target !== 'string') return null
  if (target.startsWith('makima://')) return parseDeepLink(target)
  // "//outro.com" e "/\\outro.com" viram outro site quando o navegador interpreta
  return /^\/(?![/\\])/.test(target) ? target : null
}

export function DesktopGo() {
  const navigate = useNavigate()
  useEffect(() => {
    if (!isDesktop()) return
    const go = (e: Event) => { const to = desktopRoute((e as CustomEvent).detail); if (to) navigate(to) }
    window.addEventListener('makima:go', go)
    return () => window.removeEventListener('makima:go', go)
  }, [navigate])
  return null
}
