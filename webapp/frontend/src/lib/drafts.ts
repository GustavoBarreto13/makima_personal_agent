// Rascunhos guardados no aparelho: o que a pessoa escreveu e ainda não salvou volta depois de fechar o app.
//
// Ficam separados por conta, num registro só por conta. Assim, sair da conta apaga todos de uma vez e nenhum rascunho
// aparece para quem entrar depois.

import { readJSON, writeJSON } from '../design/core/ports'
import { webStorage } from '../design/headless/web'
import { readLastUser } from '../pwa/session'

type Drafts = Record<string, unknown>
const keyOf = (account: string) => `makima:drafts:${account}`
/** Conta aberta neste aparelho; sem conta conhecida, nada é guardado. */
const owner = (): string => readLastUser(webStorage)?.email ?? ''

/** Lê um rascunho pelo nome (`null` se não há). */
export function readDraft<T>(name: string): T | null {
  const account = owner()
  return account ? ((readJSON<Drafts>(webStorage, keyOf(account), {})[name] as T | undefined) ?? null) : null
}

/** Guarda um rascunho, trocando o anterior de mesmo nome. */
export function saveDraft(name: string, value: unknown): void {
  const account = owner()
  if (account) writeJSON(webStorage, keyOf(account), { ...readJSON<Drafts>(webStorage, keyOf(account), {}), [name]: value })
}

/** Apaga um rascunho (foi salvo de verdade ou descartado). */
export function clearDraft(name: string): void {
  const account = owner()
  if (!account) return
  const { [name]: _gone, ...rest } = readJSON<Drafts>(webStorage, keyOf(account), {})
  if (Object.keys(rest).length) writeJSON(webStorage, keyOf(account), rest)
  else webStorage.remove(keyOf(account))
}

/** Apaga todos os rascunhos de uma conta (ao sair dela). */
export function clearAccountDrafts(account: string): void {
  webStorage.remove(keyOf(account))
}
