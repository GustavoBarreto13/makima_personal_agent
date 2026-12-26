// Retrato com a arte do dia, silhueta padrão e favoritos do Hub (spec 087).
import { AgentPortrait, PortraitArt, storedFavorites } from './AgentPortrait'
// Esqueleto de página do padrão: AppShell = Sidebar + Topbar + conteúdo + (celular) faixa de seções e barra de baixo.
// A anatomia é FIXA em todos os agentes (o estilo de arte nunca a muda):
//   Sidebar: marca (retrato + nome + subtítulo) → UM CTA primário → navegação → rodapé
//            (Voltar à Makima + seletor de agentes · tema · preferências).
//   Topbar:  título + subtítulo mono · busca · Ctrl+K · "+" contextual.
//   < 900px: sidebar em rail de 64px · < 640px: gaveta + faixa de seções no topo + a barra de baixo do app.
// Layout por container query (ds-frame): funciona embutido na moldura de celular de /design.

import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent as ReactKeyboardEvent, type ReactNode } from 'react'
import { ACTIVE_AGENTS, SOON_AGENTS, type AgentId } from '../core/agents'
import { SHORTCUTS } from '../core/hotkeys'
import { useCommandProvider, type Command } from '../headless/commands'
import { undoLast } from '../headless/toast'
import { useBreakpoint, useContainerBreakpoint } from '../headless/useBreakpoint'
import { useHotkeys } from '../headless/useHotkeys'
import { usePublishPrimary } from '../headless/shellPrimary'
import { topLayer, useDismissable, useFocusTrap } from '../headless/overlay'
import { usePrefs } from '../headless/usePrefs'
import { useTheme } from '../headless/useTheme'
import { shortcutLabel } from '../headless/web'
import { ToastHost } from './feedback'
import { Icon } from './Icon'
import type { IconName } from './icons'
import { MobileNav, type MobileNavItem } from './mobile-nav'
import { CommandPalette } from './palette'
import { ConfirmHost, OverlayRootContext, Sheet, usePortalRoot } from './overlay'
import { Button, cx, IconButton, SegmentedControl, SettingRow, Toggle } from './primitives'
import { usePresence } from '../headless/motion'
import { createPortal } from 'react-dom'

// ── agente atual (cor, retrato) ──────────────────────────────────────────────

// Identidade do agente da página: nome, retrato e (opcional) cor do acento.
export interface AgentIdentity {
  id: string
  name: string
  /** Subtítulo mono da marca, ex.: "Tarefas · Agenda". */
  subtitle: string
  portrait?: string | null
  /** Matiz/croma do acento (omitidos = vêm de agents.json via data-agent). */
  hue?: number
  chroma?: number
}

// Contexto que entrega a identidade do agente a Hero e outros componentes filhos.
const AgentContext = createContext<AgentIdentity | null>(null)
// Lê o agente atual (null fora de um AppShell).
export const useAgent = (): AgentIdentity | null => useContext(AgentContext)

// Itens globais da topbar (ex.: o sino de avisos): declarados UMA vez na raiz do app e aparecem em todo AppShell,
// sem cada shell precisar conhecê-los. O design/ não sabe o que são — só os desenha.
const ShellExtrasContext = createContext<ReactNode>(null)
// Camadas globais (ex.: o painel Registrar): também declaradas na raiz, mas desenhadas DENTRO do AppShell aberto, para
// herdarem a moldura, a cor do agente e as regras de celular dele.
export const ShellLayers = createContext<ReactNode>(null)
// Itens da barra de baixo do celular, iguais em todos os agentes (spec 097).
const MobileNavContext = createContext<MobileNavItem[]>([])
/** Item da barra que abre a busca: quem sabe abri-la é a moldura aberta, então o app só o declara. */
export const SEARCH_ITEM = 'search'
/** Itens da barra prontos para desenhar, com o de busca ligado à paleta de quem chama. */
export function useMobileNav(searchOpen: boolean, openSearch: () => void): MobileNavItem[] {
  return useContext(MobileNavContext).map((i) => (i.id === SEARCH_ITEM ? { ...i, open: searchOpen, onSelect: openSearch } : i))
}
const NO_ITEMS: MobileNavItem[] = []
// Registra os itens extras da topbar, as camadas globais e a barra do celular para todos os AppShell abaixo.
export function ShellExtrasProvider({ extra, layers, mobileNav = NO_ITEMS, children }: { extra: ReactNode; layers?: ReactNode; mobileNav?: MobileNavItem[]; children: ReactNode }) {
  return (
    <ShellExtrasContext.Provider value={extra}>
      <ShellLayers.Provider value={layers}>
        <MobileNavContext.Provider value={mobileNav}>{children}</MobileNavContext.Provider>
      </ShellLayers.Provider>
    </ShellExtrasContext.Provider>
  )
}

// A silhueta mora em AgentPortrait (que a usa como reserva); reexportada aqui para quem já importava do shell.
export { PortraitArt }

