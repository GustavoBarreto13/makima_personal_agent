// O sinal do foco (spec 111): quando toca, como toca e como para. Sem React.
//
// Várias janelas podem estar abertas no mesmo computador (site, widget, mini janela). Elas conversam por um canal do
// navegador: uma mudança no foco chega a todas, e só uma toca.

import type { FocusSession } from '../pages/kaguya/types'
import schoolBreak from '../assets/sons/sinal-pausa.mp3'
import schoolFocus from '../assets/sons/sinal-foco.mp3'
import { ownSound, type End } from './prefs'

const SCHOOL: Record<End, string> = { foco: schoolFocus, pausa: schoolBreak }
/** Silêncio entre as duas vezes que o sinal toca. */
const GAP_MS = 5_000
/** Áudio próprio muito longo é cortado: é um aviso, não uma música inteira. */
const MAX_MS = 30_000
/** Passou disto, o computador estava dormindo: tocar agora só confundiria. */
export const LATE_MS = 120_000
const RUNG = 'makima-foco-tocou'

// ── Conversa entre as janelas ────────────────────────────────────────────────

type Message = 'changed' | 'stop'
const listeners = new Set<(m: Message) => void>()
const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('makima-foco')
if (channel) channel.onmessage = (e: MessageEvent<Message>) => listeners.forEach((l) => l(e.data))
const tell = (m: Message) => { listeners.forEach((l) => l(m)); channel?.postMessage(m) }

export function onFocusMessage(listener: (m: Message) => void): () => void {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
/** O foco começou, parou, mudou ou acabou por um toque da pessoa. O sinal que estiver tocando também para. */
export const focusChanged = () => { tell('stop'); tell('changed') }
/** Para o sinal em qualquer janela. */
export const stopBell = () => tell('stop')

// ── Quando ───────────────────────────────────────────────────────────────────

/** Os fins que ainda vão chegar. Pausado e cronômetro não têm hora para acabar, então não há nenhum. */
export function endsOf(s: FocusSession, now: number): { end: End; at: number }[] {
  if (s.paused_at || s.ended_at || s.count_up) return []
  const focus = new Date(s.started_at).getTime() + s.duration_planned_min * 60_000
  const ends: { end: End; at: number }[] = [{ end: 'foco', at: focus }]
  if (s.break_planned_min > 0) ends.push({ end: 'pausa', at: focus + s.break_planned_min * 60_000 })
  return ends.filter((e) => e.at > now)
}

// ── Como ─────────────────────────────────────────────────────────────────────

let halt: (() => void) | null = null
listeners.add((m) => { if (m === 'stop') halt?.() })

/** Baixa inteiro antes de tocar: assim ele também sai da cópia guardada no aparelho, sem internet. */
const load = async (end: End): Promise<Blob> => (await fetch(SCHOOL[end])).blob()

/** Deixa o som pronto, para ele começar na hora. */
export const prepareBell = (end: End): void => { void load(end).catch(() => {}) }

/** Toca um arquivo até o fim, `times` vezes. Lança se o navegador não deixar ou não souber tocar. */
async function playFile(file: Blob, times: number): Promise<void> {
  halt?.()
  const url = URL.createObjectURL(file)
  const audio = new Audio(url)
  let timer: ReturnType<typeof setTimeout> | undefined
  let cut: ReturnType<typeof setTimeout> | undefined
  const stop = () => {
    clearTimeout(timer); clearTimeout(cut)
    audio.onended = null
    audio.pause()
    URL.revokeObjectURL(url)
    if (halt === stop) halt = null
  }
  halt = stop
  const finished = () => {
    clearTimeout(cut)
    audio.pause()
    if (--times <= 0) { stop(); return }
    timer = setTimeout(() => { audio.currentTime = 0; void begin().catch(stop) }, GAP_MS)
  }
  const begin = () => { cut = setTimeout(finished, MAX_MS); return audio.play() }
  audio.onended = finished
  try { await begin() } catch (e) { stop(); throw e }
}

/** Toca agora. O áudio próprio que falhar dá lugar ao sinal de escola; som bloqueado pelo navegador lança. */
export async function playBell(end: End, times = 1): Promise<void> {
  const own = await ownSound(end)
  if (own) {
    try { await playFile(own.file, times); return } catch (e) { if (isBlocked(e)) throw e }
  }
  await playFile(await load(end), times)
}

/** O navegador só deixa tocar depois de um toque da pessoa na página. */
export const isBlocked = (e: unknown): boolean => e instanceof DOMException && e.name === 'NotAllowedError'

/**
 * Toca o fim de uma sessão em UMA janela só. A que conseguir marca o que tocou; se ela estiver bloqueada pelo
 * navegador, a próxima da fila ainda pode tocar.
 *
 * @returns `blocked` = nenhuma tentativa desta janela funcionou.
 */
export async function ringOnce(key: string, end: End): Promise<'rang' | 'other' | 'blocked'> {
  const attempt = async () => {
    try { if (localStorage.getItem(RUNG) === key) return 'other' } catch { /* sem armazenamento, toca do mesmo jeito */ }
    try { await playBell(end, 2) } catch { return 'blocked' }
    try { localStorage.setItem(RUNG, key) } catch { /* idem */ }
    return 'rang'
  }
  return navigator.locks ? navigator.locks.request('makima-foco-sinal', attempt) : attempt()
}
