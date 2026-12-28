// Liga o cofre ao resto do app Android (spec 102, FR-008 e FR-010). No site nada disto roda.
//
// O cofre só abre com duas coisas juntas: a trava do app aberta e a conta conhecida. Ao travar, ele fecha. Ao sair, ao
// desconectar o aparelho pelo computador ou ao perder o acesso, ele é apagado com a chave.

import { setImageSource } from '../design/headless/imageSource'
import { setOfflineLayer } from '../lib/api'
import { flushOfflineWrites, moveQueue, queueChanged } from '../lib/offlineWrites'
import { isNativeApp } from '../native/nativeAuth'
import { forgetImages, imageFor, needsLogin } from './files'
import { forgetShown, offlineLayer, setVaultReady, setVaultWaiting, shownRow, vaultReady } from './layer'
import { startSync } from './sync'
import { vault } from './vault'

let owner: string | null = null
let locked = true
let stopSync: (() => void) | null = null
/** Abrir, fechar e apagar, um de cada vez. */
let work: Promise<unknown> = Promise.resolve()
const next = (job: () => Promise<unknown>) => { work = work.then(job, job); return work }

/** Chamado uma vez, antes da primeira tela. */
export function initOfflineVault(): void {
  if (!isNativeApp()) return
  setOfflineLayer(offlineLayer)
  setImageSource({ first: needsLogin, find: imageFor })
}

async function settle(): Promise<void> {
  if (!owner || locked || vault.isOpen) return
  try {
    await vault.open(owner)
    await moveQueue({ storage: vault.state, ready: vaultReady, settled: () => vault.settled(), shown: shownRow })
    setVaultReady(true)
    stopSync ??= startSync()
    void flushOfflineWrites()
  } catch {
    // Chave ou banco indisponíveis: o app segue como antes desta entrega, só com internet.
    setVaultReady(false)
  }
}

/** A conta que está usando o app, confirmada pelo servidor ou lembrada quando não há internet. */
export function setVaultOwner(email: string | null): void {
  if (!isNativeApp()) return
  owner = email
  void next(settle)
}

export function setVaultLocked(on: boolean): void {
  if (!isNativeApp() || locked === on) return
  locked = on
  if (!on) { void next(settle); return }
  setVaultWaiting()
  stopSync?.()
  stopSync = null
  void next(async () => { forgetShown(); forgetImages(); await vault.close(); queueChanged() })
}

/** Apaga tudo que estava guardado desta conta, com a chave. */
export function eraseVault(email: string): Promise<unknown> {
  if (!isNativeApp()) return Promise.resolve()
  stopSync?.()
  stopSync = null
  owner = null
  setVaultWaiting()
  return next(async () => { forgetShown(); forgetImages(); await vault.erase(email); queueChanged() })
}
