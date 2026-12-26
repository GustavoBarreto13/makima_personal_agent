// Barra de baixo, busca e painel Registrar para as telas que ainda não usam o AppShell (Mai e Yato).
//
// Provisório: a tela antiga continua como é e recebe por cima uma moldura transparente do Design System. A barra só aparece
// no celular; no computador a moldura serve para a busca abrir com Ctrl+K, como nas outras telas.
// Sai quando os dois agentes migrarem de vez (tarefa 1200 na Kaguya).

import { useContext, useLayoutEffect, useState, type ReactNode } from 'react'
import { ConfirmHost, MobileNav, OverlayRootContext, ShellLayers, ToastHost, useHotkeys, useMobileNav } from './design'
import { useSearch } from './search/SearchProvider'

/** Tema da tela antiga (claro/escuro é escolha dela, não do app): a moldura copia para não destoar por cima. */
function useShellTheme(agent: string): string | undefined {
  const [theme, setTheme] = useState<string>()
  useLayoutEffect(() => {
    const shell = document.querySelector(`.${agent}-shell`)
    if (!shell) return
    const read = () => setTheme(shell.getAttribute('data-theme') ?? undefined)
    read()
    const watch = new MutationObserver(read)
    watch.observe(shell, { attributes: true, attributeFilter: ['data-theme'] })
    return () => watch.disconnect()
  }, [agent])
  return theme
}

function Overlay({ agent }: { agent: string }) {
  const [root, setRoot] = useState<HTMLDivElement | null>(null)
  const { open } = useSearch()
  const items = useMobileNav()
  useHotkeys([{ keys: 'mod+k', global: true, handler: (e) => { e.preventDefault(); open() } }])
  const layers = useContext(ShellLayers)
  const theme = useShellTheme(agent)
  return (
    <div className="ds-frame ds-overlay-frame" data-agent={agent} data-ds-theme={theme}>
      <div ref={setRoot} className="ds-app">
        <OverlayRootContext.Provider value={root}>
          <MobileNav items={items} />
          {layers}
          <ToastHost />
          <ConfirmHost />
        </OverlayRootContext.Provider>
      </div>
    </div>
  )
}

export function LegacyMobileFrame({ agent, children }: { agent: string; children: ReactNode }) {
  return <>{children}<Overlay agent={agent} /></>
}
