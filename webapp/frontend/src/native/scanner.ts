// Câmera que lê, no app Android (spec 099): código de barras, texto de recibo e páginas de documento. Tudo no aparelho.
// No site e no Windows nada disto existe: as telas oferecem a foto e a digitação.

import { Capacitor, registerPlugin } from '@capacitor/core'
import { base64 } from './files'
import { isNativeApp } from './nativeAuth'

interface ScannerPlugin {
  scanCode(): Promise<{ code: string }>
  readText(o: { data: string }): Promise<{ text: string }>
  scanPages(o: { max: number }): Promise<{ uris: string[] }>
  clean(o: { since: number }): Promise<void>
}
const Scanner = registerPlugin<ScannerPlugin>('Scanner')

/** Este aparelho lê pela câmera? */
export const canScan = (): boolean => isNativeApp() && Capacitor.isPluginAvailable('Scanner')

/** Código de barras de um livro. Vazio quando a pessoa desiste. */
export const scanCode = async (): Promise<string> => (await Scanner.scanCode()).code

/** Texto de uma foto. Sem leitor (site, Windows), devolve vazio e a pessoa digita. */
export const readText = async (photo: File): Promise<string> => (canScan() ? (await Scanner.readText({ data: await base64(photo) })).text : '')

/** Páginas digitalizadas, já com as bordas certas. Vazio quando a pessoa desiste. */
export async function scanPages(max: number): Promise<File[]> {
  const { uris } = await Scanner.scanPages({ max })
  return Promise.all(uris.map(async (uri, i) => new File([await (await fetch(Capacitor.convertFileSrc(uri))).blob()], `Página ${i + 1}.jpg`, { type: 'image/jpeg' })))
}

/** Apaga as fotos temporárias da câmera feitas desde `since`. As da galeria ficam. */
export const cleanShots = (since: number): void => { if (canScan()) void Scanner.clean({ since }).catch(() => {}) }
