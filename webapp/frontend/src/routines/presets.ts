// Rotinas que já vêm prontas e as telas que um passo pode abrir.

import { ACTIVE_AGENTS } from '../design/core/agents'
import type { DesktopApp, MiniKind, Routine, RoutineStep } from '../native/desktop'

export const PRESETS: Routine[] = [
  { id: 'trabalho', name: 'Trabalho', steps: [
    { kind: 'screen', path: '/kaguya#hoje', label: 'Tarefas de hoje' }, { kind: 'focus', minutes: 25 }, { kind: 'mini', mini: 'foco' },
  ] },
  { id: 'estudo', name: 'Estudo', steps: [
    { kind: 'screen', path: '/kurisu#inicio', label: 'Caderno' }, { kind: 'screen', path: '/kurisu#cards/leve', label: 'Cinco cards' }, { kind: 'focus', minutes: 15 },
  ] },
  { id: 'encerrar', name: 'Encerrar o dia', steps: [
    { kind: 'screen', path: '/kaguya#hoje', label: 'O que ficou aberto' }, { kind: 'screen', path: '/', label: 'Resumo do dia' }, { kind: 'screen', path: '/violet', label: 'Violet' },
  ] },
]

/** Telas oferecidas no editor. */
export const SCREENS: { path: string; label: string }[] = [
  { path: '/', label: 'Hoje' }, { path: '/kaguya#hoje', label: 'Tarefas de hoje' }, { path: '/kaguya#calendario', label: 'Calendário' },
  { path: '/kurisu#inicio', label: 'Caderno' }, { path: '/kurisu#cards/leve', label: 'Cinco cards' },
  ...ACTIVE_AGENTS.filter((a) => a.id !== 'kaguya' && a.id !== 'kurisu').map((a) => ({ path: a.route, label: a.name })),
]

export const MINIS: Record<MiniKind, string> = { foco: 'Cronômetro', nota: 'Nota', conversa: 'Conversa' }

/** Frase de um passo, igual na prévia, no editor e no painel. */
export function stepLabel(step: RoutineStep, programs: DesktopApp[]): string {
  switch (step.kind) {
    case 'program': return `Abrir ${programs.find((p) => p.id === step.id)?.name ?? 'um programa que saiu do cadastro'}`
    case 'screen': return `Ver ${step.label}`
    case 'focus': return `Começar foco de ${step.minutes} min`
    case 'mini': return `Janela pequena: ${MINIS[step.mini]}`
  }
}
