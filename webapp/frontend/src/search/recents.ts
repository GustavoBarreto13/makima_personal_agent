// Buscas recentes, só neste aparelho. Moram junto dos rascunhos da conta, então sair da conta apaga todas (FR-044).

import { foldText } from '../design/headless/commands'
import { clearDraft, readDraft, saveDraft } from '../lib/drafts'

const NAME = 'search'
const MAX = 6

export const readRecents = (): string[] => readDraft<string[]>(NAME) ?? []

/** Grava a lista inteira; vazia, some do aparelho. */
export function writeRecents(list: string[]): void {
  if (list.length) saveDraft(NAME, list.slice(0, MAX))
  else clearDraft(NAME)
}

/** Põe uma busca na frente. A mesma palavra com outro acento ou maiúscula não aparece duas vezes. */
export function rememberSearch(term: string): void {
  writeRecents([term, ...readRecents().filter((r) => foldText(r) !== foldText(term))])
}
