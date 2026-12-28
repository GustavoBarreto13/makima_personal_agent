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
//   5. Cada conta tem a sua fila. Antes de enviar, o servidor confirma quem está conectado: o que uma pessoa
//      escreveu nunca vai para a conta de outra.
//
// Só rotas listadas em webapp/backend/idempotency.py participam; outras escritas seguem exigindo internet.

import { useSyncExternalStore } from 'react'
import { createPersistentQueue, defaultIsTransient, type QueuedRequest, type QueueMethod } from '../design/core/offlineQueue'
import { webStorage } from '../design/headless/web'
import { toast } from '../design/headless/toast'
import { LAST_USER_KEY, readLastUser } from '../pwa/session'
import { forgetAllFiles, forgetFile, sweepFiles, withFile } from '../incoming/files'
import type { Storage } from '../design/core/ports'
import { ruleFor } from '../offline/rules'
import { hold, missingPages, realId, swap } from '../offline/hold'
import { ApiError, authFetch, errorFromResponse } from './api'

/** Evento disparado no `window` depois que a fila enviou algo: as telas recarregam seus dados. */
export const OFFLINE_SYNCED_EVENT = 'makima:offline-synced'

/** Aviso padrão quando uma escrita foi guardada no aparelho. */
export const QUEUED_MESSAGE = 'Sem internet — salvo no aparelho. Envio quando voltar.'

/** Aviso quando o envio saiu e a resposta não chegou: não dá para dizer que salvou, nem que não salvou. */
export const CHECKING_MESSAGE = 'A conexão caiu no meio. Vou conferir se foi salvo.'

let toldAt = 0

/** Resultado de uma escrita: enviada agora (com a resposta) ou guardada para depois. */
export type WriteResult<T> = { queued: false; data: T } | { queued: true; answer?: Record<string, unknown> }

/**
 * Sessão expirada (401/403) não é motivo para jogar a escrita fora: a fila espera o usuário entrar de novo.
 * Os demais 4xx continuam definitivos (dado recusado pelo servidor).
 */
function isTransient(err: unknown): boolean {
  const status = (err as { status?: unknown } | null)?.status
  return status === 401 || status === 403 || defaultIsTransient(err)
}

/**
 * Onde a fila mora. No site, no armazenamento do navegador. No app Android, no cofre cifrado: ele só abre depois da trava,
 * e `ready` faz toda gravação esperar por isso (offline/boot.ts liga os dois).
 */
export interface QueueHome { storage: Storage; ready: () => Promise<unknown>; settled: () => Promise<void>; shown: (method: QueueMethod, path: string, body: unknown) => Record<string, unknown> | null }
const site: QueueHome = { storage: webStorage, ready: () => Promise.resolve(), settled: () => Promise.resolve(), shown: () => null }
let home: QueueHome = site
const store: Storage = { get: (k) => home.storage.get(k), set: (k, v) => home.storage.set(k, v), remove: (k) => home.storage.remove(k) }

/** Monta e envia a requisição. Usada tanto no envio imediato quanto no reenvio da fila. */
async function request(method: QueueMethod, path: string, body: unknown, id: string, base?: Record<string, unknown>): Promise<Response> {
  const ready = await withFile(body, id) // item com arquivo: ele sobe antes
  const res = await authFetch(path, {
    method,
    // Com o valor de antes, o servidor percebe se o mesmo campo mudou em outro lugar (webapp/backend/offline_edits.py).
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': id, ...(base ? { 'X-Offline-Base': '1' } : {}) },
    body: base ? JSON.stringify({ ...(ready as object), base: { fields: base } }) : ready === undefined ? undefined : JSON.stringify(ready),
  })
  if (res.ok && ready !== body) void forgetFile(id) // já está no servidor
  return res
}

const BASE_KEY = 'makima-offline-queue'
/** Conta dona da fila, e se o servidor já confirmou que é ela que está conectada. */
let owner: string | null = readLastUser(webStorage)?.email ?? null
let confirmed = false
const queueKey = () => (owner ? `${BASE_KEY}:${owner}` : BASE_KEY)

/** Nota que mudou em dois lugares: o servidor guardou a versão deste aparelho numa cópia. */
export interface NoteConflict { note: string; copy: string; title: string }

function readConflicts(): NoteConflict[] {
  try {
    const saved: unknown = JSON.parse(store.get(`${queueKey()}:conflicts`) ?? '[]')
    return Array.isArray(saved) ? saved : []
  } catch { return [] }
}
const writeConflicts = (list: NoteConflict[]) => store.set(`${queueKey()}:conflicts`, JSON.stringify(list))

