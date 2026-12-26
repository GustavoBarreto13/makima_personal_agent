// Ponte com o Makima Desktop (programa do Windows, spec 093).
//
// O mesmo site abre no navegador, no Android e no programa do Windows. Este arquivo é o ÚNICO lugar
// que conversa com o programa. Fora dele, tudo aqui responde "não disponível", sem erro, e a tela
// segue o caminho comum da web. Contrato: specs/093-makima-desktop/contracts/bridge.md.

/** O que o programa informa sobre si mesmo. */
export interface DesktopInfo {
  /** Versão do programa instalado (diferente da versão do site). */
  version: string
  /** Recursos que esta versão sabe usar. */
  features: string[]
}

/** Função que o Tauri (base do programa) coloca na página para receber pedidos. */
type Invoke = (command: string, args?: Record<string, unknown>) => Promise<unknown>

/** Procura a ponte na página. No navegador e no Android ela não existe. */
function bridge(): Invoke | null {
  if (typeof window === 'undefined') return null
  const tauri = (window as { __TAURI_INTERNALS__?: { invoke?: Invoke } }).__TAURI_INTERNALS__
  return typeof tauri?.invoke === 'function' ? tauri.invoke : null
}

/** Estamos dentro do programa do Windows? */
export function isDesktop(): boolean {
  return bridge() !== null
}

/** Guarda a resposta, porque ela não muda enquanto o programa está aberto. */
let cached: Promise<DesktopInfo | null> | null = null

/** Versão e recursos do programa, ou `null` fora dele ou se a ponte recusar o pedido. */
export function desktopInfo(): Promise<DesktopInfo | null> {
  const invoke = bridge()
  if (!invoke) return Promise.resolve(null)
  cached ??= invoke('desktop_info').then(
    (info) => info as DesktopInfo,
    () => {
      cached = null // uma falha passageira não pode valer até fechar o programa
      return null
    },
  )
  return cached
}

/** O programa instalado sabe fazer isto? Pergunte pelo recurso, nunca compare versões. */
export async function hasFeature(name: string): Promise<boolean> {
  return (await desktopInfo())?.features.includes(name) ?? false
}
