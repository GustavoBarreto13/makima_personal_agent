import { useModeWidgets } from './modeWidgets'
import { OfflineStorage } from '../../offline/Storage'
import { Experiments } from '../../experiments/Experiments'
import { AgentPortrait } from '../../design/ui/AgentPortrait'
// Makima · Hoje — home do app, sobre o AppShell do Design System.
// Três telas (#hoje, #conversar, #agentes): o painel do dia, o chat com a Makima (Hermes) e a biblioteca de Apps.
// Rota `/` (sidebar do DS no desktop, barra de baixo do app no celular). Os números vêm de /api/hub/today e
// /api/hub/summary, cada bloco isolado. O título da aba Hoje é a saudação e o subtítulo a data de hoje.

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import '../../design'
import { Permissions } from '../../media/Permissions'
import { LauncherShortcuts } from '../../native/LauncherShortcuts'
import { Security } from '../../native/Security'
import { AppShell, Button, Icon, Select, SettingRow, toast, type NavGroup } from '../../design'
import { ACTIVE_AGENTS, getAgent } from '../../design/core/agents'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { carried, dropCarried } from '../../incoming/carry'
import { AGENT_TABS } from '../../lib/agentTabs'
import { RESUME, useOpenAgent } from '../../lib/NavMemoryObserver'
import { useQuick } from '../../quick/QuickProvider'
import { PhoneWidgets } from '../../widgets/Gallery'
import { About } from './components/About'
import { DesktopLock } from './components/DesktopLock'
import { Devices } from './components/Devices'
import { DesktopProgram } from './components/DesktopProgram'
import { DesktopWidgets } from './components/DesktopWidgets'
import { ModeList } from './components/ModeEditor'
import { WidgetRows } from './components/WidgetRows'
import { useNow } from './hooks'
import { greeting, HUB_HASH, longDate, threadFromHash, viewFromHash, type HubView } from './lib'
import { Apps } from './screens/Apps'
import { Messenger } from './screens/Messenger'
import { Today } from './screens/Today'
import { useModes } from './useModes'
import './makima.css'

// Metadados do agente Makima no catálogo do Design System.
const AGENT = getAgent('makima')
// Títulos e subtítulos fixos das abas que não dependem da hora atual.
const STATIC_TITLES: Record<Exclude<HubView, 'today'>, { title: string; subtitle: string }> = {
  chat: { title: 'Chat', subtitle: 'Makima e especialistas' },
  agents: { title: 'Apps', subtitle: 'Quem cuida de quê' },
}