/** Número provisório → id do servidor, do que já foi enviado. Uma tela aberta pode ainda usar o provisório. */
function sentIds(): Record<string, unknown> {
  try { return JSON.parse(store.get(`${queueKey()}:ids`) ?? '{}') as Record<string, unknown> } catch { return {} }
}
function rememberId(tmp: number, id: unknown): void {
  const last = Object.entries({ ...sentIds(), [tmp]: id }).slice(-300)
  store.set(`${queueKey()}:ids`, JSON.stringify(Object.fromEntries(last)))
}
/** Um endereço com número provisório já enviado vira o endereço de verdade. */
export const realPath = (path: string): string => (/-\d{8}/.test(path) ? swap({ path }, sentIds()).path : path)

/** Troca os provisórios de um pedido. Se ele escreve num dia do diário que ainda não existe, cria o dia antes. */
async function readyToSend<T extends { path: string; body?: unknown }>(req: T): Promise<T> {
  for (const date of missingPages(req, sentIds())) {
    const res = await authFetch('/api/journal/page', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ date }) })
    if (!res.ok) throw await errorFromResponse(res)
    rememberId(-Number(date.replaceAll('-', '')), ((await res.json()) as { page: { id: number } }).page.id)
  }
  return swap(req, sentIds())
}

/** A resposta se perdeu numa tentativa anterior? Pergunta ao servidor se gravou, em vez de repetir às cegas. */
async function alreadySaved(req: QueuedRequest): Promise<{ answer: unknown } | null> {
  if (!req.uncertain && !req.attempts) return null
  const res = await authFetch(`/api/idempotency/${encodeURIComponent(req.id)}`)
  if (!res.ok) return null // servidor antigo: repetir com a mesma chave também é seguro
  const { state, response } = (await res.json()) as { state?: string; response?: unknown }
  if (state === 'running') throw new Error('Ainda em andamento no servidor.')
  return state === 'done' ? { answer: response } : null
}