/** Aplica a cor de identidade de um agente a uma árvore: <AgentScope agent="nami">. */
export function AgentScope({ agent, hue, chroma, className, children }: { agent?: AgentId; hue?: number; chroma?: number; className?: string; children: ReactNode }) {
  const style = { ...(hue !== undefined ? { '--ds-accent-h': hue } : {}), ...(chroma !== undefined ? { '--ds-accent-c': chroma } : {}) } as CSSProperties
  return <div className={className} data-agent={agent ?? 'custom'} style={style}>{children}</div>
}

// ── tema (botão) ─────────────────────────────────────────────────────────────

// Botão que alterna entre tema claro e escuro.
export function ThemeToggle() {
  const { resolved, toggle } = useTheme()
  return <IconButton icon={resolved === 'dark' ? 'moon' : 'sun'} label="Alternar tema claro e escuro" onClick={toggle} />
}

// ── Voltar à Makima + seletor de agentes ─────────────────────────────────────

// Link “Voltar à Makima”; no app (SPA) usa `onGo` para não recarregar a página.
export function BackToMakima({ onGo, href = '/' }: { onGo?: (route: string) => void; href?: string }) {
  return (
    <a
      className="ds-back"
      href={href}
      title="Voltar à Makima"
      onClick={(e) => { if (onGo) { e.preventDefault(); onGo(href) } }}
    >
      <span className="ds-mini-p" aria-hidden="true">M</span>
      <span className="ds-bt"><b>Voltar à Makima</b><span>Hub central</span></span>
      <Icon name="back" size={14} className="ds-arr" />
    </a>
  )
}

// Propriedades do seletor de agentes.
export interface AgentSwitcherProps {
  /** Agente atual: aparece marcado "Aqui". */
  currentId: string
  /** Agentes extras (ex.: o agente fictício da página /design). */
  extra?: SwitcherAgent[]
  onGo: (route: string, agent: { id: string; name: string }) => void
}

/** Agente exibido no seletor. Os reais vêm de agents.json; o agente de exemplo da /design entra por `extra`. */
export interface SwitcherAgent {
  id: string
  name: string
  domain: string
  hue: number
  route?: string
}

// Cada linha do seletor é um agente.
type SwitcherRow = SwitcherAgent

/** Menu para trocar de agente (abre em popover, navegável por setas). */
export function AgentSwitcher({ currentId, extra = [], onGo }: AgentSwitcherProps) {
  const [open, setOpen] = useState(false)
  const btn = useRef<HTMLButtonElement>(null)
  const pop = useRef<HTMLDivElement>(null)
  const root = usePortalRoot()
  // Fecha o menu e devolve o foco ao botão que o abriu.
  const close = useCallback(() => { setOpen(false); btn.current?.focus() }, [])
  useDismissable(pop, close, open, btn)
  const pres = usePresence(open, btn)
  // Ao abrir, o foco vai para o primeiro agente que não é o atual.
  useEffect(() => {
    if (open) pop.current?.querySelector<HTMLButtonElement>('button.ds-ag:not([aria-current]):not([disabled])')?.focus()
  }, [open])

  // Linhas do menu: agentes extras primeiro, depois os ativos de agents.json.
  const favorites = storedFavorites()
  const rows: SwitcherRow[] = [...extra, ...favorites, ...ACTIVE_AGENTS.filter(a => !favorites.includes(a))]
  // Setas ↑/↓ percorrem os agentes do menu.
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
    e.preventDefault()
    const items = [...(pop.current?.querySelectorAll<HTMLButtonElement>('button.ds-ag:not([disabled])') ?? [])]
    const i = items.indexOf(document.activeElement as HTMLButtonElement)
    items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus()
  }

  return (
    <>
      <button
        ref={btn}
        type="button"
        className="ds-agbtn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Ir para outro agente"
        title="Ir para outro agente"
        onClick={() => setOpen((o) => !o)}
      >
        <Icon name="apps" size={18} />
      </button>
      {pres.show && root && createPortal(
        <>
          <div className="ds-agscrim" />
          <div ref={pop} className={cx('ds-agsw', pres.closing && 'ds-closing')} role="menu" aria-label="Ir para outro agente" onKeyDown={onKey}>
            <div className="ds-agh ds-mono">Ir para outro agente</div>
            {rows.map((a) => (
              <button
                key={a.id}
                type="button"
                role="menuitem"
                className="ds-ag"
                aria-current={a.id === currentId ? 'true' : undefined}
                style={{ '--ds-ah': a.hue } as CSSProperties}
                onClick={() => { setOpen(false); onGo(a.route ?? `/${a.id}`, a) }}
              >
                <span className="ds-av" aria-hidden="true"><AgentPortrait agent={a.id} style={{ width: "100%", height: "100%", objectFit: "cover" }} /></span>
                <span className="ds-tx"><b>{a.name}</b><small>{a.domain}</small></span>
                {a.id === currentId && <span className="ds-here">Aqui</span>}
              </button>
            ))}
            <div className="ds-agsep" />
            <div className="ds-agh ds-mono">Em breve</div>
            {SOON_AGENTS.map((a) => (
              <button key={a.id} type="button" role="menuitem" className="ds-ag" disabled style={{ '--ds-ah': a.hue } as CSSProperties}>
                <span className="ds-av" aria-hidden="true">{a.name[0]}</span>
                <span className="ds-tx"><b>{a.name}</b><small>{a.domain}</small></span>
              </button>
            ))}
          </div>
        </>,
        root,
      )}
    </>
  )
}

