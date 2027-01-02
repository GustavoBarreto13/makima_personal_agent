// Akane · Filmes — shell sobre o AppShell do Design System.
// Guarda a rota por URL limpa (/akane/diario), os locais de assistir e as ações comuns (logar, navegar),
// que as telas leem pelo contexto.

import { useCallback, useEffect, useMemo, useState, type ReactElement } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { getAgent } from '../../design/core/agents'
import type { CaptureResult } from '../../design/core/capture'
import { todayISO } from '../../design/core/format'
import { toast } from '../../design/headless/toast'
import { usePrefs } from '../../design/headless/usePrefs'
import { AppShell, useShellRoute, Button, NumberInput, SegmentedControl, SettingRow, type NavGroup } from '../../design'
import { akaneApi } from './akaneApi'
import { AddFilmForm } from './components/AddFilmForm'
import { LogForm } from './components/LogForm'
import { ScreenBoundary } from './components/ScreenBoundary'
import { AkaneContext, type AkaneCtx, type AkanePrefs, type OpenLog } from './context'
import { canSaveQuickly, draftFromCapture, emptyDraft, pickConfident, type CaptureIssues, type LogDraft } from './lib/log'
import { hashFor, routeFromHash, type Route, type ViewId } from './lib/routes'
import { submitLog } from './lib/submit'
import { Diary } from './screens/Diary'
import { Films, Watchlist } from './screens/Films'
import { Home } from './screens/Home'
import { Lists, ListDetail } from './screens/Lists'
import { MovieDetail } from './screens/MovieDetail'
import { Stats } from './screens/Stats'
import { Tags } from './screens/Tags'
import type { TmdbResult, WatchLocation } from './types'
import './akane.css'

// Dados fixos do agente (nome, retrato, arte padrão) do cadastro único do Design System.
const AGENT = getAgent('akane')

// Menu lateral: grupos e itens; `key` é a letra do atalho "g + letra".
const NAV: NavGroup[] = [
  {
    label: 'Cinemateca',
    items: [
      { id: 'home', label: 'Início', icon: 'home', key: 'h' },
      { id: 'diary', label: 'Diário', icon: 'days', key: 'd' },
      { id: 'films', label: 'Filmes', icon: 'movie', key: 'f' },
      { id: 'watchlist', label: 'Quero ver', icon: 'watchlist', key: 'q' },
    ],
  },
  {
    label: 'Coleção',
    items: [
      { id: 'lists', label: 'Listas', icon: 'list' },
      { id: 'tags', label: 'Etiquetas', icon: 'tag' },
      { id: 'stats', label: 'Estatísticas', icon: 'stats', key: 'e' },
    ],
  },
]

// Título e subtítulo do topo para cada tela.
const TITLES: Record<ViewId, string> = {
  home: 'Início', diary: 'Diário', films: 'Filmes', watchlist: 'Quero ver', lists: 'Listas', tags: 'Etiquetas', stats: 'Estatísticas',
}
const SUBTITLES: Record<ViewId, string> = {
  home: 'Sua cinemateca', diary: 'Cada sessão', films: 'O catálogo todo', watchlist: 'Para ver depois', lists: 'Coleções', tags: 'Etiquetas', stats: 'Retrospectiva',
}

const ART_OPTIONS = [{ value: 'default', label: 'Padrão' }, { value: 'noir', label: 'Cinema noir' }]

// Estado do formulário de logar filme: rascunho inicial, resultados do TMDB já buscados e pendências a mostrar.
interface LogState { initial: LogDraft; results: TmdbResult[]; issues?: CaptureIssues }

