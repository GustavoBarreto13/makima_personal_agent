// O que o app Android faz entre a tela e o servidor (spec 102). Toda tela chama `api.get`, `api.post`…; aqui se decide:
//   ler     com internet, vai ao servidor. Sem internet, ou se ele não responde, usa a cópia do cofre e mostra por cima
//           dela o que a pessoa já fez e ainda não saiu do aparelho;
//   gravar  se a regra existe (rules.ts), envia ou guarda na fila. Se não, avisa que precisa de internet.
// No site nada disto roda.

import { searchLocal } from './search'
import type { QueueMethod } from '../design/core/offlineQueue'
import { ApiError, type OfflineLayer } from '../lib/api'
import { realPath, waitingWrites, writeOrQueue } from '../lib/offlineWrites'
import { blankPage, derive } from './derive'
import { agentOf, applyWrite, findRow, ruleFor, walk } from './rules'
import { canonical, vault } from './vault'

/** A parte pedida só existe no servidor. As telas de erro reconhecem pelo nome. */
export class NeedsInternet extends Error {
  constructor(message = 'Esta parte precisa de internet.') { super(message); this.name = 'NeedsInternet' }
}

/** Espera até usar a cópia quando o sinal está ruim. O servidor continua podendo responder depois. */
const SLOW_MS = 8_000
/** Conversa, credenciais e as rotas da própria cópia: nunca se guardam. */
const NEVER = /^\/api\/(offline|idempotency|chat|devices|push|widgets|inbox\/link)\b/
/** Fora do índice do servidor, mas guardadas quando a pessoa as abre: vêm do Google. */
const SEEN = /^\/api\/tasks\/calendar\/(events|sources)$/
export const SEEN_VERSION = 'visto'

const online = () => typeof navigator === 'undefined' || navigator.onLine !== false
const down = (e: unknown) => !(e instanceof ApiError) || [502, 503, 504].includes(e.status)

// ── De quando são os dados que estão na tela ─────────────────────────────────

let servedAt: number | null = null
const watchers = new Set<() => void>()
const setServed = (at: number | null) => { if (at !== servedAt) { servedAt = at; watchers.forEach((w) => w()) } }
/** Data da cópia mais antiga em uso, ou `null` se a tela veio do servidor. */
export const servedFrom = (): number | null => servedAt
export const watchServed = (w: () => void): (() => void) => { watchers.add(w); return () => { watchers.delete(w) } }

/** Quando a cópia foi conferida por inteiro pela última vez. O que não mudou desde então continua atual. */
export const SYNCED_AT = 'sync:at'
const lastSync = () => Number(vault.state.get(SYNCED_AT) ?? 0)

// ── Últimas respostas vistas ─────────────────────────────────────────────────

/** As respostas que as telas acabaram de receber: é nelas que está o valor de antes de uma mudança. */
const recent = new Map<string, unknown>()
const see = (path: string, data: unknown) => { recent.delete(path); recent.set(path, data); if (recent.size > 16) recent.delete(recent.keys().next().value!) }
/** O item como a tela o mostra agora. */
export function shownRow(method: QueueMethod, path: string, body: unknown): Record<string, unknown> | null {
  const rule = ruleFor(method, path)
  if (!rule) return null
  for (const data of [...recent.values()].reverse()) {
    const row = findRow(rule, path, body, data)
    if (row) return row
  }
  return null
}
export const forgetShown = (): void => { recent.clear(); setServed(null) }

// ── Guardar o que passou pela tela ───────────────────────────────────────────

const fresh = new Map<string, unknown>()
let saving: ReturnType<typeof setTimeout> | null = null
/** O que a tela buscou atualiza a cópia, em grupos: o índice do cofre é regravado a cada vez. */
function keep(path: string, data: unknown): void {
  const id = canonical(path)
  if (/[?&]hide=/.test(path) || (!vault.entry(id) && !SEEN.test(path.split('?')[0]))) return
  fresh.set(id, data)
  saving ??= setTimeout(() => {
    saving = null
    const items = [...fresh].map(([p, d]) => ({ path: p, agent: agentOf(p), version: vault.entry(p)?.version ?? SEEN_VERSION, data: d }))
    fresh.clear()
    void vault.save(items).catch(() => {}) // sem espaço: a cópia antiga continua valendo
  }, 1500)
}

// ── Ler ──────────────────────────────────────────────────────────────────────

const withPending = (path: string, data: unknown) => waitingWrites().reduce((d, w) => applyWrite(path, d, w), data)

