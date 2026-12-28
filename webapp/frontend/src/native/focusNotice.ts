// O aviso fixo do foco no Android (spec 100, US2). A tela só pede para conferir: quem desenha o aviso e marca o alarme do
// fim é o código nativo (FocusNotice.kt), que lê a sessão real no servidor.

import { Capacitor, registerPlugin } from '@capacitor/core'
import { isNativeApp } from './nativeAuth'

const FocusNotice = registerPlugin<{ sync(): Promise<void>; clear(): Promise<void> }>('FocusNotice')

/** Confere o aviso com o servidor. Nunca lança: sem ele, o foco segue normal na tela. */
export function syncFocusNotice(): void {
  if (isNativeApp() && Capacitor.isPluginAvailable('FocusNotice')) void FocusNotice.sync().catch(() => {})
}
export async function clearFocusNotice(): Promise<void> {
  if (isNativeApp() && Capacitor.isPluginAvailable('FocusNotice')) await FocusNotice.clear().catch(() => {})
}
