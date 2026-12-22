import { useEffect, useState } from 'react'
import { Button, ProgressBar, toast, type MenuItem } from '../../../../design'
import { exclusive, offerUndo, track, useUndo } from '../undo'
import type { OutboxRecord } from './cardsDb'
import type { Progress } from './mediaCache'
import { offlineCards } from './runtime'
import { useConnection } from './useConnection'

const formatBytes = (bytes: number) => {
  const [value, unit] = bytes >= 1024 ** 2 ? [bytes / 1024 ** 2, 'MB'] : bytes >= 1024 ? [bytes / 1024, 'KB'] : [bytes, 'B']
  return Number(value).toLocaleString('pt-BR', { maximumFractionDigits: 1 }) + ' ' + unit
}

export function useOfflineDecks() {
  const online = useConnection()
  const { undone, running } = useUndo()
  const [version, refresh] = useState(0)
  const [state, setState] = useState<{ pins: Map<number, boolean>; bytes: number; refused: OutboxRecord[] }>()
  const [job, setJob] = useState<{ id: number; progress?: Progress }>()
  const changed = () => refresh(n => n + 1)
  useEffect(() => {
    if (!globalThis.indexedDB) return
    let active = true
    let off: (() => void) | undefined
    let sequence = 0
    void offlineCards().then(runtime => {
      if (!active) return
      function read() {
        const token = ++sequence
        const { media, engine } = runtime
        void Promise.all([media?.deckDownloads(), media?.usage(), engine.problems()]).then(([pins, usage, refused]) => {
          if (active && token === sequence) setState({
            pins: new Map(pins?.map(pin => [pin.deckId, pin.complete])),
            bytes: usage?.bytes ?? 0, refused,
          })
        }).catch(() => {})
      }
      off = runtime.engine.subscribe(read)
      read()
    }).catch(() => {})
    return () => { active = false; off?.() }
  }, [undone, version])

  function change(id: number, remove: boolean) {
    // Desfazer a remoção baixa tudo de novo, então as duas ações precisam de internet.
    if (!online) return
    void exclusive(async () => {
      setJob({ id })
      try {
        const runtime = await offlineCards()
        const result = await track(runtime.download(async media => {
          if (remove) return media.remove(id)
          await runtime.engine.sync()
          if (!await runtime.db.get('decks', id)) throw new Error('Baralho indisponível.')
          return media.downloadDeck(id, progress => setJob({ id, progress }))
        }))
        offerUndo({
          kind: remove ? 'offline_remove' : 'offline_download',
          offlineDeck: id,
          text: remove ? 'Download removido deste aparelho.'
            : result?.failed.length ? 'Parte da mídia ficou para depois. Você pode tentar baixar de novo.' : 'Baralho disponível offline.',
        })
      } catch { toast('Não foi possível atualizar o download. Tente de novo.') }
      finally { setJob(undefined); changed() }
    })
  }

  function discard(id: string) {
    void exclusive(async () => {
      try {
        const { engine } = await offlineCards()
        const removed = await track(engine.discard([id]))
        if (removed.length) offerUndo({ kind: 'offline_discard', text: 'Resposta retirada da lista.', discardedReviews: removed })
      } catch { toast('Não foi possível retirar a resposta. Tente de novo.') }
    })
  }

  return { state, job, online, running, change, discard, available: !!globalThis.caches && !!globalThis.indexedDB }
}

type OfflineState = ReturnType<typeof useOfflineDecks>

/** A opção de estudar sem internet, para o menu do baralho. Vazia quando não há o que oferecer. */
export function offlineItem(id: number, offline: OfflineState): MenuItem | undefined {
  if (!offline.available) return
  const pinned = offline.state?.pins.get(id) // true: baixado; false: faltou parte; vazio: não está no aparelho
  if (!offline.online && pinned === undefined) return
  const remove = pinned === true
  return {
    id: 'offline', disabled: offline.running || !offline.online,
    // Sem internet, apagar fica travado: o Desfazer precisa dela para baixar tudo de novo.
    label: !offline.online ? 'Apagar do aparelho (só com internet)' : remove ? 'Apagar mídia do aparelho' : pinned === false ? 'Completar download' : 'Baixar para estudar offline',
    onSelect: () => offline.change(id, remove),
  }
}
/** Um download pela metade também pode ser apagado, sem precisar terminar antes. */
export function offlineCleanup(id: number, offline: OfflineState): MenuItem | undefined {
  if (!offline.available || !offline.online || offline.state?.pins.get(id) !== false) return
  return { id: 'offline-remove', label: 'Apagar mídia do aparelho', disabled: offline.running, onSelect: () => offline.change(id, true) }
}

/** Andamento do download de um baralho; some quando termina. */
export function OfflineDeckProgress({ id, offline }: { id: number; offline: OfflineState }) {
  if (offline.job?.id !== id) return null
  const progress = offline.job.progress
  return <div className="kc-offline-deck">
    <div role="status">{progress ? `${progress.done} de ${progress.total} arquivos · ${formatBytes(progress.bytes)}` : 'Preparando…'}</div>
    {progress && <ProgressBar label="Download do baralho" value={progress.done} max={progress.total} />}
  </div>
}

export function OfflineDeckStatus({ offline }: { offline: OfflineState }) {
  const refused = offline.state?.refused
  return <>
    {offline.available && !!offline.state?.bytes && <p className="kc-offline-hint">Mídia no aparelho · {formatBytes(offline.state.bytes)}</p>}
    {!!refused?.length && <details className="kc-more kc-offline-deck">
      <summary>Respostas recusadas ({refused.length})</summary>
      <p>Estas respostas ficaram no aparelho. Você pode ver o motivo e retirá-las da lista.</p>
      <ul>{refused.map(record => <li key={record.client_rev_id}>
        <p>Card {record.card_id} · {record.message || 'Esta resposta ficou fora da revisão sincronizada.'}</p>
        <Button variant="ghost" disabled={offline.running} onClick={() => offline.discard(record.client_rev_id)}>Retirar da lista</Button>
      </li>)}</ul>
    </details>}
  </>
}
