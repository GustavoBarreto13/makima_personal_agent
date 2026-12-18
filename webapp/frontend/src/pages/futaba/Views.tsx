import { useState, type ReactNode } from 'react'
import {
  Button,
  Chip,
  EmptyState,
  ErrorState,
  Hero,
  Icon,
  IconButton,
  Input,
  LoadingState,
  QuickCapture,
  SectionHeader,
  Select,
  Stars,
  confirm,
  toast,
  useCollection,
  MediaCard,
  StatsPage,
  hueFromName,
} from '../../design'
import { fmtNumber } from '../../design/core/format'
import type { StatsPayload } from '../../design/core/stats'
import { greeting, useLoad } from '../makima/lib'
import { choices } from './Forms'
import {
  base,
  get,
  post,
  patch,
  remove,
  today,
  duration,
  dateLabel,
  statuses,
  milestones,
  platforms,
  parse,
  draftFrom,
  fits,
  type Game,
  type Log,
  type List,
} from './games'
import { api } from '../../lib/api'
import type { Actions } from './FutabaShell'

export function Data<T>({ load, children }: { load: () => Promise<T>; children: (data: T) => ReactNode }) {
  const { state, retry } = useLoad(load)
  return state.status === 'error' ? (
    <ErrorState onRetry={retry} />
  ) : state.status === 'loading' ? (
    <LoadingState variant="row" count={3} />
  ) : (
    <>{children(state.data)}</>
  )
}
export function Cover({ game: g }: { game: Game }) {
  const [failed, setFailed] = useState(false)
  return (
    <span className="ft-cover">
      {g.cover_url && !failed ? (
        <img src={g.cover_url} loading="lazy" alt="" onError={() => setFailed(true)} />
      ) : (
        <>
          <Icon name="game" size={32} />
          <b>{g.title}</b>
        </>
      )}
    </span>
  )
}
function Shelf({ items, a, play = false }: { items: Game[]; a: Actions; play?: boolean }) {
  return (
    <div className={a.list ? 'ft-stack' : 'ft-grid'}>
      {items.map((g) => (
        <article key={g.id} className={a.list ? 'ft-line' : 'ft-card'}>
          <button className="ft-open" onClick={() => a.go('jogo/' + g.id)}>
            <Cover game={g} />
            <span>
              <strong>{g.title}</strong>
              <small>
                {g.days_until != null
                  ? (g.days_until === 0 ? 'Hoje' : 'Em ' + g.days_until + ' dias') +
                    ' · ' +
                    dateLabel(g.release_date ?? '')
                  : g.status === 'backlog'
                    ? (g.hltb_main_hours ? g.hltb_main_hours + 'h · ' : '') +
                      (g.via_gamepass ? 'Game Pass' : platforms[g.platform_played])
                    : statuses[g.status] + ' · ' + duration(g.total_minutes)}
              </small>
              {g.rating ? <Stars value={g.rating} /> : null}
            </span>
          </button>
          {play && (
            <Button
              icon="add"
              size="sm"
              onClick={() =>
                a.open({ kind: 'log', draft: { game_id: g.id, platform: g.platform_played, title: g.title } })
              }
            >
              Sessão
            </Button>
          )}
        </article>
      ))}
    </div>
  )
}
type Summary = {
  hero?: Game
  jogando: Game[]
  continuo: Game[]
  favorites: Game[]
  recent_logs: Log[]
  counts: Record<string, number>
}
export function Home(a: Actions) {
  const add = () => a.open({ kind: 'add', draft: {} })
  function capture(value: ReturnType<typeof parse>, expand = false) {
    const d = draftFrom(value)
    if (!d.title) return false
    const matches = a.games.filter((g) => g.title.toLowerCase() === d.title!.toLowerCase())
    const g = matches.length === 1 ? matches[0] : undefined
    if (
      !expand &&
      g &&
      d.duration_minutes &&
      !d.people?.length &&
      !d.tags?.length &&
      !d.status &&
      d.price == null &&
      !d.milestone
    ) {
      if (a.busy) return false
      a.run(
        () =>
          post('/logs', {
            game_id: g.id,
            duration_minutes: d.duration_minutes,
            played_date: d.played_date,
            platform: d.platform,
            rating: d.rating,
          }),
        'Sessão registrada',
      )
    } else a.open({ kind: matches.length ? 'log' : 'add', draft: { ...d, game_id: g?.id } })
  }
  return (
    <Data load={() => get<Summary>('/home')}>
      {(data) => {
        const g = data.hero
        const playing = [...(data.jogando ?? []), ...(data.continuo ?? [])].filter((x) => x.id !== g?.id)
        const count = data.counts?.backlog ?? 0
        return (
          <>
            <Hero
              eyebrow="Jogoteca da Futaba"
              eyebrowIcon="game"
              title={
                greeting(
                  Number(
                    new Intl.DateTimeFormat('pt-BR', {
                      timeZone: 'America/Sao_Paulo',
                      hour: '2-digit',
                      hourCycle: 'h23',
                    }).format(new Date()),
                  ),
                ) + '.'
              }
              meta={
                <div className="ft-herometa">
                  <p className="ft-now">
                    {g ? (
                      <>
                        Jogando ·{' '}
                        <button className="ft-current" onClick={() => a.go('jogo/' + g.id)}>
                          {g.title}
                        </button>{' '}
                        · {duration(g.total_minutes)}
                        {g.current_cycle > 1 && <em> · Run {g.current_cycle}</em>}
                      </>
                    ) : (
                      'Escolha um jogo para começar sua coleção.'
                    )}
                  </p>
                  <blockquote className="ft-quote">“Pode explorar à vontade. Eu marco onde você parou.”</blockquote>
                </div>
              }
              actions={
                <>
                  <Button
                    variant="primary"
                    icon="add"
                    onClick={() =>
                      g
                        ? a.open({
                            kind: 'log',
                            draft: { game_id: g.id, platform: g.platform_played, title: g.title },
                          })
                        : add()
                    }
                  >
                    {g ? 'Nova sessão' : 'Adicionar jogo'}
                  </Button>
                  <Button variant="ghost" icon="days" onClick={() => a.go('diario')}>
                    Abrir diário
                  </Button>
                </>
              }
            />
            <QuickCapture
              label="Registro rápido"
              parser={parse}
              placeholder="Hades 45min ontem @steam"
              onSubmit={(r) => capture(r)}
              onExpand={(r) => capture(r, true)}
            />
            <div className="ft-shortcuts">
              {[
                [g ? 'adicionar' : 'catalogo', g ? 'Adicionar' : 'Catálogo'],
                ['backlog', 'Backlog · ' + count],
                ['lancamentos', 'Lançamentos'],
              ].map(([path, label], i) => (
                <Button
                  key={path}
                  icon={i === 0 ? (g ? 'add' : 'grid') : i === 1 ? 'dice' : 'calendar'}
                  onClick={() => (path === 'adicionar' ? add() : a.go(path))}
                >
                  {label}
                </Button>
              ))}
            </div>
            {!!playing.length && (
              <section>
                <SectionHeader
                  title="Em andamento"
                  action={
                    <Button variant="ghost" onClick={() => a.go('catalogo')}>
                      Ver todos
                    </Button>
                  }
                />
                <Shelf items={playing.slice(0, 3)} a={a} play />
              </section>
            )}
            {count > 0 && (
              <section>
                <SectionHeader title="O que jogar hoje?" />
                <Roulette a={a} items={a.games.filter((g) => g.status === 'backlog')} />
              </section>
            )}
            <section>
              <SectionHeader
                title="Minha vitrine"
                action={
                  <Button variant="ghost" icon="edit" onClick={() => a.open({ kind: 'favorites' })}>
                    Escolher
                  </Button>
                }
              />
              {data.favorites?.length ? (
                <Shelf items={data.favorites} a={a} />
              ) : (
                <p>Escolha até quatro jogos favoritos.</p>
              )}
            </section>
            {!!data.recent_logs?.length && (
              <section>
                <SectionHeader
                  title="Últimas sessões"
                  action={
                    <Button variant="ghost" onClick={() => a.go('diario')}>
                      Diário
                    </Button>
                  }
                />
                <Rows logs={data.recent_logs.slice(0, 3)} a={a} />
              </section>
            )}
          </>
        )
      }}
    </Data>
  )
}
const ranges = { '': 'Qualquer duração', short: 'Menos de 10h', medium: '10 a 25h', long: 'Mais de 25h' }
/** Quando o jogo cabe no filtro de plataforma da roleta ("" = qualquer). */
export const onPlatform = (g: Game, platform: string) =>
  !platform || g.platform_played === platform || (platform === 'pc_gamepass' && g.via_gamepass)
