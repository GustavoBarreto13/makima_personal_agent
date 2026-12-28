// Flashcards no app Android: os textos, as respostas à espera de envio e a mídia ficam cifrados com a chave do cofre (spec 102).
// No site nada muda: o navegador guarda como sempre guardou.

import { isNativeApp } from '../native/nativeAuth'
import type { Seal } from '../pages/kurisu/cards/offline/cardsDb'
import { CARD_FILES } from './files'
import { vaultReady } from './layer'
import { vault } from './vault'

/** Espera a trava abrir. Se o cofre não abriu, os cards só funcionam com internet. */
async function open(): Promise<void> {
  if (!(await vaultReady())) throw new Error('Armazenamento offline indisponível.')
}

export function cardSeal(): Seal | undefined {
  if (!isNativeApp()) return undefined
  return {
    wrap: async (row) => { await open(); return vault.sealed.wrap(row) },
    unwrap: async (sealed) => { await open(); return vault.sealed.unwrap(sealed as Parameters<typeof vault.sealed.unwrap>[0]) },
  }
}

/** O mesmo formato do depósito de arquivos do navegador, guardado no cofre. */
const box = {
  open: async () => {
    await open()
    return {
      match: async (name: string) => { const f = await vault.file(CARD_FILES + name); return f ? new Response(f, { headers: { 'Content-Type': f.type } }) : undefined },
      put: async (name: string, res: Response) => vault.saveFiles([{ path: CARD_FILES + name, file: await res.blob(), agent: CARD_FILES, version: '' }]),
      delete: async (name: string) => { await vault.dropFiles([CARD_FILES + name]); return true },
    }
  },
  delete: async () => { await vault.dropFiles(vault.files().filter(([, f]) => f.agent === CARD_FILES).map(([p]) => p)); return true },
}
export const cardCaches = (): Pick<CacheStorage, 'open' | 'delete'> | undefined =>
  (isNativeApp() ? (box as unknown as Pick<CacheStorage, 'open' | 'delete'>) : globalThis.caches)
