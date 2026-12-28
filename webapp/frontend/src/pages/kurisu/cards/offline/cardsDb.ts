// Banco de dados dentro do próprio aparelho (IndexedDB, o "armário" do navegador) com a cópia dos
// cards e a fila de respostas dadas sem internet. Cada "gaveta" (store) guarda um tipo de coisa.
// Este arquivo só embrulha o IndexedDB (que funciona com eventos) em funções com `await`.

export const DB_NAME = 'kurisu_cards_v1'

/** Registro vindo do servidor: sempre tem `id`; os demais campos são os do banco. */
export interface Row { id: number; deleted_at?: string | null; [field: string]: unknown }
export interface DeckRow extends Row { parent_id?: number | null }
export interface NoteTypeRow extends Row { css?: string; templates?: { qfmt?: string; afmt?: string }[] }
export interface NoteRow extends Row { notetype_id?: number; media?: string[] }
export interface CardRow extends Row { note_id?: number; deck_id?: number; orig_deck_id?: number | null }

/** Uma resposta esperando envio. Sem `status`: ainda vai ser enviada. Com `status`: o servidor recusou. */
export interface OutboxRecord {
  client_rev_id: string
  card_id: number
  rating: number
  reviewed_at: string
  duration_ms?: number
  /** Já houve tentativa de envio: o servidor pode ter a resposta. */
  attempted?: boolean
  status?: 'rejected' | 'conflict'
  message?: string | null
}
/** Anotações soltas: marcador do último download, configuração, índice de mídia. */
export interface MetaRow { key: string; [field: string]: unknown }

export interface Stores {
  decks: DeckRow
  presets: Row
  notetypes: NoteTypeRow
  notes: NoteRow
  cards: CardRow
  revlog_outbox: OutboxRecord
  meta: MetaRow
}
export type StoreName = keyof Stores
// Nome do campo que identifica cada registro em cada gaveta.
const KEYS: Record<StoreName, string> = {
  decks: 'id', presets: 'id', notetypes: 'id', notes: 'id', cards: 'id', revlog_outbox: 'client_rev_id', meta: 'key',
}

/** Uma mudança: gravar (`put`), apagar (`del`) ou esvaziar a gaveta (`clear`). */
export type Op = { store: StoreName } & (
  | { put: object; del?: never; clear?: never }
  | { del: IDBValidKey; put?: never; clear?: never }
  | { clear: true; put?: never; del?: never }
)

export interface CardsDb {
  get<S extends StoreName>(store: S, key: IDBValidKey): Promise<Stores[S] | undefined>
  getAll<S extends StoreName>(store: S): Promise<Stores[S][]>
  /** Aplica todas as mudanças juntas: se uma falhar, nenhuma vale. */
  write(ops: Op[]): Promise<void>
}

/** Como cifrar e abrir cada registro. Só o app Android usa (offline/cardFiles.ts); a chave do registro continua legível. */
export interface Seal { wrap: (row: object) => Promise<object>; unwrap: (sealed: object) => Promise<unknown> }

/** Abre (e cria, na primeira vez) o banco. `factory` existe para os testes. */
export async function openCardsDb(factory: IDBFactory = indexedDB, seal?: Seal): Promise<CardsDb> {
  const db = await openPlain(factory)
  return seal ? sealed(db, seal) : db
}

/** O mesmo banco, com os registros cifrados. O que já estava legível é cifrado na primeira abertura, sem perder resposta. */
async function sealed(db: CardsDb, { wrap, unwrap }: Seal): Promise<CardsDb> {
  type Kept = { sealed?: object }
  const close = async (store: StoreName, row: object) => ({ [KEYS[store]]: (row as Record<string, unknown>)[KEYS[store]], sealed: await wrap(row) })
  const open = async <T,>(row: T): Promise<T> => { const s = (row as Kept | undefined)?.sealed; return s ? (await unwrap(s)) as T : row }
  for (const store of Object.keys(KEYS) as StoreName[]) {
    const plain = (await db.getAll(store)).filter((r) => !(r as Kept).sealed)
    if (plain.length) await db.write(await Promise.all(plain.map(async (r) => ({ store, put: await close(store, r) }))))
  }
  return {
    get: async (store, key) => open(await db.get(store, key)),
    getAll: async (store) => Promise.all((await db.getAll(store)).map(open)),
    write: async (ops) => db.write(await Promise.all(ops.map(async (op) => (op.put ? { ...op, put: await close(op.store, op.put) } : op)))),
  }
}

function openPlain(factory: IDBFactory): Promise<CardsDb> {
  return new Promise((resolve, reject) => {
    const request = factory.open(DB_NAME, 1)
    request.onupgradeneeded = () => {
      const db = request.result
      for (const [name, keyPath] of Object.entries(KEYS)) {
        if (!db.objectStoreNames.contains(name)) db.createObjectStore(name, { keyPath })
      }
    }
    request.onerror = () => reject(request.error)
    request.onsuccess = () => resolve(wrap(request.result))
  })
}

function wrap(db: IDBDatabase): CardsDb {
  // Quando alguém pede para apagar o banco (logout), fecha esta conexão para não travar a exclusão.
  db.onversionchange = () => db.close()
  // Abre uma transação, roda `work` e só responde quando o navegador confirmar que gravou.
  function run<T>(stores: string[], mode: IDBTransactionMode, work: (tx: IDBTransaction) => T): Promise<T> {
    return new Promise((resolve, reject) => {
      const tx = db.transaction(stores, mode)
      let result: T
      const failed = () => reject(tx.error ?? new Error('Não foi possível gravar no aparelho.'))
      tx.oncomplete = () => resolve(result)
      tx.onerror = failed
      tx.onabort = failed
      try {
        result = work(tx)
      } catch (err) {
        tx.abort()
        reject(err)
      }
    })
  }
  return {
    get: (store, key) => run([store], 'readonly', tx => tx.objectStore(store).get(key)).then(r => r.result),
    getAll: store => run([store], 'readonly', tx => tx.objectStore(store).getAll()).then(r => r.result),
    async write(ops) {
      if (!ops.length) return
      await run([...new Set(ops.map(op => op.store))], 'readwrite', tx => {
        for (const op of ops) {
          const store = tx.objectStore(op.store)
          if (op.put) store.put(op.put)
          else if (op.del !== undefined) store.delete(op.del)
          else store.clear()
        }
      })
    },
  }
}

/** Lê de uma vez o que a fila de estudo offline precisa (ver `studyQueue.ts`). */
export async function readLocalData(db: CardsDb) {
  const [cards, notes, notetypes, decks, presets, outbox, config] = await Promise.all([
    db.getAll('cards'), db.getAll('notes'), db.getAll('notetypes'), db.getAll('decks'), db.getAll('presets'),
    db.getAll('revlog_outbox'), db.get('meta', 'config'),
  ])
  return { cards, notes, notetypes, decks, presets, outbox, config: (config?.value ?? {}) as Record<string, unknown> }
}