// ── Preferências ─────────────────────────────────────────────────────────────

// Preferências de aparência guardadas no navegador.
export interface Appearance {
  density: 'comfy' | 'compact'
  /** true = sem animações (além do que o sistema já pede). */
  reduceMotion: boolean
  /** Largura do conteúdo das páginas: centralizada (padrão) ou a tela inteira. */
  width?: 'centered' | 'full'
}

// Propriedades do painel de Preferências.
export interface PreferencesPanelProps {
  onClose: () => void
  appearance: Appearance
  onAppearance: (patch: Partial<Appearance>) => void
  /** Título e conteúdo da seção do agente (toggles/segmentados declarados pelo domínio). */
  agentName: string
  agentSection?: ReactNode
  /** Seletor de estilo de arte (só aparece se informado; o estilo é escolhido por página). */
  art?: { value: string; options: { value: string; label: string }[]; onChange: (v: string) => void }
}

/** Painel lateral de Preferências: tema, densidade, largura, arte e a seção do agente. */
export function PreferencesPanel({ onClose, appearance, onAppearance, agentName, agentSection, art }: PreferencesPanelProps) {
  const { preference, setPreference } = useTheme()
  // Em tela larga o painel não trava a página: dá para mudar tema, densidade e largura vendo o resultado no fundo.
  // No celular e no tablet ele ocupa a tela e continua modal.
  const bp = useBreakpoint()
  return (
    <Sheet title="Preferências" onClose={onClose} modal={bp === 'sm' || bp === 'md'}>
      <div className="ds-fgrp">
        <span className="ds-mono">Aparência</span>
        <SettingRow title="Tema">
          <SegmentedControl label="Tema" value={preference} onChange={setPreference} options={[{ value: 'light', label: 'Claro' }, { value: 'dark', label: 'Escuro' }, { value: 'system', label: 'Sistema' }]} />
        </SettingRow>
        <SettingRow title="Densidade">
          <SegmentedControl label="Densidade" value={appearance.density} onChange={(density) => onAppearance({ density })} options={[{ value: 'comfy', label: 'Confortável' }, { value: 'compact', label: 'Compacta' }]} />
        </SettingRow>
        {art && (
          <SettingRow title="Estilo de arte" help="Muda só o visual. A estrutura é a mesma.">
            <SegmentedControl label="Estilo de arte" value={art.value} onChange={art.onChange} options={art.options} />
          </SettingRow>
        )}
        <SettingRow title="Largura do conteúdo" help="Vale para todas as páginas. “Tela inteira” aproveita monitores largos.">
          <SegmentedControl label="Largura do conteúdo" value={appearance.width ?? 'centered'} onChange={(width) => onAppearance({ width })} options={[{ value: 'centered', label: 'Centralizada' }, { value: 'full', label: 'Tela inteira' }]} />
        </SettingRow>
        <SettingRow title="Reduzir animações">
          <Toggle label="Reduzir animações" checked={appearance.reduceMotion} onChange={(reduceMotion) => onAppearance({ reduceMotion })} />
        </SettingRow>
      </div>
      {agentSection && (
        <div className="ds-fgrp">
          <span className="ds-mono">{agentName}</span>
          {agentSection}
        </div>
      )}
      <div className="ds-fgrp">
        <span className="ds-mono">Atalhos</span>
        {SHORTCUTS.map((s) => (
          <div key={s.keys} className="ds-setrow">
            <span>{s.label}</span>
            <kbd className="ds-kbd">{s.keys.includes(' ') ? s.keys.split(' ').map((k) => k.toUpperCase()).join(' depois ') : shortcutLabel(s.keys)}</kbd>
          </div>
        ))}
        <p className="ds-hint">Todo atalho também existe como botão ou comando.</p>
      </div>
    </Sheet>
  )
}

// ── AppShell ─────────────────────────────────────────────────────────────────

// Um item do menu de navegação.
export interface NavEntry {
  id: string
  label: string
  icon: IconName
  count?: number | string
  /** Letra do atalho "g + letra". */
  key?: string
}

// Um grupo de itens do menu (com título opcional).
export interface NavGroup {
  label?: string
  items: NavEntry[]
}

/**
 * Barra lateral inteira desenhada pela tela (ex.: o explorador de arquivos do Caderno). O shell continua dono da gaveta
 * do celular, do foco preso nela, dos atalhos e da paleta; a tela passa a dever ao usuário o acesso às seções, à troca
 * de agente, ao tema e às preferências (`useShellSide().openPreferences`).
 */
