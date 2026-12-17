// useConfirm() — substitui window.confirm. O <ConfirmHost> (ui/) renderiza a caixa.
// Variante `danger`: botão vermelho e foco inicial em "Cancelar".

import { useSyncExternalStore } from 'react'

// Dados exibidos na caixa de diálogo de confirmação.
export interface ConfirmRequest {
  title: string
  body?: string
  confirmLabel?: string
  cancelLabel?: string
  danger?: boolean
}

// Requisição de confirmação pendente acoplada à função de resolução da Promise.
interface Pending extends ConfirmRequest {
  resolve: (ok: boolean) => void
}

let pending: Pending | null = null
const listeners = new Set<() => void>()
// Notifica todos os inscritos sobre mudanças no estado da confirmação.
const emit = () => listeners.forEach((l) => l())

/** Abre a confirmação e resolve com true (confirmou) ou false (cancelou ou fechou). */
export function confirm(req: ConfirmRequest): Promise<boolean> {
  return new Promise((resolve) => {
    pending?.resolve(false)
    pending = { ...req, resolve }
    emit()
  })
}

// Responde à confirmação pendente e limpa o estado atual.
export function answerConfirm(ok: boolean): void {
  const p = pending
  pending = null
  emit()
  p?.resolve(ok)
}

// Inscreve um ouvinte para receber atualizações da store externa.
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}
// Retorna o estado atual da confirmação pendente.
const snapshot = () => pending

// Hook que retorna a confirmação pendente atual para o ConfirmHost.
export function usePendingConfirm(): ConfirmRequest | null {
  return useSyncExternalStore(subscribe, snapshot, snapshot)
}

// Hook que expõe a função imperativa de confirmação.
export function useConfirm() {
  return confirm
}
