// O que a pessoa está enviando a outro aparelho agora. Vale para o app inteiro: a tela que estava aberta continua atrás.

import { useSyncExternalStore } from 'react'

/** Item que já está nos Guardados. Título vazio = protegido. */
export interface SendItem { id: string; title: string }
/** `screen` = a tela aberta; `content` = escolher um texto, link ou arquivo; ou um item pronto. */
export type Sending = 'screen' | 'content' | SendItem | null

let state: Sending = null
const listeners = new Set<() => void>()

export const openSend = (what: Sending): void => { state = what; listeners.forEach((l) => l()) }
export const useSend = (): Sending => useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb) }, () => state)
