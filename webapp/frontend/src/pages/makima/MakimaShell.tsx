import { AgentPortrait } from '../../design/ui/AgentPortrait'
// Makima · Hoje — home do app, sobre o AppShell do Design System.
// Três abas (#hoje, #conversar, #agentes): o painel do dia, o chat com a Makima (Hermes) e a grade de agentes.
// Rota `/` (sidebar do DS no desktop, barra inferior no celular). Os números vêm de /api/hub/today e
// /api/hub/summary, cada bloco isolado. O título da aba Hoje é a saudação e o subtítulo a data de hoje.

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { AppShell, Button, Icon, type NavGroup } from '../../design'
import { ACTIVE_AGENTS, getAgent } from '../../design/core/agents'
import { usePrefs } from '../../design/headless/usePrefs'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { onQuestion } from '../../quick/actions'
import { useQuick } from '../../quick/QuickProvider'
import { WidgetRows } from './components/WidgetRows'
import { useNow } from './hooks'
import { DEFAULT_PREFS, greeting, longDate, threadFromHash, type HomePrefs } from './lib'
import { Agents } from './screens/Agents'
import { Messenger } from './screens/Messenger'
import { Today } from './screens/Today'
import { useGlobalSearch } from './useGlobalSearch'
import './makima.css'

// Abas principais da home da Makima.
type View = 'today' | 'chat' | 'agents'

// Metadados do agente Makima no catálogo do Design System.
const AGENT = getAgent('makima')
// Segmento de hash correspondente a cada aba da Makima.
const HASH: Record<View, string> = { today: 'hoje', chat: 'conversar', agents: 'agentes' }
// Títulos e subtítulos fixos das abas que não dependem da hora atual.
const STATIC_TITLES: Record<Exclude<View, 'today'>, { title: string; subtitle: string }> = {
  chat: { title: 'Chat', subtitle: 'Makima e especialistas' },
  agents: { title: 'Agentes', subtitle: 'Quem cuida de quê' },
}

// Determina a aba ativa a partir do hash atual da URL.
function viewFromHash(hash: string): View {
  const h = hash.replace('#', '')
  // `#conversar/aviso-41` também é a aba do chat (conversa dedicada a um aviso, spec 082).
  return h === HASH.agents ? 'agents' : h === HASH.chat || h.startsWith(`${HASH.chat}/`) ? 'chat' : 'today'
}

// Shell principal da home da Makima (Hoje, Conversar e Agentes).
export function MakimaShell({ onSignOut, signOutError }: { onSignOut?: () => void; signOutError?: boolean }) {
  useDocumentTitle(AGENT_TABS.makima.title, AGENT_TABS.makima.icon)
  const navigate = useNavigate()
  const now = useNow()
  const [view, setView] = useState<View>(() => viewFromHash(window.location.hash))
  const [thread, setThread] = useState<string | undefined>(() => threadFromHash(window.location.hash))
  const [context, setContext] = useState('')
  const [opened, setOpened] = useState(false)
  useEffect(() => { if (view === 'chat') setOpened(true) }, [view])
  const [prefs, setPrefs] = usePrefs<HomePrefs>('makima', DEFAULT_PREFS)

  // Voltar/avançar do navegador e links com #… trocam de aba.
  useEffect(() => {
    const onHash = () => { setView(viewFromHash(window.location.hash)); setThread(threadFromHash(window.location.hash)) }
    window.addEventListener('hashchange', onHash)
    window.addEventListener('popstate', onHash)
    return () => {
      window.removeEventListener('hashchange', onHash)
      window.removeEventListener('popstate', onHash)
    }
  }, [])

  // Troca a aba ativa e atualiza o hash da URL no histórico do navegador.
  const goView = useCallback((v: View) => {
    setView(v)
    const hash = `#${HASH[v]}`
    setThread(undefined) // trocar de aba pelas abas volta ao chat do dia
    if (window.location.hash !== hash) window.history.pushState(window.history.state, '', `${window.location.pathname}${hash}`)
    window.scrollTo?.({ top: 0 })
  }, [])

  // href de um agente (rota SPA, com ou sem #hash).
  const go = useCallback((href: string) => navigate(href), [navigate])
  // Ctrl+K também acha tarefas, pessoas, livros, filmes… de todos os agentes.
  useGlobalSearch(go)

  const nav: NavGroup[] = [{
    label: 'Makima',
    items: [
      { id: 'today', label: 'Hoje', icon: 'sun', key: 'h' },
      { id: 'chat', label: 'Chat', icon: 'journal', key: 'c' },
      { id: 'agents', label: 'Agentes', icon: 'apps', key: 'a' },
    ],
  }]

  // Ctrl+K: abrir qualquer agente (e, pela busca global, itens de todos eles).
  const commands = useMemo(
    () => ACTIVE_AGENTS.map((a) => ({
      id: `makima.open.${a.id}`, label: `Abrir ${a.name}`, icon: 'apps' as const, keywords: `${a.domain} agente ${a.name}`, run: () => navigate(a.route),
    })),
    [navigate],
  )

  // "Registrar" abre o mesmo painel das outras telas, por cima da aba em que a pessoa está.
  const quick = useQuick()
  // Uma pergunta escrita no painel leva para o Chat, com o texto já na caixa (quem envia é a pessoa).
  useEffect(() => onQuestion(() => goView('chat')), [goView])

  const heading = view === 'today' ? { title: greeting(Number(new Intl.DateTimeFormat('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', hourCycle: 'h23' }).format(now))), subtitle: longDate(now) } : STATIC_TITLES[view]

  return (
    <AppShell
      agent={{ id: 'makima', name: AGENT.name, subtitle: 'Centro de controle', portrait: AGENT.portrait }}
      nav={nav}
      navSlot={<>
        {nav[0].items.map(item => <button key={item.id} className="ds-nav-item" title={item.label}
          aria-current={item.id === view ? 'page' : undefined} onClick={() => goView(item.id as View)}>
          <Icon name={item.icon} size={18} /><span className="ds-lbl">{item.label}</span>
        </button>)}
        <span className="ds-nav-label ds-mono">Especialistas</span>
        {ACTIVE_AGENTS.map(a => <button className="ds-nav-item" key={a.id} title={a.name} onClick={() => go(a.route)}>
          <AgentPortrait agent={a.id} className="mk-avatar" /><span className="ds-lbl">{a.name}</span>
        </button>)}
      </>}
      active={view}
      onNavigate={(id) => goView(id as View)}
      mobileTabs={['today', 'chat', 'agents']}
      primary={{ label: 'Registrar', icon: 'add', key: 'n', onClick: () => quick.open(), capture: false }}
      title={heading.title}
      subtitle={heading.subtitle}
      onGoAgent={(to) => navigate(to)}
      commands={commands}
      preferences={<>
        <WidgetRows prefs={prefs} setPrefs={setPrefs} />
        {onSignOut && <Button variant="ghost" onClick={onSignOut}>Sair da conta</Button>}
      </>}
    >
      {signOutError && <p role="alert">Não foi possível concluir a saída. Tente de novo em Preferências.</p>}
      {view === 'today' && <Today talk={value => { setContext(value); goView('chat') }} prefs={prefs} setPrefs={setPrefs} go={go} />}
      {view === 'agents' && <Agents go={go} prefs={prefs} setPrefs={setPrefs} />}
      {(view === 'chat' || opened) && <Messenger active={view === 'chat'} threadId={thread} go={go}
        context={context} clearContext={() => setContext('')} />}
    </AppShell>
  )
}