// Raiz da Akane: guarda a rota pela URL limpa, os locais de assistir e as ações de logar, e entrega tudo às telas pelo contexto.
export function AkaneShell() {
  const navigate = useNavigate()
  // "Hoje" pelo fuso local do navegador (toISOString erraria o dia após as 21h em UTC-3).
  const today = useMemo(() => todayISO(), [])
  const [prefs, setPrefs] = usePrefs<AkanePrefs>('akane', { art: AGENT.art ?? 'noir', layout: 'grid', yearlyGoal: 60 })
  const { sub, goto: gotoSub } = useShellRoute('/akane') // rota limpa: /akane/<tela>
  const route = useMemo<Route>(() => routeFromHash(sub), [sub]) // tela atual, derivada da URL
  // `rev` sobe a cada gravação; as buscas das telas dependem dele, então incrementar recarrega os dados.
  const [rev, setRev] = useState(0)
  const [locations, setLocations] = useState<WatchLocation[]>([])
  const [log, setLog] = useState<LogState | null>(null)
  const [adding, setAdding] = useState(false) // janela "Adicionar ao Quero ver" aberta?
  const [syncing, setSyncing] = useState(false)

  const reload = useCallback(() => setRev((n) => n + 1), [])

  // Locais de assistir: recarregam a cada gravação (um novo local pode ter nascido). Falhar não trava nada:
  // a linha rápida só deixa de reconhecer "@local" e abre o formulário.
  useEffect(() => {
    let live = true
    akaneApi.watchLocations().then((r) => { if (live) setLocations(r.locations) }).catch(() => { /* sem locais: segue */ })
    return () => { live = false }
  }, [rev])

  // Navega trocando a URL sem empilhar histórico (replace); aceita só o id da tela ou uma rota completa.
  const goto = useCallback((to: Route | ViewId) => {
    const next: Route = typeof to === 'string' ? { view: to } : to
    gotoSub(hashFor(next), true)
  }, [gotoSub])

  // Grava a sessão e mostra aviso com Desfazer; o erro sobe para quem chamou tratar.
  const save = useCallback(async (draft: LogDraft) => {
    const result = await submitLog(draft, akaneApi)
    reload()
    toast(result.message, {
      tone: 'success',
      undo: () => { result.undo().then(reload).catch(() => toast('Não foi possível desfazer. Confira no Diário.', { tone: 'error' })) },
    })
  }, [reload])

  // Abre o formulário; com um filme dado, já vem preenchido com ele.
  const openLog = useCallback((open: OpenLog = {}) => {
    const base = open.draft ?? emptyDraft(today)
    setLog({ initial: open.film ? { ...base, film: open.film, title: open.film.title } : base, results: [] })
  }, [today])

  // Abre a busca que guarda um filme no Quero ver (botão da tela e comando do Ctrl+K usam a mesma).
  const openAdd = useCallback(() => setAdding(true), [])

  // "Compartilhar → Makima" (makima://akane/compartilhar/<busca> → /akane/compartilhar/<busca>): abre o registro de filme já buscando o
  // item compartilhado e volta ao início com replace, para não reabrir ao voltar ou recarregar.
  useEffect(() => {
    // `/adicionar` (botão do cartão em Apps) abre a busca que guarda um filme no Quero ver.
    if (sub === 'adicionar') { gotoSub('', true); openAdd(); return }
    const m = sub.match(/^compartilhar\/([\w-]+)$/)
    if (!m) return
    gotoSub('', true)
    const busca = m[1].replace(/-/g, ' ')
    void (async () => {
      let results: TmdbResult[] = []
      try { results = (await akaneApi.tmdbSearch(busca)).results } catch { /* sem TMDB: o formulário deixa buscar de novo */ }
      setLog({ initial: { ...emptyDraft(today), title: busca }, results })
    })()
  }, [sub, gotoSub, today, openAdd])

  // Linha rápida: monta o rascunho, procura o filme no TMDB e só salva direto se tiver certeza do filme e nada faltar;
  // do contrário abre o formulário para a pessoa conferir (evita gravar o filme errado). Devolve false se não há título.
  const quickLog = useCallback((r: CaptureResult, forceForm = false): boolean => {
    const { draft, issues } = draftFromCapture(r, { today, locations })
    if (!draft.title) { toast('Escreva o título do filme.'); return false }
    void (async () => {
      let results: TmdbResult[] = []
      try { results = (await akaneApi.tmdbSearch(draft.title)).results } catch { /* sem TMDB: o formulário deixa buscar de novo */ }
      const sure = pickConfident(draft.title, results)
      const d = sure ? { ...draft, film: sure } : draft
      if (forceForm || !sure || !canSaveQuickly(d, issues, today)) {
        if (issues.place) toast(`Não achei o local “@${issues.place}”. Escolha ou cadastre no formulário.`)
        setLog({ initial: d, results, issues })
        return
      }
      await save(d)
    })().catch((e: unknown) => toast(e instanceof Error ? e.message : 'Não foi possível salvar.', { tone: 'error' }))
    return true
  }, [today, locations, save])

  // Puxa as sessões novas do Letterboxd (o servidor também faz isso sozinho todo dia).
  const sync = useCallback(async () => {
    setSyncing(true)
    try {
      const r = await akaneApi.syncLetterboxd()
      reload()
      toast(`Letterboxd: ${r.created} novos, ${r.updated} atualizados`, { tone: 'success' })
    } catch { toast('Não foi possível sincronizar com o Letterboxd.', { tone: 'error' }) }
    setSyncing(false)
  }, [reload])

  const ctx = useMemo<AkaneCtx>(
    () => ({ rev, reload, today, route, goto, locations, prefs, setPrefs, openLog, openAdd, save, quickLog }),
    [rev, reload, today, route, goto, locations, prefs, setPrefs, openLog, openAdd, save, quickLog],
  )

  // Tela de cada item do menu; funções (não elementos) para só criar a que for usada.
  const SCREENS: Record<ViewId, () => ReactElement> = {
    home: () => <Home />, diary: () => <Diary />, films: () => <Films />, watchlist: () => <Watchlist />,
    lists: () => <Lists />, tags: () => <Tags />, stats: () => <Stats />,
  }
  // Filme aberto (/akane/filme/<id>) e lista aberta (/akane/lista/<id>) ficam na URL; senão vale a tela do menu.
  const body = route.movieId ? <MovieDetail id={route.movieId} /> : route.listId ? <ListDetail id={route.listId} /> : SCREENS[route.view]()

  return (
    <AkaneContext.Provider value={ctx}>
      <AppShell
        agent={{ id: 'akane', name: AGENT.name, subtitle: 'Filmes · Cinemateca', portrait: AGENT.portrait }}
        nav={NAV}
        active={route.movieId ? 'films' : route.listId ? 'lists' : route.view}
        onNavigate={(id) => goto(id as ViewId)}
        mobileTabs={['home', 'diary', 'films']}
        primary={{ label: 'Logar filme', icon: 'add', key: 'n', onClick: () => openLog() }}
        title={route.movieId ? 'Filme' : route.listId ? 'Lista' : TITLES[route.view]}
        subtitle={route.movieId || route.listId ? 'Detalhe' : SUBTITLES[route.view]}
        onGoAgent={(to) => navigate(to)}
        art={{ value: prefs.art, options: ART_OPTIONS, onChange: (art) => setPrefs({ art }) }}
        artValue={prefs.art}
        commands={[
          { id: 'akane.log', label: 'Logar um filme', icon: 'movie', keywords: 'assisti sessão registrar', run: () => openLog() },
          { id: 'akane.add', label: 'Adicionar ao Quero ver', icon: 'watchlist', keywords: 'guardar filme watchlist assistir depois', run: openAdd },
          { id: 'akane.sync', label: 'Sincronizar com o Letterboxd', icon: 'refresh', keywords: 'letterboxd rss importar', run: () => { void sync() } },
        ]}
        preferences={
          <>
            <SettingRow title="Mostrar filmes como" help="Vale para Filmes e Quero ver.">
              <SegmentedControl
                label="Layout de Filmes e Quero ver"
                value={prefs.layout}
                options={[{ value: 'grid', label: 'Pôsteres', icon: 'grid' }, { value: 'list', label: 'Lista', icon: 'list' }]}
                onChange={(layout) => setPrefs({ layout })}
              />
            </SettingRow>
            <SettingRow title="Meta de filmes por ano" help="Aparece no cartão &quot;Filmes&quot; do Início.">
              <NumberInput aria-label="Meta de filmes por ano" min={1} max={1000} value={prefs.yearlyGoal > 0 ? prefs.yearlyGoal : 60} onChange={(e) => { const n = Math.round(Number(e.target.value)); if (n >= 1 && n <= 1000) setPrefs({ yearlyGoal: n }) }} />
            </SettingRow>
            <SettingRow title="Letterboxd" help="Busca as sessões novas do seu perfil (acontece sozinho todo dia).">
              <Button icon="refresh" disabled={syncing} onClick={() => void sync()}>{syncing ? 'Sincronizando…' : 'Sincronizar agora'}</Button>
            </SettingRow>
          </>
        }
      >
        <ScreenBoundary resetKey={hashFor(route)} onHome={() => goto('home')}>{body}</ScreenBoundary>
        {log && <LogForm key={log.initial.film?.tmdb_id ?? log.initial.title} initial={log.initial} initialResults={log.results} issues={log.issues} onClose={() => setLog(null)} />}
        {adding && <AddFilmForm onClose={() => setAdding(false)} />}
      </AppShell>
    </AkaneContext.Provider>
  )
}
