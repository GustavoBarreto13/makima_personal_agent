// Liga a barra de baixo do celular às rotas do app (spec 097). O design/ só desenha; aqui mora o que cada botão faz e
// quando ele fica marcado. Também monta os itens globais do topo, o painel Registrar e a busca em todo AppShell.

import { useEffect, useMemo, useRef, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { NOTE_FOR_LATER, ShellExtrasProvider, type MobileNavItem } from './design'
import { readJSON } from './design/core/ports'
import { webStorage } from './design/headless/web'
import { RESUME } from './lib/NavMemoryObserver'
import { NotificationBell } from './pages/avisos/components/NotificationBell'
import { DEFAULT_PREFS, HUB_HASH, startPath, viewFromHash, type HomePrefs, type HubView } from './pages/makima/lib'
import { QuickButton, useQuick } from './quick/QuickProvider'
import { QuickSheet } from './quick/QuickSheet'
import { FocusButton } from './foco/FocusButton'
import { Handoff } from './handoff/Handoff'
import { Incoming } from './incoming/Receive'
import { ExportMenu } from './media/ExportMenu'
import { PendingWrites } from './offline/PendingWrites'
import { Routines } from './routines/Routines'
import { DesktopUpdate } from './native/DesktopUpdate'
import { DesktopKeys, DesktopPreferencesKey } from './native/DesktopKeys'
import { useSearch } from './search/SearchProvider'
import { SearchSheet } from './search/SearchSheet'

/** Os cinco itens, iguais em todos os agentes. Registrar vem por último porque fica no canto direito da tela. */
function useMobileItems(): MobileNavItem[] {
  const navigate = useNavigate()
  const { pathname, hash } = useLocation()
  const quick = useQuick()
  const search = useSearch()
  const here: HubView | null = pathname === '/' ? viewFromHash(hash) : null
  return useMemo(() => {
    // Tocar no lugar em que já se está sobe até o começo dele.
    const place = (view: HubView) => () => {
      if (here === view) document.querySelector('.ds-content')?.scrollTo({ top: 0 })
      else navigate(`/#${HUB_HASH[view]}`, { state: RESUME })
    }
    return [
      { id: 'today', label: 'Hoje', icon: 'sun', current: here === 'today', onSelect: place('today') },
      { id: 'search', label: 'Buscar', icon: 'search', open: search.seed !== null, onSelect: () => search.open() },
      { id: 'chat', label: 'Chat', icon: 'journal', current: here === 'chat', onSelect: place('chat') },
      // Dentro de qualquer agente a pessoa está "em Apps": é por ali que se troca de agente.
      { id: 'agents', label: 'Apps', icon: 'apps', current: here === 'agents' || !here, onSelect: place('agents') },
      { id: 'register', label: 'Registrar', icon: 'register', open: !!quick.seed, main: true, onSelect: () => quick.open() },
    ]
  }, [here, navigate, quick, search])
}

export function MobileBar({ children }: { children: ReactNode }) {
  const items = useMobileItems()
  const quick = useQuick()
  // "Deixar anotado", nas telas que precisam de internet: abre o Registrar por cima, sem sair dali.
  useEffect(() => {
    const note = () => quick.open()
    window.addEventListener(NOTE_FOR_LATER, note)
    return () => window.removeEventListener(NOTE_FOR_LATER, note)
  }, [quick])
  return (
    <ShellExtrasProvider extra={<><FocusButton /><QuickButton /><NotificationBell /></>} layers={<><QuickSheet /><SearchSheet /><DesktopPreferencesKey /><DesktopUpdate /><Handoff /><Incoming /><ExportMenu /><PendingWrites /><Routines /></>} mobileNav={items}>
      <DesktopKeys />
      {children}
    </ShellExtrasProvider>
  )
}

/**
 * Página inicial escolhida em Preferências. Só vale ao abrir o app no endereço `/`: links, avisos e atalhos trazem o
 * próprio destino, e voltar ao Hub depois continua levando ao Hoje.
 */
export function StartPage() {
  const navigate = useNavigate()
  const { pathname, search, hash } = useLocation()
  const done = useRef(false)
  // useEffect, e não useLayoutEffect: na primeira montagem o roteador só começa a escutar trocas depois dos layout effects.
  useEffect(() => {
    if (done.current) return
    done.current = true
    if (pathname !== '/' || search || hash) return
    const to = startPath(readJSON<HomePrefs>(webStorage, 'ds:prefs:makima', DEFAULT_PREFS).start)
    if (to) navigate(to, { replace: true })
  }, [pathname, search, hash, navigate])
  return null
}
