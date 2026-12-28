// Fotos, capas e anexos guardados no aparelho (spec 102, FR-006).
//
// Textos sempre cabem; imagem não. Por isso há um limite: quando enche, sai primeiro o que faz mais tempo que não é visto.
// Baixar sozinho só acontece no Wi-Fi, a não ser que a pessoa mude isso em Preferências.

import { CapacitorHttp } from '@capacitor/core'
import { coverUrl } from '../design/ui/item'
import { apiUrl, authFetch, errorFromResponse } from '../lib/api'
import { canonical, vault, type FileEntry } from './vault'

const MB = 1024 * 1024
export const LIMITS = [200, 500, 1000, 2000] as const
export interface FilePrefs { limitMb: number; wifiOnly: boolean }
const PREFS = 'files:prefs'

export function filePrefs(): FilePrefs {
  try { return { limitMb: 500, wifiOnly: true, ...(JSON.parse(vault.state.get(PREFS) ?? '{}') as Partial<FilePrefs>) } } catch { return { limitMb: 500, wifiOnly: true } }
}
export async function setFilePrefs(next: FilePrefs): Promise<void> {
  vault.state.set(PREFS, JSON.stringify(next))
  await makeRoom(next.limitMb * MB)
}

/** Arquivo que espera envio na fila: não conta no limite e nunca sai sozinho. */
export const QUEUE_FILES = 'fila'
/** Mídia dos baralhos que a pessoa pediu para baixar: só sai quando ela manda. */
export const CARD_FILES = 'cards:'
const KEPT = new Set([QUEUE_FILES, CARD_FILES])

/** Quem sai para o total caber em `limit`: o visto há mais tempo primeiro. */
export function leaving(files: [string, FileEntry][], limit: number): string[] {
  const mine = files.filter(([, f]) => !KEPT.has(f.agent))
  let total = mine.reduce((n, [, f]) => n + f.size, 0)
  const out: string[] = []
  for (const [path, f] of [...mine].sort(([, a], [, b]) => a.usedAt - b.usedAt)) {
    if (total <= limit) break
    out.push(path)
    total -= f.size
  }
  return out
}
export const makeRoom = (limit: number): Promise<void> => vault.dropFiles(leaving(vault.files(), limit))

/** Está no Wi-Fi? Sem saber, responde que não: dados do celular custam. */
function onWifi(): boolean {
  const c = (navigator as { connection?: { type?: string; saveData?: boolean } }).connection
  return !c?.saveData && (c?.type === 'wifi' || c?.type === 'ethernet')
}

const IMAGE = /^https:\/\/\S+$/
const IMAGE_FIELD = /cover|poster|thumb|picture|image|backdrop|avatar/i
/** Endereços de capa dentro de uma resposta, já no tamanho em que as listas mostram. */
export function coversIn(data: unknown, found = new Set<string>()): Set<string> {
  if (Array.isArray(data)) data.forEach((v) => coversIn(v, found))
  else if (data && typeof data === 'object') {
    for (const [k, v] of Object.entries(data)) {
      if (typeof v === 'string') { if (IMAGE_FIELD.test(k) && IMAGE.test(v)) found.add(coverUrl(v, 'card')) } else coversIn(v, found)
    }
  }
  return found
}

const ownPath = (url: string): string | null => {
  const base = apiUrl('')
  const path = base && url.startsWith(base) ? url.slice(base.length) : url
  return /^\/(api|uploads)\//.test(path) ? path : null
}

/** Os bytes de um anexo: do servidor ou, no app Android sem internet, do aparelho. */
export async function fileFor(path: string): Promise<Blob> {
  const key = canonical(path) // o servidor e a tela escrevem o mesmo caminho de jeitos diferentes (espaço, acento)
  const kept = await vault.file(key)
  if (kept) return kept
  const res = await authFetch(path)
  if (!res.ok) throw await errorFromResponse(res)
  const blob = await res.blob()
  await vault.saveFiles([{ path: key, agent: 'kurisu', version: '', file: blob }]).catch(() => {}) // no site o cofre está fechado, e isto não faz nada
  return blob
}

