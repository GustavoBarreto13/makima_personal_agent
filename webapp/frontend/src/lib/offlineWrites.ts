// Escrita sem internet: tenta enviar na hora; se não houver rede, guarda no aparelho e envia depois.
//
// Como funciona (ver design/core/offlineQueue.ts, que guarda a fila em disco):
//   1. Cada escrita ganha um id único, mandado ao servidor no cabeçalho `Idempotency-Key`.
//   2. Se o envio falhar por falta de rede, o item entra na fila COM O MESMO id.
//   3. Quando a internet volta (evento `online`, app voltando ao primeiro plano, abertura), a fila é enviada
//      em ordem. Se o servidor já tinha gravado antes e só a resposta se perdeu, ele reconhece o id e não
//      grava de novo (webapp/backend/idempotency.py) — por isso reenviar nunca duplica.
//   4. O horário/data vai dentro do corpo, no momento em que o usuário agiu (não no do envio).
//
// Só rotas listadas em webapp/backend/idempotency.py participam; outras escritas seguem exigindo internet.

import { useSyncExternalStore } from 'react'
import { createPersistentQueue, defaultIsTransient, type QueuedRequest, type QueueMethod } from '../design/core/offlineQueue'
import { webStorage } from '../design/headless/web'
import { toast } from '../design/headless/toast'
import { ApiError, authFetch, errorFromResponse } from './api'

/** Evento disparado no `window` depois que a fila enviou algo: as telas recarregam seus dados. */
export const OFFLINE_SYNCED_EVENT = 'makima:offline-synced'

/** Aviso padrão quando uma escrita foi guardada no aparelho. */
export const QUEUED_MESSAGE = 'Sem internet — salvo no aparelho. Envio quando voltar.'

/** Aviso quando o envio saiu e a resposta não chegou: não dá para dizer que salvou, nem que não salvou. */
export const CHECKING_MESSAGE = 'A conexão caiu no meio. Vou conferir se foi salvo.'

/** Resultado de uma escrita: enviada agora (com a resposta) ou guardada para depois. */
export type WriteResult<T> = { queued: false; data: T } | { queued: true }

/**
 * Sessão expirada (401/403) não é motivo para jogar a escrita fora: a fila espera o usuário entrar de novo.
 * Os demais 4xx continuam definitivos (dado recusado pelo servidor).
 */
function isTransient(err: unknown): boolean {
  const status = (err as { status?: unknown } | null)?.status
  return status === 401 || status === 403 || defaultIsTransient(err)
}

/** Monta e envia a requisição. Usada tanto no envio imediato quanto no reenvio da fila. */
function request(method: QueueMethod, path: string, body: unknown, id: string): Promise<Response> {
  return authFetch(path, {
    method,
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': id },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

const queue = createPersistentQueue({
  storage: webStorage,
  isTransient,
  send: async (req) => {
    const res = await request(req.method, req.path, req.body, req.id)
    if (!res.ok) throw await errorFromResponse(res)
  },
})

/** O aparelho acha que tem rede? (Pode ter rede e o servidor não responder.) */
const online = () => typeof navigator === 'undefined' || navigator.onLine !== false

// ─── Estado observável (selo "N aguardando internet") ───────────────────────────────────────────

export interface PendingState {
  pending: number
  /** Há envio cuja resposta se perdeu, sendo conferido agora. */
  checking: boolean
  /** As escritas que esperam envio, na ordem. */
  items: QueuedRequest[]
  failed: QueuedRequest[]
}

const read = (): PendingState => {
  const items = queue.pending()
  return { pending: items.length, checking: items.some((i) => i.uncertain) && online(), items, failed: queue.failed() }
}
let snapshot: PendingState = read()
const listeners = new Set<() => void>()

/** Recalcula o estado e avisa quem está olhando. */
function notify(): void {
  snapshot = read()
  listeners.forEach((l) => l())
}

/** Hook: quantas escritas aguardam envio e quais foram recusadas pelo servidor. */
export function usePendingWrites(): PendingState {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb)
      return () => listeners.delete(cb)
    },
    () => snapshot,
  )
}

// ─── API pública ────────────────────────────────────────────────────────────────────────────────

/**
 * Envia uma escrita; se não houver rede, guarda para enviar depois.
 *
 * Erros do servidor (4xx/5xx) continuam sendo lançados como `ApiError`, para a tela mostrar o problema:
 * só a falta de rede vira fila.
 *
 * @param method - Verbo HTTP.
 * @param path - Rota do backend (ex.: '/api/tasks').
 * @param body - Corpo JSON.
 * @param key - Chave que evita gravar duas vezes; sem ela, uma nova é criada.
 * @param quiet - Não mostrar o aviso padrão de "salvo no aparelho" (quem chama mostra o seu, com Cancelar).
 * @returns `{ queued: false, data }` se enviou, ou `{ queued: true }` se ficou na fila.
 */