export interface ShellSide {
  content: ReactNode
  /** Nome da região para leitores de tela. */
  label: string
  /** Oculta a lateral no computador e no tablet; o botão de menu do topo aparece para trazê-la de volta. */
  collapsed: boolean
  onCollapsedChange: (collapsed: boolean) => void
  /** Largura escolhida em px. `null` = automática. O CSS limita pelo espaço disponível sem perder o valor escolhido. */
  width: number | null
  /** Há um painel do outro lado do conteúdo: a largura escolhida cede até 32% da moldura (em vez de 40%). */
  beside?: boolean
  /**
   * `false` tira a barra do topo: a tela já tem a própria (abas do Caderno). O que morava nela fica com a lateral, por
   * `useShellSide()`: paleta (`openPalette`) e itens globais (`extras`, ex.: o sino de avisos).
   */
  topbar?: boolean
}

/** Com lateral própria, ela vira gaveta até 680 px: abaixo disso não sobra largura para ler ao lado dela. */
const SIDE_DRAWER_BELOW = 681

/** Controle da lateral para quem está dentro do AppShell: mostrar, esconder e abrir as preferências. */
export interface ShellSideControl {
  isPhone: boolean
  /** Barra lateral estreita, só com ícones (tablet)? Rótulos precisam aparecer de outro jeito (ex.: `Menu` com `beside`). */
  isRail: boolean
  /** A lateral está à vista agora (gaveta aberta no celular, ou não recolhida nas telas maiores)? */
  open: boolean
  show: () => void
  hide: () => void
  /** Fecha só a gaveta do celular; nas telas maiores a lateral fica onde está. */
  closeDrawer: () => void
  openPreferences: () => void
  openPalette: () => void
  /** Itens globais do app que normalmente ficam na barra do topo. */
  extras: ReactNode
}
const NO_SIDE: ShellSideControl = { isPhone: false, isRail: false, open: true, show: () => {}, hide: () => {}, closeDrawer: () => {}, openPreferences: () => {}, openPalette: () => {}, extras: null }
const ShellSideContext = createContext<ShellSideControl>(NO_SIDE)
// Lê o controle da lateral; fora de um AppShell devolve ações vazias.
export const useShellSide = (): ShellSideControl => useContext(ShellSideContext)

/**
 * Faixa de seções do celular: o título da tela é a própria faixa. Desliza de lado, a seção aberta fica sempre à vista na
 * ponta esquerda e, no teclado, as setas andam entre elas (só uma entra no Tab, porque a Kaguya passa de vinte).
 */
export function SectionTabs({ label, items, active, onSelect }: { label: string; items: NavEntry[]; active: string; onSelect: (id: string) => void }) {
  const ref = useRef<HTMLElement>(null)
  const placed = useRef(false)
  const at = items.findIndex((i) => i.id === active)
  useLayoutEffect(() => {
    const el = ref.current?.children[at] as HTMLElement | undefined
    // Ao abrir, já nasce no lugar; depois, desliza até a seção escolhida.
    if (el) ref.current!.scrollTo?.({ left: el.offsetLeft - 16, behavior: placed.current ? 'auto' : 'instant' })
    placed.current = true
  }, [at, items.length])
  const onKeyDown = (e: ReactKeyboardEvent) => {
    const all = [...ref.current!.children] as HTMLElement[]
    const now = all.indexOf(document.activeElement as HTMLElement)
    const next = { ArrowRight: now + 1, ArrowLeft: now - 1, Home: 0, End: all.length - 1 }[e.key]
    if (next === undefined) return
    e.preventDefault()
    all[(next + all.length) % all.length].focus()
  }
  return (
    <nav ref={ref} className="ds-sections" aria-label={label} onKeyDown={onKeyDown}>
      {items.map((i, n) => (
        <button key={i.id} type="button" tabIndex={n === Math.max(at, 0) ? 0 : -1} aria-current={i.id === active ? 'page' : undefined} onClick={() => onSelect(i.id)}>
          {i.label}{typeof i.count === 'number' && i.count > 0 && <small> {i.count > 99 ? '99+' : i.count}</small>}
        </button>
      ))}
    </nav>
  )
}

