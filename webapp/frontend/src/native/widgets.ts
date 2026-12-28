// Widgets da tela inicial do Android (spec 079): entrega ao código nativo o token próprio dos widgets.
//
// O widget roda FORA do WebView e não tem a sessão do app (o refresh token é de uso único: reusá-lo revoga o aparelho).
// Por isso o app, que já está logado, pede ao servidor um token só dos widgets (`POST /api/widgets/token`, vale apenas em
// `/api/widgets/…`) e o passa ao plugin nativo `WidgetBridge`. Isso acontece ao abrir o app e a cada volta para ele — o token
// é renovado sozinho. Ao sair da conta, o token é apagado e os widgets passam a pedir para abrir o app.
// No site nada disso existe (`isNativeApp()` é falso).

import { registerPlugin } from '@capacitor/core'
import { api, apiUrl } from '../lib/api'
import { isNativeApp } from './nativeAuth'

interface WidgetBridgePlugin {
  /** Guarda o token dos widgets e o endereço do servidor, e pede uma atualização. */
  setAuth(options: { token: string; apiBase: string }): Promise<void>
  /** Apaga o token (saiu da conta). */
  clear(): Promise<void>
  /** Os widgets que estão na tela inicial. */
  installed(): Promise<{ widgets: InstalledWidget[] }>
  /** Pede ao Android para pôr um widget na tela inicial. */
  add(options: { model: string }): Promise<{ result: AddResult }>
  /** Abre a tela de ajuste nativa de um widget. */
  configure(options: { appWidgetId: number }): Promise<void>
  /** Busca os dados de todos os widgets agora. */
  refresh(): Promise<void>
  /** O que foi feito pelos widgets nos últimos 7 dias. */
  actions(): Promise<{ actions: WidgetAction[] }>
  undo(options: { id: string }): Promise<void>
  /** O modo de uso que vale por cima do ajuste dos widgets ligados a ele. Sem `mode`, todos voltam ao próprio ajuste. */
  setMode(options: { mode?: string }): Promise<void>
  /** O texto trazido da janela de escrever ("Mais opções"), em JSON. Só pode ser lido uma vez. */
  takeDraft(): Promise<{ draft?: string | null }>
}

/** O que um modo muda nos widgets que a pessoa ligou a ele (spec 101). */
export interface ModeOverlay { widgets: number[]; buttons: string[]; project?: { id: string; name: string }; /** Vale só neste dia. */ day?: string }
export interface InstalledWidget { appWidgetId: number; model: string; detail: string }
/** `unsupported`: a tela inicial deste celular não aceita widgets pedidos por um app. */
export type AddResult = 'added' | 'cancelled' | 'unsupported'
export interface WidgetAction {
  id: string
  /** O que aconteceu ("Concluída"). */
  text: string
  /** Em quê. Vazio quando o widget estava no modo privado. */
  label: string
  at: number
  state: 'sending' | 'done' | 'undone' | 'failed'
  /** Ainda espera internet. */
  waiting: boolean
  /** Motivo da recusa. */
  message: string
  canUndo: boolean
}

const WidgetBridge = registerPlugin<WidgetBridgePlugin>('WidgetBridge')

/** Endereço do servidor sem o caminho (`https://x.com`), do jeito que o código nativo monta as chamadas. */
export function serverBase(): string {
  return apiUrl('/').replace(/\/+$/, '')
}

/** Renova o token dos widgets. Nunca lança: widget sem token só mostra "Abra o app", o app segue normal. */
export async function syncWidgetToken(): Promise<void> {
  if (!isNativeApp()) return
  try {
    const { token } = await api.post<{ token: string }>('/api/widgets/token', {})
    await WidgetBridge.setAuth({ token, apiBase: serverBase() })
  } catch {
    /* sem rede, sem sessão ou build antigo sem o plugin: tenta de novo na próxima abertura */
  }
}

/** Sair da conta: o widget deixa de ter acesso. */
export async function clearWidgetToken(): Promise<void> {
  if (!isNativeApp()) return
  try {
    await WidgetBridge.clear()
  } catch {
    /* build antigo sem o plugin: nada a apagar */
  }
}

/** A ponte da galeria. App instalado antes dela não tem estes métodos: a chamada falha, e a galeria pede para atualizar. */
export const phoneWidgets = {
  installed: () => WidgetBridge.installed().then((r) => r.widgets),
  add: (model: string) => WidgetBridge.add({ model }).then((r) => r.result),
  configure: (appWidgetId: number) => WidgetBridge.configure({ appWidgetId }),
  refresh: () => WidgetBridge.refresh(),
  actions: () => WidgetBridge.actions().then((r) => r.actions),
  undo: (id: string) => WidgetBridge.undo({ id }),
  follow: (mode: ModeOverlay | null) => WidgetBridge.setMode(mode ? { mode: JSON.stringify(mode) } : {}),
}

/** O que a pessoa escreveu no widget antes de tocar em "Mais opções", para abrir o painel Registrar já preenchido. */
export async function takeWidgetDraft(): Promise<{ text?: string; kind?: string }> {
  if (!isNativeApp()) return {}
  try {
    const { draft } = await WidgetBridge.takeDraft()
    const seed = draft ? (JSON.parse(draft) as { text?: string; kind?: string | null }) : {}
    return { text: seed.text || undefined, kind: seed.kind ?? undefined }
  } catch {
    return {} // app antigo, sem este método
  }
}
