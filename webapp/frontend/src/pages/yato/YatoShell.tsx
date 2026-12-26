import { AgentPortrait } from '../../design/ui/AgentPortrait'
/**
 * YatoShell.tsx — Yato · Viagens (fatia 066)
 *
 * Shell root: sidebar (marca + viagem ativa + nav + frase) · topbar (busca +
 * seletor de viagem ativa + progresso do protocolo) · conteúdo roteado
 * internamente · footbar (próxima pendência + tweaks). Modais globais.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { usePublishPrimary } from '../../design/headless/shellPrimary'
import { useShellRoute } from '../../design/headless/useShellRoute'
import { navFromSub, subFromNav } from './lib/routes'
import { useNavigate as useRouterNavigate } from 'react-router-dom'
import type { NavState, Tweaks, Trip, CheckKey, Period, MobilityCheck, DossierResponse, CheckSource } from './types'
import { yatoApi } from './yatoApi'
import { todayLocalISO, daysBetween, fmtRange, money } from './dateUtils'

import { HomeScreen } from './screens/HomeScreen'
import { TripsScreen } from './screens/TripsScreen'
import { TripDetailScreen } from './screens/TripDetailScreen'
import { MobilityScreen } from './screens/MobilityScreen'
import { BudgetScreen } from './screens/BudgetScreen'
import { ChecklistScreen } from './screens/ChecklistScreen'

import { Icon } from './components/Icon'
import { ReadinessMeter, checkedCount } from './components/ReadinessMeter'
import { Toast } from './ui/Toast'
import { TweaksPanel } from './TweaksPanel'

import { NewTripModal, type NewTripForm } from './modals/NewTripModal'
import { NewItemModal, type NewItemForm } from './modals/NewItemModal'
import { LogExpenseModal, type LogExpenseForm } from './modals/LogExpenseModal'
import { ProtocolWizard } from './modals/ProtocolWizard'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'

import './yato.css'

// Chave do localStorage onde as preferências visuais (tema, acento…) ficam guardadas entre visitas.
const TWEAKS_KEY = 'yato-tweaks'

// Preferências iniciais, usadas quando o usuário ainda não mexeu em nada.
const DEFAULT_TWEAKS: Tweaks = {
  tema: 'Escuro', acento: 'Azul-cachecol', densidade: 'Médio', textura: true, ordenacao: 'Data de ida',
}

// Nome do acento (como aparece no painel) -> valor do atributo data-accent do CSS; undefined = acento padrão.
const ACCENT_MAP: Record<Tweaks['acento'], string | undefined> = {
  'Azul-cachecol': undefined, 'Ouro': 'ouro', 'Carmim': 'carmim', 'Musgo': 'musgo',
}
// Nome da densidade (pt-BR) -> valor do atributo data-density usado pelo CSS.
const DENSITY_MAP: Record<Tweaks['densidade'], string> = { 'Grande': 'large', 'Médio': 'medium', 'Compacto': 'compact' }

// Lê as preferências salvas; se não houver ou o JSON estiver corrompido, volta ao padrão (o try/catch evita quebrar a tela).
function loadTweaks(): Tweaks {
  try {
    const raw = localStorage.getItem(TWEAKS_KEY)
    if (raw) return { ...DEFAULT_TWEAKS, ...JSON.parse(raw) }
  } catch { /* nada */ }
  return DEFAULT_TWEAKS
}

// Item do menu lateral: qual tela abre, o texto e o nome do ícone.
interface NavItem { id: NavState['view']; label: string; icon: string }
const NAV: NavItem[] = [
  { id: 'home', label: 'Início', icon: 'inicio' },
  { id: 'trips', label: 'Viagens', icon: 'mochila' },
  { id: 'trip', label: 'Roteiro', icon: 'rota' },
  { id: 'mobility', label: 'Mobilidade', icon: 'carimbo' },
  { id: 'budget', label: 'Orçamento', icon: 'cifrao' },
  { id: 'checklist', label: 'Checklist', icon: 'lista' },
]
// Título mostrado na barra do topo para cada tela.
const TITLES: Record<NavState['view'], string> = {
  home: 'Início', trips: 'Viagens', trip: 'Roteiro', mobility: 'Dossiê de mobilidade',
  budget: 'Orçamento', checklist: 'Checklist',
}

