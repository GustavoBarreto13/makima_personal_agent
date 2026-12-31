// O aviso fixo do foco no Android (spec 100, US2). A tela só pede para conferir: quem desenha o aviso e marca o alarme do
// fim é o código nativo (FocusNotice.kt), que lê a sessão real no servidor.

import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core'
import type { FocusSession } from '../pages/kaguya/types'
import { isNativeApp } from './nativeAuth'

/** O foco travado, com as horas em milissegundos. */
export interface LockedFocus { id: number; title: string; minutes: number; ends: number; breakEnds?: number; paused?: number }
/** `lost` = número da saída que parou o foco, enquanto a pessoa não viu o aviso no app. */
export interface LockState { focus?: LockedFocus; lost: string | null }

interface FocusNoticePlugin {
  sync(): Promise<void>
  clear(): Promise<void>
  style(o: { rainbow: boolean }): Promise<void>
  screenOn(o: { on: boolean }): Promise<void>
  sounds(o: { end: 'foco' | 'pausa' }): Promise<void>
  lock(o: { session: Record<string, unknown> }): Promise<{ notices: boolean }>
  unlock(): Promise<void>
  lockState(): Promise<LockState>
  lockSeen(): Promise<void>
  undoLeave(o: { action: string }): Promise<void>
  addListener(event: 'lock', listener: (e: { synced: boolean }) => void): Promise<PluginListenerHandle>
}
const FocusNotice = registerPlugin<FocusNoticePlugin>('FocusNotice')
const here = () => isNativeApp() && Capacitor.isPluginAvailable('FocusNotice')

/** Confere o aviso com o servidor. Nunca lança: sem ele, o foco segue normal na tela. */
export function syncFocusNotice(): void {
  if (here()) void FocusNotice.sync().catch(() => {})
}
export async function clearFocusNotice(): Promise<void> {
  if (here()) await FocusNotice.clear().catch(() => {})
}
/** O widget usa as mesmas cores escolhidas na tela (spec 111). */
export function styleFocusWidget(rainbow: boolean): void {
  if (here()) void FocusNotice.style({ rainbow }).catch(() => {})
}
/** Tela acesa enquanto o relógio do foco está aberto. Um app mais antigo não conhece o pedido e segue igual. */
export function keepScreenOn(on: boolean): void {
  if (here()) void FocusNotice.screenOn({ on }).catch(() => {})
}
/** Abre, no Android, a tela onde se troca o som de cada fim. */
export function openFocusSounds(end: 'foco' | 'pausa'): void {
  if (here()) void FocusNotice.sounds({ end }).catch(() => {})
}

// ── Trava do foco (spec 112) ─────────────────────────────────────────────────

/** Trava o celular neste foco. Devolve `false` se os avisos do app estão desligados (a contagem de volta não aparece). */
export async function lockFocus(s: FocusSession): Promise<boolean> {
  if (!here()) return true
  const ends = new Date(s.started_at).getTime() + s.duration_planned_min * 60_000
  const iso = (ms: number) => new Date(ms).toISOString()
  // Vai sem o nome: quem sabe se ele é particular é o servidor, que responde logo em seguida.
  const session = {
    id: s.id, task_id: s.task_id ?? 0, title: 'Foco', private: true, minutes: s.duration_planned_min, ends_at: iso(ends),
    break_ends_at: s.break_planned_min > 0 ? iso(ends + s.break_planned_min * 60_000) : null, paused_at: s.paused_at ?? null,
  }
  const { notices } = await FocusNotice.lock({ session })
  syncFocusNotice()
  return notices
}
/** Desliga a trava. O foco continua. */
export async function unlockFocus(): Promise<void> { if (here()) await FocusNotice.unlock().catch(() => {}) }
/** O que a tela travada deve mostrar agora; `null` fora do app. */
export async function lockState(): Promise<LockState | null> { return here() ? FocusNotice.lockState().catch(() => null) : null }
export async function lockSeen(): Promise<void> { if (here()) await FocusNotice.lockSeen().catch(() => {}) }
/** Traz de volta o foco que parou na saída. */
export async function undoLeave(action: string): Promise<void> { if (here()) await FocusNotice.undoLeave({ action }).catch(() => {}) }
/** Chama `listener` quando o foco ou a trava mudam; `synced` = o Android acabou de conferir com o servidor. Devolve como parar de ouvir. */
export function onLockChange(listener: (synced: boolean) => void): () => void {
  if (!here()) return () => {}
  const sub = FocusNotice.addListener('lock', (e) => listener(e.synced))
  return () => { void sub.then((h) => h.remove()) }
}
