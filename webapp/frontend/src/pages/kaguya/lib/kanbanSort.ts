// Ordem dos cartões dentro de cada coluna do Quadro (o de uma lista e o de um grupo usam a mesma).
// Filtrar não é daqui: quem filtra é o painel de filtros, igual ao das outras telas.

import type { Task } from '../types'

// 'manual' = a ordem arrastada (campo `position`); 'due' = vence primeiro, sem data no fim; 'prio' = Alta primeiro.
export type KanbanSort = 'manual' | 'due' | 'prio'

// Opções do menu, na ordem em que aparecem.
export const KANBAN_SORTS: { id: KanbanSort; label: string }[] = [
  { id: 'manual', label: 'Manual' }, { id: 'due', label: 'Vencimento' }, { id: 'prio', label: 'Prioridade' },
]

/**
 * Ordena os cartões de uma coluna, sem mexer na lista recebida.
 *
 * @param cards tarefas da coluna.
 * @param sort ordem escolhida.
 * @returns uma lista nova, ordenada.
 */
export function sortCards(cards: Task[], sort: KanbanSort): Task[] {
  if (sort === 'manual') return [...cards].sort((a, b) => a.position - b.position)
  if (sort === 'prio') return [...cards].sort((a, b) => (b.priority ?? 0) - (a.priority ?? 0))
  // Data em texto AAAA-MM-DD se compara direto; '9' na frente manda "sem data" para o fim.
  return [...cards].sort((a, b) => (a.due_date ?? '9999-99-99').localeCompare(b.due_date ?? '9999-99-99'))
}
