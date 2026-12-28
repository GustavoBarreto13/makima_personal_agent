// O cofre: tudo que o app guarda para usar sem internet fica aqui, cifrado (spec 102, FR-007, FR-008 e FR-010).
//
// "Cifrado" quer dizer embaralhado com uma chave: quem copiar os arquivos do app vê só bytes sem sentido. A chave mora no
// cofre do Android (Keystore) e só é lida depois que a trava do app abre. Ao travar, ela sai da memória junto com o resto.
//
// O que há dentro de cada conta (um banco por conta):
//   leituras  respostas de telas, pelo endereço delas. O endereço também é cifrado, porque pode ter nome ou data do diário;
//   estado    a fila de envios e afins, que precisam responder na hora: ficam na memória e são gravados logo depois;
//   arquivos  fotos, capas e anexos, com limite de espaço (quem cuida do limite é `files.ts`).

import { SecureStorage } from '@aparajita/capacitor-secure-storage'
import type { Storage } from '../design/core/ports'

/** Uma leitura guardada, sem o conteúdo. */
export interface Entry { id: string; agent: string; version: string; savedAt: number; size: number }
/** Um arquivo guardado. `usedAt` decide quem sai primeiro quando falta espaço. */
export interface FileEntry { id: string; agent: string; version: string; size: number; usedAt: number; type: string }
export interface Saved { path: string; agent: string; version: string; data: unknown; savedAt?: number }

/** Onde a chave mora. No celular é o cofre do Android; nos testes, um objeto simples. */
export interface KeyStore {
  get(name: string): Promise<string | null>
  set(name: string, value: string): Promise<void>
  remove(name: string): Promise<void>
}

const androidKeys: KeyStore = {
  get: async (name) => (await SecureStorage.getItem(name)) ?? null,
  set: async (name, value) => { await SecureStorage.setItem(name, value) },
  remove: async (name) => { await SecureStorage.remove(name) },
}

const STORE = 'rows'
interface Row { id: string; iv: Uint8Array; zip: boolean; body: ArrayBuffer }

const text = { on: new TextEncoder(), off: new TextDecoder() }
const newId = () => crypto.randomUUID()

/** Passa bytes por um compactador do navegador. Notas ocupam cerca de um quarto do tamanho. */
async function pipe(bytes: Uint8Array, through: 'zip' | 'unzip'): Promise<Uint8Array> {
  const stream = through === 'zip' ? new CompressionStream('gzip') : new DecompressionStream('gzip')
  const writer = stream.writable.getWriter()
  // Escrever e ler ao mesmo tempo: esperar um terminar antes do outro travaria os dois.
  const written = writer.write(bytes as BufferSource).then(() => writer.close())
  const [out] = await Promise.all([new Response(stream.readable).arrayBuffer(), written])
  return new Uint8Array(out)
}

/** Endereço sempre escrito do mesmo jeito: parâmetros em ordem, sem os vazios. A mesma regra do servidor (offline_catalog.py). */
export function canonical(path: string): string {
  const [base, query = ''] = path.split('?')
  const parts = [...new URLSearchParams(query)].filter(([, v]) => v !== '')
    .sort(([a, x], [b, y]) => (a === b ? (x < y ? -1 : 1) : a < b ? -1 : 1))
  return parts.length ? `${base}?${new URLSearchParams(parts)}` : base
}

export class Vault {
  private key: CryptoKey | null = null
  private db: IDBDatabase | null = null
  private owner: string | null = null
  private reads = new Map<string, Entry>()
  private kept = new Map<string, FileEntry>()
  private memory = new Map<string, string>()
  /** Gravações do estado, uma atrás da outra. */
  private saving: Promise<void> = Promise.resolve()
  private listeners = new Set<() => void>()

  constructor(private readonly keys: KeyStore = androidKeys, private readonly factory: () => IDBFactory = () => globalThis.indexedDB) {}

  get isOpen(): boolean { return this.key !== null }
  /** Avisa quando o cofre abre, fecha ou muda. */
  subscribe(l: () => void): () => void { this.listeners.add(l); return () => { this.listeners.delete(l) } }
  private emit(): void { this.listeners.forEach((l) => l()) }

  // ── Abrir, fechar e apagar ─────────────────────────────────────────────────

  private dbName = (owner: string) => `makima-${owner}`
  private keyName = (owner: string) => `makima-offline-key:${owner}`

