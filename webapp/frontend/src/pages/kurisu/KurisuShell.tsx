import { useTabActions, type OpenOptions } from './lib/useTabActions'
import { visit } from './lib/tabLayout'
// Kurisu · Caderno — shell sobre o AppShell do Design System (spec 080).
// Guarda a rota por hash (/kurisu#notas/pasta/…, /kurisu#nota/<id>), a árvore de pastas e tags, o índice de notas
// (para [[links]]), a gravação automática (um NoteSaver para o app todo, para gravar mesmo ao trocar de tela)
// e as ações comuns (nova nota, abrir nota, seletor rápido Ctrl+O).

import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import '../../design'
import { AppShell, useShellRoute, Button, LoadingState, Page, SegmentedControl, SettingRow, Slider, type NavGroup } from '../../design'
import { getAgent } from '../../design/core/agents'
import { todayISO } from '../../design/core/format'
import { toast } from '../../design/headless/toast'
import { useHotkeys } from '../../design/headless/useHotkeys'
import { usePrefs } from '../../design/headless/usePrefs'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { onOfflineSynced } from '../../lib/offlineWrites'
import { onCaptured } from '../../quick/actions'
import { NameDialog, QuickSwitcher, TemplatePicker } from './components/Dialogs'
import { codeNoteBody, drawingBody } from './lib/newNotes'
import { FolderPickerDialog, newNoteTargets } from './components/FolderActions'
import { SyncChip } from './components/SyncChip'
import { SyncDialog } from './components/SyncDialog'
import { SideNav } from './components/SideNav'
import { Explorer } from './components/explorer/Explorer'
import { UndoDialog } from './components/UndoDialog'
import { AppearanceControls } from './components/Appearance'
import { DEFAULT_PREFS, KurisuContext, migratePrefs, type KurisuCtx, type KurisuPrefs, type OpenNoteHandle, type SideMode } from './context'
import { kurisuApi } from './kurisuApi'
import { sha256Hex } from './lib/hash'
import { fileLabel, indexExplorer } from './lib/explorer'
import { toastUndo } from './lib/undo'
import { remapPath } from './lib/treeDnd'
import { useExplorerTree } from './lib/useExplorerTree'
import { hashFor, routeFromHash, type Route, type ViewId } from './lib/routes'
import { validateFrontmatterSource } from './lib/frontmatter'
import { NoteSaver, type Outcome } from './lib/saver'
import { SyncProvider, useSync } from './lib/SyncProvider'
import { useLoad } from './lib/useLoad'
import { NoteSessions } from './lib/noteSessions'
import { useDrawings } from './lib/useDrawings'
import { zenKeys } from './lib/zenKeys'
import { useTabs } from './lib/useTabs'
import { isDrawingNote } from './lib/excalidrawMd'
import { webStorage } from '../../design/headless/web'
import { readLastUser } from '../../pwa/session'
import type { DocumentTab } from './components/TabStrip'
import { Home } from './screens/Home'
import { Notes } from './screens/Notes'
import { Stats } from './screens/Stats'
import { Trash } from './screens/Trash'
import type { Note, NoteFilter, NoteSummary, SpaceChoice } from './types'
import './kurisu.css'

// O grafo (desenho + disposição das forças) só carrega quando alguém abre a tela.
const DecksScreen = lazy(() => import('./cards/DecksScreen'))
const ReviewScreen = lazy(() => import('./cards/ReviewScreen'))
const NoteEditorScreen = lazy(() => import('./cards/NoteEditorScreen'))
const ModelsScreen = lazy(() => import('./cards/ModelsScreen'))
const BrowserScreen = lazy(() => import('./cards/BrowserScreen'))
const CardsStatsScreen = lazy(() => import('./cards/CardsStatsScreen'))
const MaintenanceScreen = lazy(() => import('./cards/MaintenanceScreen'))
const ModelEditor = lazy(() => import('./cards/ModelEditor'))
const ProposalsScreen = lazy(() => import('./cards/ProposalsScreen'))
const Graph = lazy(() => import('./screens/Graph'))

// Cadastro da Kurisu no Design System (nome, retrato, arte padrão).
const AGENT = getAgent('kurisu')

// Título e subtítulo de cada tela, mostrados na barra do topo.
const TITLES: Record<ViewId, string> = { home: 'Início', notes: 'Notas', trash: 'Lixeira', stats: 'Estatísticas', graph: 'Grafo', cards: 'Flashcards' }
const SUBTITLES: Record<ViewId, string> = {
  home: 'O caderno de relance', notes: 'Pastas, tags e texto', trash: 'Notas apagadas', stats: 'O ano em notas', graph: 'Constelação de notas e tags', cards: 'Baralhos e revisão',
}
// Artes disponíveis para a página (por enquanto só a padrão).
const ART_OPTIONS = [{ value: 'default', label: 'Padrão' }]
// Opções do seletor de espaço (Tudo · Pessoal · Trabalho) que filtra pastas e notas.
const SPACE_OPTIONS: { value: SpaceChoice; label: string; icon: 'apps' | 'work' | 'personal' }[] = [
  { value: 'all', label: 'Tudo', icon: 'apps' }, { value: 'personal', label: 'Pessoal', icon: 'personal' }, { value: 'work', label: 'Trabalho', icon: 'work' },
]
// Referências fixas: evitam criar array/objeto novo a cada render (o que dispararia efeitos à toa).
const NO_INDEX: NoteSummary[] = []
const ALL: NoteFilter = { kind: 'all' }
/** A lista só recarrega a cada tanto durante a digitação: título, prévia e tags mudam, mas sem uma consulta por gravação. */
const LIST_REFRESH_MS = 4000

