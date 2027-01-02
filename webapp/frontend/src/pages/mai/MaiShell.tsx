// Mai · Séries: casca sobre o AppShell do Design System (spec 106). Guarda a rota, o catálogo, as janelas e as gravações
// comuns, que as telas leem pelo contexto.

import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { getAgent } from '../../design/core/agents'
import type { CaptureResult } from '../../design/core/capture'
import { todayISO } from '../../design/core/format'
import { useCommandProvider, type CommandProvider } from '../../design/headless/commands'
import { toast } from '../../design/headless/toast'
import { usePrefs } from '../../design/headless/usePrefs'
import { AppShell, Button, SegmentedControl, Select, SettingRow, useShellRoute, type NavGroup } from '../../design'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { AddSeriesForm } from './components/AddSeriesForm'
import { LogForm } from './components/LogForm'
import { ScreenBoundary } from './components/ScreenBoundary'
import { MaiContext, type MaiCtx, type MaiPrefs } from './context'
import { clearLegacyFavorites, legacyFavorites, legacyPrefs } from './lib/legacy'
import { bodyFrom, draftFromCapture, epLabel, newDraft, searchSeries, validate, type LogDraft } from './lib/log'
import { navFromSub, subFromNav } from './lib/routes'
import { useLoad } from './lib/useLoad'
import { maiApi } from './maiApi'
import { Catalog } from './screens/Catalog'
import { Diary } from './screens/Diary'
import { Home } from './screens/Home'
import { SeriesPage } from './screens/SeriesPage'
import { Stats } from './screens/Stats'
import { Upcoming } from './screens/Upcoming'
import type { Change, MaiView, Series } from './types'
import './mai.css'

const AGENT = getAgent('mai')
const DEFAULTS: MaiPrefs = { art: AGENT.art ?? 'default', layout: 'grid', density: 'medium', sort: 'updated' }
// Sempre a mesma lista vazia, para as telas não recalcularem enquanto o catálogo carrega.
const NONE: Series[] = []

const TITLES: Record<MaiView, [title: string, subtitle: string]> = {
  home: ['Início', 'Suas séries'], catalog: ['Catálogo', 'Todas as séries'], watchlist: ['Quero assistir', 'A fila'], diary: ['Diário', 'Cada sessão'],
  upcoming: ['Próximos', 'Episódios com data marcada'], stats: ['Estatísticas', 'Seu ano em séries'], detail: ['Série', 'Detalhe'],
}

type Dialog = { kind: 'log'; draft: LogDraft } | { kind: 'add'; title: string; thenLog: boolean } | null

const fail = (e: unknown, fallback: string) => toast(e instanceof Error && e.message ? e.message : fallback, { tone: 'error' })

