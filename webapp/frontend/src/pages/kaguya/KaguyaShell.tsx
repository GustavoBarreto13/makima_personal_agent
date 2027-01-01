// Kaguya · Tarefas — shell sobre o AppShell do Design System (spec 075).
// Guarda a rota por hash (/tasks#lista/12/t/88), o espaço global (Tudo/Trabalho/Pessoal), os dados da sidebar e as
// ações comuns (abrir a tarefa no painel, concluir com "Desfazer", nova tarefa), que as telas leem pelo contexto.

import { onOfflineSynced } from '../../lib/offlineWrites'
import { onCaptured } from '../../quick/actions'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactElement } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { getAgent } from '../../design/core/agents'
import { todayISO } from '../../design/core/format'
import { useCommandProvider, type CommandProvider } from '../../design/headless/commands'
import { usePrefs } from '../../design/headless/usePrefs'
import { AppShell, useShellRoute, Button, IconButton, SegmentedMenu, SettingRow, toast, type NavGroup } from '../../design'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { kaguyaApi, type Space } from './api'
import { NewTaskModal } from './components/NewTaskModal'
import { ScreenBoundary } from './components/ScreenBoundary'
import { SearchModal } from './components/SearchModal'
import { SideNav } from './components/SideNav'
import { TaskDetailPanel } from './components/TaskDetailPanel'
import { DEFAULT_PREFS, KaguyaContext, type KaguyaCtx, type KaguyaPrefs, type ManageActions, type NewTaskDefaults } from './context'
import * as act from './lib/actions'
import { DEFAULT_MOBILE_TABS, buildNav, navIdToRoute, routeToNavId, titleFor, type SpaceChoice } from './lib/nav'
import { hashFor, routeFromHash, withTask, type Route } from './lib/routes'
import { useLoad } from './lib/useLoad'
import { DateScreen, FilterScreen, GroupListScreen, GroupMatrixScreen, GtdScreen, ListScreen, MatrixScreen } from './screens/ListScreens'
import { Archived, Logbook, Tags, Templates, Trash } from './screens/Records'
import { DisplaySettings, Settings } from './screens/Settings'
import { Stats } from './screens/Stats'
import { onFocusMessage } from '../../focusBell/bell'
import { syncFocusNotice } from '../../native/focusNotice'
import { endedText, FocusCancelModal, FocusStartModal, FocusWidget, toastFocusEnded, togglePause } from './components/FocusSession'
import { ContextsModal, GroupModal, ProjectModal, SmartListModal } from './components/OrganizeModals'
import { InboxWizard, WeeklyReviewModal } from './components/ReviewFlows'
import { Calendar } from './screens/Calendar'
import { Eisenhower } from './screens/Eisenhower'
import { Focus } from './screens/Focus'
import { Experiments, ExperimentDetail } from './screens/Experiments'
import { GoalDetail, Goals } from './screens/Goals'
import { GoalEditor } from './screens/GoalEditor'
import { Habits } from './screens/Habits'
import { Organize } from './screens/Organize'
import { GroupBoardScreen, KanbanScreen } from './screens/Kanban'
import { Today } from './screens/Today'
import type { Filter, FocusSession, Group, Project, Sidebar, Task } from './types'
import './kaguya.css'
import './legacy.css'

// Dados fixos do agente (nome, retrato, arte padrão) vindos do cadastro único do Design System.
const AGENT = getAgent('kaguya')

const ART_OPTIONS = [{ value: 'default', label: 'Padrão' }, { value: 'shuchiin', label: 'Shuchiin aristocrático' }]
// Listas vazias com referência ESTÁVEL: usar `[]` novo a cada render faria useMemo/useEffect rodarem à toa.
const NO_PROJECTS: Project[] = []
const NO_GROUPS: Group[] = []
const NO_FILTERS: Filter[] = []
const NO_TASKS: Task[] = []

