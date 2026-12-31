// O foco em andamento, guardado uma vez só para a página inteira: o botão do topo lê daqui, sem pedir de novo ao servidor.
// Quem atualiza é o `FocusBell`, que já confere o foco ao abrir, ao voltar para a janela e a cada mudança.

import { useSyncExternalStore } from 'react'
import type { FocusSession } from '../pages/kaguya/types'

let live: FocusSession | null = null
const listeners = new Set<() => void>()

/** Troca o foco conhecido e avisa quem está mostrando. */
export function setLiveFocus(session: FocusSession | null): void {
  live = session
  listeners.forEach((tell) => tell())
}

const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener) } }
export const useLiveFocus = (): FocusSession | null => useSyncExternalStore(subscribe, () => live)
