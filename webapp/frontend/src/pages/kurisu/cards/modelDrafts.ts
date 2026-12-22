import type { Model, ModelPatch } from './api/cardsApi'
import type { ModelForm } from './core/models'

/** Pedido sem resposta: volta idêntico na próxima tentativa. `snapshot` é o que ele deixa salvo. */
export interface PendingModel { snapshot: ModelForm; body: ModelPatch }
/** Edição de um modelo neste aparelho. `base` é o que estava salvo quando ela começou. */
export interface ModelDraft { base: Model; form: ModelForm; pending?: PendingModel }

const key = (id: number) => 'makima:cards:model:' + id
export function readModelDraft(id: number): ModelDraft | undefined {
  try { return JSON.parse(sessionStorage.getItem(key(id)) ?? 'null') ?? undefined } catch { return undefined }
}
export function writeModelDraft(id: number, draft?: ModelDraft) {
  try {
    if (draft) sessionStorage.setItem(key(id), JSON.stringify(draft))
    else sessionStorage.removeItem(key(id))
  } catch { /* sem armazenamento, o texto continua na tela */ }
}