// Qual diálogo está aberto (só um por vez); `null` = nenhum. Cada variante carrega os dados que o modal precisa.
type Dialog =
  | { kind: 'new'; defaults?: NewTaskDefaults } | { kind: 'search'; q: string }
  | { kind: 'project'; project?: Project; groupId?: number } | { kind: 'group'; group?: Group } | { kind: 'filter'; filter?: Filter } | { kind: 'contexts' } | { kind: 'inbox-wizard' } | { kind: 'weekly-review' }
  | { kind: 'focus'; task?: Task; habitId?: number } | { kind: 'focus-cancel' } | null

const SPACE_OPTIONS: { value: SpaceChoice; label: string; icon: 'apps' | 'work' | 'personal' }[] = [
  { value: 'all', label: 'Tudo', icon: 'apps' }, { value: 'personal', label: 'Pessoal', icon: 'personal' }, { value: 'work', label: 'Trabalho', icon: 'work' },
]

// Raiz da Kaguya: carrega os dados comuns uma vez, controla a rota por hash e entrega tudo às telas pelo contexto.
export function KaguyaShell() {
  useDocumentTitle(AGENT_TABS.kaguya.title, AGENT_TABS.kaguya.icon)
  const navigate = useNavigate()
  // "Hoje" no fuso local do navegador (nunca toISOString, que vira o dia errado depois das 21h em UTC-3).
  const today = useMemo(() => todayISO(), [])
  const [prefs, setPrefs] = usePrefs<KaguyaPrefs>('kaguya', { ...DEFAULT_PREFS, art: AGENT.art ?? DEFAULT_PREFS.art })
  const { sub, goto: gotoSub } = useShellRoute('/kaguya') // rota limpa: /kaguya/lista/7
  const route = useMemo<Route>(() => routeFromHash(sub), [sub]) // tela atual, derivada da URL
  // `rev` sobe a cada mudança; todas as buscas dependem dele, então incrementar recarrega a tela.
  const [rev, setRev] = useState(0)
  const [dialog, setDialog] = useState<Dialog>(null) // modal aberto no momento (null = nenhum)
  // Pede recarga geral: incrementa `rev`, de que dependem as buscas.
  const reload = useCallback(() => setRev((n) => n + 1), [])
  // Escritas feitas sem internet foram enviadas: recarrega a tela para mostrar o que entrou.
  useEffect(() => onOfflineSynced(reload), [reload])
  useEffect(() => onCaptured(reload), [reload]) // algo registrado pelo painel rápido
  // Espaço global: 'all' vira undefined (sem filtro) para a API.
  const space: Space | undefined = prefs.space === 'all' ? undefined : prefs.space

  const { state: sidebarState, retry: retrySidebar } = useLoad(() => kaguyaApi.sidebar(), [rev])
  const sidebar: Sidebar | null = sidebarState.status === 'ok' ? sidebarState.data : null
  const projects = sidebar?.projects ?? NO_PROJECTS
  const groups = sidebar?.groups ?? NO_GROUPS
  const filters = sidebar?.filters ?? NO_FILTERS
  const { state: countsState } = useLoad(() => kaguyaApi.viewCounts(space), [rev, space])
  // Índice local das tarefas abertas: alimenta a paleta (Ctrl+K), que busca de forma síncrona.
  const { state: indexState } = useLoad(() => kaguyaApi.viewTasks('all', space), [rev, space])
  const index = indexState.status === 'ok' ? indexState.data : NO_TASKS

  // Mapa id da lista → nome (para chips e títulos).
  const projectNames = useMemo(() => Object.fromEntries(projects.map((p) => [p.id, p.name])), [projects])
  const inboxId = projects.find((p) => p.is_inbox)?.id

  // Navegar grava no histórico (React Router): o Voltar volta à tela anterior.
  const goto = useCallback((to: Route) => {
    gotoSub(hashFor(to))
  }, [gotoSub])
  // Abre o painel de uma tarefa (ou fecha, com undefined) mantendo a tela atual.
  const openTask = useCallback((id: number | undefined) => goto(withTask(route, id)), [goto, route])

  // Foco (Pomodoro): a sessão ativa vive no servidor; aqui só se lê (ao montar, ao iniciar e a cada 30s, para pegar
  // a que o servidor fechou por abandono). O relógio do widget deriva de `started_at`, nunca do zero.
  const [activeFocus, setActiveFocus] = useState<FocusSession | null>(null)
  // Lê a sessão de foco ativa no servidor.
  const loadActiveFocus = useCallback(async () => {
    try { setActiveFocus(await kaguyaApi.focus.active()) } catch { /* o widget só some */ }
  }, [])
  // Leitura inicial da sessão de foco.
  useEffect(() => { void loadActiveFocus() }, [loadActiveFocus])
  // Mudou em outra janela, no aviso do celular ou na tela travada: lê de novo na hora.
  useEffect(() => onFocusMessage((m) => { if (m === 'changed') void loadActiveFocus() }), [loadActiveFocus])
  useEffect(() => {
    if (!activeFocus) return
    const id = setInterval(() => { void loadActiveFocus() }, 30000)
    return () => clearInterval(id)
  }, [activeFocus, loadActiveFocus])
  // No celular, o aviso fixo do foco acompanha o que mudou aqui.
  const focusState = activeFocus && `${activeFocus.id}|${activeFocus.paused_at ?? ''}|${activeFocus.duration_planned_min}`
  const lastFocus = useRef<string | null>(null)
  useEffect(() => { if (lastFocus.current !== focusState) { lastFocus.current = focusState; syncFocusNotice() } }, [focusState])
  // Registro oferecido no fim de uma leitura, jogo ou estudo.
  const [suggest, setSuggest] = useState<{ label: string; href: string }>()
  // Abridores de modais de organização, entregues às telas pelo contexto (ficam estáveis, por isso useMemo sem dependências).
  const manage = useMemo<ManageActions>(() => ({
    project: (project, groupId) => setDialog({ kind: 'project', project, groupId }),
    group: (group) => setDialog({ kind: 'group', group }),
    filter: (filter) => setDialog({ kind: 'filter', filter }),
    contexts: () => setDialog({ kind: 'contexts' }),
    inbox: () => setDialog({ kind: 'inbox-wizard' }),
    review: () => setDialog({ kind: 'weekly-review' }),
  }), [])
  // Abre o diálogo para iniciar foco numa tarefa ou hábito.
  const startFocus = useCallback((target: { task?: Task; habitId?: number }) => setDialog({ kind: 'focus', ...target }), [])
  // Conclui a sessão ativa no servidor e avisa se também registrou o check-in do hábito ligado a ela.
  const finishFocus = async () => {
    if (!activeFocus) return
    try {
      const r = await kaguyaApi.focus.finish(activeFocus.id)
      setActiveFocus(null)
      setSuggest(r.suggest)
      reload()
      toastFocusEnded(r.session?.habit_checked_in && !activeFocus.count_up ? 'Sessão concluída, com check-in do hábito.' : endedText(activeFocus, r.session?.duration_focused_min ?? 0), activeFocus.id, r.session?.check_in_before, (s) => { setActiveFocus(s); setSuggest(undefined); reload() })
    } catch (e) { toast(e instanceof Error && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não foi possível concluir a sessão.', { tone: 'error' }) }
  }

  // O cronômetro se descarta direto, com Desfazer; o foco pergunta antes o que atrapalhou.
  const quitFocus = async () => {
    if (!activeFocus?.count_up) { setDialog({ kind: 'focus-cancel' }); return }
    try {
      await kaguyaApi.focus.cancel(activeFocus.id)
      setActiveFocus(null)
      toastFocusEnded('Contagem descartada.', activeFocus.id, null, setActiveFocus)
    } catch { toast('Não foi possível descartar agora.', { tone: 'error' }) }
  }

  // Conclui/reabre uma tarefa e recarrega.
  const toggleComplete = useCallback((t: Task) => act.toggleComplete({ reload }, t), [reload])
  // Abre o modal de nova tarefa, com valores iniciais opcionais.
  const newTask = useCallback((defaults?: NewTaskDefaults) => setDialog({ kind: 'new', defaults }), [])

  // Atalhos do ícone do app (makima://kaguya/novo → /kaguya/novo · makima://kaguya/foco/iniciar → /foco):
  // abrem o formulário já pronto e trocam a URL (replace), para não reabrir ao voltar ou recarregar.
  useEffect(() => {
    // Iniciar foco vai direto ao relógio em tela inteira.
    if (sub === 'foco/iniciar') navigate('/foco', { replace: true })
    if (sub !== 'novo' && sub !== 'nova') return
    gotoSub('hoje', true)
    newTask()
  }, [sub, gotoSub, newTask, navigate])

  // Contexto único: as telas leem daqui em vez de receber dezenas de props.
  const ctx = useMemo<KaguyaCtx>(() => ({
    rev, reload, today, route, goto, openTask, prefs, setPrefs, space, projects, groups, filters, sidebarState, retrySidebar,
    projectNames, inboxId, newTask, manage, startFocus, toggleComplete,
  }), [rev, reload, today, route, goto, openTask, prefs, setPrefs, space, projects, groups, filters, sidebarState, retrySidebar, projectNames, inboxId, newTask, manage, startFocus, toggleComplete])

  // Paleta Ctrl+K: busca tarefas abertas no índice local e ABRE a escolhida (Enter nunca cria — o bug do shell antigo).
  const provider = useMemo<CommandProvider>(() => ({
    id: 'kaguya.tasks',
    search: (q) => {
      const n = q.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
      if (n.length < 2) return []
      return index
        .filter((t) => `${t.title} ${t.project_name ?? ''}`.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().includes(n))
        .slice(0, 8)
        .map((t) => ({ id: `task:${t.id}`, label: t.project_name ? `${t.title} · ${t.project_name}` : t.title, group: 'Tarefas', icon: 'task', run: () => openTask(t.id) }))
    },
  }), [index, openTask])
  useCommandProvider(provider)

  // Menu plano do DS: alimenta a paleta, os atalhos "g + letra" e as abas do celular (a barra lateral usa o SideNav).
  const nav: NavGroup[] = useMemo(() => buildNav({
    projects, groups, filters, counts: countsState.status === 'ok' ? countsState.data : null,
    space: prefs.space, hidden: prefs.hiddenNav, pinned: prefs.pinnedNav,
  }), [projects, groups, filters, countsState, prefs.space, prefs.hiddenNav, prefs.pinnedNav])

  // Escolhe a tela pela rota; rota sem id válido ou desconhecida cai no Meu Dia (nunca tela em branco).
  const screen = ((): ReactElement => {
    switch (route.view) {
      case 'today': return <Today />
      case 'list': return route.id !== undefined ? <ListScreen id={route.id} /> : <Today />
      case 'date': return <DateScreen dateKey={(route.key ?? 'all') as Parameters<typeof DateScreen>[0]['dateKey']} />
      case 'gtd': return <GtdScreen gtdKey={route.key ?? 'next-actions'} />
      case 'filter': return route.id !== undefined ? <FilterScreen id={route.id} /> : <Today />
      case 'kanban': return route.id !== undefined ? <KanbanScreen projectId={route.id} /> : <Today />
      case 'group-list': return route.id !== undefined ? <GroupListScreen id={route.id} /> : <Today />
      case 'group': return route.id !== undefined ? <GroupBoardScreen groupId={route.id} /> : <Today />
      case 'eisenhower': return <Eisenhower />
      case 'matrix': return route.id !== undefined ? <MatrixScreen id={route.id} /> : <Today />
      case 'group-matrix': return route.id !== undefined ? <GroupMatrixScreen id={route.id} /> : <Today />
      case 'calendar': return <Calendar />
      case 'focus': return <Focus />
      case 'habits': return <Habits />
      case 'organize': return <Organize />
      case 'goals': return route.mode ? <GoalEditor id={route.mode === 'edit' ? route.id : undefined} /> : route.id !== undefined ? <GoalDetail id={route.id} /> : <Goals />
      case 'experiments': return route.id !== undefined ? <ExperimentDetail id={route.id} /> : <Experiments />
      case 'stats': return <Stats />
      case 'logbook': return <Logbook />
      case 'trash': return <Trash />
      case 'archived': return <Archived />
      case 'templates': return <Templates />
      case 'tags': return <Tags />
      case 'settings': return <Settings />
      default: return <Today />
    }
  })()

  // Detalhe: ao lado (padrão) ou centralizado. Quadros, matrizes e calendário ocupam a tela toda, então sempre abrem centralizado.
  const centered = prefs.detailMode === 'center' || route.view === 'kanban' || route.view === 'group' || route.view === 'calendar' || route.view === 'eisenhower' || route.view === 'matrix' || route.view === 'group-matrix'
  const panelOpen = route.taskId !== undefined && !centered

  return (
    <KaguyaContext.Provider value={ctx}>
      <AppShell
        agent={{ id: 'kaguya', name: AGENT.name, subtitle: 'Tarefas · Agenda', portrait: AGENT.portrait }}
        nav={nav}
        navSlot={<SideNav counts={countsState.status === 'ok' ? countsState.data : null} onNavigate={(id) => goto(navIdToRoute(id))} />}
        active={routeToNavId(route)}
        onNavigate={(id) => goto(navIdToRoute(id))}
        mobileTabs={prefs.mobileTabs.length ? prefs.mobileTabs : DEFAULT_MOBILE_TABS}
        primary={{ label: 'Nova tarefa', icon: 'add', key: 'n', onClick: () => newTask({ projectId: route.view === 'list' ? route.id : undefined }) }}
        title={titleFor(route, projects, groups, filters)}
        subtitle={prefs.space === 'all' ? undefined : prefs.space === 'work' ? 'Espaço: Trabalho' : 'Espaço: Pessoal'}
        search={{ placeholder: 'Buscar tarefas…', onSubmit: (q) => setDialog({ kind: 'search', q }) }}
        onGoAgent={(to) => navigate(to)}
        art={{ value: prefs.art, options: ART_OPTIONS, onChange: (art) => setPrefs({ art }) }}
        artValue={prefs.art}
        topbarExtra={
          <SegmentedMenu
            label="Espaço"
            className="ds-seg-compact"
            value={prefs.space}
            options={SPACE_OPTIONS}
            onChange={(v) => setPrefs({ space: v })}
          />
        }
        commands={[
          { id: 'kaguya.new', label: 'Nova tarefa', icon: 'add', keywords: 'criar adicionar tarefa', run: () => newTask() },
          { id: 'kaguya.list.new', label: 'Nova lista', icon: 'folder', keywords: 'criar lista projeto', run: () => manage.project() },
          { id: 'kaguya.group.new', label: 'Novo grupo', icon: 'folder-open', keywords: 'criar grupo pasta', run: () => manage.group() },
          { id: 'kaguya.filter.new', label: 'Nova smart-list', icon: 'filter', keywords: 'criar filtro salvo', run: () => manage.filter() },
          { id: 'kaguya.inbox', label: 'Processar o Inbox', icon: 'inbox', keywords: 'gtd clarificar inbox zero', run: () => manage.inbox() },
          { id: 'kaguya.review', label: 'Revisão semanal', icon: 'weekly-review', keywords: 'gtd revisar semana', run: () => manage.review() },
          { id: 'kaguya.contexts', label: 'Locais (Onde @)', icon: 'place', keywords: 'contextos gtd casa', run: () => manage.contexts() },
          { id: 'kaguya.focus', label: 'Iniciar foco', icon: 'timer', keywords: 'pomodoro concentrar', run: () => navigate('/foco') },
          { id: 'kaguya.settings', label: 'Ajustes da Kaguya', icon: 'prefs', keywords: 'preferencias agenda menu', run: () => goto({ view: 'settings' }) },
          { id: 'kaguya.today', label: 'Ir para o Meu Dia', icon: 'sun', run: () => goto({ view: 'today' }) },
          { id: 'kaguya.search', label: 'Buscar tarefas (inclui concluídas)', icon: 'search', keywords: 'procurar', run: () => setDialog({ kind: 'search', q: '' }) },
          { id: 'kaguya.space.work', label: 'Espaço: só Trabalho', icon: 'work', run: () => setPrefs({ space: 'work' }) },
          { id: 'kaguya.space.personal', label: 'Espaço: só Pessoal', icon: 'personal', run: () => setPrefs({ space: 'personal' }) },
          { id: 'kaguya.space.all', label: 'Espaço: Tudo', icon: 'apps', run: () => setPrefs({ space: 'all' }) },
        ]}
        preferences={
          <>
            <DisplaySettings compact />
            <SettingRow title="Mais ajustes" help="Agenda de trabalho, menu lateral e barra do celular.">
              <Button size="sm" icon="forward" onClick={() => { goto({ view: 'settings' }); document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })) }}>Abrir Ajustes</Button>
            </SettingRow>
          </>
        }
      >
        <div className={`kn-split${panelOpen ? ' kn-with-panel' : ''}`}>
          <div className="kn-main-col">
            <ScreenBoundary resetKey={hashFor(withTask(route, undefined))} onHome={() => goto({ view: 'today' })}>{screen}</ScreenBoundary>
          </div>
          {route.taskId !== undefined && (
            <ScreenBoundary resetKey={String(route.taskId)} onHome={() => openTask(undefined)}>
              <TaskDetailPanel key={`${route.taskId}-${centered}`} taskId={route.taskId} mode={centered ? 'center' : 'side'} onClose={() => openTask(undefined)} />
            </ScreenBoundary>
          )}
        </div>
        {dialog?.kind === 'new' && <NewTaskModal defaults={dialog.defaults} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'project' && <ProjectModal project={dialog.project} groupId={dialog.groupId} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'group' && <GroupModal group={dialog.group} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'filter' && <SmartListModal filter={dialog.filter} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'inbox-wizard' && <InboxWizard onClose={() => setDialog(null)} />}
        {dialog?.kind === 'weekly-review' && <WeeklyReviewModal onClose={() => setDialog(null)} />}
        {dialog?.kind === 'contexts' && <ContextsModal onClose={() => setDialog(null)} />}
        {dialog?.kind === 'focus' && <FocusStartModal task={dialog.task} habitId={dialog.habitId} onClose={() => setDialog(null)} onStarted={() => navigate('/foco')} />}
        {dialog?.kind === 'focus-cancel' && activeFocus && (
          <FocusCancelModal
            sessionId={activeFocus.id}
            elapsedMin={Math.max(0, Math.floor((Date.now() - new Date(activeFocus.started_at).getTime()) / 60000))}
            onClose={() => setDialog(null)}
            onCancelled={() => { if (activeFocus) toastFocusEnded('Foco encerrado.', activeFocus.id, null, (s) => { setActiveFocus(s); reload() }); setActiveFocus(null); reload() }}
          />
        )}
        {activeFocus && <FocusWidget session={activeFocus} onOpen={() => navigate('/foco')} onPause={() => void togglePause(activeFocus).then((s) => { if (s) setActiveFocus(s) })} onFinish={() => void finishFocus()} onCancel={() => void quitFocus()} />}
        {suggest && !activeFocus && (
          <aside className="kn-fw" aria-label="Registrar o que você fez">
            <Button size="sm" variant="primary" onClick={() => { setSuggest(undefined); navigate(suggest.href) }}>{suggest.label}</Button>
            <IconButton icon="close" label="Agora não" size={16} onClick={() => setSuggest(undefined)} />
          </aside>
        )}
        {dialog?.kind === 'search' && <SearchModal initial={dialog.q} onClose={() => setDialog(null)} />}
      </AppShell>
    </KaguyaContext.Provider>
  )
}