// Propriedades do AppShell (a moldura de toda página).
export interface AppShellProps {
  agent: AgentIdentity
  nav: NavGroup[]
  active: string
  onNavigate: (id: string) => void
  /** UM CTA primário por contexto. */
  primary: {
    label: string; icon?: IconName; onClick: () => void; /** tecla, ex.: 'n' */ key?: string
    /** Entra em primeiro lugar no painel Registrar? Padrão: sim. `false` quando não é um registro, ou ainda não dá para abrir. */
    capture?: boolean
  }
  title: string
  subtitle?: string
  search?: { placeholder?: string; onSubmit: (q: string) => void }
  /** Navegação entre agentes e Voltar à Makima (SPA: passe o navigate do router). */
  onGoAgent: (route: string, agent?: { id: string; name: string }) => void
  /** Conteúdo da seção do agente no painel de Preferências. */
  preferences?: ReactNode
  /** Comandos extras da paleta (Ctrl+K) deste shell. */
  commands?: Command[]
  /** Seletor de estilo de arte (demonstração). */
  art?: { value: string; options: { value: string; label: string }[]; onChange: (v: string) => void }
  /** Valor de data-ds-art no .ds-app. */
  artValue?: string | null
  /** Ocupa o pai em vez da janela (página /design, moldura de celular). */
  embedded?: boolean
  /** Agentes extras no seletor (agente fictício). */
  extraAgents?: AgentSwitcherProps['extra']
  /** Seções que vêm primeiro na faixa do topo do celular; as outras seguem na ordem do menu. */
  mobileTabs?: string[]
  /** `false` tira a faixa de seções: o Hub não precisa dela, porque as três telas dele já estão na barra de baixo. */
  sections?: boolean
  /** Área extra à direita da topbar. */
  topbarExtra?: ReactNode
  /** Substitui a lista de navegação da barra lateral (o `nav` segue valendo para paleta, atalhos e faixa de seções). */
  navSlot?: ReactNode
  /** Substitui a barra lateral INTEIRA (marca, botão primário, navegação e rodapé). Ver `ShellSide`. */
  side?: ShellSide
  /**
   * Modo imersivo ("zen"): esconde a barra lateral, o topo e a barra de baixo do celular,
   * deixando só o conteúdo. Quem liga e desliga é a tela (ex.: Ctrl+\ no Caderno); a tela também oferece um
   * jeito visível de sair, porque o menu some junto.
   */
  immersive?: boolean
  children: ReactNode
}