/** Tira o que é de um agente escondido (`hide=`): a cópia guarda tudo, a tela não pode mostrar. */
function hideAgents(path: string, data: unknown): unknown {
  const hidden = new Set((new URLSearchParams(path.split('?')[1]).get('hide') ?? '').split(',').filter(Boolean))
  if (!hidden.size) return data
  return walk(data, (row) => (typeof row.agent === 'string' && hidden.has(row.agent) ? null : Object.fromEntries(Object.entries(row).filter(([k]) => !hidden.has(k)))))
}

/** Lê do cofre. `null` = não está guardado. */
export async function readLocal<T>(path: string): Promise<{ data: T; at: number } | null> {
  const asked = canonical(path)
  if (asked.startsWith('/api/hub/search?')) {
    const data = await searchLocal(path)
    return data && { data: data as T, at: lastSync() }
  }
  const exact = await vault.read(asked)
  if (exact) return { data: hideAgents(path, withPending(asked, exact.data)) as T, at: Math.max(exact.savedAt, vault.entry(asked)?.version === SEEN_VERSION ? 0 : lastSync()) }
  const how = derive(asked, vault.entries().map(([p]) => p))
  if (!how) return null
  const sources = await Promise.all(how.from.map(async (p) => ({ p, hit: await vault.read(p) })))
  if (sources.some((s) => !s.hit)) return null
  const data = how.make(sources.map((s) => withPending(s.p, s.hit!.data)))
  return { data: (how.from.length ? data : withPending(asked, data)) as T, at: Math.max(lastSync(), ...sources.map((s) => s.hit!.savedAt)) }
}

async function read<T>(asked: string, network: (path: string) => Promise<T>): Promise<T> {
  if (!asked.startsWith('/api/') || NEVER.test(asked) || !(await vaultReady())) return network(asked)
  const path = realPath(asked)
  const local = async (): Promise<T | undefined> => {
    const hit = await readLocal<T>(path)
    if (!hit) return undefined
    see(path, hit.data)
    setServed(servedAt === null ? hit.at : Math.min(servedAt, hit.at))
    return hit.data
  }
  if (!online()) {
    const hit = await local()
    if (hit === undefined) throw new NeedsInternet()
    return hit
  }
  const net = network(path).then((data) => { see(path, data); keep(path, data); setServed(null); return data })
  const slow = new Promise<'slow'>((r) => { setTimeout(() => r('slow'), SLOW_MS) })
  try {
    const first = await Promise.race([net.then((data) => ({ data })), slow])
    if (first !== 'slow') return first.data
    const hit = await local()
    if (hit === undefined) return await net
    net.catch(() => {}) // se chegar depois, só atualiza a cópia
    return hit
  } catch (e) {
    if (!down(e)) throw e
    const hit = await local()
    if (hit !== undefined) return hit
    throw e instanceof ApiError ? e : new NeedsInternet()
  }
}

// ── Gravar ───────────────────────────────────────────────────────────────────

async function write<T>(method: QueueMethod, path: string, body: unknown, network: () => Promise<T>): Promise<T> {
  if (!path.startsWith('/api/') || NEVER.test(path) || !(await vaultReady())) return network()
  if (!ruleFor(method, path)) {
    if (!online()) throw new NeedsInternet('Esta ação precisa de internet. Nada foi mudado.')
    return network()
  }
  // Abrir o dia do diário não grava nada importante: sem internet, a tela recebe o dia guardado ou um em branco.
  if (path === '/api/journal/page') {
    try { if (online()) return await network() } catch (e) { if (!down(e)) throw e }
    const date = (body as { date: string }).date
    const hit = await readLocal<{ page: { id: number | null } }>(`/api/journal/page?date=${date}`)
    const blank = blankPage(date)
    return (hit?.data.page.id ? hit.data : { ...blank, ...hit?.data, page: { ...hit?.data.page, ...blank.page } }) as T
  }
  const w = await writeOrQueue<T>(method, path, body)
  return w.queued ? ((w.answer ?? {}) as T) : w.data
}

export const offlineLayer: OfflineLayer = { read, write }

// ── Esperar o cofre ──────────────────────────────────────────────────────────

let gate: { promise: Promise<boolean>; open: (ok: boolean) => void } | null = null
const newGate = () => { let open!: (ok: boolean) => void; const promise = new Promise<boolean>((r) => { open = r }); return { promise, open } }
/** Enquanto o app está travado, os pedidos esperam aqui. `false` = o cofre não abriu, e o app funciona só com internet. */
export const vaultReady = (): Promise<boolean> => { gate ??= newGate(); return gate.promise }
export function setVaultReady(ok: boolean): void { gate ??= newGate(); gate.open(ok) }
export function setVaultWaiting(): void { gate = newGate() }
