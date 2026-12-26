// Qual nota ou conversa estava aberta na mini janela, para reabrir no mesmo ponto. Guarda só o id, por conta.

import { clearDraft, readDraft, saveDraft } from '../lib/drafts'

type What = 'nota' | 'conversa'

export const lastPlace = (what: What): string | null => readDraft<string>(`janela:${what}`)
export function keepPlace(what: What, id: string | undefined): void {
  if (id) saveDraft(`janela:${what}`, id)
  else clearDraft(`janela:${what}`)
}