/** Moldura padrão das páginas: barra lateral, topo, paleta Ctrl+K, atalhos, preferências e gaveta no celular. */
export function AppShell({
  agent, nav, active, onNavigate, primary, title, subtitle, search, onGoAgent, preferences, commands = [], art, artValue,
  embedded, extraAgents, mobileTabs, sections = true, topbarExtra, navSlot, side, immersive = false, children,
}: AppShellProps) {
  const globalExtra = useContext(ShellExtrasContext)
  const globalLayers = useContext(ShellLayers)
  // A moldura embutida (página /design) não é o agente aberto: não publica a ação dela.
  usePublishPrimary(embedded || primary.capture === false ? null : { agent: agent.id, label: primary.label, icon: primary.icon ?? 'add', run: primary.onClick })
  const frameRef = useRef<HTMLDivElement>(null)
  // Raiz do app, usada como ponto de montagem dos popovers (portal).
  const [appEl, setAppEl] = useState<HTMLDivElement | null>(null)
  const bp = useContainerBreakpoint(frameRef, side ? SIDE_DRAWER_BELOW : undefined)
  const isPhone = bp === 'sm'
  const [drawer, setDrawer] = useState(false) // gaveta do menu no celular aberta?
  const [prefsOpen, setPrefsOpen] = useState(false) // painel de preferências aberto?
  const [paletteOpen, setPaletteOpen] = useState(false) // paleta Ctrl+K aberta?
  const [appearance, setAppearance] = usePrefs<Appearance>('appearance', { density: 'comfy', reduceMotion: false })
  const searchRef = useRef<HTMLInputElement>(null)
  const { toggle: toggleTheme } = useTheme()

  // Todos os itens do menu numa lista só (atalhos, paleta e faixa de seções).
  const entries = useMemo(() => nav.flatMap((g) => g.items), [nav])
  // Navega e fecha a gaveta.
  const go = useCallback((id: string) => { setDrawer(false); onNavigate(id) }, [onNavigate])
  // Trocar de seção pela faixa começa a tela nova do alto. Só por ali: no Voltar, a altura guardada é que vale.
  const contentRef = useRef<HTMLElement>(null)
  const fromTop = useRef(false)
  useLayoutEffect(() => {
    if (!fromTop.current) return
    fromTop.current = false
    contentRef.current?.scrollTo?.({ top: 0, behavior: 'instant' })
  }, [active])

  // Atalhos: Ctrl+K, N (ação primária), / (busca), ? (preferências), g + letra (navegar). Esc fecha a gaveta.
  useHotkeys([
    { keys: 'mod+k', global: true, handler: (e) => { e.preventDefault(); setPaletteOpen(true) } },
    { keys: primary.key ?? 'n', handler: (e) => { e.preventDefault(); primary.onClick() } },
    { keys: '/', handler: (e) => { e.preventDefault(); searchRef.current?.focus() } },
    { keys: '?', handler: () => setPrefsOpen(true) },
    // Ctrl+Z: a mesma ação do "Desfazer" do aviso (em campos de texto vale o desfazer nativo do navegador).
    { keys: 'mod+z', handler: (e) => { if (undoLast()) e.preventDefault() } },
    { keys: 'esc', global: true, handler: () => setDrawer(false) },
    ...entries.filter((n) => n.key).map((n) => ({ keys: `g ${n.key}`, handler: () => go(n.id) })),
  ])

  const shellCommands: Command[] = useMemo(() => [
    { id: 'primary', label: primary.label, icon: primary.icon ?? 'add', shortcut: primary.key ?? 'n', run: primary.onClick },
    ...entries.map((n) => ({ id: `nav.${n.id}`, label: `Ir para ${n.label}`, icon: n.icon, shortcut: n.key ? `g ${n.key}` : undefined, run: () => go(n.id) })),
    { id: 'theme', label: 'Alternar tema claro e escuro', icon: 'sun', keywords: 'escuro claro dark', run: toggleTheme },
    { id: 'prefs', label: 'Abrir preferências', icon: 'prefs', shortcut: '?', run: () => setPrefsOpen(true) },
    { id: 'makima', label: 'Voltar à Makima', icon: 'back', run: () => onGoAgent('/', { id: 'makima', name: 'Makima' }) },
    ...ACTIVE_AGENTS.map((a) => ({ id: `agent.${a.id}`, label: `Ir para ${a.name}`, icon: 'apps' as IconName, group: 'Agentes', keywords: a.domain, run: () => onGoAgent(a.route, a) })),
    ...commands,
  ], [primary, entries, go, onGoAgent, commands, toggleTheme])
  // Provedor da paleta: além dos comandos, oferece "Buscar “texto” em <agente>" — é o que mantém a busca
  // do agente acessível no celular, onde o campo de busca do topo some.
  const provider = useMemo(() => ({
    id: `shell:${agent.id}`,
    commands: shellCommands,
    search: search
      ? (q: string) => [{ id: 'agent-search', group: 'Buscar', label: `Buscar “${q}” em ${agent.name}`, icon: 'search', run: () => search.onSubmit(q) }]
      : undefined,
  }), [agent.id, agent.name, shellCommands, search])
  useCommandProvider(provider)
  // Gaveta aberta no celular: o foco fica preso dentro dela (como nos modais) e volta ao botão ao fechar.
  const sideRef = useRef<HTMLElement>(null)
  useFocusTrap(sideRef, isPhone && drawer)
  // Esc (e o Voltar do Android, que vira Esc) fecha a gaveta antes de sair da tela.
  useEffect(() => {
    if (!isPhone || !drawer) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape' && topLayer() === sideRef.current) setDrawer(false) }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [isPhone, drawer])
  // Entrar no modo imersivo fecha a gaveta do celular (senão ela ficaria aberta por cima do texto, sem menu para fechar).
  useEffect(() => { if (immersive) setDrawer(false) }, [immersive])

  // Seções da faixa: as escolhidas primeiro, depois todo o resto do menu. O `Map` tira o repetido (item fixado aparece duas vezes no menu).
  const strip = useMemo(() => {
    const byId = new Map(entries.map((e) => [e.id, e]))
    const first = (mobileTabs ?? []).map((id) => byId.get(id)).filter((e): e is NavEntry => !!e)
    return [...new Map([...first, ...entries].map((e) => [e.id, e])).values()]
  }, [entries, mobileTabs])
  const showStrip = isPhone && sections && strip.length > 1
  // Quando o título é o nome da seção aberta, a faixa já o mostra: a linha de cima diz só de quem é a tela.
  const titleInStrip = showStrip && strip.some((e) => e.id === active && e.label === title)
  const mobileItems = useMobileNav(paletteOpen, useCallback(() => setPaletteOpen(true), []))
  const accentStyle = { ...(agent.hue !== undefined ? { '--ds-accent-h': agent.hue } : {}), ...(agent.chroma !== undefined ? { '--ds-accent-c': agent.chroma } : {}) } as CSSProperties
  // A barra lateral fica fora do alcance (leitor de tela e Tab) quando está fechada no celular ou no modo imersivo.
  const collapsed = !isPhone && !!side?.collapsed
  const sideHidden = (isPhone && !drawer) || immersive || collapsed
  // Mostrar/esconder a lateral: no celular é a gaveta; nas telas maiores é o "recolhida" que a tela guarda.
  const setCollapsed = side?.onCollapsedChange
  const sideControl = useMemo<ShellSideControl>(() => ({
    isPhone, isRail: bp === 'md' && !side, open: !sideHidden,
    show: () => { if (isPhone) setDrawer(true); else setCollapsed?.(false) },
    hide: () => { if (isPhone) setDrawer(false); else setCollapsed?.(true) },
    closeDrawer: () => setDrawer(false),
    openPreferences: () => { setDrawer(false); setPrefsOpen(true) },
    openPalette: () => { setDrawer(false); setPaletteOpen(true) },
    extras: globalExtra,
  }), [isPhone, bp, side, sideHidden, setCollapsed, globalExtra])
  const bare = side?.topbar === false

  return (
    <AgentContext.Provider value={agent}>
      <ShellSideContext.Provider value={sideControl}>
      <div ref={frameRef} className={cx('ds-frame', embedded && 'ds-embedded')} data-agent={agent.id} data-ds-density={appearance.density} data-ds-width={appearance.width === 'full' ? 'full' : undefined} style={accentStyle}>
        <div
          ref={setAppEl}
          className={cx('ds-app', drawer && 'ds-drawer-open')}
          data-ds-art={artValue && artValue !== 'default' ? artValue : undefined}
          data-ds-motion={appearance.reduceMotion ? 'off' : undefined}
          // Modo imersivo: o CSS (components.css) esconde as barras com uma transição suave.
          data-ds-immersive={immersive ? 'true' : undefined}
          data-ds-side={side ? (collapsed ? 'collapsed' : 'open') : undefined}
          data-ds-beside={side?.beside || undefined}
          style={side?.width ? { '--ds-side-w': `${side.width}px` } as CSSProperties : undefined}
        >
          <OverlayRootContext.Provider value={appEl}>
            <a className="ds-skip" href="#ds-content">Pular para o conteúdo</a>

            <aside ref={sideRef} className="ds-side" id="ds-side" aria-label={side?.label ?? `Menu do ${agent.name}`} aria-hidden={sideHidden || undefined} inert={sideHidden}>
              {side ? side.content : <>
              {isPhone && (
                // No celular, "Voltar à Makima" e "Trocar de agente" ficam no topo da gaveta (no rodapé exigiam rolar a lista toda).
                <div className="ds-back-row ds-back-top">
                  <BackToMakima onGo={(r) => onGoAgent(r, { id: 'makima', name: 'Makima' })} />
                  <AgentSwitcher currentId={agent.id} extra={extraAgents} onGo={onGoAgent} />
                </div>
              )}
              <div className="ds-brand">
                <div className="ds-portrait">
                  {agent.portrait ? <AgentPortrait agent={agent.id} src={agent.portrait} alt="" style={{ width: '100%', height: '100%', objectFit: 'cover' }} /> : <PortraitArt />}
                </div>
                <div className="ds-txt"><b>{agent.name}</b><span className="ds-mono">{agent.subtitle}</span></div>
              </div>
              <div className="ds-side-cta">
                <Button variant="primary" block icon={primary.icon ?? 'add'} kbd={shortcutLabel(primary.key ?? 'n')} title={`${primary.label} (${shortcutLabel(primary.key ?? 'n')})`} onClick={primary.onClick}>
                  {primary.label}
                </Button>
              </div>
              {/* Com `navSlot` os itens são da tela: escolher um (`.ds-nav-item`) também fecha a gaveta do celular. */}
              <nav className="ds-nav" aria-label="Seções" onClick={navSlot ? (e) => { if ((e.target as HTMLElement).closest('.ds-nav-item')) setDrawer(false) } : undefined}>
                {navSlot ?? nav.map((g, gi) => (
                  <div key={gi} style={{ display: 'contents' }}>
                    {g.label && <span className="ds-nav-label ds-mono">{g.label}</span>}
                    {g.items.map((n) => (
                      <button key={n.id} type="button" className="ds-nav-item" aria-current={n.id === active ? 'page' : undefined} title={n.label} onClick={() => go(n.id)}>
                        <Icon name={n.icon} size={18} />
                        <span className="ds-lbl">{n.label}</span>
                        {n.count !== undefined && <span className="ds-cnt ds-lbl">{n.count}</span>}
                      </button>
                    ))}
                  </div>
                ))}
              </nav>
              <div className="ds-side-foot">
                {!isPhone && (
                  <div className="ds-back-row">
                    <BackToMakima onGo={(r) => onGoAgent(r, { id: 'makima', name: 'Makima' })} />
                    <AgentSwitcher currentId={agent.id} extra={extraAgents} onGo={onGoAgent} />
                  </div>
                )}
                <div className="ds-foot-row">
                  <ThemeToggle />
                  <IconButton icon="prefs" label="Preferências" onClick={() => setPrefsOpen(true)} />
                </div>
              </div>
              </>}
            </aside>
            {isPhone && drawer && <div className="ds-scrim-d" onClick={() => setDrawer(false)} />}

            <div className="ds-main" data-ds-bare={bare || undefined}>
              {!bare &&
              /* No modo imersivo o topo some da tela; `inert` tira os botões dele do Tab enquanto isso. */
              <header className="ds-topbar" inert={immersive} data-ds-strip={showStrip ? (titleInStrip ? 'title' : 'extra') : undefined}>
                <IconButton className="ds-menu-btn" icon="menu" label="Abrir menu" size={20} aria-expanded={!sideHidden} aria-controls="ds-side" onClick={sideControl.show} />
                <div className="ds-tt">
                  <h1>{title}</h1>
                  {subtitle && <span className="ds-mono">{subtitle}</span>}
                  {titleInStrip && <span className="ds-tt-who">{[agent.name, subtitle].filter(Boolean).join(' · ')}</span>}
                </div>
                <div className="ds-tb-right">
                  {search && (
                    <label className="ds-search">
                      <Icon name="search" size={16} />
                      <input
                        ref={searchRef}
                        type="search"
                        placeholder={search.placeholder ?? 'Buscar…'}
                        aria-label={search.placeholder ?? 'Buscar'}
                        autoComplete="off"
                        onKeyDown={(e) => { if (e.key === 'Enter') { search.onSubmit(e.currentTarget.value); e.currentTarget.value = '' } }}
                      />
                      <kbd className="ds-kbd">/</kbd>
                    </label>
                  )}
                  {globalExtra}
                  {topbarExtra}
                  <Button size="sm" className="ds-cmdk" aria-label={`${shortcutLabel('mod+k')} Abrir a paleta de comandos`} title="Busca e comandos" onClick={() => setPaletteOpen(true)}>
                    <kbd className="ds-kbd">{shortcutLabel('mod+k')}</kbd>
                  </Button>
                  <IconButton primary icon="add" label={primary.label} onClick={primary.onClick} />
                </div>
                {showStrip && <SectionTabs label={`Seções: ${agent.name}`} items={strip} active={active} onSelect={(id) => { fromTop.current = id !== active; go(id) }} />}
              </header>}
              <main ref={contentRef} className="ds-content" id="ds-content" tabIndex={-1}>{bare && <h1 className="ds-sr-only">{title}</h1>}{children}</main>
              <MobileNav items={mobileItems} hidden={immersive} />
            </div>

            {prefsOpen && (
              <PreferencesPanel onClose={() => setPrefsOpen(false)} appearance={appearance} onAppearance={setAppearance} agentName={agent.name} agentSection={preferences} art={art} />
            )}
            <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} />
            {!embedded && globalLayers}
            <ToastHost />
            <ConfirmHost />
          </OverlayRootContext.Provider>
        </div>
      </div>
      </ShellSideContext.Provider>
    </AgentContext.Provider>
  )
}

// ── Página e seção ───────────────────────────────────────────────────────────

/** `full`: sempre a largura toda. `fill`: ocupa a altura do conteúdo (telas com rolagem interna, como o calendário). */
export function Page({ wide, full, fill, children, className }: { wide?: boolean; full?: boolean; fill?: boolean; children: ReactNode; className?: string }) {
  return <div className={cx('ds-page', wide && 'ds-wide', full && 'ds-full', fill && 'ds-fill', className)}>{children}</div>
}

// Cabeçalho de seção: título + ação ou rótulo mono à direita.
export function SectionHeader({ title, id, action, mono }: { title: string; id?: string; action?: ReactNode; mono?: ReactNode }) {
  return (
    <div className="ds-sec-h">
      <h2 id={id}>{title}</h2>
      {action ?? (mono ? <span className="ds-mono">{mono}</span> : null)}
    </div>
  )
}

// ── Hero (padrão da Marin) ───────────────────────────────────────────────────

// Propriedades do Hero (faixa de destaque do topo da página).
export interface HeroProps {
  eyebrow: string
  eyebrowIcon?: IconName
  title: ReactNode
  meta?: ReactNode
  actions?: ReactNode
  /** Cor do hero (ex.: tirada da capa). Padrão: acento do agente. */
  tone?: { hue: number }
  /** Retrato: URL, `null` (sem retrato) ou omitido (usa o do agente do AppShell). */
  portrait?: string | null
  texture?: 'sparkle' | 'none'
  /** Versão compacta (topo das estatísticas). */
  compact?: boolean
}

/** Faixa de destaque da página: título, metadados, ações e retrato do agente. */
export function Hero({ eyebrow, eyebrowIcon = 'sparkles', title, meta, actions, tone, portrait, texture = 'sparkle', compact }: HeroProps) {
  const agent = useAgent()
  const src = portrait === undefined ? agent?.portrait ?? null : portrait
  const showPortrait = portrait !== null
  const style = (tone ? { '--ds-accent-h': tone.hue, ...(compact ? { minHeight: 190 } : {}) } : compact ? { minHeight: 190 } : undefined) as CSSProperties | undefined
  return (
    <section className="ds-hero" style={style} aria-label={eyebrow}>
      {texture === 'sparkle' && <div className="ds-spark" />}
      <div className={cx('ds-hero-in', compact && 'ds-hero-in-compact')}>
        <p className="ds-eyebrow"><Icon name={eyebrowIcon} size={14} /> {eyebrow}</p>
        <h2>{title}</h2>
        {meta && <div className="ds-meta">{meta}</div>}
        {actions && <div className="ds-inline">{actions}</div>}
      </div>
      {showPortrait && (
        <div className={cx('ds-hero-p', compact && 'ds-hero-p-compact')}>
          <div className="ds-halo" />
          {src && agent && portrait === undefined ? <AgentPortrait agent={agent.id} frame="hero" src={src} className="ds-hero-img" /> : src ? <img src={src} alt="" className="ds-hero-img" /> : <PortraitArt size={230} />}
        </div>
      )}
    </section>
  )
}
