// Experimentos no Android (spec 104). Cada um é pequeno, vem desligado e só entra aqui depois do "sim" do Gustavo.
//
// Um por vez, por 14 dias. No fim a tela pergunta se fica; encerrar apaga tudo o que ele guardou.

import { useSyncExternalStore } from 'react'
import { readJSON, writeJSON } from '../design/core/ports'
import { webStorage } from '../design/headless/web'

export const DAYS = 14
const DAY_MS = 86_400_000

export interface Experiment {
  id: string
  name: string
  /** O que faz, em uma frase. */
  what: string
  /** O que ele pede ao celular; "Nenhuma" quando não pede nada. */
  permission: string
  risk: string
  /** Como fazer o mesmo sem ele. */
  manual: string
  /** Prepara e pede a permissão. Se falhar, continua desligado. */
  start: () => Promise<void>
  /** Apaga os dados e devolve as preferências que mudou. */
  stop: () => Promise<void>
}

/** Aprovados para teste. Vazio = a seção nem aparece em Preferências. */
export const EXPERIMENTS: Experiment[] = []

const KEY = 'makima.experiment'
interface Running { id: string | null; since: number }
const NONE: Running = { id: null, since: 0 }
const listeners = new Set<() => void>()
let cache: Running | null = null

export const running = (): Running => (cache ??= readJSON<Running>(webStorage, KEY, NONE))
function save(next: Running): void { cache = next; writeJSON(webStorage, KEY, next); listeners.forEach((l) => l()) }
export const useRunning = (): Running => useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb) }, running)

/** Liga um experimento. Lança se já houver outro ligado: só um por vez. */
export async function turnOn(e: Experiment, now = Date.now()): Promise<void> {
  if (running().id && running().id !== e.id) throw new Error('Já há um experimento ligado. Desligue o outro antes.')
  await e.start()
  save({ id: e.id, since: now })
}

/** Desliga e apaga os dados. Se apagar falhar, continua ligado: a tela não diz que apagou o que não apagou. */
export async function turnOff(e: Experiment): Promise<void> {
  await e.stop()
  save(NONE)
}

/** Recomeça a contagem: a pessoa quer mais tempo para decidir. */
export const extend = (now = Date.now()): void => save({ ...running(), since: now })

/** Dias que faltam para decidir; 0 = está na hora. */
export const daysLeft = (since: number, now = Date.now()): number => Math.max(0, Math.ceil((since + DAYS * DAY_MS - now) / DAY_MS))