  /** Abre o cofre de uma conta. Na primeira vez, cria a chave. */
  async open(owner: string): Promise<void> {
    if (this.key && this.owner === owner) return
    if (this.key) await this.close()
    const saved = await this.keys.get(this.keyName(owner))
    const raw = saved ? Uint8Array.from(atob(saved), (c) => c.charCodeAt(0)) : crypto.getRandomValues(new Uint8Array(32))
    if (!saved) await this.keys.set(this.keyName(owner), btoa(String.fromCharCode(...raw)))
    const key = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['encrypt', 'decrypt'])
    this.db = await this.connect(this.dbName(owner))
    this.owner = owner
    this.key = key
    this.reads = new Map(Object.entries((await this.load<Record<string, Entry>>('index')) ?? {}))
    this.kept = new Map(Object.entries((await this.load<Record<string, FileEntry>>('files')) ?? {}))
    this.memory = new Map(Object.entries((await this.load<Record<string, string>>('state')) ?? {}))
    this.emit()
  }

  /** Fecha: a chave e tudo que estava aberto saem da memória. O que estava sendo gravado termina antes. */
  async close(): Promise<void> {
    await this.saving.catch(() => {})
    this.db?.close()
    this.key = this.db = this.owner = null
    this.reads.clear(); this.kept.clear(); this.memory.clear()
    this.emit()
  }

  /** Apaga tudo de uma conta, com a chave. Funciona com o cofre fechado. Sem a chave, o que sobrar é ilegível. */
  async erase(owner: string): Promise<void> {
    if (this.owner === owner) await this.close()
    await this.keys.remove(this.keyName(owner)).catch(() => {})
    await new Promise<void>((resolve) => {
      const r = this.factory().deleteDatabase(this.dbName(owner))
      r.onsuccess = r.onerror = r.onblocked = () => resolve()
    })
  }

  private connect(name: string): Promise<IDBDatabase> {
    return new Promise((resolve, reject) => {
      const r = this.factory().open(name, 1)
      r.onupgradeneeded = () => { r.result.createObjectStore(STORE, { keyPath: 'id' }) }
      r.onerror = () => reject(r.error)
      r.onsuccess = () => { r.result.onversionchange = () => r.result.close(); resolve(r.result) }
    })
  }

  private run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T> | void): Promise<T | undefined> {
    return new Promise((resolve, reject) => {
      if (!this.db) return reject(new Error('Cofre fechado.'))
      const tx = this.db.transaction([STORE], mode)
      const answer = work(tx.objectStore(STORE))
      tx.oncomplete = () => resolve(answer ? answer.result : undefined)
      tx.onerror = tx.onabort = () => reject(tx.error ?? new Error('Não foi possível gravar no aparelho.'))
    })
  }

  // ── Cifrar ─────────────────────────────────────────────────────────────────

  private async seal(id: string, bytes: Uint8Array, zip = true): Promise<Row> {
    if (!this.key) throw new Error('Cofre fechado.')
    const key = this.key
    const small = zip && bytes.length > 512 && typeof CompressionStream !== 'undefined'
    const iv = crypto.getRandomValues(new Uint8Array(12))
    const body = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, (small ? await pipe(bytes, 'zip') : bytes) as BufferSource)
    return { id, iv, zip: small, body }
  }

  private async unseal(row: Row): Promise<Uint8Array> {
    if (!this.key) throw new Error('Cofre fechado.')
    const bytes = new Uint8Array(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: row.iv as BufferSource }, this.key, row.body))
    return row.zip ? pipe(bytes, 'unzip') : bytes
  }

  private json = (id: string, value: unknown) => this.seal(id, text.on.encode(JSON.stringify(value)))

  /** Lê uma linha. O que não abre (chave trocada, arquivo quebrado) conta como não guardado. */
  private async load<T>(id: string): Promise<T | null> {
    const row = await this.run<Row>('readonly', (s) => s.get(id))
    if (!row) return null
    try { return JSON.parse(text.off.decode(await this.unseal(row))) as T } catch { return null }
  }

  // ── Leituras ───────────────────────────────────────────────────────────────

  /** O que há guardado de um endereço, sem abrir o conteúdo. */
  entry(path: string): Entry | undefined { return this.reads.get(canonical(path)) }
  /** Todos os endereços guardados. */
  entries(): [string, Entry][] { return [...this.reads] }

  async read<T = unknown>(path: string): Promise<{ data: T; savedAt: number } | null> {
    const entry = this.reads.get(canonical(path))
    if (!entry) return null
    const data = await this.load<{ data: T }>(entry.id)
    return data ? { data: data.data, savedAt: entry.savedAt } : null
  }

  /** Guarda várias leituras de uma vez: ou entram todas, ou nenhuma. Por isso a cópia continua de onde parou. */
  async save(items: Saved[]): Promise<void> {
    if (!items.length || !this.key) return
    const next = new Map(this.reads)
    const rows = await Promise.all(items.map(async (item) => {
      const path = canonical(item.path)
      const id = next.get(path)?.id ?? newId()
      const row = await this.json(id, { data: item.data })
      next.set(path, { id, agent: item.agent, version: item.version, savedAt: item.savedAt ?? Date.now(), size: row.body.byteLength })
      return row
    }))
    const index = await this.json('index', Object.fromEntries(next))
    await this.run('readwrite', (s) => { [...rows, index].forEach((r) => s.put(r)) })
    this.reads = next
    this.emit()
  }

  async drop(paths: string[]): Promise<void> {
    const gone = paths.map(canonical).flatMap((p) => { const e = this.reads.get(p); return e ? [[p, e.id] as const] : [] })
    if (!gone.length) return
    gone.forEach(([p]) => this.reads.delete(p))
    const index = await this.json('index', Object.fromEntries(this.reads))
    await this.run('readwrite', (s) => { gone.forEach(([, id]) => { s.delete(id) }); s.put(index) })
    this.emit()
  }

  // ── Arquivos ───────────────────────────────────────────────────────────────

  files(): [string, FileEntry][] { return [...this.kept] }

  /** Guarda vários arquivos de uma vez. `usedAt: 0` = baixado sozinho, nunca visto: é o primeiro a sair. */
  async saveFiles(items: { path: string; file: Blob; agent: string; version: string; usedAt?: number }[]): Promise<void> {
    if (!items.length || !this.key) return
    const rows: Row[] = []
    const added: [string, FileEntry][] = []
    for (const { path, file, agent, version, usedAt = Date.now() } of items) {
      const id = this.kept.get(path)?.id ?? newId()
      const row = await this.seal(id, new Uint8Array(await file.arrayBuffer()), false) // imagem já vem compactada
      rows.push(row)
      added.push([path, { id, agent, version, size: row.body.byteLength, usedAt, type: file.type }])
    }
    const next = new Map([...this.kept, ...added])
    const index = await this.json('files', Object.fromEntries(next))
    await this.run('readwrite', (s) => { [...rows, index].forEach((r) => s.put(r)) })
    this.kept = next
    this.emit()
  }

  async file(path: string): Promise<Blob | null> {
    const entry = this.kept.get(path)
    if (!entry) return null
    const row = await this.run<Row>('readonly', (s) => s.get(entry.id))
    if (!row) return null
    entry.usedAt = Date.now() // vai para o disco na próxima gravação: perder uma data de uso não faz falta
    try { return new Blob([await this.unseal(row) as BlobPart], { type: entry.type }) } catch { return null }
  }

  async dropFiles(paths: string[]): Promise<void> {
    const ids = paths.flatMap((p) => this.kept.get(p)?.id ?? [])
    if (!ids.length) return
    paths.forEach((p) => this.kept.delete(p))
    const index = await this.json('files', Object.fromEntries(this.kept))
    await this.run('readwrite', (s) => { ids.forEach((id) => { s.delete(id) }); s.put(index) })
    this.emit()
  }

  // ── Estado (fila de envios, preferências do offline) ───────────────────────

  private persist(): void {
    if (!this.key) return
    const work = async () => { const row = await this.json('state', Object.fromEntries(this.memory)); await this.run('readwrite', (s) => { s.put(row) }) }
    this.saving = this.saving.catch(() => {}).then(work)
    this.saving.catch(() => {}) // quem precisa saber espera `settled()`
  }

  /** Responde na hora, da memória. A gravação sai em seguida. */
  readonly state: Storage = {
    get: (key) => this.memory.get(key) ?? null,
    set: (key, value) => { this.memory.set(key, value); this.persist() },
    remove: (key) => { this.memory.delete(key); this.persist() },
  }

  /** Espera o estado chegar ao disco. Lança se o aparelho não deixou: aí a tela não pode dizer "salvo". */
  settled(): Promise<void> { return this.saving }

  /** Uma linha solta, cifrada, para quem guarda por conta própria (cartões, arquivos da fila). */
  sealed = {
    wrap: async (value: unknown): Promise<Omit<Row, 'id'>> => { const { id: _, ...rest } = await this.json('', value); return rest },
    unwrap: async <T,>(row: Omit<Row, 'id'>): Promise<T> => JSON.parse(text.off.decode(await this.unseal({ ...row, id: '' }))) as T,
  }
}

/** O cofre do app. No site ele nunca abre. */
export const vault = new Vault()
