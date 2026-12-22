// Rascunho do editor de oclusão. É a única fonte do que está na tela: o Desfazer e um envio de imagem que termina
// depois de a pessoa sair escrevem aqui, com o editor aberto ou fechado.
import { useSyncExternalStore } from 'react'
import { clashesOf, mergeDrawing, sameDrawing, type Drawing } from './core/occlusion'
import type { OcclusionPending } from './occlusionWrites'

export interface OcclusionForm { deckId: number; fields: Record<string, string>; tags: string[]; drawing: Drawing }
/** `base` é o que estava salvo quando a pessoa começou. `pending` são pedidos ainda sem resposta. */
export interface OcclusionDraft { form: OcclusionForm; base: OcclusionForm; pending: OcclusionPending }

/** Lugar da nota nova. Não é o `undefined` do card de texto: os dois rascunhos convivem. */
export const NEW = -1
const key = (slot: number) => 'makima:cards:occlusion:' + (slot === NEW ? 'new' : slot)
const memory = new Map<number, OcclusionDraft | undefined>()
const views = new Set<() => void>()

const names = (...forms: OcclusionForm[]) => [...new Set(forms.flatMap(f => Object.keys(f.fields)))]
const tagsOf = (f: OcclusionForm) => f.tags.join('\n')
export const sameForm = (a: OcclusionForm, b: OcclusionForm) => a.deckId === b.deckId && tagsOf(a) === tagsOf(b) &&
  names(a, b).every(name => (a.fields[name] ?? '') === (b.fields[name] ?? '')) && sameDrawing(a.drawing, b.drawing)

/** O que `mine` mudou em relação a `base` vale; o resto acompanha `theirs`. */
export function mergeForm(theirs: OcclusionForm, base: OcclusionForm, mine: OcclusionForm): OcclusionForm {
  const fields = { ...theirs.fields }
  for (const name of names(base, mine)) if ((mine.fields[name] ?? '') !== (base.fields[name] ?? '')) fields[name] = mine.fields[name] ?? ''
  return { fields, deckId: mine.deckId !== base.deckId ? mine.deckId : theirs.deckId, tags: tagsOf(mine) !== tagsOf(base) ? mine.tags : theirs.tags,
    drawing: mergeDrawing(theirs.drawing, base.drawing, mine.drawing) }
}

export function readOcclusion(slot: number): OcclusionDraft | undefined {
  if (!memory.has(slot)) {
    let draft: OcclusionDraft | undefined
    try { draft = JSON.parse(sessionStorage.getItem(key(slot)) ?? 'null') ?? undefined } catch { draft = undefined }
    memory.set(slot, draft)
  }
  return memory.get(slot)
}
export function writeOcclusion(slot: number, draft?: OcclusionDraft) {
  const kept = draft && (draft.pending.length || !sameForm(draft.form, draft.base)) ? draft : undefined
  memory.set(slot, kept)
  try {
    if (kept) sessionStorage.setItem(key(slot), JSON.stringify(kept))
    else sessionStorage.removeItem(key(slot))
  } catch { /* sem armazenamento, o desenho vale até recarregar a página */ }
  views.forEach(run => run())
}

/** O rascunho sobre o que está salvo agora, e o que mudou nos dois lados. */
export function currentOcclusion(draft: OcclusionDraft | undefined, saved: OcclusionForm) {
  if (!draft) return { form: saved, pending: [] as OcclusionPending, clash: [] as string[] }
  const { form, base, pending } = draft
  if (sameForm(base, saved)) return { form, pending, clash: [] }
  const three = (pick: (f: OcclusionForm) => string) => new Set([pick(saved), pick(base), pick(form)]).size === 3
  const clash = pending.length ? [] // a diferença pode ser o próprio pedido sem resposta; o salvar confere
    : [...clashesOf(saved.drawing, base.drawing, form.drawing), ...names(form).filter(name => three(f => f.fields[name] ?? '')).map(name => `“${name}”`),
      ...three(tagsOf) ? ['Etiquetas'] : [], ...three(f => String(f.deckId)) ? ['Baralho'] : []]
  return { form: mergeForm(saved, base, form), pending, clash }
}

function subscribe(run: () => void) {
  views.add(run)
  return () => { views.delete(run) }
}
export const useOcclusionDraft = (slot: number) => useSyncExternalStore(subscribe, () => readOcclusion(slot))

/** Só para testes: volta ao estado de uma página recém-carregada. */
export function __resetOcclusion() { memory.clear() }
