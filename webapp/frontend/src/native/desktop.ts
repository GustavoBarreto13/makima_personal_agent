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

/** Recursos que o site atual sabe usar. O que faltar no programa instalado é oferecido como atualização. */
const KNOWN_FEATURES = ['login', 'lock', 'windows']

/** O programa instalado é mais antigo que o site? `false` fora do programa. */
export async function desktopOutdated(): Promise<boolean> {
  const info = await desktopInfo()
  return !!info && KNOWN_FEATURES.some((name) => !info.features.includes(name))
}

/** Textos para cada motivo de falha que o programa informa (`src-tauri/src/auth.rs`). */
const LOGIN_ERRORS: Record<string, string> = {
  cancelado: 'O login não foi concluído. Quando quiser, tente de novo.',
  expirou: 'O tempo do login acabou. Tente de novo.',
  negado: 'Esta conta não tem acesso à Makima.',
  'sem-conexao': 'Sem conexão com a Makima. Confira a internet e tente de novo.',
  navegador: 'Não consegui abrir o navegador. Confira se há um navegador padrão no Windows.',
  cofre: 'O Windows não deixou guardar o acesso com segurança. Reinicie o computador e tente de novo.',
}

/**
 * Entra na conta pelo navegador padrão. Devolve `false` se a pessoa desistiu, o que não é um erro.
 * Falha com um `Error` cuja mensagem pode ir para a tela.
 */
export async function signInDesktop(): Promise<boolean> {
  try {
    await bridge()?.('sign_in')
    return true
  } catch (err) {
    const code = (err as { code?: string } | null)?.code ?? ''
    if (code === 'desistiu') return false
    throw new Error(LOGIN_ERRORS[code] ?? 'Não foi possível entrar. Tente de novo.')
  }
}

/** Desiste do login em andamento. */
export async function cancelSignInDesktop(): Promise<void> {
  await bridge()?.('cancel_sign_in')
}

/** Desconecta este computador no servidor e apaga a credencial. Falha se não houver conexão. */
export async function signOutDesktop(): Promise<void> {
  await bridge()?.('sign_out')
}

/** Apaga tudo o que a janela guardou no computador. Só depois de sair da conta. */
export async function clearDesktopData(): Promise<void> {
  await bridge()?.('clear_local_data')
}

/** Preferências guardadas neste computador (`src-tauri/src/prefs.rs`). */
export interface DesktopPrefs {
  lock_enabled: boolean
  lock_on_minimize: boolean
  /** Minutos parado até bloquear; 0 = nunca. */
  lock_idle_minutes: number
  /** O Windows Hello está pronto? Sem ele, a identificação é pelo navegador. */
  hello: boolean
}

/** Preferências do computador, ou `null` se o programa não tiver bloqueio (ou não for o programa). */
export async function desktopPrefs(): Promise<DesktopPrefs | null> {
  if (!(await hasFeature('lock'))) return null
  return (await bridge()?.('get_prefs')) as DesktopPrefs
}

/** Muda uma preferência do computador. */
export async function setDesktopPref<K extends Exclude<keyof DesktopPrefs, 'hello'>>(key: K, value: DesktopPrefs[K]): Promise<void> {
  await bridge()?.('set_pref', { key, value })
}

/** Esconde a Makima até a pessoa se identificar. */
export async function lockDesktop(): Promise<void> {
  await bridge()?.('lock_now')
}

/** Abre um endereço da Makima em outra janela, ou traz à frente a que já existe. */
export async function openAgentWindow(path: string): Promise<void> {
  await bridge()?.('open_agent_window', { path })
}

/** Liga e desliga a tela cheia desta janela. */
export async function toggleFullscreen(): Promise<void> {
  await bridge()?.('toggle_fullscreen')
}