const queue = createPersistentQueue({
  key: queueKey,
  storage: store,
  isTransient,
  send: async (queued) => {
    const saved = await alreadySaved(queued)
    const req = await readyToSend(queued)
    let answer: unknown = saved?.answer
    if (!saved) {
      const res = await request(req.method, req.path, req.body, req.id, req.base)
      if (!res.ok) throw await errorFromResponse(res)
      answer = await res.json().catch(() => null)
    } else void forgetFile(req.id)
    const id = realId(req.method, req.path, answer)
    if (req.tmp && id !== null) rememberId(req.tmp, id)
    // Ninguém está olhando esta resposta: sem guardar o conflito, a pessoa nunca saberia que há duas versões.
    const data = answer as { status?: string; note?: { id: string; title: string }; copy?: { id: string } } | null
    if (data?.status === 'conflict' && data.note && data.copy) {
      writeConflicts([...readConflicts(), { note: data.note.id, copy: data.copy.id, title: data.note.title }])
    }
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
  /** Notas com duas versões, esperando a escolha da pessoa. */
  conflicts: NoteConflict[]
}

const read = (): PendingState => {
  const items = queue.pending()
  return { pending: items.length, checking: items.some((i) => i.uncertain) && online(), items, failed: queue.failed(), conflicts: readConflicts() }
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
  await home.ready()
  const id = key ?? (globalThis.crypto?.randomUUID?.() ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`)
  const guardar = async (uncertain: boolean): Promise<WriteResult<T>> => {
    // O site guarda como sempre guardou. O app troca números provisórios, junta mudanças e cancela o que foi desfeito.
    const answer = home === site ? void queue.enqueue({ id, method, path, body, uncertain }) : hold(queue, { id, method, path, body, uncertain }, home.shown(method, path, body))
    try { await home.settled() } catch (cause) {
      queue.remove(id) // o aparelho não deixou gravar: dizer "salvo" seria mentira
      notify()
      throw new Error('Não coube neste aparelho. Copie o texto e tente de novo com internet, ou libere espaço.', { cause })
    }
    notify()
    // Muitas mudanças seguidas sem internet: um aviso por minuto basta. A lista "Envios guardados" tem todas.
    const now = Date.now()
    if (!quiet && (uncertain || home === site || now - toldAt > 60_000)) { toldAt = now; toast(uncertain ? CHECKING_MESSAGE : QUEUED_MESSAGE, { tone: 'info' }) }
    if (uncertain) checkSoon()
    return answer ? { queued: true, answer } : { queued: true }
  }
  // Aparelho sabidamente offline: nem tenta (evita esperar o tempo limite da rede).
  if (!online()) return guardar(false)
  // Mexe em algo que ainda espera na fila: entra atrás dele, senão chegaria antes e se perderia.
  const waiting = queue.pending()
  const mine = JSON.stringify([path, body ?? null])
  const follows = home !== site && ruleFor(method, path)?.kind !== 'new' // criar outro item não depende de ninguém
  if (waiting.some((q) => (follows && q.path === path) || (q.tmp && mine.includes(String(q.tmp))))) {
    const later = await guardar(false)
    void flushOfflineWrites()
    return later
  }

  let res: Response
  try {
    const now = await readyToSend({ path, body })
    path = now.path
    res = await request(method, path, now.body, id)
  } catch (e) {
    if (e instanceof ApiError) throw e // ex.: sessão que não renova — não é falta de rede
    return guardar(online()) // fetch rejeitou: guarda com o MESMO id usado acima
  }
  // 502 e 504 vêm do meio do caminho: a Makima pode ter gravado sem conseguir responder. Repetir com outro id duplicaria.
  if (res.status === 502 || res.status === 504) return guardar(true)
  if (!res.ok) throw await errorFromResponse(res)
  return { queued: false, data: (res.status === 204 ? {} : await res.json()) as T }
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
let sending = false
const setSending = (on: boolean) => { sending = on; listeners.forEach((l) => l()) }
/** Hook: a fila está sendo enviada agora? */
export const useSending = (): boolean => useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb) }, () => sending)

/** Uma janela envia por vez: o programa do Windows abre várias com a mesma fila. */
async function alone<T>(run: () => Promise<T>): Promise<T | null> {
  const locks = typeof navigator === 'undefined' ? undefined : navigator.locks
  if (!locks) return run()
  return locks.request('makima-offline-queue', { ifAvailable: true }, (lock) => (lock ? run() : null)) as Promise<T | null>
}

/** Define de quem é a fila. Só chamar com a conta que o servidor confirmou. */
export function setOfflineOwner(email: string): void {
  if (owner !== email) {
    // Itens de antes de existir fila por conta passam para quem entrou: só havia uma pessoa neste aparelho.
    const old = webStorage.get(BASE_KEY)
    owner = email
    if (old && old !== '[]' && !webStorage.get(queueKey())) webStorage.set(queueKey(), old) // o cofre os pega ao abrir (enterVault)
    webStorage.remove(BASE_KEY)
  }
  confirmed = true
  notify()
}

/** Muda a fila para o cofre do app, levando o que estava no armazenamento comum. Só apaga de lá depois de gravar aqui. */
export async function moveQueue(to: QueueHome): Promise<void> {
  const list = (s: Storage, k: string): { id?: string; copy?: string }[] => { try { return JSON.parse(s.get(k) ?? '[]') } catch { return [] } }
  const keys = ['', ':failed', ':conflicts'].map((end) => queueKey() + end)
  const moved = keys.filter((k) => list(webStorage, k).length > 0)
  for (const k of moved) {
    const here = list(to.storage, k)
    const mark = (i: { id?: string; copy?: string }) => i.id ?? i.copy
    to.storage.set(k, JSON.stringify([...list(webStorage, k).filter((i) => !here.some((h) => mark(h) === mark(i))), ...here]))
  }
  if (moved.length) await to.settled()
  home = to
  keys.forEach((k) => webStorage.remove(k))
  notify()
  void sweepFiles(new Set([...queue.pending(), ...queue.failed()].map((i) => i.id)))
}
/** O cofre fechou: a fila some da memória e espera ele abrir de novo. */
export const queueChanged = (): void => notify()
/** O que espera envio, em ordem. As leituras guardadas usam para mostrar o que a pessoa já fez. */
export const waitingWrites = (): QueuedRequest[] => queue.pending()

/** O servidor confirma que a conta conectada é a dona da fila? Sem internet, a resposta é não. */
async function confirmOwner(): Promise<boolean> {
  if (!owner || confirmed) return true
  try {
    const res = await authFetch('/auth/me')
    if (!res.ok) return false
    const { email } = (await res.json()) as { email?: string }
    if (email !== owner) return false // a tela de entrada troca de fila quando a conta nova aparecer
    confirmed = true
    return true
  } catch { return false }
}

/** Envia a fila agora (ignora se já há envio em andamento). Avisa as telas e mostra o que foi recusado. */
export function flushOfflineWrites(): Promise<void> {
  if (flushing) return flushing
  if (queue.size() === 0) return Promise.resolve()
  flushing = (async () => {
    setSending(true)
    try {
      if (!(await confirmOwner())) return
      const r = await alone(() => queue.flush())
      if (!r) return // outra janela já está enviando
      notify()
      if (r.sent > 0) window.dispatchEvent(new Event(OFFLINE_SYNCED_EVENT))
      if (r.rejected > 0) {
        toast(`${r.rejected} alteraç${r.rejected > 1 ? 'ões' : 'ão'} feita${r.rejected > 1 ? 's' : ''} sem internet não ${r.rejected > 1 ? 'puderam' : 'pôde'} ser enviada${r.rejected > 1 ? 's' : ''}.`, { tone: 'error' })
      }
    } finally {
      flushing = null
      setSending(false)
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

/** Descarta uma escrita recusada. Devolve a função que a traz de volta, ou `null` se já não estava lá. */
export function discardFailedWrite(id: string): (() => void) | null {
  const item = queue.dropFailed(id)
  notify()
  return item ? () => { queue.keepFailed(item); notify() } : null
}

/** Tenta de novo uma escrita recusada, com o mesmo id. */
export function retryFailedWrite(id: string): Promise<void> {
  const item = queue.dropFailed(id)
  if (item) queue.enqueue(item)
  notify()
  return flushOfflineWrites()
}

/** A pessoa decidiu um conflito: reenvia só com o que ela escolheu. A base passa a ser o que está no servidor. */
export function resolveFailedWrite(id: string, fields: Record<string, unknown>): Promise<void> {
  const item = queue.dropFailed(id)
  if (item?.conflict) {
    const body = { ...(item.body as object), ...fields }
    // Id novo: com o antigo, o servidor poderia repetir a resposta da tentativa recusada.
    queue.enqueue({ ...item, id: globalThis.crypto.randomUUID(), uncertain: false, body, base: { ...item.base, ...item.conflict.theirs } })
  }
  notify()
  return flushOfflineWrites()
}

/** Recoloca na fila uma escrita cancelada (Desfazer). Volta com o mesmo id, no fim da fila. */
export function requeueWrite(item: QueuedRequest): Promise<void> {
  queue.enqueue(item)
  notify()
  return flushOfflineWrites()
}

/** A pessoa já escolheu entre as versões. Devolve a função que traz a pergunta de volta. */
export function settleConflict(conflict: NoteConflict): () => void {
  writeConflicts(readConflicts().filter((c) => c.copy !== conflict.copy))
  notify()
  return () => { writeConflicts([...readConflicts(), conflict]); notify() }
}

/** Quantas escritas só existem neste aparelho: esperando envio ou recusadas. */
export const unsentWrites = (): number => queue.size() + queue.failed().length

/** Apaga tudo (logout pedido pelo usuário): nada do que foi escrito fica guardado no aparelho. */
export function clearOfflineWrites(): void {
  for (const item of queue.pending()) queue.remove(item.id)
  queue.clearFailed()
  writeConflicts([])
  store.remove(`${queueKey()}:ids`)
  void forgetAllFiles()
  notify()
}

/** Liga o reenvio automático: ao abrir e sempre que a internet voltar. Devolve a função que desliga. */
export function initOfflineWrites(): () => void {
  const flush = () => void flushOfflineWrites()
  // Outra janela mexeu na fila (ou entrou com outra conta): esta mostra o estado novo.
  const other = (e: StorageEvent) => {
    if (e.key === LAST_USER_KEY) { confirmed = false; owner = readLastUser(webStorage)?.email ?? owner }
    if (e.key === LAST_USER_KEY || e.key?.startsWith(BASE_KEY)) notify()
  }
  void sweepFiles(new Set([...queue.pending(), ...queue.failed()].map((i) => i.id)))
  window.addEventListener('online', flush)
  window.addEventListener('storage', other)
  flush()
  return () => { window.removeEventListener('online', flush); window.removeEventListener('storage', other) }
}

/** Hook: roda `onSynced` quando a fila enviou algo (para a tela recarregar os dados). */
export function onOfflineSynced(onSynced: () => void): () => void {
  window.addEventListener(OFFLINE_SYNCED_EVENT, onSynced)
  return () => window.removeEventListener(OFFLINE_SYNCED_EVENT, onSynced)
}
