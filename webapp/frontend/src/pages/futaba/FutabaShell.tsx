import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  AppShell,
  Page,
  Button,
  EmptyState,
  Input,
  Modal,
  SettingRow,
  SegmentedControl,
  LoadingState,
  ErrorState,
  toast,
  usePrefs,
  useShellRoute,
  type NavGroup,
} from '../../design'
import { getAgent } from '../../design/core/agents'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { api } from '../../lib/api'
import { useLoad } from '../makima/lib'
import { ScreenBoundary } from '../akane/components/ScreenBoundary'
import { get, base, sendUndo, today, undoSteps, type Game, type Request, type Draft } from './games'
import { AddGame, Session, Edit } from './Forms'
import { Home } from './Home'
import { Revision,  Catalog, Diary, Releases, Stats, Lists, Connections } from './Views'
import { GameDetail } from './GameDetail'
import './futaba.css'

const nav: NavGroup[] = [
  {
    label: 'Jogoteca',
    items: [
      { id: 'inicio', label: 'Início', icon: 'home', key: 'h' },
      { id: 'catalogo', label: 'Catálogo', icon: 'grid', key: 'c' },
      { id: 'diario', label: 'Diário', icon: 'journal', key: 'd' },
      { id: 'backlog', label: 'Backlog', icon: 'dice', key: 'b' },
    ],
  },
  {
    label: 'Coleção',
    items: [
      { id: 'lancamentos', label: 'Lançamentos', icon: 'calendar' },
      { id: 'listas', label: 'Listas', icon: 'list' },
      { id: 'estatisticas', label: 'Estatísticas', icon: 'stats' },
    ],
  },
]
const agent = getAgent('futaba')
const PAGE = 500
/** Busca o catálogo inteiro em páginas de 500 (sem teto prático). `total` do servidor diz quando parar. */
async function loadAllGames(): Promise<Game[]> {
  const all: Game[] = []
  for (;;) {
    const page = await get<{ games: Game[]; total?: number }>(`?limit=${PAGE}&offset=${all.length}&sort=title`)
    const games = page.games ?? []
    all.push(...games)
    if (!games.length || all.length >= (page.total ?? all.length) || games.length < PAGE) return all
  }
}
type Dialog = { kind: 'add' | 'log'; draft: Draft } | { kind: 'edit'; game: Game } | { kind: 'favorites' }
export type Actions = {
  games: Game[]
  go: (path: string) => void
  run: Request
  open: (dialog: Dialog) => void
  busy: boolean
  list: boolean
}
export function FutabaShell() {
  const navigate = useNavigate()
  const { sub, goto } = useShellRoute('/futaba')
  const [part, id = ''] = sub.split('/')
  const view = part === 'jogo' ? 'catalogo' : nav.flatMap((g) => g.items).some((i) => i.id === part) ? part : 'inicio'
  const go = (path: string) => goto(path)
  const [prefs, setPrefs] = usePrefs('futaba', { art: 'phantom', layout: 'grid' })
  useDocumentTitle('Futaba · Jogos', AGENT_TABS.futaba.icon)
  const [dialog, open] = useState<Dialog>()
  const [rev, refresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const here = useRef(sub) // página aberta agora: o Desfazer é tocado depois, quando `sub` já pode ser outro
  here.current = sub
  const {
    state,
    retry,
    refresh: reload,
  } = useLoad(loadAllGames)
  const games = state.status === 'ok' ? state.data : []
  const close = () => open(undefined)
  useEffect(() => {
    // `/adicionar` é o botão do cartão em Apps: o mesmo formulário do compartilhar, em branco.
    if (part === 'sessao' || part === 'compartilhar' || part === 'adicionar') {
      let title = id
      try {
        title = decodeURIComponent(id)
      } catch {
        /* Texto literal */
      }
      open({ kind: part === 'sessao' ? 'log' : 'add', draft: { title } })
      goto('inicio', true)
    }
  }, [part, id, goto])
  // Faz uma gravação por vez e recarrega as telas quando ela termina.
  const write = async (operation: () => Promise<unknown>) => {
    lock.current = true
    setBusy(true)
    try {
      const result = await operation()
      reload()
      refresh((r) => r + 1)
      return result
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  // Toque em Desfazer. Se não deu (sem internet, ou outra gravação no meio), o aviso de erro traz o Desfazer de novo;
  // só o conflito (409) não traz, porque o item já mudou e tentar outra vez daria no mesmo.
  const revert = (undo: () => Promise<unknown>) => {
    const again = () => revert(undo)
    if (lock.current) {
      toast('Ainda estou salvando. Tente desfazer de novo.', { undo: again })
      return
    }
    void write(undo)
      .then((result) => {
        // O jogo ou a lista tinha acabado de ser criado e deixou de existir: sai da página dele.
        const { id: gone, gone: left } = (result ?? {}) as { id?: string; gone?: boolean }
        const [screen, open] = here.current.split('/')
        if (left && open === gone) goto(screen === 'listas' ? 'listas' : 'catalogo')
        toast('Desfeito', { tone: 'success' })
      })
      .catch((e) =>
        toast(e instanceof Error ? e.message : 'Não foi possível desfazer.', {
          tone: 'error',
          undo: (e as { status?: number })?.status === 409 ? undefined : again,
        }),
      )
  }
  const run: Request = (operation, message = 'Salvo', after = close, undo) => {
    if (lock.current) return
    void write(operation)
      .then((result) => {
        after()
        const steps = undoSteps(result)
        const waiting = (result as { queued?: boolean } | null)?.queued // na fila do aparelho: nada a desfazer ainda
        const back = steps.length ? () => sendUndo(steps) : waiting ? undefined : undo
        toast(message, { tone: 'success', undo: back && (() => revert(back)) })
      })
      .catch((e) => toast(e instanceof Error ? e.message : 'Não foi possível salvar.', { tone: 'error' }))
  }
  const actions = { games, go, run, open, busy, list: prefs.layout === 'list' }
  const form = { run, close, busy }
  const add = () => open({ kind: 'add', draft: {} })
  const session = () => open({ kind: 'log', draft: part === 'jogo' ? { game_id: id } : {} })
  return (
    <AppShell
      agent={{ id: agent.id, name: agent.name, subtitle: 'Jogos', portrait: agent.portrait }}
      nav={nav}
      active={view}
      onNavigate={go}
      mobileTabs={['inicio', 'catalogo', 'diario']}
      primary={{ label: 'Nova sessão', icon: 'add', key: 'n', onClick: session }}
      title={part === 'jogo' ? 'Ficha do jogo' : nav.flatMap((g) => g.items).find((i) => i.id === view)!.label}
      onGoAgent={(to) => navigate(to)}
      artValue={prefs.art}
      art={{
        value: prefs.art,
        options: [
          { value: 'phantom', label: 'Phantom' },
          { value: 'default', label: 'Padrão' },
        ],
        onChange: (art) => setPrefs({ art }),
      }}
      commands={[
        { id: 'futaba.add', label: 'Adicionar jogo', icon: 'game', run: add },
        ...games.map((g) => ({ id: 'futaba.' + g.id, label: g.title, run: () => go('jogo/' + g.id) })),
      ]}
      preferences={
        <>
          <SettingRow title="Catálogo">
            <SegmentedControl
              label="Visualização"
              value={prefs.layout}
              options={[
                { value: 'grid', label: 'Capas' },
                { value: 'list', label: 'Lista' },
              ]}
              onChange={(layout) => setPrefs({ layout })}
            />
          </SettingRow>
          <Connections />
        </>
      }
    >
      <ScreenBoundary resetKey={sub} onHome={() => go('inicio')}>
        <Revision.Provider value={rev}>
        <Page className="ft-page" key={sub}>
          {part === 'jogo' && id ? (
            <GameDetail {...actions} id={id} />
          ) : view === 'diario' ? (
            <Diary {...actions} />
          ) : view === 'listas' ? (
            <Lists {...actions} id={id} />
          ) : view === 'estatisticas' ? (
            <Stats go={go} />
          ) : view === 'lancamentos' ? (
            <Releases {...actions} />
          ) : state.status === 'error' ? (
            <ErrorState onRetry={retry} />
          ) : state.status === 'loading' ? (
            <LoadingState variant="row" />
          ) : view === 'inicio' ? (
            <Home {...actions} />
          ) : (
            <Catalog {...actions} backlog={view === 'backlog'} />
          )}
        </Page>
        </Revision.Provider>
      </ScreenBoundary>
      {dialog?.kind === 'add' && (
        <AddGame
          {...form}
          title={dialog.draft.title}
          initial={dialog.draft}
          added={(game_id) => {
            // Só abre o formulário de sessão se a captura trouxe algo de sessão (tempo, marco, nota, anotação ou
            // pessoas); senão vai direto à ficha, e nada do que foi digitado (status, valor, tags) se perde.
            const d = dialog.draft
            if (d.back === 'log' || d.duration_minutes || d.milestone || d.rating || d.notes || d.people?.length)
              open({ kind: 'log', draft: { ...d, game_id } })
            else {
              close()
              go('jogo/' + game_id)
            }
          }}
        />
      )}
      {dialog?.kind === 'log' && (
        <Session
          {...form}
          draft={dialog.draft}
          games={games}
          add={() =>
            open({ kind: 'add', draft: { ...dialog.draft, back: 'log', played_date: dialog.draft.played_date || today() } })
          }
        />
      )}
      {dialog?.kind === 'edit' && <Edit {...form} game={dialog.game} />}
      {dialog?.kind === 'favorites' && <Favorites {...form} games={games} />}
    </AppShell>
  )
}
function Favorites({ run, close, games, busy }: Pick<Actions, 'games' | 'run' | 'busy'> & { close: () => void }) {
  const { state, retry } = useLoad(() => get<{ favorites: Game[] }>('/favorites'))
  const [picked, set] = useState<string[]>()
  const [filter, setFilter] = useState('')
  const ids = picked ?? (state.status === 'ok' ? (state.data.favorites?.map((g) => g.id) ?? []) : [])
  const q = filter.trim().toLowerCase()
  const visible = q ? games.filter((g) => g.title.toLowerCase().includes(q)) : games
  return (
    <Modal
      title="Vitrine · até quatro jogos"
      onClose={close}
      dirty={picked !== undefined}
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            Cancelar
          </Button>
          <Button
            variant="primary"
            disabled={busy || state.status !== 'ok'}
            onClick={() => run(() => api.put(base + '/favorites', { ids }), 'Vitrine atualizada')}
          >
            Salvar vitrine
          </Button>
        </>
      }
    >
      {state.status === 'error' ? (
        <ErrorState onRetry={retry} />
      ) : state.status === 'loading' ? (
        <LoadingState variant="row" />
      ) : !games.length ? (
        <EmptyState icon="game" title="Catálogo vazio" hint="Adicione jogos primeiro para montar sua vitrine." />
      ) : (
        <div className="ft-stack">
          <div className="ft-meta-bar">
            <span className="ft-muted ft-count">{ids.length} de 4 selecionados</span>
            {ids.length > 0 && (
              <Button variant="ghost" size="sm" onClick={() => set([])}>
                Limpar seleção
              </Button>
            )}
          </div>
          {games.length > 6 && (
            <Input
              aria-label="Filtrar jogos da vitrine"
              placeholder="Filtrar por título…"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />
          )}
          {visible.length ? (
            visible.map((g) => (
              <Button
                key={g.id}
                disabled={ids.length >= 4 && !ids.includes(g.id)}
                variant={ids.includes(g.id) ? 'primary' : 'default'}
                onClick={() => set(ids.includes(g.id) ? ids.filter((i) => i !== g.id) : [...ids, g.id])}
              >
                {ids.includes(g.id) ? ids.indexOf(g.id) + 1 + ' · ' : ''}
                {g.title}
              </Button>
            ))
          ) : (
            <EmptyState title="Nenhum jogo encontrado" hint="Tente outro termo na busca." />
          )}
        </div>
      )}
    </Modal>
  )
}
