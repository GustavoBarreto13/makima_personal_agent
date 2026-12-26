// Atalhos e comandos que só existem no programa do Windows (spec 093, história 4).
//
// No navegador, Ctrl+N e Ctrl+1 pertencem ao próprio navegador. Por isso nada disto é ligado fora do programa.
// Contrato: specs/093-makima-desktop/contracts/ui.md.

import { useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { toast, useCommandProvider, useHotkeys, useShellSide, type HotkeyBinding } from '../design'
import { ACTIVE_AGENTS } from '../design/core/agents'
import { filterCommands, type CommandProvider } from '../design/headless/commands'
import { RESUME } from '../lib/NavMemoryObserver'
import { useQuick } from '../quick/QuickProvider'
import { hasFeature, isDesktop, openAgentWindow, openImport, openMini, toggleFullscreen, type MiniKind } from './desktop'

/** Lista mostrada em Preferências. */
export const DESKTOP_SHORTCUTS = [
  { keys: 'mod+n', label: 'Registrar' },
  { keys: 'mod+,', label: 'Preferências' },
  { keys: 'mod+1', label: 'Hoje' },
  { keys: 'mod+2', label: 'Chat' },
  { keys: 'mod+3', label: 'Avisos' },
  { keys: 'alt+←', label: 'Voltar' },
  { keys: 'alt+→', label: 'Avançar' },
  { keys: 'f11', label: 'Tela cheia' },
] as const

/** Há texto no campo em que a pessoa está? Trocar de tela ali poderia perder o que ela escreveu. */
export function typingNow(): boolean {
  const el = document.activeElement as HTMLElement | null
  if (!el) return false
  if (el.isContentEditable) return true
  return (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) && el.value.trim() !== ''
}

/** O programa tem o recurso? `false` enquanto a resposta não chega, e sempre fora dele. */
export function useDesktopFeature(name: string): boolean {
  const [has, setHas] = useState(false)
  useEffect(() => {
    let active = true
    void hasFeature(name).then((yes) => { if (active) setHas(yes) })
    return () => { active = false }
  }, [name])
  return has
}

/** Abre um endereço da Makima em outra janela e explica se não der. */
export function openInWindow(path: string): void {
  openAgentWindow(path).catch(() => toast('Não consegui abrir outra janela. Tente de novo.', { tone: 'error' }))
}

/** Atalhos de navegação. Vale em qualquer tela, dentro do roteador. */
export function DesktopKeys() {
  const navigate = useNavigate()
  const { pathname, search, hash } = useLocation()
  const quick = useQuick()
  const windows = useDesktopFeature('windows')

  const go = (to: string) => (e: KeyboardEvent) => {
    e.preventDefault()
    if (!typingNow()) navigate(to, { state: RESUME })
  }
  const bindings: HotkeyBinding[] = [
    { keys: 'mod+n', global: true, handler: (e) => { e.preventDefault(); quick.open() } },
    { keys: 'mod+1', global: true, handler: go('/#hoje') },
    { keys: 'mod+2', global: true, handler: go('/#conversar') },
    { keys: 'mod+3', global: true, handler: go('/avisos') },
    // Sem `global`: dentro de um campo, Alt + seta é do editor
    { keys: 'alt+arrowleft', handler: (e) => { e.preventDefault(); navigate(-1) } },
    { keys: 'alt+arrowright', handler: (e) => { e.preventDefault(); navigate(1) } },
  ]
  if (windows) bindings.push({ keys: 'f11', global: true, handler: (e) => { e.preventDefault(); void toggleFullscreen() } })
  useHotkeys(bindings, isDesktop())

  // Ctrl+K: a tela atual como comando; os agentes só ao digitar, para a lista inicial não dobrar de tamanho.
  const provider = useMemo<CommandProvider>(() => {
    if (!windows) return { id: 'desktop.windows' }
    return {
      id: 'desktop.windows',
      commands: [{ id: 'desktop.window', label: 'Abrir esta tela em outra janela', icon: 'outlink', keywords: 'destacar lado a lado monitor', run: () => openInWindow(pathname + search + hash) }],
      search: (q) => filterCommands(ACTIVE_AGENTS.map((a) => ({ ...a, label: `Abrir ${a.name} em outra janela`, keywords: a.domain })), q)
        .map((a) => ({ id: `window.${a.id}`, label: a.label, group: 'Outra janela', icon: 'outlink', run: () => openInWindow(a.route) })),
    }
  }, [windows, pathname, search, hash])
  useCommandProvider(provider)

  // Mini janelas: a nota aberta entra pelo endereço; as outras duas valem em qualquer tela.
  const mini = useDesktopFeature('mini')
  const note = /^\/kurisu\/nota\/([\w-]+)$/.exec(pathname)?.[1]
  const minis = useMemo<CommandProvider>(() => {
    const open = (kind: MiniKind, id?: string) => () => void openMini(kind, id).catch(() => toast('Não consegui abrir a janela. Tente de novo.', { tone: 'error' }))
    return {
      id: 'desktop.mini',
      commands: mini ? [
        { id: 'mini.foco', label: 'Foco em janela pequena', icon: 'focus', keywords: 'pomodoro cronômetro mini flutuante', run: open('foco') },
        { id: 'mini.nota', label: note ? 'Esta nota em janela pequena' : 'Nota em janela pequena', icon: 'notebook', keywords: 'caderno mini flutuante', run: open('nota', note) },
        { id: 'mini.conversa', label: 'Conversa em janela pequena', icon: 'journal', keywords: 'chat makima mini flutuante', run: open('conversa') },
      ] : [],
    }
  }, [mini, note])
  useCommandProvider(minis)

  const imports = useDesktopFeature('imports')
  useCommandProvider(useMemo<CommandProvider>(() => ({
    id: 'desktop.imports',
    commands: imports ? [{ id: 'import.open', label: 'Enviar arquivo ou texto', icon: 'import', keywords: 'pdf imagem extrato recorte captura importar',
      run: () => void openImport().catch(() => toast('Não consegui abrir a janela. Tente de novo.', { tone: 'error' })) }] : [],
  }), [imports]))
  return null
}

/** Ctrl + vírgula. Fica dentro da moldura da tela, que é a dona do painel de Preferências. */
export function DesktopPreferencesKey() {
  const side = useShellSide()
  useHotkeys([{ keys: 'mod+,', global: true, handler: (e) => { e.preventDefault(); side.openPreferences() } }], isDesktop())
  return null
}
