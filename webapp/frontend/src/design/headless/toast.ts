// Toasts globais: um host (<ToastHost>) e uma store simples. Toda exclusão deve oferecer "Desfazer".
// O Ctrl+Z desfaz a ação mais recente (a mesma do botão do toast).

import { useSyncExternalStore } from 'react'

// Tom visual e semântico de uma notificação toast.
export type ToastTone = 'info' | 'success' | 'error'

// Estrutura interna de um toast ativo na fila global.
export interface ToastItem {
  id: number
  message: string
  tone: ToastTone
  /** Se houver, o toast mostra "Desfazer". */
  undo?: () => void
  /** Botão próprio do aviso (ex.: "Parar" o sinal do foco). */
  action?: { label: string; run: () => void }
  /** ms até sumir (padrão 4200; erro com desfazer dura mais). */
  duration: number
  /** Chamado só quando a pessoa fecha no ✕ (não quando o tempo acaba). */
  onClose?: () => void
  /** Se devolver false, o Ctrl+Z ignora este aviso; o botão "Desfazer" dele continua valendo. */
  hotkey?: () => boolean
}

// Opções aceitas ao disparar um novo toast.
export interface ToastOptions {
  tone?: ToastTone
  undo?: () => void
  action?: { label: string; run: () => void }
  duration?: number
  onClose?: () => void
  hotkey?: () => boolean
}

// Fila global de toasts ativos (máximo de 4 simultâneos).
let items: ToastItem[] = []
// Contador incremental para gerar IDs únicos de toast.
let seq = 0
// Conjunto de ouvintes inscritos via useSyncExternalStore.
const listeners = new Set<() => void>()
// Notifica todos os ouvintes após alteração na fila de toasts.
const emit = () => listeners.forEach((l) => l())

/** Ouvinte opcional chamado a cada toast (o app Android usa para vibrar). O design/ não conhece o Capacitor. */
let toneListener: ((tone: ToastTone) => void) | null = null

// Registra ou remove o ouvinte global de tom de toast (ex.: feedback háptico).
export function setToastToneListener(fn: ((tone: ToastTone) => void) | null): void {
  toneListener = fn
}

// Adiciona um novo toast à fila global e retorna seu ID.
export function toast(message: string, opts: ToastOptions = {}): number {
  const id = ++seq
  toneListener?.(opts.tone ?? 'info')
  const item: ToastItem = {
    id,
    message,
    tone: opts.tone ?? 'info',
    undo: opts.undo,
    action: opts.action,
    duration: opts.duration ?? (opts.undo ? 6000 : 4200),
    onClose: opts.onClose,
    hotkey: opts.hotkey,
  }
  items = [...items, item].slice(-4)
  emit()
  return id
}

// Remove imediatamente um toast da fila pelo seu ID.
export function dismissToast(id: number): void {
  items = items.filter((t) => t.id !== id)
  emit()
}

/** O que o Ctrl+Z faz quando não há aviso com "Desfazer" na tela (ex.: a Nami guarda as ações por mais tempo). */
let undoFallback: (() => boolean) | null = null

// Registra (ou remove, com null) a reserva do Ctrl+Z. Ela devolve true se tinha algo para desfazer.
export function setUndoFallback(fn: (() => boolean) | null): void {
  undoFallback = fn
}

/** Executa o "Desfazer" do toast mais recente que tiver um; sem nenhum, usa a reserva. Devolve true se desfez algo. */
export function undoLast(): boolean {
  const last = [...items].reverse().find((t) => t.undo && (t.hotkey?.() ?? true))
  if (!last) return undoFallback?.() ?? false
  last.undo?.()
  dismissToast(last.id)
  return true
}

// Inscreve um ouvinte na store de toasts para o useSyncExternalStore.
const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}
// Retorna o snapshot atual da lista de toasts.
const snapshot = () => items

// Hook reativo que retorna a lista atual de toasts exibidos pelo ToastHost.
export function useToastItems(): ToastItem[] {
  return useSyncExternalStore(subscribe, snapshot, snapshot)
}

/** Hook de conveniência: `const { toast } = useToast()`. */
export function useToast() {
  return { toast, dismiss: dismissToast, undoLast }
}

/** Só para testes. */
export function __resetToasts(): void {
  items = []
  seq = 0
  emit()
}
