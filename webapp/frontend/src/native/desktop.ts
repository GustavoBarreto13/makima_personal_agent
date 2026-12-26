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
const KNOWN_FEATURES = ['login', 'lock', 'windows', 'tray', 'updates', 'notices', 'quick', 'mini', 'imports', 'widgets', 'voice', 'routines', 'glass']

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
  /** O que fazer ao fechar a janela principal. */
  close_action: 'ask' | 'tray' | 'quit'
  start_with_windows: boolean
  /** Ao abrir com o Windows, ficar só na bandeja. */
  start_minimized: boolean
  /** Tela que aparece ao abrir, como caminho do site. */
  open_at: string
  /** Atalho global do Registrar rápido; vazio = desligado. */
  quick_shortcut: string
  notices: boolean
  /** Mostrar o conteúdo no aviso do Windows, e não só um texto genérico. */
  notices_text: boolean
  /** Botão de falar no Chat. */
  voice?: boolean
  /** Personagem na tela. */
  character?: boolean
  /** O Windows Hello está pronto? Sem ele, a identificação é pelo navegador. */
  hello: boolean
  /** Atalhos que podem ser escolhidos. */
  shortcuts: string[]
}
/** O que a pessoa pode mudar. `hello` e `shortcuts` só informam. */
export type DesktopPrefKey = Exclude<keyof DesktopPrefs, 'hello' | 'shortcuts'>

/** Preferências do computador, ou `null` se o programa não tiver bloqueio (ou não for o programa). */
export async function desktopPrefs(): Promise<DesktopPrefs | null> {
  if (!(await hasFeature('lock'))) return null
  return (await bridge()?.('get_prefs')) as DesktopPrefs
}

