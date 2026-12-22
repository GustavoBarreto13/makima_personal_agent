import { useEffect, useId, useState } from 'react'
import { Button, ProgressBar, toast } from '../../../../design'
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

export function OfflineDeckButton({ id, offline }: { id: number; offline: OfflineState }) {
  const hint = useId()
  if (!offline.available) return null
  const pinned = offline.state?.pins.get(id)
  const working = offline.job?.id === id
  const progress = working ? offline.job?.progress : undefined
  if (!offline.online && pinned === undefined && !working) return null
  return <details className="kc-offline-deck">
    <summary>{pinned ? 'Disponível offline · baixado' : 'Disponível offline'}</summary>
    <div className="kc-row">
      {!pinned && <Button icon="download" disabled={offline.running || !offline.online} onClick={() => offline.change(id, false)}>
        {pinned === false ? 'Completar download' : 'Baixar para estudar offline'}
      </Button>}
      {pinned !== undefined && <Button variant="ghost" disabled={offline.running || !offline.online}
        aria-describedby={offline.online ? undefined : hint} onClick={() => offline.change(id, true)}>Apagar mídia do aparelho</Button>}
    </div>
    {pinned !== undefined && !offline.online && <p id={hint}>Para apagar, conecte-se à internet. Assim dá para desfazer e baixar de novo.</p>}
    {working && <div role="status">
      {progress ? `${progress.done} de ${progress.total} arquivos · ${formatBytes(progress.bytes)}` : 'Preparando…'}
    </div>}
    {progress && <ProgressBar label="Download do baralho" value={progress.done} max={progress.total} />}
  </details>
}

export function OfflineDeckStatus({ offline }: { offline: OfflineState }) {
  const refused = offline.state?.refused
  return <>
    {offline.available && offline.state && <p className="kc-offline-hint">Mídia no aparelho · {formatBytes(offline.state.bytes)}</p>}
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
