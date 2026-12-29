// Fotos e arquivos (spec 099): galeria, salvar, compartilhar e imprimir. No app Android quem faz é o FilesPlugin.kt; no
// site e no Windows, o próprio navegador.

import { Capacitor, registerPlugin } from '@capacitor/core'
import { isNativeApp } from './nativeAuth'

interface FilesPlugin {
  /** Seletor de fotos do Android: o app só enxerga as escolhidas. */
  pickImages(o: { max: number }): Promise<{ uris: string[]; /** Formato de cada uma. Falta nos apps antigos. */ types?: string[] }>
  /** Escreve um conteúdo (base64) na pasta temporária. */
  prepare(o: { name: string; data: string }): Promise<{ id: string }>
  save(o: { id: string }): Promise<{ saved?: string; cancelled?: boolean }>
  remove(o: { saved: string }): Promise<void>
  share(o: { ids: string[] }): Promise<void>
  print(o: { title: string; html: string }): Promise<void>
}
const Files = registerPlugin<FilesPlugin>('Files')

/** Fotos escolhidas na galeria do Android. Vazio quando a pessoa desiste. */
export async function pickFromGallery(max: number): Promise<File[]> {
  const { uris, types } = await Files.pickImages({ max })
  return Promise.all(uris.map(async (uri, i) => {
    const blob = await (await fetch(Capacitor.convertFileSrc(uri))).blob()
    // O endereço da galeria nem sempre diz o formato. Sem ele, a foto passaria por "outro arquivo" e sairia com o local gravado.
    return new File([blob], `Foto ${i + 1}`, { type: blob.type || types?.[i] || 'image/jpeg' })
  }))
}

export const base64 = (blob: Blob) => new Promise<string>((ok, no) => {
  const r = new FileReader()
  r.onload = () => ok(String(r.result).split(',')[1] ?? '')
  r.onerror = () => no(new Error('Não consegui ler o arquivo.'))
  r.readAsDataURL(blob)
})
const prepare = async (file: File) => (await Files.prepare({ name: file.name, data: await base64(file) })).id

/** `null` = a pessoa desistiu. `undo` só existe no app: no site, quem guarda é o navegador. */
export type Saved = { undo?: () => Promise<void> } | null

/** Salva no aparelho. Foto vai para a galeria; o resto, para onde a pessoa escolher. */
export async function saveFile(file: File): Promise<Saved> {
  if (isNativeApp()) {
    const r = await Files.save({ id: await prepare(file) })
    return r.cancelled ? null : { undo: () => Files.remove({ saved: r.saved! }) }
  }
  const url = URL.createObjectURL(file)
  Object.assign(document.createElement('a'), { href: url, download: file.name }).click()
  // O navegador lê o arquivo depois do clique: soltar o endereço na hora cancelaria um download grande.
  setTimeout(() => URL.revokeObjectURL(url), 60_000)
  return {}
}

/** Este aparelho sabe mandar arquivos para outro app? */
export const canShareFiles = (files: File[]): boolean => isNativeApp() || !!navigator.canShare?.({ files })

/** Abre a lista de apps para receber os arquivos. */
export async function shareFiles(files: File[]): Promise<void> {
  if (isNativeApp()) { await Files.share({ ids: await Promise.all(files.map(prepare)) }); return }
  try { await navigator.share({ files }) } catch (e) { if ((e as Error).name !== 'AbortError') throw e }
}

/** Abre a impressão do sistema, que também salva em PDF. `html` é uma página inteira, sem programação. */
export async function printHtml(title: string, html: string): Promise<void> {
  if (isNativeApp()) { await Files.print({ title, html }); return }
  const frame = document.createElement('iframe')
  frame.setAttribute('sandbox', 'allow-same-origin allow-modals')
  frame.setAttribute('aria-hidden', 'true')
  Object.assign(frame.style, { position: 'fixed', width: '0', height: '0', border: '0' })
  frame.srcdoc = html
  await new Promise<void>((ok) => { frame.onload = () => ok(); document.body.append(frame) })
  frame.contentWindow!.print()
  setTimeout(() => frame.remove(), 60_000)
}
