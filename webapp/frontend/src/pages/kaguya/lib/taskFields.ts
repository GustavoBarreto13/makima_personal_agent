// Campos GTD de esforço e "quem faz" (spec 088), compartilhados pelo modal "Nova tarefa" e pelo painel da tarefa.
// Esforço é o quanto de energia a tarefa pede (não o relógio): 1 rápida, 2 média, 3 alta energia; vazio = ainda não sei.
// "Quem faz" separa o que é meu do que a IA pode adiantar, para a IA não disputar as 3 prioridades do dia.

import type { TaskExecutor } from '../types'

// Valor do seletor de esforço: '' = ainda não sei (sem classificação), senão '1' | '2' | '3'.
export const EFFORT_OPTIONS: { value: string; label: string }[] = [
  { value: '', label: 'Ainda não sei' },
  { value: '1', label: 'Rápida' },
  { value: '2', label: 'Média' },
  { value: '3', label: 'Alta energia' },
]

// Quem executa a tarefa; "eu" é o padrão e não pede decisão.
export const EXECUTOR_OPTIONS: { value: TaskExecutor; label: string }[] = [
  { value: 'me', label: 'Eu' },
  { value: 'ai', label: 'A IA' },
  { value: 'ai_me', label: 'IA e eu' },
]

// Converte o valor do seletor para o número gravado (null = sem esforço).
export const effortFromSelect = (v: string): number | null => (v ? Number(v) : null)
