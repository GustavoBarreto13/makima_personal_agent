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
