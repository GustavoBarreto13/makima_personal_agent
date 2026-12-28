// Ícones na tela inicial e atalhos do ícone do app (spec 100, FR-015 e FR-016). Um atalho só abre uma tela, nunca grava.

import { useEffect, useState } from 'react'
import { Capacitor, registerPlugin } from '@capacitor/core'
import { toast } from '../design/headless/toast'
import { parseDeepLink } from '../lib/deepLink'
import { isNativeApp } from './nativeAuth'
import { isProtected } from './protection'

/** `path` é o endereço sem `makima://` (`kaguya/lista/7`). */
export interface Shortcut { path: string; label: string; icon: string }

const Plugin = registerPlugin<{
  canPin(): Promise<{ ok: boolean }>
  pin(o: Shortcut): Promise<{ ok: boolean }>
  launcher(): Promise<{ items: Shortcut[] }>
  setLauncher(o: { items: Shortcut[] }): Promise<void>
}>('Shortcuts')

const here = () => isNativeApp() && Capacitor.isPluginAvailable('Shortcuts')
let can: Promise<boolean> | undefined

/** Ícones com outro nome no Android (scripts/gen-widget-icons.mjs). */
const ICON: Record<string, string> = { folder: 'project', page: 'note', notebook: 'note', bank: 'account', money: 'expense', pen: 'text', calendar: 'days' }

/** Quantos atalhos cabem ao segurar o ícone do app. */
export const MAX_SHORTCUTS = 4
export const readLauncher = (): Promise<Shortcut[] | null> => (here() ? Plugin.launcher().then((r) => r.items, () => null) : Promise.resolve(null))
export const writeLauncher = (items: Shortcut[]): Promise<void> => Plugin.setLauncher({ items: items.map((i) => ({ ...i, icon: ICON[i.icon] ?? i.icon })) })

/** A tela inicial deste celular aceita ícones pedidos por um app? */
export function useCanPin(): boolean {
  const [ok, setOk] = useState(false)
  useEffect(() => {
    if (!here()) return
    can ??= Plugin.canPin().then((r) => r.ok, () => false)
    void can.then(setOk)
  }, [])
  return ok
}

/**
 * Endereço de uma tela → caminho do link do app, ou `null` se o link não abriria a mesma tela.
 *
 * @example linkPath('/frieren?registrar=1') // 'frieren/registrar'
 */
export function linkPath(href: string): string | null {
  const form = /^\/\?registrar=1&tipo=([\w-]+)$/.exec(href)
  if (form) return `capturar/${form[1]}`
  const path = href === '/' ? 'makima' : href.replace(/^\/#/, '/makima/').replace(/\?registrar=1$/, '/registrar').replace(/^\//, '')
  return parseDeepLink(`makima://${path}`) === href ? path : null
}

/** Pede ao Android o ícone. É ele quem mostra a confirmação, e quem retira o ícone depois. */
export async function pinToHome(s: Shortcut, agent?: string): Promise<void> {
  // O nome fica à vista de quem pegar o celular: o de uma área protegida não diz o que é.
  const label = isProtected(agent) ? 'Makima' : s.label
  const { ok } = await Plugin.pin({ path: s.path, label, icon: ICON[s.icon] ?? s.icon.replaceAll('-', '_') }).catch(() => ({ ok: false }))
  if (!ok) toast('Seu celular não deixou criar o ícone.', { tone: 'error' })
}