/** Casca do Yato: guarda a viagem ativa, as preferências e os modais, e escolhe qual tela mostrar. */
export function YatoShell() {
  useDocumentTitle(AGENT_TABS.yato.title, AGENT_TABS.yato.icon)

  const [tweaks, setTweaks] = useState<Tweaks>(loadTweaks) // preferências visuais (tema, densidade), lembradas no navegador
  const { sub, goto: gotoSub } = useShellRoute('/yato') // rota limpa: /yato/viagem/<id>
  const nav = useMemo(() => navFromSub(sub), [sub]) // tela atual do shell e seu parâmetro (ex.: id da viagem), derivados da URL
  const [trips, setTrips] = useState<Trip[]>([]) // todas as viagens
  const [tripsStatus, setTripsStatus] = useState<'loading' | 'ready' | 'error'>('loading') // estado da lista (distingue "carregando", "falhou" e "viagem inexistente")
  const [activeTripId, setActiveTripId] = useState<string | null>(null) // viagem ativa (barra lateral, topo e modais)
  const [query, setQuery] = useState('') // texto da busca do topo (só vale na lista de viagens)
  const [toast, setToast] = useState<string | null>(null) // aviso temporário na tela
  // reloadKey: contador que as telas filhas observam; incrementar (bump) manda todo mundo recarregar os dados.
  const [reloadKey, setReloadKey] = useState(0)
  const scrollRef = useRef<HTMLDivElement>(null)

  // Resumos da viagem ativa usados na barra lateral, no topo e no rodapé (dossiê, checklist, roteiro, gastos).
  const [activeDossierChecks, setActiveDossierChecks] = useState<MobilityCheck[] | null>(null)
  const [nextPendingLabel, setNextPendingLabel] = useState<string | null>(null) // rótulo do próximo passo pendente do dossiê
  const [checklistOpenCount, setChecklistOpenCount] = useState(0) // itens do checklist ainda abertos
  const [itineraryCount, setItineraryCount] = useState(0) // itens no roteiro
  const [expensesTotal, setExpensesTotal] = useState(0) // total gasto na viagem

  const [showTweaks, setShowTweaks] = useState(false) // painel de ajustes aberto?
  const [newTripOpen, setNewTripOpen] = useState(false) // modal de nova viagem aberto?
  // O Yato ainda não usa o AppShell: publica a própria ação para o painel Registrar e para `/yato?registrar=1`.
  usePublishPrimary({ agent: 'yato', label: 'Nova viagem', icon: 'trip', run: () => setNewTripOpen(true) })
  const [newItem, setNewItem] = useState<{ tripId: string; day: string; period: Period } | null>(null) // modal de novo item do roteiro (viagem, dia e período)
  const [logExpOpen, setLogExpOpen] = useState(false) // modal de registrar gasto aberto?
  const [wizard, setWizard] = useState<{ uf: string; city: string; key: CheckKey } | null>(null) // assistente de protocolo aberto (cidade e passo)
  const [wizardDossier, setWizardDossier] = useState<DossierResponse | null>(null) // dossiê da cidade do assistente

  // Ao abrir o assistente de protocolo, busca o dossiê da cidade; ao fechar, limpa.
  useEffect(() => {
    if (!wizard) { setWizardDossier(null); return }
    yatoApi.getDossier(wizard.uf, wizard.city).then(setWizardDossier).catch(() => setWizardDossier(null))
  }, [wizard?.uf, wizard?.city])

  // Pede para todas as telas recarregarem (incrementa a chave de recarga).
  const bump = useCallback(() => setReloadKey(k => k + 1), [])

  // Mostra um aviso temporário.
  const showToast = useCallback((msg: string) => {
    setToast(msg)
  }, [])
  // O aviso some sozinho após 2,8 s; o cleanup cancela o timer se outro aviso chegar antes.
  useEffect(() => {
    if (!toast) return
    const id = setTimeout(() => setToast(null), 2800)
    return () => clearTimeout(id)
  }, [toast])

  // Navegação do roteador do site (para sair do shell e voltar à Makima); o `navigate` abaixo é a interna do shell.
  const routerNavigate = useRouterNavigate()
  // Troca de tela dentro do shell: volta ao topo e limpa a busca fora da lista de viagens.
  const navigate = useCallback((view: string, param?: string) => {
    gotoSub(subFromNav(view, param))
    if (scrollRef.current) scrollRef.current.scrollTop = 0
    if (view !== 'trips') setQuery('')
  }, [gotoSub])

  // Usado por telas que podem levar a uma viagem específica (Home/Trips) — ao
  // navegar para 'trip' com um param, essa viagem também vira a "ativa" (sidebar,
  // topbar, orçamento, checklist), evitando que o modal de novo item use os
  // dias de uma viagem diferente da que está sendo vista.
  const navigateToTrip = useCallback((view: string, param?: string) => {
    if (view === 'trip' && param) setActiveTripId(param)
    navigate(view, param)
  }, [navigate])

  // Abrir /yato/viagem/<id> (link, Voltar ou recarregar) torna essa viagem a ativa.
  useEffect(() => {
    if (nav.view === 'trip' && nav.param) setActiveTripId(nav.param)
  }, [nav.view, nav.param])

  // ── Carrega viagens e resolve a viagem ativa ──────────────────────────────
  useEffect(() => {
    yatoApi.listTrips({ sort: 'upcoming', limit: 200 }).then(res => {
      setTrips(res.trips)
      setTripsStatus('ready')
      setActiveTripId(prev => {
        if (prev && res.trips.some(t => t.id === prev)) return prev
        const ongoing = res.trips.find(t => t.status === 'confirmada' || t.status === 'em_curso')
        return ongoing?.id ?? res.trips[0]?.id ?? null
      })
    }).catch(() => { setTrips([]); setTripsStatus(prev => (prev === 'ready' ? prev : 'error')) })
  }, [reloadKey])

  // Objeto completo da viagem ativa (ou null enquanto não há nenhuma).
  const activeTrip = trips.find(t => t.id === activeTripId) || null

  // ── Dados agregados p/ sidebar/topbar/footbar (dossiê, checklist, roteiro) ─
  useEffect(() => {
    if (!activeTrip) {
      setActiveDossierChecks(null); setNextPendingLabel(null); setChecklistOpenCount(0); setItineraryCount(0); setExpensesTotal(0)
      return
    }
    yatoApi.getDossier(activeTrip.state_uf, activeTrip.city).then(res => setActiveDossierChecks(res.checks)).catch(() => setActiveDossierChecks(null))
    yatoApi.listItinerary(activeTrip.id).then(res => setItineraryCount(res.days.reduce((a, d) => a + d.items.length, 0))).catch(() => setItineraryCount(0))
    yatoApi.listChecklist(activeTrip.id, false).then(res => { setNextPendingLabel(res.items[0]?.label ?? null); setChecklistOpenCount(res.items.length) })
      .catch(() => { setNextPendingLabel(null); setChecklistOpenCount(0) })
    yatoApi.getBudget(activeTrip.id).then(res => setExpensesTotal(res.total_actual)).catch(() => setExpensesTotal(0))
  }, [activeTrip?.id, reloadKey])

  // As funções saveX abaixo gravam na API, fecham o modal, avisam o usuário e mandam recarregar (bump).
  // ── Mutações ───────────────────────────────────────────────────────────────
  const saveTrip = async (f: NewTripForm) => {
    const trip = await yatoApi.createTrip({
      title: f.title || null, city: f.city.trim(), state_uf: f.uf,
      start_date: f.start, end_date: f.end, profile: f.profile,
    })
    setNewTripOpen(false)
    setActiveTripId(trip.id)
    bump()
    navigate('trip', trip.id)
    showToast('Viagem criada — cinco ienes bem gastos.')
  }

  // Grava um item do roteiro e recarrega as telas.
  const saveItem = async (f: NewItemForm) => {
    if (!newItem) return
    await yatoApi.addItineraryItem(newItem.tripId, {
      day_date: f.day, period: f.period, start_time: f.time || null, title: f.title,
      address: f.addr || null, transport_mode: f.mode,
      cost_estimate: f.cost === '' ? null : Number(f.cost),
    })
    setNewItem(null)
    showToast('Item no roteiro.')
    bump()
  }

  // Registra o gasto (a API também lança na Nami) e recarrega.
  const saveExpense = async (f: LogExpenseForm) => {
    if (!activeTrip) return
    await yatoApi.logExpense(activeTrip.id, { category: f.cat, amount: Number(f.v), description: f.desc, account: f.account, date: f.date })
    setLogExpOpen(false)
    showToast('Gasto registrado e espelhado nas finanças.')
    bump()
  }

  // Carimba um passo do protocolo com o veredito e a evidência.
  const saveCheck = async (uf: string, city: string, key: CheckKey, verdict: 'confirmado' | 'ausente' | 'inconclusivo', evidence: string, source: CheckSource) => {
    await yatoApi.upsertCheck(uf, city, key, { verdict, source, evidence: evidence || null })
    showToast('Passo carimbado: ' + verdict + '.')
    bump()
  }
  // Pular um passo do protocolo não grava nada: o passo continua "pendente" (não errado).
  const skipCheck = () => {
    showToast('Pulado — fica pendente, não fica errado.')
  }

  // ── data-* no shell (tweaks) ────────────────────────────────────────────
  const shellProps: Record<string, string> = {
    'data-theme': tweaks.tema === 'Claro' ? 'light' : 'dark',
    'data-density': DENSITY_MAP[tweaks.densidade],
    'data-texture': tweaks.textura ? 'on' : 'off',
  }
  const accent = ACCENT_MAP[tweaks.acento]
  if (accent) shellProps['data-accent'] = accent

  // Dias que faltam para a viagem (negativo = já começou/passou); alimenta o texto "faltam N dias".
  const cd = activeTrip ? daysBetween(todayLocalISO(), activeTrip.start_date) : null

  // Escolhe a tela conforme nav.view; telas que dependem de viagem mostram um aviso se não houver viagem ativa.
  const renderScreen = () => {
    switch (nav.view) {
      case 'trips':
        return <TripsScreen trips={trips} query={query} sort={tweaks.ordenacao} onNav={navigateToTrip} onNewTrip={() => setNewTripOpen(true)} />
      case 'trip': {
        // URL com id que não existe (viagem apagada ou link velho): em vez de divergir do seletor, oferece a saída.
        if (nav.param && tripsStatus === 'loading') return <div className="page"><p className="dim">Carregando viagem…</p></div>
        if (nav.param && tripsStatus === 'error') {
          return (
            <div className="page">
              <p className="dim">Não foi possível carregar as viagens.</p>
              <button className="btn btn-sm" onClick={() => { setTripsStatus('loading'); bump() }}>Tentar novamente</button>
              <button className="btn btn-sm" onClick={() => navigate('trips')}>Ver minhas viagens</button>
            </div>
          )
        }
        if (nav.param && !trips.some(t => t.id === nav.param)) {
          return (
            <div className="page">
              <p className="dim">Não encontrei essa viagem. Ela pode ter sido removida.</p>
              <button className="btn btn-sm" onClick={() => navigate('trips')}>Ver minhas viagens</button>
            </div>
          )
        }
        const tripId = nav.param || activeTripId
        if (!tripId) return <div className="page"><p className="dim">Nenhuma viagem selecionada.</p></div>
        return (
          <TripDetailScreen
            tripId={tripId}
            onNav={navigate}
            onAddItem={(tid, day, period) => setNewItem({ tripId: tid, day, period })}
            onShowToast={showToast}
            reloadKey={reloadKey}
            onChanged={bump}
          />
        )
      }
      case 'mobility':
        return (
          <MobilityScreen
            activeTrip={activeTrip}
            reloadKey={reloadKey}
            onCheck={(uf, city, key) => setWizard({ uf, city, key })}
            onStart={(uf, city) => setWizard({ uf, city, key: 'porte_cidade' })}
          />
        )
      case 'budget':
        return activeTrip
          ? <BudgetScreen trip={activeTrip} onLogExpense={() => setLogExpOpen(true)} reloadKey={reloadKey} onChanged={bump} />
          : <div className="page"><p className="dim">Nenhuma viagem ativa.</p></div>
      case 'checklist':
        return activeTrip
          ? <ChecklistScreen trip={activeTrip} onShowToast={showToast} reloadKey={reloadKey} onChanged={bump} />
          : <div className="page"><p className="dim">Nenhuma viagem ativa.</p></div>
      default:
        return (
          <HomeScreen
            activeTrip={activeTrip}
            otherTrips={trips.filter(t => t.id !== activeTripId).slice(0, 6)}
            onNav={navigateToTrip}
            onNewTrip={() => setNewTripOpen(true)}
          />
        )
    }
  }

  return (
    <div className="yato-shell" {...shellProps}>
      <div className="yato-tex" />

      {/* ── Sidebar ── */}
      <aside className="yato-side">
        <div className="side-brand">
          <div className="brand-mark"><AgentPortrait agent="yato" frame="avatar" alt="Yato" /></div>
          <div className="brand-text">
            <div className="brand-name">🎒 Yato</div>
            <div className="brand-role">viagens</div>
          </div>
        </div>

        {activeTrip && (
          <button className="side-trip" onClick={() => navigate('trip', activeTrip.id)}>
            <div className="st-label">viagem ativa</div>
            <div className="st-city">{activeTrip.city}/{activeTrip.state_uf}</div>
            <div className="st-dates">{fmtRange(activeTrip.start_date, activeTrip.end_date)}</div>
            <div className="st-count">{cd != null ? (cd > 0 ? `faltam ${cd} dias` : cd === 0 ? 'é hoje' : 'já rolou') : ''}</div>
          </button>
        )}

        <nav className="side-nav">
          {NAV.map(n => {
            const count = n.id === 'trips' ? trips.length
              : n.id === 'trip' ? itineraryCount
              : n.id === 'mobility' ? (activeDossierChecks ? activeDossierChecks.filter(c => c.verdict === 'pendente').length : undefined)
              : n.id === 'checklist' ? checklistOpenCount
              : undefined
            return (
              <button key={n.id} className={'nav-item' + (nav.view === n.id ? ' active' : '')}
                      title={n.label} aria-label={n.label} aria-current={nav.view === n.id ? 'page' : undefined}
                      onClick={() => navigate(n.id, n.id === 'trip' ? (activeTripId ?? undefined) : undefined)}>
                <Icon name={n.icon} /> <span className="nav-label">{n.label}</span>
                {count != null && <span className="nav-count">{count}</span>}
              </button>
            )
          })}
        </nav>

        <div className="side-foot">
          <p className="side-quote">"Só saio de casa quando sei como volto."</p>
          <button className="side-new" onClick={() => setNewTripOpen(true)}><Icon name="plus" /> <span>Nova viagem</span></button>
          {/* Botão (e não <a href>) para voltar sem recarregar a página inteira. */}
          <button type="button" className="back-makima" title="Voltar à Makima" aria-label="Voltar à Makima" onClick={() => routerNavigate('/')}><span className="dot" /> <span className="back-label">Voltar à Makima</span></button>
        </div>
      </aside>

      {/* ── Main ── */}
      <main className="yato-main">
        <div className="yato-topbar">
          <span className="topbar-title">{TITLES[nav.view]}</span>
          <div className="search">
            <Icon name="search" />
            <input value={query} placeholder="Buscar viagem, cidade…"
                   onChange={e => { setQuery(e.target.value); if (e.target.value && nav.view !== 'trips') navigate('trips') }} />
          </div>
          <div className="trip-select">
            {trips.length > 0 && (
              <select value={activeTripId ?? ''} onChange={e => {
                // Na tela do roteiro, a URL acompanha a viagem escolhida (senão o roteiro continuaria mostrando a anterior).
                setActiveTripId(e.target.value)
                if (nav.view === 'trip') navigate('trip', e.target.value)
              }}>
                {trips.map(t => <option key={t.id} value={t.id}>{t.city}/{t.state_uf}</option>)}
              </select>
            )}
            <button className="topbar-prot" onClick={() => navigate('mobility')} title="abrir dossiê de mobilidade">
              <ReadinessMeter checks={activeDossierChecks} />
              {checkedCount(activeDossierChecks)}/7 checados
            </button>
          </div>
        </div>
        <div className="yato-scroll" ref={scrollRef}>{renderScreen()}</div>
      </main>

      {/* ── Footbar ── */}
      <div className="footbar">
        <button className="fb-pend" onClick={() => navigate('checklist')}>
          <span className="fb-box" />
          {nextPendingLabel ? <>{nextPendingLabel} · {activeTrip?.city}</> : 'checklist zerado — pode embarcar'}
        </button>
        <span className="fb-right">{itineraryCount} itens · {money(expensesTotal)} gastos</span>
        <button className="btn btn-sm fb-gear" style={{ padding: '4px 8px' }} title="preferências" aria-label="Preferências" onClick={() => setShowTweaks(true)}>
          <Icon name="gear" style={{ width: 14, height: 14 }} />
        </button>
      </div>

      {/* ── Modais ── */}
      <NewTripModal open={newTripOpen} onClose={() => setNewTripOpen(false)} onSave={saveTrip} />
      <NewItemModal
        open={!!newItem}
        trip={activeTrip}
        preset={newItem ? { day: newItem.day, period: newItem.period } : null}
        onClose={() => setNewItem(null)}
        onSave={saveItem}
      />
      <LogExpenseModal open={logExpOpen} onClose={() => setLogExpOpen(false)} onSave={saveExpense} />
      <ProtocolWizard
        open={!!wizard}
        dossier={wizardDossier}
        startKey={wizard?.key ?? null}
        onClose={() => setWizard(null)}
        onSave={(key, verdict, evidence, source) => {
          if (!wizard) return
          saveCheck(wizard.uf, wizard.city, key, verdict, evidence, source)
          yatoApi.getDossier(wizard.uf, wizard.city).then(setWizardDossier).catch(() => {})
        }}
        onSkip={skipCheck}
      />
      <Toast message={toast} />
      <TweaksPanel open={showTweaks} tweaks={tweaks} onChange={t => { setTweaks(t); try { localStorage.setItem(TWEAKS_KEY, JSON.stringify(t)) } catch { /* nada */ } }} onClose={() => setShowTweaks(false)} />
    </div>
  )
}
