// Preferências do timer do foco, guardadas só neste aparelho: cores, som ligado, áudio próprio (spec 111), a trava do
// celular (spec 112) e o último tempo escolhido.

import { useSyncExternalStore } from 'react'

/** Qual fim: o do foco ou o da pausa. */
export type End = 'foco' | 'pausa'
export interface TimerPrefs { sound: boolean; rainbow: boolean; /** Travar o celular ao começar um foco. */ lock: boolean; /** Minutos do último foco começado: é onde o relógio abre. */ minutes: number }

const PLACE = 'makima-foco-timer'
/** Avisa esta mesma janela: o evento `storage` do navegador só chega às outras. */
const CHANGED = 'makima:foco-timer'
const DEFAULT: TimerPrefs = { sound: true, rainbow: true, lock: false, minutes: 25 }

let raw: string | null = null
let current = DEFAULT

/** Devolve sempre o mesmo objeto enquanto nada muda: é o que o React exige de uma fonte externa. */
export function timerPrefs(): TimerPrefs {
  let now = raw
  try { now = localStorage.getItem(PLACE) ?? raw } catch { /* janela privada: vale o que está na memória */ }
  if (now !== raw) {
    raw = now
    try { current = { ...DEFAULT, ...(JSON.parse(now ?? '{}') as Partial<TimerPrefs>) } } catch { current = { ...DEFAULT } }
  }
  return current
}

export function setTimerPrefs(change: Partial<TimerPrefs>): void {
  const next = JSON.stringify({ ...timerPrefs(), ...change })
  try { localStorage.setItem(PLACE, next) } catch { raw = next; current = JSON.parse(next) as TimerPrefs }
  window.dispatchEvent(new Event(CHANGED))
}

const subscribe = (listener: () => void) => {
  window.addEventListener('storage', listener)
  window.addEventListener(CHANGED, listener)
  return () => { window.removeEventListener('storage', listener); window.removeEventListener(CHANGED, listener) }
}
export const useTimerPrefs = (): TimerPrefs => useSyncExternalStore(subscribe, timerPrefs, timerPrefs)

// ── Áudio próprio ────────────────────────────────────────────────────────────
// O arquivo é grande demais para o `localStorage`, então fica no banco do navegador. Nunca vai para o servidor.

export interface OwnSound { name: string; file: Blob }

function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    if (!globalThis.indexedDB) { reject(new Error('Este navegador não guarda arquivos.')); return }
    const open = indexedDB.open('makima_foco_sons', 1)
    open.onupgradeneeded = () => { open.result.createObjectStore('sons') }
    open.onerror = () => reject(open.error)
    open.onsuccess = () => {
      const db = open.result
      const tx = db.transaction('sons', mode)
      const answer = work(tx.objectStore('sons'))
      tx.oncomplete = () => { db.close(); resolve(answer.result) }
      tx.onerror = tx.onabort = () => { db.close(); reject(tx.error) }
    }
  })
}

/** O áudio que a pessoa escolheu, ou nada se usa o sinal de escola. */
export const ownSound = (end: End): Promise<OwnSound | undefined> => run<OwnSound | undefined>('readonly', (s) => s.get(end)).catch(() => undefined)
/** Guarda o áudio; sem `sound`, volta ao sinal de escola. */
export const saveOwnSound = async (end: End, sound?: OwnSound): Promise<void> => {
  if (sound) await run('readwrite', (s) => s.put(sound, end))
  else await run('readwrite', (s) => s.delete(end))
}
