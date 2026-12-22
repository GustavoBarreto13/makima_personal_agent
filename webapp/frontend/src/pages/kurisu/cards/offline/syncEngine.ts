// Sincronização dos cards: envia as respostas dadas sem internet e baixa o que mudou no servidor.
// Contrato em webapp/docs/API.md, seção "Sync offline".
// Regra principal: uma resposta só sai do aparelho quando o servidor confirma que a guardou.

import { api } from '../../../../lib/api'
import { onOfflineSynced } from '../../../../lib/offlineWrites'
import type { CardRow, CardsDb, DeckRow, NoteRow, NoteTypeRow, Op, OutboxRecord, Row, StoreName } from './cardsDb'

const ROOT = '/api/kurisu/cards/sync'
const MAX_BATCH = 500 // limite do servidor por envio

export type NewReview = Pick<OutboxRecord, 'client_rev_id' | 'card_id' | 'rating' | 'reviewed_at' | 'duration_ms'>
export interface PushResponse {
  status: string
  results: { client_rev_id: string; card_id: number; status: string; revlog_id: number | null; message: string | null }[]
  cards: CardRow[]
}
export interface PullResponse {
  status: string
  server_time: string
  next_page: { since: string | null; until: string; note_id: number; card_id: number } | null
  config: Record<string, unknown> | null
  presets: Row[]
  decks: DeckRow[]
  notetypes: NoteTypeRow[]
  notes: NoteRow[]
  cards: CardRow[]
}
export interface PushReport { sent: number; kept: number; refused: number }

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const WITH_ZONE = /(Z|[+-]\d{2}:?\d{2})$/i // data ISO termina em "Z" ou em "-03:00"

// O servidor recusa o lote INTEIRO se um item estiver errado, então conferimos antes de guardar.
function check(r: NewReview) {
  const ok = UUID.test(r.client_rev_id) && Number.isInteger(r.card_id) && r.card_id >= 1
    && [1, 2, 3, 4].includes(r.rating) && WITH_ZONE.test(r.reviewed_at) && !Number.isNaN(Date.parse(r.reviewed_at))
    && (r.duration_ms === undefined || (Number.isInteger(r.duration_ms) && r.duration_ms >= 0))
  if (!ok) throw new Error('Resposta inválida: não foi guardada.')
}

/** Grava o que veio com conteúdo e apaga o que veio marcado com `deleted_at`. */
const apply = (store: Exclude<StoreName, 'revlog_outbox' | 'meta'>, rows: Row[]): Op[] =>
  rows.map(row => (row.deleted_at ? { store, del: row.id } : { store, put: row }))

