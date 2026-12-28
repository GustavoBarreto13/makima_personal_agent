// A proteção por agente e o código da Makima, vistos pelas telas (spec 100, US3 e US6).
//
// Este é o ponto único que responde "este agente está protegido?" e "ele está aberto agora?". Quem confere o código é o
// Android (ProtectionPlugin.kt): aqui chega só "certo", "errado" ou "espere". No site e no Windows nada disto existe.

import { useSyncExternalStore } from 'react'
import { Capacitor, registerPlugin } from '@capacitor/core'
import type { AgentId } from '../design/core/agents'
import { OpenAreas } from './appLockRules'
import { isNativeApp } from './nativeAuth'

export type CodeKind = 'pin' | 'pattern' | 'password'
/** Por que a digital não basta agora: digital nova no celular, celular reiniciado ou três dias sem usar o código. */
export type CodeReason = 'fingers' | 'reboot' | 'days'
export interface CodeAnswer { result: 'ok' | 'wrong' | 'wait'; /** Quanto falta para poder tentar. */ waitMs: number }

export interface ProtectionState {
  agents: AgentId[]
  /** Tipo do código próprio; `null` = ainda não criou, e vale o bloqueio do celular. */
  kind: CodeKind | null
  /** A digital ou o rosto abrem no lugar do código. */
  biometry: boolean
  biometryAvailable: boolean
  codeNeeded: CodeReason | null
  waitMs: number
}

interface ProtectionPlugin {
  get(): Promise<ProtectionState>
  set(o: { agents: string[] }): Promise<{ agents: AgentId[] }>
  check(o: { code: string }): Promise<CodeAnswer>
  biometric(o: { title: string }): Promise<{ result: 'ok' | 'cancel' | 'code' | 'unavailable' }>
  evaluate(o: { kind: CodeKind; code: string }): Promise<{ problem: string }>
  createCode(o: { kind: CodeKind; code: string; current?: string; biometry?: boolean }): Promise<CodeAnswer & { recovery?: string }>
  removeCode(o: { current: string }): Promise<CodeAnswer>
  undoCode(): Promise<void>
  setBiometry(o: { code: string; on: boolean }): Promise<CodeAnswer>
  recover(o: { code?: string }): Promise<CodeAnswer>
  clear(): Promise<void>
}

export const Protection = registerPlugin<ProtectionPlugin>('Protection')

const NONE: ProtectionState = { agents: [], kind: null, biometry: false, biometryAvailable: false, codeNeeded: null, waitMs: 0 }

// ── Estado compartilhado ─────────────────────────────────────────────────────

/** `loading` e `error` não mostram conteúdo nenhum: sem saber o que é protegido, a tela não arrisca. */
let state: ProtectionState | 'loading' | 'error' = isNativeApp() && Capacitor.isPluginAvailable('Protection') ? 'loading' : NONE
/** O app inteiro está coberto pela trava: as áreas esperam, para não pedirem duas digitais ao mesmo tempo. */
let appLocked = isNativeApp()
const areas = new OpenAreas()
const listeners = new Set<() => void>()
let version = 0
const emit = () => { version++; listeners.forEach((l) => l()) }
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }

/** Lê do Android como está a proteção. */
export async function loadProtection(): Promise<ProtectionState | null> {
  if (!isNativeApp() || !Capacitor.isPluginAvailable('Protection')) return NONE
  try { state = await Protection.get() } catch { if (typeof state === 'string') state = 'error' }
  emit()
  return typeof state === 'string' ? null : state
}

/** Redesenha quando a proteção muda. */
export function useProtection() {
  useSyncExternalStore(subscribe, () => version)
  return { state, appLocked }
}

/** Os agentes protegidos numa palavra só, para recarregar uma tela quando a lista muda. */
export const useHiddenAgents = (): string => { useProtection(); return protectedAgents().join() }

export function setAppLocked(on: boolean): void { if (appLocked !== on) { appLocked = on; emit() } }

/** Agentes protegidos neste aparelho. */
export const protectedAgents = (): AgentId[] => (typeof state === 'string' ? [] : state.agents)
export const isProtected = (agent: string | null | undefined): boolean => !!agent && protectedAgents().includes(agent as AgentId)

/** Precisa da trava para mostrar este agente agora? */
export const isLocked = (agent: string | null | undefined): boolean => isProtected(agent) && !areas.isOpen(agent!, Date.now())

export const openArea = (agent: string): void => { areas.open(agent); emit() }
export const enterArea = (agent: string): void => { areas.enter(agent, Date.now()); emit() }
export const leaveArea = (agent: string): void => areas.leave(agent, Date.now())
export const closeAreas = (): void => { areas.closeAll(); emit() }

/** Liga ou desliga a proteção de um agente. Quem desliga já passou pela trava. */
export async function protect(agent: AgentId, on: boolean): Promise<void> {
  const { agents } = await Protection.set({ agents: on ? [...new Set([...protectedAgents(), agent])] : protectedAgents().filter((a) => a !== agent) })
  if (typeof state !== 'string') state = { ...state, agents }
  if (!on) areas.leave(agent, 0)
  emit()
}

/**
 * Endereço que pede ao servidor para nem consultar os agentes protegidos: assim nada deles, nem a quantidade, chega à
 * busca, aos fixados, ao Hoje e ao histórico (FR-020). Vale mesmo com a área aberta, porque essas telas ficam fora dela.
 */
export function withHide(path: string): string {
  const agents = protectedAgents()
  return agents.length ? `${path}${path.includes('?') ? '&' : '?'}hide=${agents.join(',')}` : path
}

// ── Pedido em andamento ──────────────────────────────────────────────────────

let asking = 0
let quietUntil = 0
/** Marca que a janela da digital está na frente: ela pausa o app, e isso não pode trancar nada. */
export async function whileAsking<T>(run: () => Promise<T>, settleMs: number): Promise<T> {
  asking++
  try { return await run() } finally { asking--; quietUntil = Date.now() + settleMs }
}
export const isAsking = (): boolean => asking > 0 || Date.now() < quietUntil
