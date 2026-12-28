// Yato · Viagens: casca sobre o AppShell do Design System (spec 107). Guarda a rota, as viagens, os formulários e o Desfazer
// comum, que as telas leem pelo contexto.

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { getAgent } from '../../design/core/agents'
import { todayISO } from '../../design/core/format'
import { useCommandProvider, type CommandProvider } from '../../design/headless/commands'
import { toast } from '../../design/headless/toast'
import { usePrefs } from '../../design/headless/usePrefs'
import { AppShell, SegmentedControl, SettingRow, useShellRoute, type NavGroup } from '../../design'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { ScreenBoundary } from '../mai/components/ScreenBoundary'
import { useLoad } from '../mai/lib/useLoad'
import { ExpenseForm } from './components/ExpenseForm'
import { PlaceForm } from './components/PlaceForm'
import { TripForm } from './components/TripForm'
import { YatoContext, type PlacePreset, type YatoCtx, type YatoPrefs } from './context'
import type { ExpenseDraft } from './lib/expense'
import { legacyPrefs } from './lib/legacy'
import { isTab, navFromSub, subFromNav } from './lib/routes'
import { defaultTrip, ongoing, tripName, tripPlace } from './lib/trips'
import { Home } from './screens/Home'
import { Mobility } from './screens/Mobility'
import { Stats } from './screens/Stats'
import { TripPage } from './screens/TripPage'
import { Trips } from './screens/Trips'
import { carried, dropCarried } from '../../incoming/carry'
import type { Trip, YatoView } from './types'
import { yatoApi } from './yatoApi'
import './yato.css'

const AGENT = getAgent('yato')
const DEFAULTS: YatoPrefs = { art: AGENT.art ?? 'default', layout: 'grid', account: '' }
// Sempre a mesma lista vazia, para as telas não recalcularem enquanto as viagens carregam.
const NONE: Trip[] = []

const TITLES: Record<YatoView, [title: string, subtitle: string]> = {
  home: ['Início', 'Suas viagens'], trips: ['Viagens', 'Todas as viagens'], trip: ['Viagem', 'Roteiro'], budget: ['Viagem', 'Orçamento'],
  checklist: ['Viagem', 'Checklist'], arrive: ['Viagem', 'Locomoção'], mobility: ['Mobilidade', 'Como andar em cada cidade'], stats: ['Estatísticas', 'Seu ano em viagens'],
}

type Dialog = { kind: 'trip'; trip?: Trip } | { kind: 'place'; trip: Trip; preset?: PlacePreset } | { kind: 'expense'; trip: Trip; draft?: ExpenseDraft } | null

const fail = (e: unknown, fallback: string) => toast(e instanceof Error && e.message ? e.message : fallback, { tone: 'error' })