/** Baixa um arquivo. Os do servidor levam o login; as capas vêm de outros sites, pelo lado Android, que não tem CORS. */
async function download(path: string): Promise<Blob> {
  if (ownPath(path)) {
    const res = await authFetch(path)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    return res.blob()
  }
  const res = await CapacitorHttp.get({ url: path, responseType: 'blob' })
  if (res.status !== 200) throw new Error(`HTTP ${res.status}`)
  const type = Object.entries(res.headers).find(([k]) => k.toLowerCase() === 'content-type')?.[1] ?? 'image/jpeg'
  if (!type.startsWith('image/')) throw new Error('Não é imagem.')
  return new Blob([Uint8Array.from(atob(res.data as string), (c) => c.charCodeAt(0))], { type })
}

export interface Wanted { path: string; agent: string; version: string; size: number }
let fetching = false

/** Baixa o que falta, até encher o limite. As fotos e os anexos da pessoa vêm antes das capas. */
export async function fetchFiles(own: Wanted[], covers: Wanted[]): Promise<void> {
  const { limitMb, wifiOnly } = filePrefs()
  if (fetching || (wifiOnly && !onWifi())) return
  fetching = true
  try {
    const have = new Map(vault.files())
    const alive = new Set(own.map((f) => f.path))
    // Foto apagada no servidor sai daqui também.
    await vault.dropFiles([...have].filter(([p, f]) => ownPath(p) && !KEPT.has(f.agent) && !alive.has(p)).map(([p]) => p))
    let used = [...have.values()].reduce((n, f) => n + (KEPT.has(f.agent) ? 0 : f.size), 0)
    // O servidor lista na ordem em que foram criados: os últimos são os recentes.
    const missing = [...own.reverse(), ...covers].filter((f) => { const h = have.get(f.path); return !h || (f.version && h.version !== f.version) })
    for (let i = 0; i < missing.length; i += 8) {
      if (!vault.isOpen || navigator.onLine === false || (wifiOnly && !onWifi()) || used >= limitMb * MB) return
      const lot = await Promise.all(missing.slice(i, i + 8).map(async (f) => ({ ...f, file: await download(f.path).catch(() => null) })))
      const ok = lot.flatMap((f) => (f.file ? [{ path: f.path, agent: f.agent, version: f.version, file: f.file, usedAt: 0 }] : []))
      const size = ok.reduce((n, f) => n + f.file.size, 0)
      if (used + size > limitMb * MB) return // nada do que já está guardado sai para dar lugar ao que ninguém pediu
      await vault.saveFiles(ok)
      used += size
    }
  } finally { fetching = false }
}

// ── Mostrar ──────────────────────────────────────────────────────────────────

/** Endereços provisórios das imagens abertas agora. */
const shown = new Map<string, string>()
export function forgetImages(): void { shown.forEach((u) => URL.revokeObjectURL(u)); shown.clear() }

/** Imagens do próprio servidor precisam do login, que uma tag `<img>` não manda: passam sempre por aqui. */
export const needsLogin = (url: string): boolean => !!ownPath(url)

/** A imagem guardada, ou a baixada agora. `null` = não há como mostrar. */
export async function imageFor(url: string): Promise<string | null> {
  const key = ownPath(url) ?? url
  const open = shown.get(key)
  if (open) return open
  let blob = await vault.file(key) ?? await vault.file(coverUrl(url, 'card'))
  if (!blob && ownPath(url) && navigator.onLine !== false) {
    blob = await download(key).catch(() => null)
    if (blob) {
      const agent = /maomao/.test(key) ? 'maomao' : /kurisu/.test(key) ? 'kurisu' : 'komi'
      await vault.saveFiles([{ path: key, agent, version: '', file: blob }]).then(() => makeRoom(filePrefs().limitMb * MB)).catch(() => {})
    }
  }
  if (!blob) return null
  const made = URL.createObjectURL(blob)
  shown.set(key, made)
  if (shown.size > 150) { const [old, was] = shown.entries().next().value!; URL.revokeObjectURL(was); shown.delete(old) }
  return made
}
