// Arquivos guardados sem internet (spec 099, FR-009). O pedido espera na fila de escritas; o arquivo, grande demais para
// ela, espera aqui no IndexedDB com a mesma chave. Na hora do envio o arquivo sobe primeiro, e o pedido leva o id dele.

import { cleanImage } from '../media/prepareImage'
import { QUEUE_FILES } from '../offline/files'
import { vault } from '../offline/vault'
import { ApiError, authFetch, errorFromResponse } from '../lib/api'

const DB = 'makima_inbox_files_v1'
const STORE = 'files'
interface Kept { id: string; file: Blob; name: string; private: boolean; at: number }

/** Abre o banco, faz `work` numa transação e só responde quando o navegador confirma. */
function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    const open = globalThis.indexedDB.open(DB, 1)
    open.onupgradeneeded = () => { open.result.createObjectStore(STORE, { keyPath: 'id' }) }
    open.onerror = () => reject(open.error)
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction([STORE], mode)
      const answer = work(tx.objectStore(STORE))
      tx.oncomplete = () => { db.close(); resolve(answer.result) }
      tx.onerror = tx.onabort = () => { db.close(); reject(tx.error) }
    }
  })
}

/** Guarda o arquivo de um envio. Lança se o aparelho não deixar: aí a tela avisa em vez de prometer. */
export async function keepFile(id: string, file: File, isPrivate: boolean): Promise<void> {
  const clean = await cleanImage(file)
  if (vault.isOpen) {
    await vault.saveFiles([{ path: keptAt(id), file: clean, agent: QUEUE_FILES, version: JSON.stringify({ name: clean.name, private: isPrivate, at: Date.now() }) }])
    return
  }
  await run('readwrite', (s) => s.put({ id, file: clean, name: clean.name, private: isPrivate, at: Date.now() } satisfies Kept))
}

/** No app Android o arquivo espera no cofre cifrado; no site, no banco do navegador. */
const keptAt = (id: string) => `${QUEUE_FILES}:${id}`
async function find(id: string): Promise<Kept | undefined> {
  const entry = vault.files().find(([p]) => p === keptAt(id))?.[1]
  const file = entry && await vault.file(keptAt(id))
  if (entry && file) return { ...(JSON.parse(entry.version) as Pick<Kept, 'name' | 'private' | 'at'>), id, file }
  return run<Kept | undefined>('readonly', (s) => s.get(id))
}

export const forgetFile = async (id: string): Promise<void> => {
  await vault.dropFiles([keptAt(id)]).catch(() => {})
  await run('readwrite', (s) => s.delete(id)).catch(() => {})
}
/** Saiu da conta: nada fica no aparelho. */
export const forgetAllFiles = (): Promise<unknown> => (globalThis.indexedDB ? run('readwrite', (s) => s.clear()).catch(() => {}) : Promise.resolve())

/** Apaga arquivos cujo pedido não existe mais na fila (cancelado há mais de um dia). */
export async function sweepFiles(alive: Set<string>): Promise<void> {
  if (!globalThis.indexedDB) return
  const old = vault.files().filter(([, f]) => f.agent === QUEUE_FILES).map(([p]) => p)
  await vault.dropFiles(old.filter((p) => !alive.has(p.slice(QUEUE_FILES.length + 1)))).catch(() => {})
  try {
    const all = await run<Kept[]>('readonly', (s) => s.getAll())
    for (const k of all) if (!alive.has(k.id) && Date.now() - k.at > 86_400_000) await forgetFile(k.id)
  } catch { /* sem banco: não há o que limpar */ }
}

/** Sobe um arquivo e devolve o id dele no servidor. Subir de novo o mesmo conteúdo devolve o mesmo id. */
async function upload(kept: Kept): Promise<string> {
  const form = new FormData()
  form.append('file', new File([kept.file], kept.name, { type: kept.file.type }))
  const res = await authFetch(`/api/kurisu/attachments${kept.private ? '?private=true' : ''}`, { method: 'POST', body: form })
  if (!res.ok) throw await errorFromResponse(res)
  return ((await res.json()) as { id: string }).id
}

/** Troca `has_file` pelo id do arquivo no servidor. Qualquer outro corpo passa como veio. */
export async function withFile(body: unknown, id: string): Promise<unknown> {
  if (!body || typeof body !== 'object' || !('has_file' in body)) return body
  const { has_file: _, ...rest } = body as Record<string, unknown>
  const kept = await find(id)
  if (!kept) throw new ApiError('O arquivo não está mais neste aparelho. Guarde de novo.', 410)
  return { ...rest, attachment_id: await upload(kept) }
}