// Ouvinte dos resultados de gravação (salvou, conflito…): a nota aberta se inscreve para atualizar a própria tela.
type Listener = (id: string, outcome: Outcome) => void

/** O estado da sincronização fica acima de tudo: o indicador do topo, o diálogo e a lista leem do mesmo lugar. */
export function KurisuShell() {
  return <SyncProvider><KurisuApp /></SyncProvider>
}

/** O shell de verdade: rota, dados, gravação automática, ações e a moldura (AppShell) com as telas. */
function KurisuApp() {
  useDocumentTitle(AGENT_TABS.kurisu.title, AGENT_TABS.kurisu.icon)
  const navigate = useNavigate()
  // “Hoje” no fuso local (nunca toISOString, que erra o dia depois das 21h em UTC-3).
  const today = useMemo(() => todayISO(), [])
  const [prefs, setPrefs] = usePrefs<KurisuPrefs>('kurisu', useMemo(() => ({ ...DEFAULT_PREFS, art: AGENT.art ?? DEFAULT_PREFS.art }), []))
  // Preferências gravadas numa versão antiga recebem os padrões novos uma única vez (ex.: a letra de livro).
  useEffect(() => { const patch = migratePrefs(prefs); if (patch) setPrefs(patch) }, [prefs, setPrefs])
  // rev: recarrega tudo (árvore, índice, telas) · listRev: recarrega só a lista (depois de gravar, no máximo a cada 4 s).
  const [rev, setRev] = useState(0)
  const [listRev, setListRev] = useState(0) // sobe depois de gravar, para atualizar só a lista
  // Estados dos diálogos abertos pelo shell: seletor rápido, modelos, nova pasta, sincronização.
  const [quick, setQuick] = useState(false)
  const [templatePicker, setTemplatePicker] = useState(false) // seletor de modelos aberto?
  const [folderDialog, setFolderDialog] = useState<{ initial: string } | null>(null) // diálogo de nova pasta (com o caminho inicial)
  const [syncOpen, setSyncOpen] = useState(false) // painel de sincronização aberto?
  // Com Trabalho ativo, nota nova na raiz cairia em Pessoal (a raiz é sempre Pessoal): pergunta a pasta antes.
  const [folderAsk, setFolderAsk] = useState<{ title?: string; template?: string; body?: string } | null>(null)

  const [undoOpen, setUndoOpen] = useState(false) // lista de ações recentes aberta?
  const [menuOpen, setMenuOpen] = useState(false) // navegação do cabeçalho Kurisu aberta?
  const [mode, setMode] = useState<SideMode>('files') // modo da lateral
  const [dest, setDest] = useState<string | null>(null) // pasta clicada por último (destino da nota nova)

  // O filtro da lista sobrevive a abrir uma nota (a URL da nota não carrega o filtro). `picked` só avisa o React de que
  // o filtro mudou com a nota aberta: nesse caso a URL continua a mesma.
  const [picked, setPicked] = useState(0)
  const lastFilter = useRef<NoteFilter>(ALL)
  // Devolve ao abrir uma nota o filtro que a lista tinha antes.
  const adopt = useCallback((r: Route): Route => {
    if (r.noteId && r.filter.kind === 'all') return { ...r, filter: lastFilter.current }
    if (!r.noteId) lastFilter.current = r.filter
    return r
  }, [])
  // Rota atual, lida da URL limpa (/kurisu/nota/<id>, /kurisu/notas/pasta/…); a tela reage a cada mudança.
  const { sub, goto: gotoSub } = useShellRoute('/kurisu')
  // eslint-disable-next-line react-hooks/exhaustive-deps -- `picked` relê o filtro guardado na ref
  const route = useMemo<Route>(() => adopt(routeFromHash(sub)), [adopt, sub, picked])

  // Recarrega tudo (árvore, índice e telas).
  const reload = useCallback(() => setRev((n) => n + 1), [])

  // Um ciclo de sincronização terminou: notas e pastas podem ter mudado (veio coisa do repositório).
  const sync = useSync()
  // Cada ciclo de sync concluído recarrega os dados.
  useEffect(() => { if (sync.cycles > 0) reload() }, [sync.cycles, reload])
  const syncEnabled = !!sync.st?.enabled
  // Abre o painel de sincronização.
  const openSync = useCallback(() => setSyncOpen(true), [])

  // Árvore completa do explorador. Não recarrega a cada gravação de texto (`listRev`): só em mudança de estrutura.
  // As tags dependem do texto: entrar no modo Tags depois de escrever busca a árvore de novo.
  const [tagRev, setTagRev] = useState(0)
  useEffect(() => { if (mode === 'tags') setTagRev(listRev) }, [mode, listRev])
  const { tree, failed: treeFailed, status: treeState, retry: retryTree } = useExplorerTree(prefs.space, rev + tagRev)
  const explorer = useMemo(() => indexExplorer(tree?.folders ?? [], tree?.files ?? []), [tree])
  // Servidor sem a lista de arquivos: um explorador vazio pareceria perda de notas, então vale a navegação de antes.
  const legacyNav = !!tree && !tree.files
  const { state: indexState } = useLoad(() => kurisuApi.list(ALL, 500).then((r) => r.items), [rev, listRev])
  const index = indexState.status === 'ok' ? indexState.data : NO_INDEX

  // Escritas que saíram da fila offline mudaram o servidor: recarrega.
  useEffect(() => onOfflineSynced(reload), [reload])
  useEffect(() => onCaptured(reload), [reload]) // algo registrado pelo painel rápido

  // Aba para onde a tela está indo (ver `goTab`). Qualquer outro pedido de navegação cancela a espera.
  const heading = useRef<{ id: string | undefined } | null>(null)
  // Navega: empurra a URL no histórico do navegador (voltar/avançar funcionam).
  const goto = useCallback((to: Route | ViewId) => {
    heading.current = null
    const next: Route = adopt(typeof to === 'string' ? { view: to, filter: to === 'notes' ? lastFilter.current : ALL } : to)
    gotoSub(hashFor(next))
    window.scrollTo?.({ top: 0 })
  }, [adopt, gotoSub])

  // Filtro da lateral. Com nota aberta, ela continua aberta (e editável): só a lista muda.
  const pickFilter = useCallback((filter: NoteFilter, to: SideMode) => {
    setMode(to)
    if (route.noteId && route.view === 'notes') { lastFilter.current = filter; setPicked((n) => n + 1) }
    else if (filter.kind === 'all' && route.view !== 'notes') { lastFilter.current = filter; gotoSub(hashFor({ view: 'notes', filter })) }
    else goto({ view: 'notes', filter })
  }, [route, goto, gotoSub])
  // Chegar por URL a uma pasta, tag ou filtro põe a lateral no modo que mostra aquilo.
  useEffect(() => {
    const r = routeFromHash(sub)
    if (r.view !== 'notes' || r.noteId) { if (r.noteId) setDest(null); return }
    const { filter } = r
    if (filter.kind === 'folder') { setDest(filter.path); setMode((m) => (m === 'search' ? m : 'files')) }
    else if (filter.kind === 'root') { setDest(''); setMode('search') }
    else if (filter.kind === 'pinned') setMode('search')
    else if (filter.kind !== 'all') setMode('tags')
  }, [sub])

  const openNotes = useMemo(() => new Map<string, OpenNoteHandle>(), [])
  // Toda mudança de organização passa por aqui: rascunho gravado antes, nota aberta e árvore atualizadas depois.
  const restructure = useCallback(async <T,>(op: () => Promise<T>, opts?: { refresh?: boolean }): Promise<T> => {
    await Promise.all([...openNotes.values()].map(n => n.flush()))
    const result = await op()
    // Se a nota aberta não puder ser relida (sem rede, ou foi para a lixeira), a mudança em si já deu certo.
    if (opts?.refresh !== false) await Promise.all([...openNotes.values()].map(n => n.refresh().catch(() => undefined)))
    reload()
    return result
  }, [reload])
  const remapExpanded = useCallback((from: string, to: string) => {
    setPrefs({ expanded: prefs.expanded.map((p) => remapPath(p, from, to)) })
    setDest((d) => (d === null ? d : remapPath(d, from, to)))
  }, [prefs.expanded, setPrefs])
  const openUndo = useCallback(() => setUndoOpen(true), [])

  const tabs = useTabs(prefs.space, route.noteId, tree?.files && !treeFailed ? explorer.byId : null)

  // Trocar de espaço: o filtro de pasta/tag que sobrou de outro espaço esvaziaria a lista, então volta a "todas".
  const changeSpace = useCallback((space: SpaceChoice) => {
    setPrefs({ space })
    setDest(null)
    // A nota aberta só acompanha a troca se também for do espaço novo; senão entra a última aba de lá.
    const id = route.noteId
    if (id && space !== 'all') {
      const root = explorer.byId.get(id)?.folder.split('/', 1)[0]
      const own = prefs.space !== 'all' ? prefs.space : root && tree?.folders.find((n) => n.path === root)?.space === 'work' ? 'work' : 'personal'
      if (own !== space) {
        tabs.leave(id)
        const last = tabs.lastOf(space)
        lastFilter.current = ALL
        goto(last ? { view: 'notes', filter: ALL, noteId: last } : { view: 'notes', filter: ALL })
        return
      }
    }
    const f = route.filter
    if (route.view === 'notes' && !route.noteId && (f.kind === 'folder' || f.kind === 'tag' || (f.kind === 'root' && space === 'work'))) goto({ view: 'notes', filter: ALL })
  }, [setPrefs, route, goto, explorer, prefs.space, tree, tabs])

  // Quem pede para continuar escrevendo marca a nota: a tela dela põe o cursor no fim ao abrir.
  const focusEnd = useRef<string | null>(null)
  // ── gravação automática ──────────────────────────────────────────────────────────────────────────────────────
  const listeners = useRef(new Set<Listener>())
  const sessions = useMemo(() => new NoteSessions(readLastUser(webStorage)?.email), [])
  // O que a faixa de abas avisa: gravação que falhou e cópia de conflito ainda não vista.
  const [failed, setFailed] = useState<Readonly<Record<string, true>>>({})
  const [conflicts, setConflicts] = useState<Readonly<Record<string, NoteSummary>>>({})
  const [kinds, setKinds] = useState<Readonly<Record<string, DocumentTab['kind']>>>({})
  const dismissConflict = useCallback((id: string) => setConflicts((cur) => { const next = { ...cur }; delete next[id]; return next }), [])
  const seeNote = useCallback((n: Note) => {
    sessions.notes.set(n.id, n)
    const kind = isDrawingNote(n.body_md) ? 'drawing' : n.frontmatter?.tipo === 'codigo' ? 'code' : 'text'
    setKinds((cur) => (cur[n.id] === kind ? cur : { ...cur, [n.id]: kind }))
  }, [sessions])
  // O gravador nasce antes do baralho de desenhos; esta ref liga um ao outro.
  const deckRef = useRef<{ replace: (id: string, md: string) => void }>({ replace: () => {} })
  const refreshTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  // Gravador automático das notas: avisa os ouvintes e atualiza a lista com espera (LIST_REFRESH_MS).
  const saver = useMemo(() => new NoteSaver({
    save: (id, text, base, properties) => kurisuApi.saveText(id, text, base, properties),
    hash: sha256Hex,
    latest: (id) => sessions.text(id),
    validate: validateFrontmatterSource,
    onOutcome: (id, outcome) => {
      const here = openNotes.has(id)
      if (outcome.kind === 'error') {
        setFailed((cur) => ({ ...cur, [id]: true }))
        if (!here) toast(`“${sessions.notes.get(id)?.title ?? 'Uma nota'}” não salvou. ${sessions.forNote(id).properties.sourceOpen(id) ? 'As propriedades dela pedem revisão. ' : ''}O texto está guardado na aba dela.`, { tone: 'error' })
      } else setFailed((cur) => { if (!cur[id]) return cur; const next = { ...cur }; delete next[id]; return next })
      if (outcome.kind === 'copied') setConflicts((cur) => ({ ...cur, [id]: outcome.copy }))
      if (outcome.kind === 'conflict') {
        setConflicts((cur) => ({ ...cur, [id]: outcome.copy }))
        // Aba escondida: a próxima visita abre a versão do servidor (o que foi digitado está na cópia).
        if (!here) { seeNote(outcome.note); sessions.forNote(id).editor.states.delete(id); deckRef.current.replace(id, outcome.note.body_md) }
      } else if (outcome.kind === 'saved' && !here) seeNote(outcome.note)
      listeners.current.forEach((fn) => fn(id, outcome))
      if ((outcome.kind === 'saved' || outcome.kind === 'conflict' || outcome.kind === 'copied') && refreshTimer.current === undefined) {
        refreshTimer.current = setTimeout(() => { refreshTimer.current = undefined; setListRev((n) => n + 1) }, LIST_REFRESH_MS)
      }
    },
  }), [sessions, seeNote])
  useEffect(() => onOfflineSynced(() => saver.synced()), [saver])
  const { deck, canvases } = useDrawings(sessions, saver, tabs.state.ids, () => setZen(false), tabs.edit)
  deckRef.current = deck
  // Ao desmontar, cancela o timer pendente.
  useEffect(() => () => clearTimeout(refreshTimer.current), [])
  // Registra um ouvinte do resultado das gravações e devolve a função que o remove.
  const onOutcome = useCallback((fn: Listener) => { listeners.current.add(fn); return () => { listeners.current.delete(fn) } }, [])

  // ── ações ────────────────────────────────────────────────────────────────────────────────────────────────────
  // Guarda o id da nota recém-criada para a tela dela focar o título.
  const justCreated = useRef<string | null>(null)
  // Cria uma nota (pergunta a pasta quando o espaço é Trabalho e não há pasta) e a abre.
  const newNote = useCallback(async (opts?: { folder?: string; title?: string; template?: string; body?: string }): Promise<string | null> => {
    const filter = lastFilter.current
    // Onde nasce: pasta pedida → pasta clicada → pasta da nota aberta → filtro de pasta → raiz.
    const here = route.noteId ? explorer.byId.get(route.noteId)?.folder : undefined
    const folder = opts?.folder ?? dest ?? here ?? (filter.kind === 'folder' ? filter.path : '')
    if (!folder && prefs.space === 'work') { setFolderAsk({ title: opts?.title, template: opts?.template, body: opts?.body }); return null }
    try {
      const r = await kurisuApi.create({ title: opts?.title, folder, template: opts?.template, body: opts?.body })
      justCreated.current = r.note.id
      tabs.commit(visit(tabs.now.current, r.note.id, 'created', false))
      reload()
      goto({ view: 'notes', filter, noteId: r.note.id })
      if (r.undo_id) toastUndo({ restructure }, 'Nota criada', [r.undo_id])
      return r.note.id
    } catch (e) {
      toast(e instanceof Error && e.message ? e.message : 'Não foi possível criar a nota. Confira a conexão.', { tone: 'error' })
      return null
    }
  }, [tabs.commit, tabs.now, goto, reload, prefs.space, dest, explorer, route.noteId, restructure])

  // ── abas ─────────────────────────────────────────────────────────────────────────────────────────────────────
  const { close, drop, reopen, move, allow, settle } = tabs
  // Para onde a tela está indo: muda já no pedido, antes de a rota redesenhar. Fechar várias abas em seguida depende
  // disso para não parar numa nota que acabou de perder a aba.
  const noteIdRef = useRef(route.noteId)
  // O roteador entrega as rotas em transição: com dois pedidos seguidos, o primeiro ainda pode aparecer depois do
  // segundo. Enquanto o destino pedido não chega, as paradas no caminho não contam.
  useEffect(() => {
    if (heading.current && heading.current.id !== route.noteId) return
    heading.current = null
    noteIdRef.current = route.noteId
    settle(route.noteId)
  }, [route.noteId, settle])
  const goTab = useCallback((id: string | null) => {
    const moving = noteIdRef.current !== (id ?? undefined)
    noteIdRef.current = id ?? undefined
    if (id) allow(id)
    const next: Route = id ? { view: 'notes', filter: lastFilter.current, noteId: id } : { view: 'notes', filter: ALL }
    // Se o foco já voltou antes de a rota intermediária chegar, substitui a navegação pendente.
    if (moving && heading.current && route.noteId === (id ?? undefined)) gotoSub(hashFor(next), true)
    else goto(next)
    if (moving) heading.current = { id: id ?? undefined }
  }, [goto, gotoSub, route.noteId, allow])
  const protectedId = useRef(conflicts)
  protectedId.current = conflicts
  const closeTab = useCallback(async (id: string) => {
    const held = () => tabs.now.current.layout?.locked.includes(id) || protectedId.current[id] || sessions.hasDraft(id)
    if (held()) { toast('Destrave a aba ou resolva as pendências antes de fechar.'); return }
    const drawing = sessions.drawings.get(id)
    // Imagem que ainda não subiu: a aba fica, com o aviso no próprio desenho.
    if (drawing && !(await drawing.settled())) {
      goTab(id)
      toast('Uma imagem do desenho ainda não foi salva, então a aba continua aberta.', { tone: 'error' })
      return
    }
    drawing?.flush()
    await openNotes.get(id)?.flush()
    await saver.idle(id)
    if (saver.status(id) === 'error') {
      goTab(id)
      toast('Ainda não deu para salvar esta nota, então a aba continua aberta.', { tone: 'error' })
      return
    }
    const text = sessions.text(id)
    if (held() || !tabs.now.current.ids.includes(id) || (text !== null && saver.isDirty(id, text))) return
    const next = close(id)
    dismissConflict(id)
    if (noteIdRef.current === id) goTab(next)
  }, [saver, sessions, close, goTab, dismissConflict, tabs.now, openNotes])
  const dropTab = useCallback((id: string) => { const next = drop(id); if (noteIdRef.current === id) goTab(next) }, [drop, goTab])
  const reopenTab = useMemo(() => (tabs.state.closed.length ? () => goTab(reopen()) : null), [tabs.state.closed.length, reopen, goTab])
  // Aba fechada há pouco ainda reabre com cursor e histórico; as mais antigas liberam a memória.
  useEffect(() => { sessions.keepOnly(new Set([...tabs.state.ids, ...tabs.state.closed.slice(0, 10).map((t) => t.id), ...(route.noteId ? [route.noteId] : [])])) }, [sessions, tabs.state, route.noteId])
  const tabActions = useTabActions(tabs, sessions, saver, goTab, conflicts, explorer.byId, closeTab, () => {
    setMode('files')
    setPrefs({ sideHidden: false })
  })
  const openNote = useCallback((id: string, opts?: OpenOptions) => {
    focusEnd.current = opts?.atEnd ? id : null
    tabActions.open(id, opts)
  }, [tabActions.open])
  const documentTabs = useMemo<DocumentTab[]>(() => tabs.state.ids.map((id) => {
    const file = explorer.byId.get(id) ?? sessions.notes.get(id)
    const kind = kinds[id] ?? explorer.byId.get(id)?.kind ?? (/\.excalidraw(\.md)?$/i.test(file?.path ?? '') ? 'drawing' : 'text')
    return { id, locked: tabs.state.layout?.locked.includes(id), edited: tabs.state.layout?.edited.includes(id),
      pending: tabActions.pending(id), title: file ? fileLabel(file) : 'Nota', kind, attention: failed[id] ? 'error' : conflicts[id] ? 'conflict' : undefined }
  }), [tabs.state, explorer, sessions, kinds, failed, conflicts, tabActions.pending, listRev])

  // Abre (criando se preciso) a nota do dia.
  const openDaily = useCallback(async () => {
    try {
      const r = await kurisuApi.daily()
      if (r.created) reload()
      openNote(r.note.id, { intent: r.created ? 'created' : 'replace' })
    } catch (e) {
      toast(e instanceof Error && e.message ? e.message : 'Não foi possível abrir a nota de hoje. Confira a conexão.', { tone: 'error' })
    }
  }, [openNote, reload])
  // Abre o seletor de modelos.
  const newFromTemplate = useCallback(() => setTemplatePicker(true), [])

  // Modo zen (Ctrl+\ na nota). Só vale com uma nota aberta: sem nota, não há folha para ficar sozinha na tela.
  const [zen, setZen] = useState(false)
  const immersive = zen && route.view === 'notes' && !!route.noteId
  // Saiu da nota (voltou à lista, foi ao Início…)? O zen desliga, para a lista não voltar escondida depois.
  useEffect(() => { if (!(route.view === 'notes' && route.noteId)) setZen(false) }, [route.view, route.noteId])

  // Abre o seletor rápido de notas (Ctrl+O).
  const openQuick = useCallback(() => setQuick(true), [])
  // Abre o diálogo de nova pasta.
  const newFolder = useCallback((initial = '') => setFolderDialog({ initial }), [])
  useHotkeys([{ keys: 'mod+o', global: true, handler: (e) => { e.preventDefault(); setQuick(true) } }])

  // Contexto compartilhado com todas as telas do Caderno; useMemo evita recriá-lo (e re-renderizar tudo) sem necessidade.
  const ctx = useMemo<KurisuCtx>(() => ({
    rev, listRev, reload, today, route, goto, openNote, tree, treeState, retryTree, explorer, legacyNav, treeFailed, mode, setMode, pickFilter, dest, setDest,
    restructure, tabActions, tabs: documentTabs, closeTab, dropTab, moveTab: move, reopenTab, sessions, seeNote, deck, conflicts, dismissConflict, openNotes, remapExpanded, openUndo, index, newNote, saver,
    justCreated, focusEnd, onOutcome, prefs, setPrefs, openQuick, openDaily, newFromTemplate, newFolder, syncEnabled, openSync,
    zen: immersive, setZen,
  }), [rev, listRev, reload, today, route, goto, openNote, tree, treeState, retryTree, explorer, legacyNav, treeFailed, mode, pickFilter, dest, restructure, tabActions, documentTabs, closeTab, dropTab, move, reopenTab, sessions, seeNote, deck, conflicts, dismissConflict, remapExpanded, openUndo, index, newNote, saver, onOutcome, prefs, setPrefs, openQuick, openDaily, newFromTemplate, newFolder, syncEnabled, openSync, immersive])

  // Menu lateral: cada item tem atalho de teclado (key) e contadores vindos da árvore.
  const nav: NavGroup[] = [{
    label: 'Caderno',
    items: [
      { id: 'home', label: 'Início', icon: 'home', key: 'h' },
      { id: 'daily', label: 'Hoje', icon: 'calendar', key: 'd' },
      { id: 'notes', label: 'Notas', icon: 'journal', key: 'o', count: tree?.counts.all || undefined },
      { id: 'cards', label: 'Flashcards', icon: 'cards' },
      { id: 'graph', label: 'Grafo', icon: 'graph', key: 'f' },
      { id: 'stats', label: 'Estatísticas', icon: 'stats', key: 'e' },
      { id: 'trash', label: 'Lixeira', icon: 'archive', key: 'l', count: tree?.counts.trash || undefined },
    ],
  }]

  // Mapa rota -> tela. O Grafo é lazy: só baixa o código quando alguém abre a tela.
  const SCREENS: Record<ViewId, () => React.ReactElement> = {
    home: () => <Home />, notes: () => <Notes />, trash: () => <Trash />, stats: () => <Stats />,
    cards: () => <Suspense fallback={<Page><LoadingState variant="stat" count={2} /></Page>}>
      {route.review ? <ReviewScreen key={sub} mode={route.review} deckId={route.deckId} />
        : route.editor ? <NoteEditorScreen key={sub} noteId={route.editor === 'new' ? undefined : route.editor} /> : route.proposals ? <ProposalsScreen /> : route.browse || route.deckCards ? <BrowserScreen key={sub} deckId={route.deckCards} />
        : route.cardsPage === 'estatisticas' ? <CardsStatsScreen /> : route.cardsPage ? <MaintenanceScreen />
        : route.models === 'list' ? <ModelsScreen /> : route.models ? <ModelEditor key={sub} id={route.models} /> : <DecksScreen />}
    </Suspense>,
    graph: () => <Suspense fallback={<Page><LoadingState variant="stat" count={2} /></Page>}><Graph /></Suspense>,
  }
  // "Hoje" não é uma tela: abre (ou cria) a nota do dia; os outros itens trocam de tela.
  const onNavigate = (id: string) => {
    if (id === 'daily') void openDaily()
    // De outra tela, "Notas" volta para a aba em que a pessoa estava.
    else if (id === 'notes' && route.view !== 'notes' && tabs.state.active) goTab(tabs.state.active)
    else goto(id as ViewId)
  }
  // A lateral do Caderno é o explorador; a barra comum do shell só volta com servidor antigo.
  const [screenWidth, setScreenWidth] = useState(window.innerWidth)
  const [showBesideSplit, setShowBesideSplit] = useState(false)
  const divided = !!tabs.state.layout?.split && route.view === 'notes' && !!route.noteId
  useEffect(() => {
    const measure = () => setScreenWidth(window.innerWidth)
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [])
  useEffect(() => { if (!divided) setShowBesideSplit(false) }, [divided])
  const sideWidth = Math.min(screenWidth * .4, prefs.sideWidth ?? Math.max(248, Math.min(320, screenWidth * .26)))
  const compact = divided && screenWidth >= 728 && screenWidth - sideWidth < 728
  const side = legacyNav ? undefined : {
    label: 'Explorador do Caderno', topbar: route.view !== 'notes', collapsed: prefs.sideHidden || (compact && !showBesideSplit),
    onCollapsedChange: (sideHidden: boolean) => {
      setShowBesideSplit(!sideHidden)
      setPrefs({ sideHidden })
    }, width: prefs.sideWidth,
    beside: !tabs.state.layout?.split && route.view === 'notes' && !!route.noteId && !prefs.panelHidden,
    onMore: () => setMenuOpen(true),
    content: <Explorer spaces={SPACE_OPTIONS} onSpace={changeSpace} menuOpen={menuOpen} setMenuOpen={setMenuOpen} />,
  }

  return (
    <KurisuContext.Provider value={ctx}>
      <AppShell
        agent={{ id: 'kurisu', name: AGENT.name, subtitle: 'Caderno · Conhecimento', portrait: AGENT.portrait }}
        nav={nav}
        navSlot={legacyNav ? <SideNav nav={nav} onNavigate={onNavigate} /> : undefined}
        side={side}
        active={route.view}
        onNavigate={onNavigate}
        mobileTabs={['home', 'notes', 'cards']}
        immersive={immersive || !!route.review}
        primary={{ label: 'Nova nota', icon: 'add', key: 'n', onClick: () => void newNote() }}
        title={TITLES[route.view]}
        topbarExtra={route.view !== 'cards' &&
          <>
            <SegmentedControl label="Espaço" className="ds-seg-compact" value={prefs.space} options={SPACE_OPTIONS} onChange={changeSpace} />
            <SyncChip onOpen={openSync} />
          </>
        }
        subtitle={prefs.space === 'all' ? SUBTITLES[route.view] : `${SUBTITLES[route.view]} · Espaço: ${prefs.space === 'work' ? 'Trabalho' : 'Pessoal'}`}
        onGoAgent={(to) => navigate(to)}
        art={{ value: prefs.art, options: ART_OPTIONS, onChange: (art) => setPrefs({ art }) }}
        artValue={prefs.art}
        // Comandos da paleta (Ctrl+K): ações do Caderno com palavras-chave para a busca achar sem acento/sinônimos.
        commands={[
          ...(route.noteId ? [
            { id: 'kurisu.split', label: tabs.state.layout?.split ? 'Unir painéis' : 'Dividir tela', icon: 'detail-panel' as const, run: tabActions.toggle },
            { id: 'kurisu.lock', label: tabs.state.layout?.locked.includes(route.noteId) ? 'Destravar aba' : 'Travar aba', icon: 'blocked' as const, run: () => tabActions.action('lock', route.noteId!) },
            { id: 'kurisu.closeAll', label: 'Fechar todas as abas disponíveis', icon: 'close' as const, run: () => tabActions.action('all', route.noteId!) },
          ] : []),
          { id: 'kurisu.new', label: 'Nova nota', icon: 'add', keywords: 'criar escrever anotar caderno', run: () => void newNote() },
          { id: 'kurisu.drawing', label: 'Novo desenho', icon: 'edit', keywords: 'excalidraw desenhar diagrama esquema quadro', run: () => void newNote({ title: 'Novo desenho', body: drawingBody('Novo desenho') }) },
          { id: 'kurisu.codenote', label: 'Nova nota de código', icon: 'code', keywords: 'código sql python snippet script', run: () => void newNote({ title: 'Nova nota de código', body: codeNoteBody('Nova nota de código') }) },
          { id: 'kurisu.daily', label: 'Nota de hoje', icon: 'calendar', keywords: 'diário dia hoje daily', run: () => void openDaily() },
          { id: 'kurisu.template', label: 'Nova nota a partir de modelo…', icon: 'add', keywords: 'modelo template reunião estudo', run: newFromTemplate },
          { id: 'kurisu.open', label: 'Abrir nota…', icon: 'search', keywords: 'buscar achar ir para nota', run: openQuick },
          { id: 'kurisu.trash', label: 'Ver a lixeira', icon: 'archive', keywords: 'apagadas restaurar', run: () => goto('trash') },
          { id: 'kurisu.sync', label: 'Sincronizar com o Obsidian…', icon: 'refresh', keywords: 'git github obsidian espelho vault sincronização', run: () => setSyncOpen(true) },
          { id: 'kurisu.graph', label: 'Ver o grafo de notas', icon: 'graph', keywords: 'ligações links mapa conexões', run: () => goto({ view: 'graph', filter: ALL }) },
          { id: 'kurisu.stats', label: 'Ver as estatísticas', icon: 'stats', keywords: 'palavras escritas sequência órfãs números', run: () => goto('stats') },
          { id: 'kurisu.space.work', label: 'Espaço: só Trabalho', icon: 'work', keywords: 'trabalho pasta filtro', run: () => changeSpace('work') },
          { id: 'kurisu.space.personal', label: 'Espaço: só Pessoal', icon: 'personal', keywords: 'pessoal pasta filtro', run: () => changeSpace('personal') },
          { id: 'kurisu.space.all', label: 'Espaço: Tudo', icon: 'apps', keywords: 'todos trabalho pessoal filtro', run: () => changeSpace('all') },
          {
            id: 'kurisu.listview', label: prefs.listView === 'titles' ? 'Lista com prévia' : 'Lista só com títulos', icon: 'list',
            keywords: 'compacta títulos prévia obsidian lista de notas', run: () => setPrefs({ listView: prefs.listView === 'titles' ? 'preview' : 'titles' }),
          },
          { id: 'kurisu.card', label: 'Novo card', icon: 'cards', keywords: 'flashcard anki criar baralho nota cloze', run: () => goto({ view: 'cards', filter: ALL, editor: 'new' }) },
          { id: 'kurisu.browse', label: 'Buscar cards', icon: 'search', keywords: 'flashcard navegador browser anki mover suspender etiquetar bandeira apagar em massa', run: () => goto({ view: 'cards', filter: ALL, browse: true }) },
          { id: 'kurisu.models', label: 'Modelos de card', icon: 'template', keywords: 'flashcard tipo de nota campos html css template anki', run: () => goto({ view: 'cards', filter: ALL, models: 'list' }) },
          { id: 'kurisu.cardStats', label: 'Estatísticas dos cards', icon: 'stats', keywords: 'flashcard retenção revisões futuras maturidade', run: () => goto({ view: 'cards', filter: ALL, cardsPage: 'estatisticas' }) },
          { id: 'kurisu.cardCare', label: 'Verificar coleção de cards', icon: 'check', keywords: 'flashcard manutenção banco mídia órfã limpar check database', run: () => goto({ view: 'cards', filter: ALL, cardsPage: 'manutencao' }) },
          { id: 'kurisu.proposals', label: 'Propostas da Kurisu', icon: 'insight', keywords: 'flashcard melhoria sugestão aprovar rejeitar lote', run: () => goto({ view: 'cards', filter: ALL, proposals: true }) },
          { id: 'kurisu.notes', label: 'Ver todas as notas', icon: 'journal', keywords: 'pastas tags lista', run: () => pickFilter(ALL, 'search') },
          { id: 'kurisu.undo', label: 'Desfazer ações recentes…', icon: 'undo', keywords: 'voltar atrás histórico mover renomear apagar', run: openUndo },
          { id: 'kurisu.side', label: prefs.sideHidden ? 'Mostrar o explorador' : 'Ocultar o explorador', icon: 'side-open', keywords: 'lateral arquivos painel', run: () => setPrefs({ sideHidden: !prefs.sideHidden }) },
        ]}
        preferences={
          <>
            <SettingRow title="Aparência do texto" help="Fonte, tamanho, espaço entre linhas e largura. Também dá para ajustar pela barra de cada nota, vendo o texto mudar.">
              <AppearanceControls prefs={prefs} setPrefs={setPrefs} />
            </SettingRow>
            <SettingRow title="Meta do dia" help="Quantas palavras você quer escrever por dia. Um anel no canto da nota enche até ela; o que vem do Obsidian não conta.">
              <Slider label="Palavras por dia" value={prefs.dailyGoal} min={0} max={2000} step={50} className="kr-goal"
                format={(v) => (v ? `${v.toLocaleString('pt-BR')} palavras` : 'Sem meta')} ends={['Sem meta', '2.000']} onChange={(dailyGoal) => setPrefs({ dailyGoal })} />
            </SettingRow>
            <SettingRow title="Lista de notas" help="Só títulos mostra uma linha por nota, como no Obsidian. A busca sempre mostra o trecho encontrado.">
              <SegmentedControl label="Lista de notas" value={prefs.listView} onChange={(listView) => setPrefs({ listView })}
                options={[{ value: 'preview', label: 'Com prévia' }, { value: 'titles', label: 'Só títulos' }]} />
            </SettingRow>
            <SettingRow title="Obsidian (Git)" help="Espelha as notas num repositório, nos dois sentidos.">
              <Button onClick={() => setSyncOpen(true)}>Sincronização…</Button>
            </SettingRow>
          </>
        }
      >
        {SCREENS[route.view]()}
        {/* Sem caixa própria: só repassa as teclas do modo foco, que o canvas não faz chegar à tela Notas. */}
        <div style={{ display: 'contents' }} onKeyDown={(e) => zenKeys(e, immersive, setZen)}>{canvases}</div>
        {syncOpen && <SyncDialog onClose={() => setSyncOpen(false)} onOpenNote={openNote} />}
        {undoOpen && <UndoDialog onClose={() => setUndoOpen(false)} />}
        {quick && <QuickSwitcher onClose={() => setQuick(false)} onPick={openNote} />}
        {folderDialog && (
          <NameDialog title="Nova pasta" label="Nome da pasta" hint="Use / para criar uma subpasta (Faculdade/Cálculo)." initial={folderDialog.initial} confirmLabel="Criar"
            onClose={() => setFolderDialog(null)}
            onSubmit={async (path) => {
              const clean = path.replace(/^\/+|\/+$/g, '')
              const made = await kurisuApi.createFolder(path)
              const ids = [made.undo_id]
              // Pasta nova na raiz com Trabalho ativo nasceria Pessoal e sumiria da tela: já nasce em Trabalho.
              if (prefs.space === 'work' && clean && !clean.includes('/')) ids.push((await kurisuApi.setFolderSpace(clean, 'work')).undo_id)
              reload()
              toastUndo({ restructure }, 'Pasta criada', ids)
              // Mostra a pasta nova na árvore sem fechar a nota aberta.
              const above = clean.split('/').slice(0, -1).map((_, i, a) => a.slice(0, i + 1).join('/'))
              if (legacyNav) goto({ view: 'notes', filter: { kind: 'folder', path: clean } })
              else { setPrefs({ expanded: [...new Set([...prefs.expanded, ...above])] }); setDest(clean); setMode('files') }
            }} />
        )}
        {folderAsk && (
          <FolderPickerDialog title="Em qual pasta de Trabalho?" confirmLabel="Criar a nota" targets={newNoteTargets(tree?.folders ?? [], prefs.space)}
            hint="Com o espaço Trabalho ligado, a nota precisa nascer numa pasta de Trabalho (a raiz é Pessoal). Crie uma pasta pela barra lateral se ainda não houver."
            onPick={async (folder) => { const ask = folderAsk; await newNote({ ...ask, folder }) }} onClose={() => setFolderAsk(null)} />
        )}
        {templatePicker && <TemplatePicker onClose={() => setTemplatePicker(false)} onPick={(t) => void newNote({ template: t.id, title: t.name })} />}
      </AppShell>
    </KurisuContext.Provider>
  )
}