// Shell principal da home da Makima (Hoje, Conversar e Agentes).
export function MakimaShell({ onSignOut, signOutError }: { onSignOut?: () => void; signOutError?: boolean }) {
  useDocumentTitle(AGENT_TABS.makima.title, AGENT_TABS.makima.icon)
  const navigate = useNavigate()
  const now = useNow()
  // A tela aberta vem do endereço: barra de baixo, links, avisos e o Voltar passam todos por ele.
  const { hash, search } = useLocation()
  const view = viewFromHash(hash)
  const thread = threadFromHash(hash)
  const [context, setContext] = useState('')
  const [opened, setOpened] = useState(false)
  useEffect(() => {
    if (view !== 'chat') return
    setOpened(true)
    // Texto que veio do "Compartilhar": entra como citação, e só é enviado quando a pessoa mandar.
    const came = carried('chat')
    if (came) { setContext([came.text, came.url].filter(Boolean).join('\n')); if (!came.files) dropCarried('chat') } // as fotos, quem pega é o Chat
  }, [view])
  // Bloco "Falar" do painel rápido (makima://falar): abre o Chat, pronto para segurar o microfone.
  useEffect(() => {
    if (new URLSearchParams(search).get('falar') !== '1') return
    navigate(`/#${HUB_HASH.chat}`, { replace: true })
    toast('Segure o microfone para falar.')
  }, [search, navigate])
  const modes = useModes()
  useModeWidgets(modes)
  const { prefs, setPrefs } = modes

  // Troca de tela; quem volta a uma delas a encontra na altura em que deixou.
  const goView = useCallback((v: HubView) => navigate(`/#${HUB_HASH[v]}`, { state: RESUME }), [navigate])
  const openAgent = useOpenAgent()

  // href de um agente (rota SPA, com ou sem #hash).
  const go = useCallback((href: string) => navigate(href), [navigate])

  const nav: NavGroup[] = [{
    label: 'Makima',
    items: [
      { id: 'today', label: 'Hoje', icon: 'sun', key: 'h' },
      { id: 'chat', label: 'Chat', icon: 'journal', key: 'c' },
      { id: 'agents', label: 'Apps', icon: 'apps', key: 'a' },
    ],
  }]

  // Ctrl+K: abrir qualquer agente (a busca de itens de todos eles é do app inteiro, em src/search).
  const commands = useMemo(
    () => ACTIVE_AGENTS.map((a) => ({
      id: `makima.open.${a.id}`, label: `Abrir ${a.name}`, icon: 'apps' as const, keywords: `${a.domain} agente ${a.name}`, run: () => navigate(a.route),
    })),
    [navigate],
  )

  // "Registrar" abre o mesmo painel das outras telas, por cima da aba em que a pessoa está.
  const quick = useQuick()
  const heading = view === 'today' ? { title: greeting(Number(new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', hourCycle: 'h23' }).format(now))), subtitle: longDate(now) } : STATIC_TITLES[view]

  return (
    <AppShell
      agent={{ id: 'makima', name: AGENT.name, subtitle: 'Centro de controle', portrait: AGENT.portrait }}
      nav={nav}
      navSlot={<>
        {nav[0].items.map(item => <button key={item.id} className="ds-nav-item" title={item.label}
          aria-current={item.id === view ? 'page' : undefined} onClick={() => goView(item.id as HubView)}>
          <Icon name={item.icon} size={18} /><span className="ds-lbl">{item.label}</span>
        </button>)}
        <span className="ds-nav-label ds-mono">Especialistas</span>
        {ACTIVE_AGENTS.map(a => <button className="ds-nav-item" key={a.id} title={a.name} onClick={() => openAgent(a)}>
          <AgentPortrait agent={a.id} className="mk-avatar" /><span className="ds-lbl">{a.name}</span>
        </button>)}
      </>}
      active={view}
      onNavigate={(id) => goView(id as HubView)}
      sections={false} // as três telas já estão na barra de baixo
      primary={{ label: 'Registrar', icon: 'add', key: 'n', onClick: () => quick.open(), capture: false }}
      title={heading.title}
      subtitle={heading.subtitle}
      onGoAgent={(to) => navigate(to)}
      commands={commands}
      preferences={<>
        <SettingRow title="Página inicial" help="A tela que aparece ao abrir o app.">
          <Select aria-label="Página inicial" value={prefs.start ?? 'today'} onChange={(e) => setPrefs({ start: e.target.value })}>
            {nav[0].items.map((i) => <option key={i.id} value={i.id}>{i.label}</option>)}
            {ACTIVE_AGENTS.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </Select>
        </SettingRow>
        <h3 className="mk-label">Modos do Hoje</h3>
        <ModeList modes={modes} />
        <h3 className="mk-label">Seus números</h3>
        <WidgetRows prefs={prefs} setPrefs={setPrefs} />
        <PhoneWidgets />
        <LauncherShortcuts />
        <DesktopProgram />
        <DesktopWidgets />
        <DesktopLock />
        <Security />
        <OfflineStorage />
        <Permissions />
        <Devices />
        <Experiments />
        <About />
        {onSignOut && <Button variant="ghost" onClick={onSignOut}>Sair da conta</Button>}
      </>}
    >
      {signOutError && <p role="alert">Não foi possível concluir a saída. Tente de novo em Preferências.</p>}
      {view === 'today' && <Today talk={value => { setContext(value); goView('chat') }} modes={modes} go={go} />}
      {view === 'agents' && <Apps go={go} prefs={prefs} setPrefs={setPrefs} />}
      {(view === 'chat' || opened) && <Messenger active={view === 'chat'} threadId={thread} go={go}
        context={context} clearContext={() => setContext('')} />}
    </AppShell>
  )
}
