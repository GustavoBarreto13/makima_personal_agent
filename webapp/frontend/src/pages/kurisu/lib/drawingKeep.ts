// Imagens de desenho que ainda não entraram na nota, guardadas no próprio aparelho (IndexedDB). O Markdown só pode citar
// uma imagem cujo arquivo já está no servidor. Até lá ela existiria só na memória, e recarregar a página a perderia.
// Cada registro sai quando a nota que cita a imagem é gravada, quando a pessoa a apaga do desenho ou no logout.

import type { CanvasFile } from './drawingImages'
import type { DrawingElement } from './excalidrawMd'

export interface KeptImage {
  noteId: string
  file: CanvasFile
  /** Onde a imagem estava no desenho (a mesma pode aparecer mais de uma vez). */
  elements: DrawingElement[]
}

const DB_NAME = 'kurisu_drawing_images_v1'
const STORE = 'images'
// O banco pode não responder (outra aba travada). O desenho não espera por ele mais do que isto.
const OPEN_LIMIT_MS = 1500

const keyOf = (noteId: string, fileId: string) => `${noteId}/${fileId}`
/** O que esta página sabe que está guardado: gravar uma nota sem imagem pendente não precisa abrir o banco. */
const known = new Set<string>()
/** Imagens que um canvas desta página já está levando para a nota. Depois de um conflito, o canvas antigo as entrega numa
 *  cópia; o novo não pode trazê-las também. */
const claimed = new Set<string>()

export const claimImage = (noteId: string, fileId: string): void => { claimed.add(keyOf(noteId, fileId)) }
export const releaseImage = (noteId: string, fileId: string): void => { claimed.delete(keyOf(noteId, fileId)) }
export const isClaimed = (noteId: string, fileId: string): boolean => claimed.has(keyOf(noteId, fileId))

/** Abre o banco, faz `work` numa transação e só responde quando o navegador confirma. */
function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T> | void): Promise<T | undefined> {
  return new Promise((resolve, reject) => {
    const request = globalThis.indexedDB.open(DB_NAME, 1)
    request.onupgradeneeded = () => { if (!request.result.objectStoreNames.contains(STORE)) request.result.createObjectStore(STORE, { keyPath: 'key' }) }
    request.onerror = () => reject(request.error)
    request.onsuccess = () => {
      const db = request.result
      const tx = db.transaction([STORE], mode)
      const answer = work(tx.objectStore(STORE))
      tx.oncomplete = () => { db.close(); resolve(answer?.result) }
      tx.onerror = tx.onabort = () => { db.close(); reject(tx.error) }
    }
  })
}

/** Guarda (ou atualiza) uma imagem. `false` = o aparelho não deixou: ela continua protegida só enquanto a página existir. */
export async function keepImage(image: KeptImage): Promise<boolean> {
  const key = keyOf(image.noteId, image.file.id)
  known.add(key)
  try {
    await run('readwrite', (store) => { store.put({ ...image, key }) })
    return true
  } catch { return false }
}

/** As imagens já estão na nota, ou foram apagadas do desenho. */
export async function forgetImages(noteId: string, fileIds: readonly string[]): Promise<void> {
  const keys = fileIds.map((id) => keyOf(noteId, id)).filter((key) => known.has(key))
  if (!keys.length) return
  try {
    await run('readwrite', (store) => { for (const key of keys) store.delete(key) })
    for (const key of keys) { known.delete(key); claimed.delete(key) }
  } catch { /* continua em `known`: a próxima gravação da nota tenta de novo */ }
}

async function all(): Promise<Array<KeptImage & { key: string }>> {
  if (!globalThis.indexedDB) return []
  return (await run<Array<KeptImage & { key: string }>>('readonly', (store) => store.getAll())) ?? []
}

/** Imagens desta nota que ficaram sem salvar. Nunca falha nem prende a abertura do desenho. */
export async function keptImages(noteId: string): Promise<KeptImage[]> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const limit = new Promise<KeptImage[]>((resolve) => { timer = setTimeout(() => resolve([]), OPEN_LIMIT_MS) })
  const found = all().then((rows) => rows.filter((r) => r.noteId === noteId), () => [])
  const images = await Promise.race([found, limit])
  clearTimeout(timer)
  for (const image of images) known.add(keyOf(noteId, image.file.id))
  return images
}

/** Quantas imagens só existem neste aparelho (o logout pergunta antes de apagá-las). */
export const countKeptImages = async (): Promise<number> => (await all()).length

/** Apaga todas. Não tem volta. */
export async function clearKeptImages(): Promise<void> {
  if (!globalThis.indexedDB) return
  await run('readwrite', (store) => { store.clear() })
  known.clear()
  claimed.clear()
}
