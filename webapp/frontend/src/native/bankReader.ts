// Leitor das notificações do banco no app Android (spec 092): conversa com o plugin nativo `BankReader`.
// O que é lido, a lista fechada de bancos e a fila sem internet ficam no código nativo (android/.../bank/).
// No site nada disso existe: `bankReaderStatus` devolve null e a tela explica que é coisa do celular.

import { registerPlugin } from '@capacitor/core'
import { isNativeApp } from './nativeAuth'

/** Estado real do leitor, lido do Android a cada consulta. */
export interface BankReaderStatus {
  /** Ligado dentro da Makima. */
  on: boolean
  /** O Android deu permissão para ler notificações. */
  permission: boolean
  /** Compras guardadas no aparelho esperando internet. */
  pending: number
  /** Textos que o servidor não aceitou, do mais novo para o mais antigo: a pessoa lança à mão. */
  refused?: string[]
  /** Último envio (ms), 0 = nenhum ainda. */
  lastSentAt: number
}

interface BankReaderPlugin {
  status(): Promise<BankReaderStatus>
  setOn(options: { on: boolean }): Promise<BankReaderStatus>
  clearRefused(): Promise<BankReaderStatus>
  openSettings(): Promise<void>
}

const BankReader = registerPlugin<BankReaderPlugin>('BankReader')

/** Estado atual, ou null no site e em versões antigas do app sem o leitor. */
export async function bankReaderStatus(): Promise<BankReaderStatus | null> {
  if (!isNativeApp()) return null
  try { return await BankReader.status() } catch { return null }
}

/** Liga ou desliga; desligar apaga o que esperava envio. */
export const setBankReader = (on: boolean): Promise<BankReaderStatus> => BankReader.setOn({ on })

/** Apaga do aparelho os avisos não aceitos, depois que a pessoa viu. */
export const clearRefusedNotices = (): Promise<BankReaderStatus> => BankReader.clearRefused()

/** Abre a tela do Android em que a permissão é dada ou tirada. */
export const openBankReaderSettings = (): Promise<void> => BankReader.openSettings()
