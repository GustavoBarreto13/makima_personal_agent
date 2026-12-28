import { cardCaches, cardSeal } from '../../../../offline/cardFiles'
import { openCardsDb } from './cardsDb'
import { createMediaCache, type MediaCache } from './mediaCache'
import { createSyncEngine } from './syncEngine'

export const disconnected = () => navigator.onLine === false
export const networkFailure = (error: unknown) => disconnected() || error instanceof TypeError

function createRuntime(db: Awaited<ReturnType<typeof openCardsDb>>) {
  const engine = createSyncEngine({ db })
  const caches = cardCaches()
  const media = caches ? createMediaCache({ db, caches }) : undefined
  let downloads: Promise<unknown> = Promise.resolve()
  let paused = false
  let stop: (() => void) | undefined
  function stopSync() {
    stop?.()
    stop = undefined
  }
  return {
    db, engine, media,
    start() {
      paused = false
      stop ??= engine.start(() => {})
      return stopSync
    },
    async pause() {
      paused = true
      stopSync()
      await Promise.all([downloads, engine.idle()])
    },
    download<T>(work: (cache: MediaCache) => Promise<T>) {
      if (!media || paused) return Promise.reject(new Error('Armazenamento offline indisponível.'))
      const next = downloads.then(() => {
        if (paused) throw new Error('Armazenamento offline pausado.')
        return work(media)
      })
      downloads = next.catch(() => {})
      return next
    },
  }
}

let current: Promise<ReturnType<typeof createRuntime>> | undefined
let factory: IDBFactory | undefined

export function offlineCards() {
  if (factory !== globalThis.indexedDB) {
    factory = globalThis.indexedDB
    current = undefined
  }
  if (!factory) return Promise.reject(new Error('Armazenamento offline indisponível.'))
  return current ??= openCardsDb(factory, cardSeal()).then(createRuntime).catch(error => {
    current = undefined
    throw error
  })
}

export async function pauseOfflineCards() {
  await (await current)?.pause()
}

export function resetOfflineCards() {
  current = undefined
}