/** Raiz da Mai. */
export function MaiShell() {
  useDocumentTitle(AGENT_TABS.mai.title, AGENT_TABS.mai.icon)
  const navigate = useNavigate()
  const today = todayISO()
  const [prefs, setPrefs] = usePrefs<MaiPrefs>('mai', useMemo(() => legacyPrefs(DEFAULTS), []))
  const { sub, goto: gotoSub } = useShellRoute('/mai')
  const nav = useMemo(() => navFromSub(sub), [sub])
  const [rev, setRev] = useState(0)
  const [dialog, setDialog] = useState<Dialog>(null)
  const [topQuery, setTopQuery] = useState('')
  const reload = useCallback(() => setRev((n) => n + 1), [])
  const clearTopQuery = useCallback(() => setTopQuery(''), [])

  const { state: seriesState, retry: retrySeries } = useLoad(() => maiApi.list(), [rev])
  const series = seriesState.status === 'ok' ? seriesState.data : NONE

  const goto = useCallback((view: MaiView, param?: string) => { gotoSub(subFromNav(view, param)); window.scrollTo?.({ top: 0 }) }, [gotoSub])
  const open = useCallback((id: string) => goto('detail', id), [goto])
  const openAdd = useCallback((title = '', thenLog = false) => setDialog({ kind: 'add', title, thenLog }), [])

  // "Compartilhar → Makima" (/mai/compartilhar/<busca>): abre a busca e tira o endereço do histórico.
  useEffect(() => {
    // `/adicionar` (botão do cartão em Apps) abre o mesmo formulário, em branco.
    const m = sub.match(/^(?:compartilhar\/([\w-]+)|adicionar)$/)
    if (!m) return
    gotoSub('', true)
    openAdd((m[1] ?? '').replace(/-/g, ' '))
  }, [sub, gotoSub, openAdd])

  // Favoritas da Mai antiga, que só existiam neste navegador: sobem uma vez, e nunca por cima de uma escolha já salva.
  useEffect(() => {
    if (seriesState.status !== 'ok') return
    const ids = legacyFavorites().filter((id) => seriesState.data.some((s) => s.id === id))
    if (!ids.length) { clearLegacyFavorites(); return }
    maiApi.favorites()
      .then(async (cur) => { if (!cur.length) await maiApi.setFavorites(ids); clearLegacyFavorites(); if (!cur.length) reload() })
      .catch(() => { /* sem rede: tenta na próxima visita */ })
  }, [seriesState, reload])

  // Aviso com Desfazer, igual para toda gravação: o servidor já devolveu como voltar.
  const offerUndo = useCallback((seriesId: string, c: Change, done: string) => {
    reload()
    toast(done, {
      tone: 'success',
      undo: c.previous ? () => { maiApi.undo(seriesId, c).then(reload).catch((e: unknown) => { reload(); fail(e, 'Não foi possível desfazer.') }) } : undefined,
    })
  }, [reload])

  const change = useCallback<MaiCtx['change']>(async (seriesId, run, done) => {
    try { offerUndo(seriesId, await run(), done); return true } catch (e) { fail(e, 'Não foi possível salvar.'); return false }
  }, [offerUndo])

  const saveLog = useCallback(async (d: LogDraft) => {
    if (!d.seriesId) throw new Error('Escolha a série.')
    const c = d.logId ? await maiApi.updateLog(d.logId, bodyFrom(d)) : await maiApi.logWatch(d.seriesId, bodyFrom(d))
    const what = `${epLabel(d.season, d.epStart, d.epEnd)} de ${series.find((s) => s.id === d.seriesId)?.title ?? 'série'}`
    offerUndo(d.seriesId, c, d.logId ? `${what}: sessão corrigida` : `${what} no diário`)
  }, [series, offerUndo])

  const advance = useCallback(async (s: Series) => { try { await saveLog(newDraft(today, s)) } catch (e) { fail(e, 'Não foi possível salvar.') } }, [saveLog, today])

  // Aceita um rascunho pronto, o id da série ou nada (sugere a única em andamento).
  const openLog = useCallback<MaiCtx['openLog']>((from) => {
    if (typeof from === 'object') { setDialog({ kind: 'log', draft: from }); return }
    const watching = series.filter((s) => s.status === 'assistindo')
    const s = from ? series.find((x) => x.id === from) : watching.length === 1 ? watching[0] : null
    setDialog({ kind: 'log', draft: { ...newDraft(today, s), seriesId: from ?? s?.id ?? null } })
  }, [series, today])

  const quickLog = useCallback((r: CaptureResult, forceForm = false): boolean => {
    const draft = draftFromCapture(r, today, series)
    // Título que não lembra nenhuma série do catálogo: oferece adicionar.
    if (!draft.seriesId && draft.title && !searchSeries(draft.title, series).length) { openAdd(draft.title, true); return true }
    if (forceForm || draft.epStart === null || validate(draft, today)) { setDialog({ kind: 'log', draft }); return true }
    void saveLog(draft).catch((e: unknown) => fail(e, 'Não foi possível salvar.'))
    return true
  }, [today, series, saveLog, openAdd])

  const ctx = useMemo<MaiCtx>(
    () => ({ rev, reload, today, nav, goto, open, series, seriesState, retrySeries, prefs, setPrefs, openLog, openAdd, quickLog, saveLog, advance, change, topQuery, clearTopQuery }),
    [rev, reload, today, nav, goto, open, series, seriesState, retrySeries, prefs, setPrefs, openLog, openAdd, quickLog, saveLog, advance, change, topQuery, clearTopQuery],
  )

  // Ctrl+K também acha séries do catálogo.
  const provider = useMemo<CommandProvider>(() => ({
    id: 'mai.series',
    search: (q) => (q.trim().length < 2 ? [] : searchSeries(q, series).slice(0, 8).map((s) => ({ id: `series:${s.id}`, label: s.title, group: 'Séries', icon: 'series', run: () => open(s.id) }))),
  }), [series, open])
  useCommandProvider(provider)

  const groups: NavGroup[] = [
    { label: 'Acervo', items: [
      { id: 'home', label: 'Início', icon: 'home', key: 'h' },
      { id: 'catalog', label: 'Catálogo', icon: 'series', key: 'c', count: series.length || undefined },
      { id: 'diary', label: 'Diário', icon: 'days', key: 'd' },
      { id: 'watchlist', label: 'Quero assistir', icon: 'watchlist', key: 'q', count: series.filter((s) => s.status === 'quero_assistir').length || undefined },
    ] },
    { label: 'Descobrir', items: [
      { id: 'upcoming', label: 'Próximos', icon: 'airing', key: 'l' },
      { id: 'stats', label: 'Estatísticas', icon: 'stats', key: 'e' },
    ] },
  ]

  const screen = {
    home: () => <Home />, catalog: () => <Catalog key="all" />, watchlist: () => <Catalog key="queue" queue />, diary: () => <Diary />,
    upcoming: () => <Upcoming />, stats: () => <Stats />, detail: () => <SeriesPage key={nav.param} id={nav.param ?? ''} />,
  }[nav.view]

  return (
    <MaiContext.Provider value={ctx}>
      <AppShell
        agent={{ id: 'mai', name: AGENT.name, subtitle: 'Séries · Catálogo', portrait: AGENT.portrait }}
        nav={groups}
        active={nav.view === 'detail' ? 'catalog' : nav.view}
        onNavigate={(id) => goto(id as MaiView)}
        mobileTabs={['home', 'catalog', 'diary']}
        primary={{ label: 'Registrar sessão', icon: 'episode', key: 'n', onClick: () => openLog(nav.view === 'detail' ? nav.param ?? undefined : undefined) }}
        title={TITLES[nav.view][0]}
        subtitle={TITLES[nav.view][1]}
        search={{ placeholder: 'Buscar série…', onSubmit: (q) => { setTopQuery(q); goto('catalog') } }}
        onGoAgent={(to) => navigate(to)}
        artValue={prefs.art}
        commands={[
          { id: 'mai.log', label: 'Registrar sessão', icon: 'episode', keywords: 'assisti episódio ep temporada', run: () => openLog() },
          { id: 'mai.add', label: 'Adicionar série', icon: 'add', keywords: 'nova tmdb cadastrar', run: () => openAdd() },
        ]}
        preferences={
          <>
            <SettingRow title="Mostrar séries como"><SegmentedControl label="Mostrar séries como" value={prefs.layout} options={[{ value: 'grid', label: 'Pôsteres', icon: 'grid' }, { value: 'list', label: 'Lista', icon: 'list' }]} onChange={(layout) => setPrefs({ layout })} /></SettingRow>
            <SettingRow title="Tamanho dos pôsteres"><SegmentedControl label="Tamanho dos pôsteres" value={prefs.density} options={[{ value: 'large', label: 'Grande' }, { value: 'medium', label: 'Médio' }, { value: 'compact', label: 'Compacto' }]} onChange={(density) => setPrefs({ density })} /></SettingRow>
            <SettingRow title="Ordem inicial do Catálogo">
              <Select aria-label="Ordem inicial do Catálogo" value={prefs.sort} onChange={(e) => setPrefs({ sort: e.target.value as MaiPrefs['sort'] })}>
                <option value="updated">Atualizada</option><option value="title">Título</option><option value="rating">Nota</option><option value="progress">Progresso</option><option value="year">Estreia</option>
              </Select>
            </SettingRow>
            <SettingRow title="Nova série"><Button icon="add" onClick={() => openAdd()}>Adicionar série</Button></SettingRow>
          </>
        }
      >
        <ScreenBoundary resetKey={sub} onHome={() => goto('home')}>{screen()}</ScreenBoundary>
        {dialog?.kind === 'log' && <LogForm key={`${dialog.draft.logId}-${dialog.draft.seriesId}`} initial={dialog.draft} onClose={() => setDialog(null)} />}
        {dialog?.kind === 'add' && (
          <AddSeriesForm
            initialTitle={dialog.title}
            thenLog={dialog.thenLog}
            onClose={() => setDialog(null)}
            // A série nova ainda não está na lista carregada, então o rascunho leva só o id dela.
            onAdded={(id) => { if (dialog.thenLog) setDialog({ kind: 'log', draft: { ...newDraft(today), seriesId: id } }); else { setDialog(null); open(id) } }}
          />
        )}
      </AppShell>
    </MaiContext.Provider>
  )
}
