// Barra de baixo, busca e painel Registrar para as telas que ainda não usam o AppShell (Mai e Yato).
//
// Provisório: a tela antiga continua como é e, só no celular, recebe por cima uma moldura transparente do Design System.
// Sai quando os dois agentes migrarem de vez (tarefa 1200 na Kaguya).

import { useContext, useLayoutEffect, useState, type ReactNode } from 'react'
import { ConfirmHost, CommandPalette, MobileNav, OverlayRootContext, ShellLayers, ToastHost, useMobileNav } from './design'
import { useBreakpoint } from './design/headless/useBreakpoint'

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
  const [search, setSearch] = useState(false)
  const items = useMobileNav(search, () => setSearch(true))
  const layers = useContext(ShellLayers)
  const theme = useShellTheme(agent)
  return (
    <div className="ds-frame ds-overlay-frame" data-agent={agent} data-ds-theme={theme}>
      <div ref={setRoot} className="ds-app">
        <OverlayRootContext.Provider value={root}>
          <MobileNav items={items} />
          <CommandPalette open={search} onClose={() => setSearch(false)} />
          {layers}
          <ToastHost />
          <ConfirmHost />
        </OverlayRootContext.Provider>
      </div>
    </div>
  )
}

export function LegacyMobileFrame({ agent, children }: { agent: string; children: ReactNode }) {
  const phone = useBreakpoint() === 'sm'
  return <>{children}{phone ? <Overlay agent={agent} /> : <ToastHost />}</>
}