export function createSyncEngine({ db, post = api.post, subscribeSynced = onOfflineSynced }: {
  db: CardsDb
  post?: <T>(path: string, body: unknown) => Promise<T>
  subscribeSynced?: (listener: () => void) => () => void
}) {
  const listeners = new Set<() => void>()
  const notify = () => listeners.forEach(listener => listener())
  let running: Promise<PushReport> | undefined
  let again = false // chegou resposta nova enquanto a rodada acontecia: fazer mais uma

  // Trava: "marcar que vai enviar" e "cancelar" fazem fila, um de cada vez, na ordem em que foram pedidos.
  let queueTail: Promise<unknown> = Promise.resolve()
  function locked<T>(task: () => Promise<T>): Promise<T> {
    const result = queueTail.then(task)
    queueTail = result.catch(() => undefined)
    return result
  }

  const all = () => db.getAll('revlog_outbox')
  const byTime = (a: OutboxRecord, b: OutboxRecord) => Date.parse(a.reviewed_at) - Date.parse(b.reviewed_at)
  const pending = async () => (await all()).filter(r => !r.status).sort(byTime)
  const problems = async () => (await all()).filter(r => r.status).sort(byTime)

  async function push(): Promise<PushReport> {
    const queue = await pending() // foto da fila: cada item é enviado uma vez por rodada
    const report = { sent: 0, kept: 0, refused: 0 }
    for (let start = 0; start < queue.length; start += MAX_BATCH) {
      // Sem internet declarada pelo aparelho, nada sai: não marca, e o desfazer local continua valendo.
      if (globalThis.navigator?.onLine === false) throw new TypeError('Sem internet: envio adiado.')
      // Relê a fila e marca a tentativa ANTES do envio: se a resposta se perder, o servidor pode ter
      // gravado, então o aparelho não pode mais dizer que cancelou.
      const batch = await locked(async () => {
        const marked: OutboxRecord[] = []
        for (const { client_rev_id } of queue.slice(start, start + MAX_BATCH)) {
          const current = await db.get('revlog_outbox', client_rev_id)
          if (current && !current.status) marked.push({ ...current, attempted: true })
        }
        await db.write(marked.map(record => ({ store: 'revlog_outbox', put: record })))
        return marked
      })
      if (!batch.length) continue
      // Se a rede cair aqui, o erro sobe e nada é apagado; reenviar é seguro (vira "duplicate").
      const response = await post<PushResponse>(ROOT + '/push', {
        reviews: batch.map(({ client_rev_id, card_id, rating, reviewed_at, duration_ms }) =>
          ({ client_rev_id, card_id, rating, reviewed_at, duration_ms })),
      })
      const results = new Map(response.results.map(r => [r.client_rev_id.toLowerCase(), r]))
      const ops: Op[] = apply('cards', response.cards)
      for (const record of batch) {
        const result = results.get(record.client_rev_id.toLowerCase())
        if (result && ['applied', 'logged', 'duplicate'].includes(result.status)) {
          ops.push({ store: 'revlog_outbox', del: record.client_rev_id })
          report.sent++
        } else if (result && (result.status === 'rejected' || result.status === 'conflict')) {
          // Fica guardada e visível, com o motivo, até a pessoa decidir o que fazer.
          ops.push({ store: 'revlog_outbox', put: { ...record, status: result.status, message: result.message } })
          report.refused++
        } else {
          report.kept++ // "retry", status desconhecido ou item sem resposta: tenta de novo depois
        }
      }
      await db.write(ops)
    }
    return report
  }

  async function pull(): Promise<void> {
    const since = (await db.get('meta', 'since'))?.value as string | undefined
    let page: PullResponse['next_page'] = null
    let first = true
    do {
      const data: PullResponse = await post<PullResponse>(ROOT + '/pull', page ? { page } : since ? { since } : {})
      const ops: Op[] = []
      if (first) {
        // Estas listas vêm completas: substituem o que há no aparelho.
        for (const store of ['presets', 'decks', 'notetypes'] as const) {
          ops.push({ store, clear: true }, ...apply(store, data[store]))
        }
        if (data.config) ops.push({ store: 'meta', put: { key: 'config', value: data.config } })
        // Download completo: o que sobrou de antes pode já ter sido apagado no servidor.
        if (!since) ops.push({ store: 'notes', clear: true }, { store: 'cards', clear: true })
        first = false
      }
      ops.push(...apply('notes', data.notes), ...apply('cards', data.cards))
      page = data.next_page
      // O marcador só avança na última página, junto com os dados dela.
      if (!page) ops.push({ store: 'meta', put: { key: 'since', value: data.server_time } })
      await db.write(ops)
    } while (page)
  }

  /** Envia e depois baixa. Chamadas simultâneas compartilham a mesma rodada. */
  function sync(): Promise<PushReport> {
    return running ??= (async () => {
      try {
        const total: PushReport = { sent: 0, kept: 0, refused: 0 }
        do {
          again = false
          const round = await push()
          total.sent += round.sent
          total.refused += round.refused
          total.kept = round.kept
          await pull()
        } while (again)
        return total
      } finally {
        running = undefined
        notify()
      }
    })()
  }

  return {
    push, pull, sync, pending, problems,
    idle: () => running?.catch(() => undefined),
    /** Guarda uma resposta no aparelho (não envia; chame `sync`). */
    async record(review: NewReview, attempted = false) {
      check(review)
      await locked(async () => {
        if (await db.get('revlog_outbox', review.client_rev_id)) return
        await db.write([{ store: 'revlog_outbox', put: { ...review, ...(attempted ? { attempted } : {}) } }])
      })
      if (running) again = true
      notify()
    },
    /**
     * Desfazer de uma resposta que nunca saiu do aparelho (ou que o servidor recusou). `false`: já foi
     * ou pode ter ido (use a rota /review/undo depois de sincronizar).
     */
    cancel(clientRevId: string) {
      return locked(async () => {
        const record = await db.get('revlog_outbox', clientRevId)
        if (!record || (record.attempted && !record.status)) return false
        await db.write([{ store: 'revlog_outbox', del: clientRevId }])
        notify()
        return true
      })
    },
    /** Tira recusadas da lista. Devolve o que saiu, para o Desfazer chamar `restore`. */
    async discard(ids: string[]) {
      const removed = (await problems()).filter(r => ids.includes(r.client_rev_id))
      await db.write(removed.map(r => ({ store: 'revlog_outbox', del: r.client_rev_id })))
      notify()
      return removed
    },
    async restore(records: OutboxRecord[]) {
      await db.write(records.map(r => ({ store: 'revlog_outbox', put: { ...r } })))
      notify()
    },
    /** Avisa a tela quando a fila ou os dados mudam. Devolve a função que cancela o aviso. */
    subscribe(listener: () => void) {
      listeners.add(listener)
      return () => { listeners.delete(listener) }
    },
    /** Sincroniza agora, quando a internet volta e quando a fila geral do app é enviada. */
    start(onError: (error: unknown) => void = error => console.warn('Sync dos cards adiado:', error)) {
      const run = () => {
        if (globalThis.navigator?.onLine !== false) sync().catch(onError)
      }
      const off = subscribeSynced(run)
      window.addEventListener('online', run)
      run()
      return () => {
        off()
        window.removeEventListener('online', run)
      }
    },
  }
}
export type SyncEngine = ReturnType<typeof createSyncEngine>