/** Raiz do Yato. */
export function YatoShell() {
  useDocumentTitle(AGENT_TABS.yato.title, AGENT_TABS.yato.icon)
  const navigate = useNavigate()
  const today = todayISO()
  const [prefs, setPrefs] = usePrefs<YatoPrefs>('yato', useMemo(() => legacyPrefs(DEFAULTS), []))
  const { sub, goto: gotoSub } = useShellRoute('/yato')
  const nav = useMemo(() => navFromSub(sub), [sub])
  const [rev, setRev] = useState(0)
  const [dialog, setDialog] = useState<Dialog>(null)
  const [topQuery, setTopQuery] = useState('')
  const reload = useCallback(() => setRev((n) => n + 1), [])
  const clearTopQuery = useCallback(() => setTopQuery(''), [])

  const { state: tripsState, retry: retryTrips } = useLoad(() => yatoApi.listTrips({ limit: 200 }).then((r) => r.trips), [rev])
  const trips = tripsState.status === 'ok' ? tripsState.data : NONE

  const goto = useCallback<YatoCtx['goto']>((view, param) => { gotoSub(subFromNav(view, param)); window.scrollTo?.({ top: 0 }) }, [gotoSub])
  const openTripForm = useCallback((trip?: Trip) => setDialog({ kind: 'trip', trip }), [])
  const openPlace = useCallback((trip: Trip, preset?: PlacePreset) => setDialog({ kind: 'place', trip, preset }), [])
  const openExpense = useCallback((trip: Trip, draft?: ExpenseDraft) => setDialog({ kind: 'expense', trip, draft }), [])

  const act = useCallback<YatoCtx['act']>(async (run, done, undo) => {
    try {
      const r = await run()
      reload()
      toast(typeof done === 'function' ? done(r) : done, {
        tone: 'success',
        undo: undo && (() => { undo(r).then(reload).catch((e: unknown) => { reload(); fail(e, 'Não foi possível desfazer.') }) }),
      })
      return r
    } catch (e) { fail(e, 'Não foi possível salvar.'); return null }
  }, [reload])

  const change = useCallback<YatoCtx['change']>(async (tripId, run, done) => {
    try {
      const r = await run()
      reload()
      // Sem `previous` nada mudou de verdade (ex.: a lista já tinha tudo), então não há o que desfazer.
      toast(typeof done === 'function' ? done(r) : done, {
        tone: 'success',
        undo: r.previous && (() => { yatoApi.undo(tripId, r.previous).then(reload).catch((e: unknown) => { reload(); fail(e, 'Não foi possível desfazer.') }) }),
      })
      return r
    } catch (e) { fail(e, 'Não foi possível salvar.'); return null }
  }, [reload])

  const ctx = useMemo<YatoCtx>(
    () => ({ rev, reload, today, nav, goto, trips, tripsState, retryTrips, prefs, setPrefs, openTripForm, openPlace, openExpense, act, change, topQuery, clearTopQuery }),
    [rev, reload, today, nav, goto, trips, tripsState, retryTrips, prefs, setPrefs, openTripForm, openPlace, openExpense, act, change, topQuery, clearTopQuery],
  )

  // Ctrl+K também acha viagens.
  const provider = useMemo<CommandProvider>(() => ({
    id: 'yato.viagens',
    search: (q) => {
      const t = q.trim().toLowerCase()
      return t.length < 2 ? [] : trips.filter((x) => `${tripName(x)} ${tripPlace(x)}`.toLowerCase().includes(t)).slice(0, 8).map((x) => ({ id: `trip:${x.id}`, label: `${tripName(x)} · ${tripPlace(x)}`, group: 'Viagens', icon: 'trip' as const, run: () => goto('trip', x.id) }))
    },
  }), [trips, goto])
  useCommandProvider(provider)

  // Viagem aberta na tela, ou a que está acontecendo: nela, a ação principal é guardar um lugar.
  const travelling = ongoing(trips, today)[0]
  const target = (isTab(nav.view) && nav.param ? trips.find((t) => t.id === nav.param) : undefined) ?? travelling
  const current = target ?? defaultTrip(trips, today)
  const addPlace = () => { if (target) openPlace(target, { day: target === travelling && target.start_date <= today && today <= target.end_date ? today : null }) }

  // "Compartilhar → Lugar de uma viagem": abre o lugar já com o nome, sem dia marcado.
  useEffect(() => {
    if (!sub.startsWith('compartilhar') || tripsState.status !== 'ok') return
    const came = carried('place')
    dropCarried('place')
    if (current) openPlace(current, { day: null, title: came?.title, notes: [came?.url, came?.text === came?.title ? '' : came?.text].filter(Boolean).join('\n') })
    else toast('Crie uma viagem primeiro. Depois compartilhe o lugar de novo.')
    gotoSub(current ? subFromNav('trip', current.id) : '', true)
  }, [sub, tripsState.status, current, openPlace, gotoSub])

  const groups: NavGroup[] = [{ label: 'Viagens', items: [
    { id: 'home', label: 'Início', icon: 'home', key: 'h' },
    { id: 'trips', label: 'Viagens', icon: 'trip', key: 'v', count: trips.length || undefined },
    { id: 'mobility', label: 'Mobilidade', icon: 'car', key: 'm' },
    { id: 'stats', label: 'Estatísticas', icon: 'stats', key: 'e' },
  ] }]

  const screen = () => {
    if (isTab(nav.view)) return <TripPage key={nav.param} id={nav.param} />
    if (nav.view === 'trips') return <Trips />
    if (nav.view === 'mobility') return <Mobility key={nav.param} place={nav.param} />
    return nav.view === 'stats' ? <Stats /> : <Home />
  }

  return (
    <YatoContext.Provider value={ctx}>
      <AppShell
        agent={{ id: 'yato', name: AGENT.name, subtitle: 'Viagens · Roteiro', portrait: AGENT.portrait }}
        nav={groups}
        active={isTab(nav.view) ? 'trips' : nav.view}
        onNavigate={(id) => goto(id as YatoView)}
        mobileTabs={['home', 'trips', 'mobility']}
        primary={target ? { label: 'Adicionar lugar', icon: 'place', key: 'n', onClick: addPlace } : { label: 'Nova viagem', icon: 'trip', key: 'n', onClick: () => openTripForm() }}
        title={TITLES[nav.view][0]}
        subtitle={TITLES[nav.view][1]}
        search={{ placeholder: 'Buscar viagem…', onSubmit: (q) => { setTopQuery(q); goto('trips') } }}
        onGoAgent={(to) => navigate(to)}
        artValue={prefs.art}
        commands={[
          { id: 'yato.trip', label: 'Nova viagem', icon: 'trip', keywords: 'criar viajar', run: () => openTripForm() },
          ...(current ? [
            { id: 'yato.place', label: `Adicionar lugar em ${tripName(current)}`, icon: 'place' as const, keywords: 'roteiro atividade', run: () => openPlace(current) },
            { id: 'yato.expense', label: `Registrar gasto em ${tripName(current)}`, icon: 'money' as const, keywords: 'despesa nami paguei', run: () => openExpense(current) },
          ] : []),
        ]}
        preferences={<SettingRow title="Mostrar viagens como"><SegmentedControl label="Mostrar viagens como" value={prefs.layout} options={[{ value: 'grid', label: 'Cartões', icon: 'grid' }, { value: 'list', label: 'Lista', icon: 'list' }]} onChange={(layout) => setPrefs({ layout })} /></SettingRow>}
      >
        <ScreenBoundary resetKey={sub} onHome={() => goto('home')} hint="Suas viagens estão salvas. Tente de novo ou volte ao Início.">{screen()}</ScreenBoundary>
        {dialog?.kind === 'trip' && <TripForm trip={dialog.trip} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'place' && <PlaceForm trip={dialog.trip} preset={dialog.preset} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'expense' && <ExpenseForm trip={dialog.trip} draft={dialog.draft} onClose={() => setDialog(null)} />}
      </AppShell>
    </YatoContext.Provider>
  )
}
