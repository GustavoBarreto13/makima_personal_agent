// O que chegou e ainda espera uma escolha, e se a caixa está aberta. Vale para o app inteiro: a tela que estava aberta
// continua atrás.

import { useSyncExternalStore } from 'react'
import type { Incoming } from './incoming'

interface State { items: Incoming[]; inbox: { focus?: string; open?: boolean } | null }
let state: State = { items: [], inbox: null }
const listeners = new Set<() => void>()
const set = (next: Partial<State>) => { state = { ...state, ...next }; listeners.forEach((l) => l()) }

/** Chegaram itens de outro app: entram no fim da fila. */
export const receive = (items: Incoming[]): void => set({ items: [...state.items, ...items] })
/** Põe um item de volta na frente (Desfazer do Cancelar). */
export const putBack = (item: Incoming): void => set({ items: [item, ...state.items] })
/** Este item já foi resolvido. */
export const settle = (item: Incoming): void => set({ items: state.items.filter((i) => i !== item) })
/** Abre os Guardados, destacando um item se for o caso; com `open`, já dentro dele. */
export const openInbox = (focus?: string, open = false): void => set({ inbox: { focus, open } })
export const closeInbox = (): void => set({ inbox: null })

export const useIncoming = (): State => useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb) }, () => state)