function Roulette({ items, a, show = false }: { items: Game[]; a: Actions; show?: boolean }) {
  const [range, set] = useState('')
  const [platform, setPlatform] = useState('')
  const [pick, choose] = useState<Game>()
  const filtered = items.filter((g) => fits(g, range) && onPlatform(g, platform))
  const pool = filtered.length > 1 ? filtered.filter((g) => g.id !== pick?.id) : filtered
  // Um toque: coloca o sorteado em "jogando" e abre a ficha; o Desfazer devolve ao backlog.
  const playNow = (g: Game) =>
    a.run(
      () => patch('/' + g.id, { status: 'jogando' }),
      `${g.title} agora está em andamento`,
      () => a.go('jogo/' + g.id),
      () => a.run(() => patch('/' + g.id, { status: 'backlog' }), 'Voltou ao backlog', () => undefined),
    )
  return (
    <div className="ft-stack">
      <div className="ft-actions">
        {optionsFor(ranges, range, (v) => {
          set(v)
          choose(undefined)
        })}
      </div>
      <div className="ft-actions">
        <Select
          aria-label="Plataforma do sorteio"
          value={platform}
          onChange={(e) => {
            setPlatform(e.target.value)
            choose(undefined)
          }}
        >
          <option value="">Qualquer plataforma</option>
          {choices(platforms)}
        </Select>
        <Button
          icon="dice"
          variant="primary"
          disabled={!pool.length}
          onClick={() => choose(pool[Math.floor(Math.random() * pool.length)])}
        >
          Sortear jogo
        </Button>
      </div>
      {pick && filtered.includes(pick) && (
        <div className="ft-actions">
          <strong>{pick.title}</strong>
          <Button icon="play" variant="primary" disabled={a.busy} onClick={() => playNow(pick)}>
            Jogar agora
          </Button>
          <Button variant="ghost" onClick={() => a.go('jogo/' + pick.id)}>
            Ver ficha
          </Button>
        </div>
      )}
      {!filtered.length ? <p>Nenhum jogo com esses filtros.</p> : show && <Shelf items={filtered} a={a} />}
    </div>
  )
}
function optionsFor(map: Record<string, string>, value: string, change: (key: string) => void) {
  return Object.entries(map).map(([k, v]) => (
    <Chip key={k} on={k === value} onClick={() => change(k)}>
      {v}
    </Chip>
  ))
}
const schema = {
  scope: 'futaba:catalog',
  search: (g: Game) => [g.title, ...(g.genres ?? []), ...(g.tags ?? [])],
  facets: [],
  groups: [],
  sorts: [
    { id: 'title', label: 'Título', value: (g: Game) => g.title },
    { id: 'hours', label: 'Mais jogados', value: (g: Game) => -g.total_minutes },
  ],
}
export function Catalog(a: Actions & { backlog: boolean }) {
  const [status, set] = useState('')
  const [platform, filter] = useState('')
  const [tag, select] = useState('')
  const collection = useCollection(schema, a.games)
  const items = collection.result.items.filter(
    (g) =>
      (a.backlog ? g.status === 'backlog' : !status || g.status === status) &&
      (!platform ||
        (platform === 'pc_gamepass'
          ? g.via_gamepass || g.platform_played === platform
          : g.platform_played === platform)) &&
      (!tag || g.tags?.includes(tag)),
  )
  const tags = [...new Set(a.games.flatMap((g) => g.tags ?? []))]
  return (
    <>
      <div className="ft-row">
        <Input
          aria-label="Buscar jogo"
          placeholder="Título, gênero ou tag"
          value={collection.state.q}
          onChange={(e) => collection.setQ(e.target.value)}
        />
        <Button icon="add" onClick={() => a.open({ kind: 'add', draft: { title: collection.state.q } })}>
          Adicionar
        </Button>
      </div>
      <div className="ft-filters">
        {!a.backlog && (
          <Select aria-label="Status" value={status} onChange={(e) => set(e.target.value)}>
            <option value="">Todos os status</option>
            {choices(statuses)}
          </Select>
        )}
        <Select aria-label="Plataforma" value={platform} onChange={(e) => filter(e.target.value)}>
          <option value="">Todas as plataformas</option>
          {choices(platforms)}
        </Select>
        {!!tags.length && (
          <Select aria-label="Tag" value={tag} onChange={(e) => select(e.target.value)}>
            <option value="">Todas as tags</option>
            {tags.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </Select>
        )}
        <Select
          aria-label="Ordenar"
          value={collection.state.sortBy}
          onChange={(e) => collection.setSort(e.target.value)}
        >
          {schema.sorts.map((s) => (
            <option key={s.id} value={s.id}>
              {s.label}
            </option>
          ))}
        </Select>
      </div>
      {a.backlog ? (
        <Roulette a={a} items={items} show />
      ) : items.length ? (
        <Shelf items={items} a={a} />
      ) : (
        <EmptyState title="Nenhum jogo encontrado" hint="Ajuste os filtros ou adicione um título." />
      )}
    </>
  )
}
export function Rows({ logs, a }: { logs: Log[]; a: Actions }) {
  return (
    <div className="ft-stack">
      {logs.map((l) => (
        <div key={l.id} className="ft-row ft-log">
          <button className="ft-open" onClick={() => a.go('jogo/' + l.game_id)}>
            <strong>{l.game_title}</strong>
            <small>
              {dateLabel(l.played_date)} · {duration(l.duration_minutes)} · {platforms[l.platform]} · Run {l.cycle}
            </small>
            {l.milestone && <span>{milestones[l.milestone]}</span>}
            {!!l.rating && <Stars value={l.rating} />}
            {l.notes && <span>{l.notes}</span>}
          </button>
          <IconButton icon="edit" label="Editar sessão" onClick={() => a.open({ kind: 'log', draft: { ...l, people: undefined, known: l.people } })} />
          <IconButton
            icon="delete"
            label="Excluir sessão"
            onClick={() =>
              a.run(
                () => remove('/logs/' + l.id),
                'Sessão excluída',
                undefined,
                () => a.run(() => post('/logs/' + l.id + '/restore'), 'Sessão restaurada'),
              )
            }
          />
        </div>
      ))}
    </div>
  )
}
export function Diary(a: Actions) {
  const [platform, set] = useState('')
  const [cycle, filter] = useState('')
  const [page, turn] = useState(0)
  return (
    <Data key={page} load={() => get<{ logs: Log[] }>('/logs?limit=100&offset=' + page * 100)}>
      {({ logs }) => {
        const rows = (logs ?? []).filter(
          (l) => (!platform || l.platform === platform) && (!cycle || l.cycle === Number(cycle)),
        )
        return (
          <>
            <div className="ft-pair">
              <Select aria-label="Plataforma" value={platform} onChange={(e) => set(e.target.value)}>
                <option value="">Todas as plataformas</option>
                {choices(platforms)}
              </Select>
              <Input
                aria-label="Run"
                type="number"
                min={1}
                placeholder="Todas as runs"
                value={cycle}
                onChange={(e) => filter(e.target.value)}
              />
            </div>
            {rows.length ? <Rows logs={rows} a={a} /> : <EmptyState title="Nenhuma sessão nesta página" />}
            <div className="ft-actions">
              {page > 0 && <Button onClick={() => turn(page - 1)}>Mais recentes</Button>}
              {logs?.length === 100 && <Button onClick={() => turn(page + 1)}>Mais antigas</Button>}
            </div>
          </>
        )
      }}
    </Data>
  )
}
export function Releases(a: Actions) {
  return (
    <Data load={() => get<{ releases: Game[] }>('/releases?days=1095')}>
      {({ releases }) =>
        releases?.length ? (
          <Shelf a={a} items={releases} />
        ) : (
          <EmptyState
            title="Nenhum lançamento previsto"
            hint="Adicione jogos com data de lançamento à lista de desejos."
          />
        )
      }
    </Data>
  )
}
export function Lists(a: Actions & { id: string }) {
  const path = '/lists/' + a.id
  if (!a.id)
    return (
      <>
        <form
          className="ft-row"
          onSubmit={(e) => {
            e.preventDefault()
            const name = new FormData(e.currentTarget).get('name')
            a.run(() => post('/lists', { name }), 'Lista criada')
          }}
        >
          <Input name="name" aria-label="Nome da lista" required placeholder="Nova lista" />
          <Button type="submit" icon="add">
            Criar
          </Button>
        </form>
        <Data load={() => get<{ lists: List[] }>('/lists')}>
          {(data) =>
            data.lists?.map((l) => (
              <Button key={l.id} icon="list" onClick={() => a.go('listas/' + l.id)}>
                {l.name}
              </Button>
            ))
          }
        </Data>
      </>
    )
  return (
    <Data load={() => get<{ list: List; games: Game[] }>(path)}>
      {({ list, games }) => (
        <>
          <Button icon="left" onClick={() => a.go('listas')}>
            Todas as listas
          </Button>
          <form
            className="ft-stack"
            onSubmit={(e) => {
              e.preventDefault()
              const data = new FormData(e.currentTarget)
              a.run(() => patch(path, { name: data.get('name'), ranked: data.has('ranked') }))
            }}
          >
            <Input aria-label="Nome" name="name" required defaultValue={list.name} />
            <label>
              <input name="ranked" type="checkbox" defaultChecked={list.ranked} /> Lista ordenada
            </label>
            <Button type="submit">Salvar lista</Button>
          </form>
          <Select
            aria-label="Adicionar à lista"
            value=""
            onChange={(e) => {
              const game_id = e.target.value
              a.run(() => post(path + '/items', { game_id, position: (games?.length ?? 0) + 1 }))
            }}
          >
            <option value="">Adicionar jogo…</option>
            {a.games
              .filter((g) => !games?.some((i) => i.id === g.id))
              .map((g) => (
                <option key={g.id} value={g.id}>
                  {g.title}
                </option>
              ))}
          </Select>
          {games?.map((g, i) => (
            <div className="ft-row" key={g.id}>
              <Button onClick={() => a.go('jogo/' + g.id)}>
                {list.ranked ? i + 1 + '. ' : ''}
                {g.title}
              </Button>
              {list.ranked && (
                <>
                  {(['up', 'down'] as const).map((dir) => {
                    const target = dir === 'up' ? i - 1 : i + 1
                    if (target < 0 || target >= games.length) return null
                    return (
                      <IconButton
                        key={dir}
                        label={(dir === 'up' ? 'Subir ' : 'Descer ') + g.title}
                        icon={dir}
                        disabled={a.busy}
                        onClick={() =>
                          a.run(() => {
                            // Uma chamada só renumera a lista inteira (sem estados pela metade).
                            const ids = games.map((x) => x.id)
                            ;[ids[i], ids[target]] = [ids[target], ids[i]]
                            return api.put(base + path + '/order', { game_ids: ids })
                          }, 'Ordem atualizada')
                        }
                      />
                    )
                  })}
                </>
              )}
              <IconButton
                label="Remover da lista"
                icon="close"
                onClick={() => a.run(() => remove(path + '/items/' + g.id))}
              />
            </div>
          ))}
          <Button
            variant="ghost"
            onClick={async () => {
              if (await confirm({ title: 'Excluir lista?', body: list.name, confirmLabel: 'Excluir', danger: true }))
                a.run(
                  () => remove(path),
                  'Lista excluída',
                  () => a.go('listas'),
                )
            }}
          >
            Excluir lista
          </Button>
        </>
      )}
    </Data>
  )
}
/** Estatísticas: o ano em jogos. Tudo vem do backend no contrato `StatsPayload` do Design System. */
export function Stats({ go }: { go: (path: string) => void }) {
  const maxYear = Number(today().slice(0, 4))
  const [year, setYear] = useState(maxYear)
  const [month, setMonth] = useState('')
  return (
    <>
      <label className="ft-stack">
        Mês
        <Select aria-label="Mês" value={month} onChange={(e) => setMonth(e.target.value)}>
          <option value="">Ano inteiro</option>
          {Array.from({ length: 12 }, (_, i) => (
            <option key={i} value={i + 1}>
              {new Intl.DateTimeFormat('pt-BR', { month: 'long' }).format(new Date(2020, i, 1))}
            </option>
          ))}
        </Select>
      </label>
      {/* A chave refaz a consulta sempre que o período muda. */}
      <StatsBody
        key={year + ':' + month}
        year={year}
        month={month}
        maxYear={maxYear}
        go={go}
        onYear={(y) => {
          setYear(y)
          setMonth('')
        }}
      />
    </>
  )
}
function StatsBody({ year, month, maxYear, go, onYear }: { year: number; month: string; maxYear: number; go: (path: string) => void; onYear: (y: number) => void }) {
  const { state, retry } = useLoad(() =>
    get<StatsPayload & { first_year?: number }>('/stats?year=' + year + (month ? '&month=' + month : '')),
  )
  if (state.status === 'loading') return <LoadingState variant="stat" count={4} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const p = state.data
  const kpi = (key: string) => p.kpis.find((k) => k.key === key)?.value ?? 0
  const summary = (
    <>
      <span>{fmtNumber(kpi('games'))} {kpi('games') === 1 ? 'jogo' : 'jogos'}</span>
      <span>·</span>
      <span>{fmtNumber(kpi('hours'), 1)} h jogadas</span>
      {kpi('beaten') > 0 && (
        <>
          <span>·</span>
          <span>{fmtNumber(kpi('beaten'))} {kpi('beaten') === 1 ? 'zerado' : 'zerados'}</span>
        </>
      )}
    </>
  )
  return (
    <>
      <StatsPage
        payload={p}
        hero={{ eyebrow: 'Seu ano em jogos', summary }}
        minYear={p.first_year ?? year}
        maxYear={maxYear}
        onYear={onYear}
        today={today()}
        heatThresholds={[30, 60, 120, 240]}
        formatDaily={(v) => duration(v)}
        heatmapTitle="Dias que você jogou"
        emptyHint="Registre uma sessão neste ano para ver as estatísticas."
        momentsClass="ds-grid-poster"
        renderMoment={(m, i) => (
          <MediaCard
            key={m.id}
            cover="poster"
            title={m.title}
            subtitle={m.subtitle}
            image={m.image}
            icon="game"
            hue={hueFromName(m.title)}
            rating={m.rating}
            index={i}
            onOpen={() => go('jogo/' + m.id)}
          />
        )}
      />
    </>
  )
}
type Sync = { configured?: boolean; authorized?: boolean; last_sync_at?: string; last_error?: string }
type SyncResult = { created?: number; updated?: number; logs_recorded?: number }
// Texto de uma loja: o estado atual (nunca culpa; só informa) em uma frase curta.
export function syncLabel(s?: Sync, ready?: boolean): string {
  if (!ready) return 'Ainda não conectada'
  if (s?.last_error) return 'Última tentativa falhou — tente de novo'
  if (s?.last_sync_at) return new Date(s.last_sync_at).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })
  return 'Sem sincronizações'
}
function Store({ id, label, status, onDone }: { id: 'steam' | 'xbox'; label: string; status?: Sync; onDone: () => void }) {
  const [busy, setBusy] = useState(false)
  const ready = id === 'steam' ? !!status?.configured : !!status?.authorized
  async function sync() {
    setBusy(true)
    try {
      const r = await post<SyncResult>('/sync/' + id)
      toast(`${label}: ${r.created ?? 0} novos, ${r.updated ?? 0} atualizados`, { tone: 'success' })
    } catch (e) {
      // Uma loja falhar nunca impede a outra: o erro fica só neste botão.
      toast(e instanceof Error ? e.message : `Não foi possível sincronizar a ${label}.`, { tone: 'error' })
    } finally {
      setBusy(false)
      onDone()
    }
  }
  return (
    <div className="ft-row">
      <p>
        {label} · {syncLabel(status, ready)}
      </p>
      <Button disabled={!ready || busy} onClick={() => void sync()} icon="refresh">
        {busy ? 'Sincronizando…' : 'Sincronizar agora'}
      </Button>
    </div>
  )
}
export function Connections() {
  const { state, retry, refresh } = useLoad(() => get<{ steam: Sync; xbox: Sync }>('/sync/status'))
  return (
    <details>
      <summary>Steam e Xbox</summary>
      {state.status === 'error' ? (
        <ErrorState onRetry={retry} />
      ) : state.status === 'loading' ? (
        <LoadingState variant="row" count={2} />
      ) : (
        <>
          <Store id="steam" label="Steam" status={state.data.steam} onDone={refresh} />
          <Store id="xbox" label="Xbox" status={state.data.xbox} onDone={refresh} />
          <small>A sincronização automática roda a cada 6 horas.</small>
        </>
      )}
    </details>
  )
}
