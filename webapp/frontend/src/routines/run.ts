// Execução de uma rotina (spec 093, história 14): um passo por vez, com resultado, parada e volta.
//
// O estado fica fora do React porque cada tela da Makima tem a sua moldura: ao trocar de agente, o painel é
// desmontado e montado de novo, e a rotina precisa continuar de onde estava.

import { useSyncExternalStore } from 'react'
import { ApiError } from '../lib/api'
import { openMini, openProgram, type Routine, type RoutineStep } from '../native/desktop'
import { kaguyaApi } from '../pages/kaguya/api'

export type StepState = 'waiting' | 'doing' | 'done' | 'skipped' | 'failed' | 'stopped' | 'undone'
export interface RunStep { step: RoutineStep; label: string; state: StepState; note?: string; undo?: () => Promise<unknown> }
export interface Run {
  name: string
  steps: RunStep[]
  /** Uma tela foi aberta: a rotina espera a pessoa terminar ali. */
  paused: boolean
  finished: boolean
}

/** O que muda o mundo. Trocado nos testes. */
export interface Hands { go: (path: string) => void; here: () => string }

let run: Run | null = null
let hands: Hands | null = null
const listeners = new Set<() => void>()
const set = (next: Run | null) => { run = next; listeners.forEach((l) => l()) }
const patch = (at: number, change: Partial<RunStep>) => { if (run) set({ ...run, steps: run.steps.map((s, i) => (i === at ? { ...s, ...change } : s)) }) }

export const currentRun = () => run
export const useRun = (): Run | null => useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l) }, currentRun)

const PROGRAM_ERRORS: Record<string, string> = { sumiu: 'Não achei o programa. Cadastre de novo em Rotinas.', programa: 'O Windows não conseguiu abrir.', bloqueado: 'A Makima está bloqueada.' }

/** Faz um passo. Devolve o recado e, se houver volta, como desfazer. */
async function act(step: RoutineStep, h: Hands): Promise<Pick<RunStep, 'note' | 'undo'> & { skipped?: boolean }> {
  switch (step.kind) {
    case 'program':
      await openProgram(step.id)
      return { note: 'Aberto. Ele continua aberto depois da rotina.' }
    case 'mini':
      await openMini(step.mini)
      return { note: 'Janela aberta.' }
    case 'screen': {
      const before = h.here()
      h.go(step.path)
      return { note: 'Tela aberta.', undo: async () => h.go(before) }
    }
    case 'focus': {
      // Um foco em andamento nunca é trocado por uma rotina.
      if (await kaguyaApi.focus.active()) return { skipped: true, note: 'Já havia um foco em andamento. Ele continua.' }
      const session = await kaguyaApi.focus.start({ focus_min: step.minutes, break_min: 5, remember: false })
      return { note: `Foco de ${step.minutes} min começou.`, undo: () => kaguyaApi.focus.discard(session.id) }
    }
  }
}

/** Avança até a próxima tela, o fim ou a parada. */
async function advance(): Promise<void> {
  for (;;) {
    const mine = run
    if (!mine || mine.finished || !hands) return
    const at = mine.steps.findIndex((s) => s.state === 'waiting')
    if (at < 0) { set({ ...mine, finished: true, paused: false }); return }
    set({ ...mine, paused: false })
    patch(at, { state: 'doing' })
    const { step } = mine.steps[at]
    let result: Partial<RunStep>
    try {
      const { skipped, ...rest } = await act(step, hands)
      result = { ...rest, state: skipped ? 'skipped' : 'done' }
    } catch (e) {
      // Uma falha não derruba o resto: o que já foi feito continua valendo e reversível.
      result = { state: 'failed', note: typeof e === 'string' ? PROGRAM_ERRORS[e] ?? 'Não deu certo.' : e instanceof ApiError ? e.message : 'Não deu certo.' }
    }
    patch(at, result)
    const now = currentRun()
    if (!now || now.finished) return // pararam enquanto o passo terminava
    if (step.kind === 'screen' && result.state === 'done' && now.steps.some((s) => s.state === 'waiting')) { set({ ...now, paused: true }); return }
  }
}

/** Começa. `chosen` = passos que a pessoa deixou marcados na prévia. */
export function startRun(routine: Routine, label: (s: RoutineStep) => string, chosen: boolean[], h: Hands): Promise<void> {
  hands = h
  set({ name: routine.name, paused: false, finished: false, steps: routine.steps.map((step, i) => ({ step, label: label(step), state: chosen[i] ? 'waiting' : 'skipped' })) })
  return advance()
}
export const nextStep = (): Promise<void> => advance()

/** Pula o próximo passo e segue. */
export function skipStep(): Promise<void> {
  const at = run?.steps.findIndex((s) => s.state === 'waiting') ?? -1
  if (at >= 0) patch(at, { state: 'skipped' })
  return advance()
}

/** Para agora. O que já foi feito fica, e ainda dá para desfazer. */
export function stopRun(): void {
  if (run) set({ ...run, paused: false, finished: true, steps: run.steps.map((s) => (s.state === 'waiting' ? { ...s, state: 'stopped' } : s)) })
}

/** Desfaz o que tem volta, do último para o primeiro. */
export async function undoRun(): Promise<void> {
  stopRun()
  for (let at = (run?.steps.length ?? 0) - 1; at >= 0; at--) {
    const s = run?.steps[at]
    if (s?.state !== 'done' || !s.undo) continue
    try { await s.undo(); patch(at, { state: 'undone', note: 'Desfeito.', undo: undefined }) } catch { patch(at, { note: 'Não deu para desfazer. Tente de novo.' }) }
  }
}
export const closeRun = () => set(null)
