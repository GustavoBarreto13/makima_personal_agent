// Ação principal do agente aberto ("Lançar" na Nami, "Nova tarefa" na Kaguya), lida de fora do AppShell.
//
// O painel Registrar (spec 097) mostra essa ação em primeiro lugar, mas é montado acima dos shells e não enxerga as
// props deles. Cada shell publica aqui a sua ação; quem precisa, lê. O design/ não sabe quem lê.

import { useEffect, useRef, useSyncExternalStore } from 'react'

/** O que o agente aberto oferece como ação principal. */
export interface ShellPrimary {
  agent: string
  label: string
  /** Nome de ícone do registro (ui/icons). */
  icon: string
  run: () => void
}

let current: ShellPrimary | null = null
const listeners = new Set<() => void>()
const emit = () => listeners.forEach((l) => l())

/** A ação publicada agora (`null` = nenhum agente aberto, ou o aberto não tem ação de registro). */
export const currentShellPrimary = (): ShellPrimary | null => current

/** Hook: acompanha a ação do agente aberto. */
export function useShellPrimary(): ShellPrimary | null {
  return useSyncExternalStore((l) => { listeners.add(l); return () => { listeners.delete(l) } }, currentShellPrimary, currentShellPrimary)
}

/** Publica a ação enquanto o shell estiver na tela. `null` = não publicar (ainda carregando, ou não é um registro). */
export function usePublishPrimary(action: ShellPrimary | null): void {
  // A função muda a cada desenho da tela; guardar a última evita republicar (e redesenhar quem lê) toda vez.
  const run = useRef(action?.run)
  run.current = action?.run
  const { agent, label, icon } = action ?? {}
  useEffect(() => {
    if (!agent || !label || !icon) return
    const mine: ShellPrimary = { agent, label, icon, run: () => run.current?.() }
    current = mine
    emit()
    // Ao trocar de agente, o novo pode publicar antes de o antigo sair: só apaga se ainda for a nossa.
    return () => { if (current === mine) { current = null; emit() } }
  }, [agent, label, icon])
}
