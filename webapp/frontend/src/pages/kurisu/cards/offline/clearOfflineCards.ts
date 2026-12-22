// Limpeza do logout: apaga do aparelho o banco dos cards e a mídia baixada. O servidor não é tocado.

import { DB_NAME, openCardsDb } from './cardsDb'
import { MEDIA_CACHE } from './mediaCache'

export interface ClearResult {
  /** `false`: nada foi apagado porque há respostas que ainda não chegaram ao servidor. */
  cleared: boolean
  /** Respostas guardadas só no aparelho (esperando envio ou recusadas e ainda não vistas). */
  pending: number
}

/**
 * Apaga o IndexedDB `kurisu_cards_v1` e o cache de mídia. Apagar não tem volta: com respostas pendentes,
 * só apaga se `discardPending` vier `true` (a tela pergunta antes).
 */
export async function clearOfflineCards({ discardPending = false, factory = indexedDB, caches: storage = globalThis.caches }: {
  discardPending?: boolean
  factory?: IDBFactory
  caches?: Pick<CacheStorage, 'delete'>
} = {}): Promise<ClearResult> {
  const pending = (await (await openCardsDb(factory)).getAll('revlog_outbox')).length
  if (pending && !discardPending) return { cleared: false, pending }
  // Conexões abertas se fecham sozinhas (onversionchange), o que também impede um sync em voo de regravar.
  await new Promise<void>((resolve, reject) => {
    const request = factory.deleteDatabase(DB_NAME)
    request.onsuccess = () => resolve()
    request.onerror = () => reject(request.error)
    request.onblocked = () => reject(new Error('Feche as outras abas da Makima para concluir a limpeza.'))
  })
  // Fora de HTTPS o navegador não oferece Cache Storage; então não há mídia guardada.
  await storage?.delete(MEDIA_CACHE)
  return { cleared: true, pending }
}
