import type { Pending } from './noteWrites'

/** O que está escrito no editor. */
export interface Form { typeId: number; deckId: number; fields: Record<string, string>; tags: string[] }
/** Rascunho deste aparelho. `base` é o que estava salvo quando a pessoa começou a digitar. */
export interface Draft { form: Form; base: Form; pending: Pending }

const key = (noteId?: number) => 'makima:cards:draft:' + (noteId ?? 'new')
export function readDraft(noteId?: number): Draft | undefined {
  try { return JSON.parse(sessionStorage.getItem(key(noteId)) ?? 'null') ?? undefined } catch { return undefined }
}
export function writeDraft(noteId: number | undefined, draft?: Draft) {
  try {
    if (draft) sessionStorage.setItem(key(noteId), JSON.stringify(draft))
    else sessionStorage.removeItem(key(noteId))
  } catch { /* sem armazenamento, o texto continua na tela */ }
}

export const equal = (a: Form, b: Form) => a.typeId === b.typeId && a.deckId === b.deckId && a.tags.join('\n') === b.tags.join('\n') &&
  [...new Set([...Object.keys(a.fields), ...Object.keys(b.fields)])].every(name => (a.fields[name] ?? '') === (b.fields[name] ?? ''))