export async function writeOrQueue<T = unknown>(method: QueueMethod, path: string, body?: unknown, key?: string, quiet = false): Promise<WriteResult<T>> {
  // `key`: quem pode tentar de novo a MESMA escrita manda sempre a mesma chave, e o servidor não grava duas vezes.
  const id = key ?? (globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`)
  const guardar = (uncertain: boolean): WriteResult<T> => {
    queue.enqueue({ id, method, path, body, uncertain })
    notify()
    if (!quiet) toast(uncertain ? CHECKING_MESSAGE : QUEUED_MESSAGE, { tone: 'info' })
    if (uncertain) checkSoon()
    return { queued: true }
  }
  // Aparelho sabidamente offline: nem tenta (evita esperar o tempo limite da rede).
  if (!online()) return guardar(false)

  let res: Response
  try {
    res = await request(method, path, body, id)
  } catch (e) {
    if (e instanceof ApiError) throw e // ex.: sessão que não renova — não é falta de rede
    return guardar(online()) // fetch rejeitou: guarda com o MESMO id usado acima
  }
  // 502 e 504 vêm do meio do caminho: a Makima pode ter gravado sem conseguir responder. Repetir com outro id duplicaria.
  if (res.status === 502 || res.status === 504) return guardar(true)
  if (!res.ok) throw await errorFromResponse(res)
  return { queued: false, data: (await res.json()) as T }
}

/** Esperas até conferir de novo um envio incerto. Depois da última, fica para quando a internet voltar ou o app abrir. */
const CHECK_AFTER_MS = [3_000, 10_000, 30_000, 60_000]
let checking: ReturnType<typeof setTimeout> | null = null

/**
 * Confere logo os envios incertos, sem esperar o evento `online` (que não vem quando quem caiu foi o servidor).
 * Conferir é repetir com o mesmo id: se já estava gravado, o servidor devolve a resposta de antes e não grava outra vez.
 */
function checkSoon(step = 0): void {
  if (checking || step >= CHECK_AFTER_MS.length) return
  checking = setTimeout(() => {
    checking = null
    void flushOfflineWrites().then(() => { if (snapshot.checking) checkSoon(step + 1) })
  }, CHECK_AFTER_MS[step])
}

let flushing: Promise<void> | null = null

/** Envia a fila agora (ignora se já há envio em andamento). Avisa as telas e mostra o que foi recusado. */
export function flushOfflineWrites(): Promise<void> {
  if (flushing) return flushing
  if (queue.size() === 0) return Promise.resolve()
  flushing = (async () => {
    try {
      const r = await queue.flush()
      notify()
      if (r.sent > 0) window.dispatchEvent(new Event(OFFLINE_SYNCED_EVENT))
      if (r.rejected > 0) {
        toast(`${r.rejected} alteraç${r.rejected > 1 ? 'ões' : 'ão'} feita${r.rejected > 1 ? 's' : ''} sem internet não ${r.rejected > 1 ? 'puderam' : 'pôde'} ser enviada${r.rejected > 1 ? 's' : ''}.`, { tone: 'error' })
      }
    } finally {
      flushing = null
    }
  })()
  return flushing
}

/**
 * Tira uma escrita da fila antes de ela ser enviada.
 *
 * @returns `false` se ela já não estava lá (foi enviada): aí quem desfaz é o servidor.
 */
export async function cancelOfflineWrite(id: string): Promise<boolean> {
  // Um envio em andamento pode estar levando justamente este item: espera terminar para saber de que lado ele ficou.
  if (flushing) await flushing
  const removed = queue.remove(id)
  notify()
  return removed
}

/** Descarta as escritas que o servidor recusou (depois de o usuário ver o aviso). */
export function discardFailedWrites(): void {
  queue.clearFailed()
  notify()
}

/** Apaga tudo (logout pedido pelo usuário): nada do que foi escrito fica guardado no aparelho. */
export function clearOfflineWrites(): void {
  for (const item of queue.pending()) queue.remove(item.id)
  queue.clearFailed()
  notify()
}

/** Liga o reenvio automático: ao abrir e sempre que a internet voltar. Devolve a função que desliga. */
export function initOfflineWrites(): () => void {
  const flush = () => void flushOfflineWrites()
  window.addEventListener('online', flush)
  flush()
  return () => window.removeEventListener('online', flush)
}

/** Hook: roda `onSynced` quando a fila enviou algo (para a tela recarregar os dados). */
export function onOfflineSynced(onSynced: () => void): () => void {
  window.addEventListener(OFFLINE_SYNCED_EVENT, onSynced)
  return () => window.removeEventListener(OFFLINE_SYNCED_EVENT, onSynced)
}
