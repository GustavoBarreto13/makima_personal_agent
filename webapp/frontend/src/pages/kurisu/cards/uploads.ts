// Envios de mídia de cada nota. Ficam fora dos componentes: sair do editor e voltar não perde o arquivo que não
// chegou ao servidor. Um File não cabe no sessionStorage, por isso só recarregar a página o perde (e ela avisa antes).
import { useSyncExternalStore } from 'react'
import type { Stored } from './api/cardsApi'
import { offerUndo, onUndone, type Action } from './undo'

export interface Job { field: string; text: string; file?: File; run: (signal: AbortSignal) => Promise<Stored> }
/** O que está acontecendo agora, em qual campo. `since` só existe enquanto grava. */
export interface Working { field: string; text: string; since?: number; finish?: () => void; cancel?: () => void }
/** Arquivo que não chegou ao servidor. `label` troca o texto do botão que envia; `blocking` avisa que ele segura o salvar. */
export interface Failed { job: Job; text: string; label?: string; blocking?: boolean }
interface Uploads { working?: Working; failed: readonly Failed[] }

type NoteId = number | undefined // sem número: o card novo
const none: Uploads = { failed: [] }
const notes = new Map<NoteId, Uploads>()
const views = new Set<() => void>()

const warn = (e: Event) => e.preventDefault() // o navegador pergunta antes de recarregar ou fechar

export const uploadsOf = (noteId: NoteId) => notes.get(noteId) ?? none
export function setUploads(noteId: NoteId, changes: Partial<Uploads>) {
  const next = { ...uploadsOf(noteId), ...changes }
  if (next.working || next.failed.length) notes.set(noteId, next)
  else notes.delete(noteId)
  if (notes.size) window.addEventListener('beforeunload', warn)
  else window.removeEventListener('beforeunload', warn)
  views.forEach(run => run())
}
export const addFailed = (noteId: NoteId, item: Failed) => setUploads(noteId, { failed: [...uploadsOf(noteId).failed, item] })
export const dropFailed = (noteId: NoteId, job: Job) => setUploads(noteId, { failed: uploadsOf(noteId).failed.filter(f => f.job !== job) })

function subscribe(run: () => void) {
  views.add(run)
  return () => { views.delete(run) }
}
export const useUploads = (noteId: NoteId) => useSyncExternalStore(subscribe, () => uploadsOf(noteId))

// O histórico guarda só dados; o arquivo acompanha a ação enquanto ela estiver nele.
const kept = new WeakMap<Action, readonly Failed[]>()
/** Deixa o arquivo de lado, com Desfazer no mesmo histórico das outras ações. */
export function shelve(noteId: NoteId, item: Failed, kind: 'dismiss' | 'cancel', text: string) {
  dropFailed(noteId, item.job)
  const action: Action = { kind, text, noteId }
  kept.set(action, [item])
  offerUndo(action)
}
/** Limpar o editor leva junto os arquivos por enviar; desfazer traz os dois de volta. */
export function shelveWith(action: Action) {
  kept.set(action, uploadsOf(action.noteId).failed)
  setUploads(action.noteId, { failed: [] })
  offerUndo(action)
}
onUndone(action => {
  const items = kept.get(action) ?? []
  // O lembrete era daquela tentativa de salvar.
  if (items.length) setUploads(action.noteId, { failed: [...uploadsOf(action.noteId).failed, ...items.map(item => ({ ...item, blocking: false }))] })
})

/** Só para testes: volta ao estado de uma página recém-carregada. */
export function __resetUploads() {
  for (const noteId of [...notes.keys()]) setUploads(noteId, { working: undefined, failed: [] })
}
