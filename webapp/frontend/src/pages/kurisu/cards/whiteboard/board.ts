// Memória do quadro de prática: os traços e o histórico (desfazer/refazer).
// Fica FORA do componente para o desenho não sumir quando o quadro é fechado.
// Vive só na memória do navegador (recarregar a página apaga) e guarda apenas o card atual.

import { useSyncExternalStore } from 'react'

/** Um ponto do traço, medido em "larguras do canvas" (0 = borda esquerda, 1 = direita), para aguentar redimensionamento. */
export type Point = readonly [number, number]
/** Um traço: do encostar ao soltar o dedo, a caneta ou o mouse. */
export interface Stroke { width: number; points: Point[] }

interface Board {
  cardKey: string | number | null
  present: Stroke[]
  // Cada item de `past` e `future` é uma foto do desenho inteiro (os traços são compartilhados, então é barato).
  past: Stroke[][]
  future: Stroke[][]
}

const empty = (cardKey: Board['cardKey']): Board => ({ cardKey, present: [], past: [], future: [] })
let board = empty(null)
const listeners = new Set<() => void>()
const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }
const set = (next: Board) => { board = next; listeners.forEach(l => l()) }
// Grava um desenho novo no histórico; o que estava no "refazer" deixa de fazer sentido.
const commit = (present: Stroke[]) => set({ ...board, present, past: [...board.past, board.present], future: [] })

/** Aponta o quadro para um card; trocar de card começa um desenho vazio. */
export function openBoard(cardKey: string | number): void {
  if (board.cardKey !== cardKey) set(empty(cardKey))
}

export function addStroke(stroke: Stroke): void {
  commit([...board.present, stroke])
}

export function undoStroke(): void {
  const present = board.past.at(-1)
  if (present) set({ ...board, present, past: board.past.slice(0, -1), future: [board.present, ...board.future] })
}

export function redoStroke(): void {
  const [present, ...future] = board.future
  if (present) set({ ...board, present, past: [...board.past, board.present], future })
}

/**
 * Limpa o quadro e devolve a função que desfaz ESTA limpeza (usada no aviso).
 * Ela traz os traços apagados de volta sem remover o que foi desenhado depois.
 */
export function clearBoard(): () => void {
  const { cardKey, present: cleared } = board
  commit([])
  return () => {
    const missing = cleared.filter(stroke => !board.present.includes(stroke))
    if (board.cardKey === cardKey && missing.length) commit([...missing, ...board.present])
  }
}

export function useBoard(): Board {
  return useSyncExternalStore(subscribe, () => board)
}

/** Só para testes. */
export function __resetBoard(): void {
  set(empty(null))
}
