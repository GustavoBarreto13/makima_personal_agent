// "Compartilhar → Makima" e o menu de texto selecionado do Android (spec 099): lê o que outro app mandou e mostra a prévia.
//
// A parte nativa (ShareIntentPlugin.java) copia os arquivos para uma pasta só do app na hora, porque a permissão do outro
// app vale pouco. Aqui o conteúdo é lido, conferido e entregue à tela de receber (src/incoming). Nada sai do aparelho.

import { Capacitor, registerPlugin, type PluginListenerHandle } from '@capacitor/core'
import { toast } from '../design/headless/toast'
import { fromText, prepare, type Incoming } from '../incoming/incoming'
import { receive } from '../incoming/store'
import { isNativeApp } from './nativeAuth'

interface NativeItem {
  id: string
  text?: string
  subject?: string
  /** Trecho escolhido no menu de texto selecionado. */
  selected?: boolean
  name?: string
  path?: string
  /** O arquivo não pôde ser copiado: a frase vai para a tela. */
  error?: string
}

interface ShareIntentPlugin {
  /** Itens que ainda não foram tratados. Continuam lá até o `discard`. */
  pending(): Promise<{ items: NativeItem[] }>
  /** Esquece os itens e apaga as cópias. */
  discard(options: { ids: string[] }): Promise<void>
  addListener(event: 'shareReceived', fn: () => void): Promise<PluginListenerHandle>
}

const ShareIntent = registerPlugin<ShareIntentPlugin>('ShareIntent')

/** Transforma um item do Android no formato da tela de receber. */
async function read(item: NativeItem): Promise<Incoming> {
  if (item.error) throw new Error(item.error)
  if (!item.path) return fromText(item.text ?? '', item.subject, item.selected)
  const blob = await (await fetch(Capacitor.convertFileSrc(item.path))).blob()
  return { ...(await prepare(new File([blob], item.name || 'Arquivo', { type: blob.type }))), source: undefined }
}

/** Lê o que chegou e entrega à tela. Um arquivo recusado é explicado, e os outros seguem. */
export async function takeShared(): Promise<void> {
  const { items } = await ShareIntent.pending()
  if (!items.length) return
  const ready: Incoming[] = []
  for (const item of items) {
    try { ready.push(await read(item)) } catch (e) { toast(e instanceof Error ? e.message : 'Não consegui abrir o que chegou.', { tone: 'error' }) }
  }
  await ShareIntent.discard({ ids: items.map((i) => i.id) })
  if (ready.length) receive(ready)
}

/** Começa a escutar. Trata o que abriu o app e o que chegar depois. Devolve a função que para de escutar. */
export function initShare(): () => void {
  if (!isNativeApp()) return () => {}
  // Dois avisos seguidos não podem ler o mesmo item duas vezes.
  let turn: Promise<void> = Promise.resolve()
  const look = () => { turn = turn.then(takeShared).catch(() => { /* app antigo, sem esta parte: compartilhar não faz nada */ }) }
  look()
  const sub = ShareIntent.addListener('shareReceived', look).catch(() => null)
  return () => { void sub.then((h) => h?.remove()) }
}