/** Muda uma preferência do computador. */
export async function setDesktopPref<K extends DesktopPrefKey>(key: K, value: DesktopPrefs[K]): Promise<void> {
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

/** Nome interno desta janela no programa (`main`, `quick`, `mini-foco`…); vazio fora dele. */
export function windowName(): string {
  if (typeof window === 'undefined') return ''
  const tauri = (window as { __TAURI_INTERNALS__?: { metadata?: { currentWindow?: { label?: string } } } }).__TAURI_INTERNALS__
  return tauri?.metadata?.currentWindow?.label ?? ''
}

/** Mostra um endereço da Makima na janela principal e a traz à frente. */
export async function openInMain(path: string): Promise<void> {
  await bridge()?.('open_in_main', { path })
}

/** O que cabe numa mini janela. */
export type MiniKind = 'foco' | 'nota' | 'conversa'

/** Abre uma mini janela, ou traz à frente a que já existe. `id` = qual nota ou conversa. */
export async function openMini(kind: MiniKind, id?: string): Promise<void> {
  await bridge()?.('open_mini', { kind, id })
}

/** Liga ou desliga "ficar por cima" nesta mini janela. Devolve como ficou. */
export async function togglePin(): Promise<boolean> {
  return (await bridge()?.('toggle_pin')) as boolean
}

/** Esconde o Registrar rápido e devolve o foco ao programa em que a pessoa estava. */
export async function closeQuick(): Promise<void> {
  await bridge()?.('close_quick')
}

/** Motivos para recusar um arquivo (`src-tauri/src/imports.rs`). */
const IMPORT_ERRORS: Record<string, string> = {
  formato: 'A Makima ainda não importa esse tipo de arquivo. O original continua no lugar.',
  conteudo: 'O conteúdo não combina com o tipo do arquivo, então não vou abrir. O original continua no lugar.',
  grande: 'O arquivo passa do limite de 20 MB.',
  vazio: 'O arquivo está vazio.',
  sumiu: 'Não consegui ler o arquivo. Confira se ele ainda está no lugar.',
}

/** Próximo arquivo do "Enviar para", já conferido (`null` = nada esperando). `left` = quantos ainda esperam. */
export async function takeImport(): Promise<{ file: File; left: number } | null> {
  if (windowName() !== 'enviar' || !(await hasFeature('imports'))) return null
  let got: { name: string; data: string; left: number } | null
  try { got = (await bridge()?.('take_import')) as typeof got } catch (code) {
    throw new Error(IMPORT_ERRORS[String(code)] ?? 'Não consegui abrir o arquivo. Tente de novo.')
  }
  if (!got) return null
  return { file: new File([Uint8Array.from(atob(got.data), (c) => c.charCodeAt(0))], got.name), left: got.left }
}

/** Abre a janela Enviar. */
export async function openImport(): Promise<void> {
  await bridge()?.('open_import')
}

/** Abre o recorte de tela do Windows. `true` = recortou, e a imagem espera um Ctrl+V. */
export async function captureRegion(): Promise<boolean> {
  return (await bridge()?.('capture_region')) as boolean
}

/** O que um widget da área de trabalho mostra. */
export type WidgetKind = 'dia' | 'agenda' | 'foco' | 'habitos'
export interface DesktopWidget {
  id: number
  kind: WidgetKind
  /** Mostrar os itens privados. */
  reveal: boolean
}

/** Widgets deste computador, ou `null` se o programa não tiver. */
export async function listWidgets(): Promise<{ widgets: DesktopWidget[]; hidden: boolean } | null> {
  if (!(await hasFeature('widgets'))) return null
  return (await bridge()?.('widgets_list')) as { widgets: DesktopWidget[]; hidden: boolean }
}

/** Cria um widget e o mostra. Falha com `'limite'` quando já há oito. */
export async function addWidget(kind: WidgetKind): Promise<DesktopWidget> {
  return (await bridge()?.('widget_add', { kind })) as DesktopWidget
}

/** Remove um widget e devolve como ele era, para `restoreWidget`. */
export async function removeWidget(id: number): Promise<DesktopWidget> {
  return (await bridge()?.('widget_remove', { id })) as DesktopWidget
}

export async function restoreWidget(widget: DesktopWidget): Promise<void> {
  await bridge()?.('widget_restore', { widget })
}

/** Mostra ou esconde os itens privados de um widget. */
export async function revealWidget(id: number, reveal: boolean): Promise<void> {
  await bridge()?.('widget_reveal', { id, reveal })
}

/** Esconde ou mostra todos os widgets. */
export async function hideWidgets(hidden: boolean): Promise<void> {
  await bridge()?.('widgets_hide', { hidden })
}

/** Começa a arrastar este widget. */
export async function dragWidget(): Promise<void> {
  await bridge()?.('drag_widget')
}

/** Liga o microfone. Só funciona com a voz ligada em Preferências. */
export async function startVoice(): Promise<void> {
  await bridge()?.('voice_start')
}

/** Desliga o microfone e devolve o que foi dito. */
export async function stopVoice(): Promise<string> {
  return ((await bridge()?.('voice_stop')) as string | undefined) ?? ''
}

/** Desliga o microfone e joga fora o que foi dito. */
export async function cancelVoice(): Promise<void> {
  await bridge()?.('voice_cancel')
}

/** Um programa cadastrado neste computador. O caminho dele fica só no programa da Makima. */
export interface DesktopApp { id: number; name: string }
/** Um passo de rotina (`src-tauri/src/routines.rs`). */
export type RoutineStep =
  | { kind: 'program'; id: number }
  | { kind: 'screen'; path: string; label: string }
  | { kind: 'focus'; minutes: number }
  | { kind: 'mini'; mini: MiniKind }
export interface Routine { id: string; name: string; steps: RoutineStep[] }

/** Programas e rotinas. `routines: null` = a pessoa nunca mudou nada. */
export async function getRoutines(): Promise<{ programs: DesktopApp[]; routines: Routine[] | null }> {
  return ((await bridge()?.('routines_get')) as { programs: DesktopApp[]; routines: Routine[] | null } | undefined) ?? { programs: [], routines: null }
}

/** Guarda a lista inteira de rotinas. */
export async function saveRoutines(routines: Routine[]): Promise<void> {
  await bridge()?.('routines_save', { routines })
}

/** Abre a escolha do Windows. `null` = a pessoa desistiu. */
export async function addProgram(): Promise<DesktopApp | null> {
  return ((await bridge()?.('program_add')) as DesktopApp | null | undefined) ?? null
}

/** Tira do cadastro (`true`) ou desfaz (`false`). O programa em si não muda. */
export async function removeProgram(id: number, removed: boolean): Promise<void> {
  await bridge()?.(removed ? 'program_remove' : 'program_restore', { id })
}

/** Abre um programa cadastrado. */
export async function openProgram(id: number): Promise<void> {
  await bridge()?.('program_open', { id })
}

/** Versão nova do programa. */
export interface DesktopUpdate {
  version: string
  notes: string
  /** A pessoa já voltou desta versão para a anterior: não oferecer sozinho. */
  skipped: boolean
}

/** Procura uma versão nova do programa (`null` = já é a mais nova). Falha se não der para consultar. */
export async function checkUpdate(): Promise<DesktopUpdate | null> {
  if (!(await hasFeature('updates'))) return null
  return (await bridge()?.('check_update')) as DesktopUpdate | null
}

/** Baixa, confere e instala. Se der certo o programa reinicia; se falhar, nada muda. */
export async function installUpdate(): Promise<void> {
  await bridge()?.('install_update')
}

/** Volta para a versão anterior publicada. O programa reinicia. */
export async function restorePrevious(): Promise<void> {
  await bridge()?.('restore_previous')
}
