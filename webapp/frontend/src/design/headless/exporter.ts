// Exportar a lista da tela: o Design System só desenha o botão. Quem monta a planilha e salva no aparelho é o app, que
// registra aqui o seu "exportador". Mesmo padrão da entrada por voz (voice.ts).

import { useSyncExternalStore } from 'react'
import type { CollectionSchema } from '../core/collection'

/** Recebe o esquema da lista e os itens que estão na tela, já filtrados e na ordem escolhida. */
export type ListExporter = <T>(schema: CollectionSchema<T>, items: T[]) => void

let exporter: ListExporter | null = null
const listeners = new Set<() => void>()

/** Registra (ou, com `null`, remove) quem sabe exportar. */
export function setListExporter(fn: ListExporter | null): void {
  exporter = fn
  listeners.forEach((l) => l())
}
const get = () => exporter
/** O exportador atual. Sem ele, o botão não aparece. */
export const useListExporter = (): ListExporter | null => useSyncExternalStore((cb) => { listeners.add(cb); return () => { listeners.delete(cb) } }, get, get)
