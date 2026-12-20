// Roteador de teste dos shells: abre o agente na rota que o teste pôs em `window.location.hash`
// (ex.: '#livro/12' → /frieren/livro/12) e espelha de volta a rota atual no hash do jsdom.
//
// Os shells leem a rota do React Router (useShellRoute), que não toca em `window.location`. Os testes
// antigos descrevem a tela pelo hash; este roteador mantém esse vocabulário, então eles continuam
// afirmando `window.location.hash` sem saber que a URL real é limpa.

import { useEffect, type ReactNode } from 'react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { subFromPath } from './headless/useShellRoute'

/** Espelha a rota do roteador no hash do jsdom (somente leitura para os testes). */
function HashMirror({ base }: { base: string }) {
  const { pathname, hash } = useLocation()
  useEffect(() => {
    const sub = subFromPath(pathname, base) || hash.replace(/^[#/]+/, '')
    const { pathname: p, search } = window.location
    window.history.replaceState(window.history.state, '', `${p}${search}${sub ? `#${sub}` : ''}`)
  }, [pathname, hash, base])
  return null
}

/**
 * Roteador de teste de um shell.
 *
 * @param base - Rota do agente (ex.: '/frieren').
 */
export function ShellRouter({ base, children }: { base: string; children: ReactNode }) {
  return (
    <MemoryRouter initialEntries={[`${base}${window.location.hash}`]}>
      <HashMirror base={base} />
      {children}
    </MemoryRouter>
  )
}
