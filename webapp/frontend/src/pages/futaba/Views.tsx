import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  Button,
  CollectionLayout,
  Cover as Picture,
  EmptyState,
  ErrorState,
  Field,
  Icon,
  IconButton,
  Input,
  LoadingState,
  Select,
  Stars,
  Swap,
  confirm,
  defineCollection,
  toast,
  useCollection,
  MediaCard,
  StatsPage,
  hueFromName,
} from '../../design'
import { fmtNumber } from '../../design/core/format'
import type { StatsPayload } from '../../design/core/stats'
import { useLoad } from '../makima/lib'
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
  fits,
  type Game,
  type Log,
  type List,
} from './games'
import { api } from '../../lib/api'
import type { Actions } from './FutabaShell'

/** Sobe a cada gravação. As telas buscam de novo por trás: só o que mudou se redesenha, e a rolagem fica no lugar. */
export const Revision = createContext(0)

export function Data<T>({ load, children }: { load: () => Promise<T>; children: (data: T) => ReactNode }) {
  const { state, retry, refresh } = useLoad(load)
  const rev = useContext(Revision)
  const seen = useRef(rev) // a primeira busca já é a do `useLoad`; só as gravações seguintes pedem outra
  useEffect(() => {
    if (seen.current === rev) return
    seen.current = rev
    refresh()
  }, [rev, refresh])
  return state.status === 'error' ? (
    <ErrorState onRetry={retry} />
  ) : state.status === 'loading' ? (
    <LoadingState variant="row" count={3} />
  ) : (
    <>{children(state.data)}</>
  )
}
export function Cover({ game: g }: { game: Game }) {
  return (
    <span className="ft-cover">
      <Picture src={g.cover_url} fallback={<><Icon name="game" size={32} /><b>{g.title}</b></>} />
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
// Um toque: coloca o sorteado em "jogando" e abre a ficha; o Desfazer devolve ao backlog, com as datas de antes.
export const playNow = (a: Actions, g: Game) =>
  a.run(
    () => patch('/' + g.id, { status: 'jogando' }),
    `${g.title} agora está em andamento`,
    () => a.go('jogo/' + g.id),
  )
/** Sorteia um jogo entre os que passaram pelos filtros da tela. */
function Roulette({ items, a }: { items: Game[]; a: Actions }) {
  const [pick, choose] = useState<Game>()
  // "Outro" não repete o jogo que já está na mesa, a não ser que ele seja o único.
  const pool = items.length > 1 ? items.filter((g) => g.id !== pick?.id) : items
  return (
    <div className="ft-stack">
      <div className="ft-actions">
        <Button
          icon="dice"
          variant={pick && items.includes(pick) ? 'default' : 'primary'}
          disabled={!pool.length}
          onClick={() => choose(pool[Math.floor(Math.random() * pool.length)])}
        >
          Sortear jogo
        </Button>
      </div>
      {pick && items.includes(pick) && (
        <div className="ds-card ft-actions ft-pick" aria-live="polite">
          <div className="ft-pick-info">
            <Swap k={pick.id}>
              <strong>{pick.title}</strong>
            </Swap>
            <small>
              {[
                pick.hltb_main_hours ? pick.hltb_main_hours + 'h' : null,
                pick.via_gamepass ? 'Game Pass' : platforms[pick.platform_played],
              ]
                .filter(Boolean)
                .join(' · ')}
            </small>
          </div>
          <Button icon="play" variant="primary" disabled={a.busy} onClick={() => playNow(a, pick)}>
            Jogar agora
          </Button>
          <Button variant="ghost" onClick={() => a.go('jogo/' + pick.id)}>
            Ver ficha
          </Button>
          {items.length > 1 && (
            <Button onClick={() => choose(pool[Math.floor(Math.random() * pool.length)])}>Outro</Button>
          )}
          <Button variant="ghost" onClick={() => choose(undefined)}>
            Fechar
          </Button>
        </div>
      )}
      <Shelf items={items} a={a} />
    </div>
  )
}
// Faixas de duração da campanha (pelo tempo do HowLongToBeat).
const ranges = { short: 'Menos de 10h', medium: '10 a 25h', long: 'Mais de 25h' }
const optionList = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }))

/** Filtros da Biblioteca e do Backlog. No Backlog a situação é sempre a mesma, então o grupo Status não existe. */
const gamesSchema = (backlog: boolean) =>
  defineCollection<Game>({
    scope: `futaba:${backlog ? 'backlog' : 'library'}`,
    search: (g) => [g.title, ...(g.genres ?? []), ...(g.tags ?? [])],
    facets: [
      ...(backlog ? [] : [{ kind: 'enum' as const, id: 'status', label: 'Status', options: optionList(statuses), get: (g: Game) => g.status }]),
      {
        kind: 'enum',
        id: 'platform',
        label: 'Plataforma',
        options: optionList(platforms),
        // Um jogo do PC que também está no Game Pass aparece nas duas opções.
        get: (g) => (g.via_gamepass ? [g.platform_played, 'pc_gamepass'] : g.platform_played),
      },
      {
        kind: 'enum',
        id: 'length',
        label: 'Duração',
        options: optionList(ranges),
        get: (g) => Object.keys(ranges).find((range) => fits(g, range)) ?? '',
      },
      { kind: 'tags', id: 'tags', label: 'Etiquetas', get: (g) => g.tags ?? [] },
    ],
    groups: [],
    sorts: [
      { id: 'title', label: 'Título', value: (g) => g.title },
      { id: 'hours', label: 'Mais jogados', value: (g) => -g.total_minutes },
    ],
    defaults: { sortBy: 'title', dir: 'asc' },
  })
const schemas = { library: gamesSchema(false), backlog: gamesSchema(true) }

/** Biblioteca (todos os jogos) ou Backlog (só os que esperam, com o sorteio). */
export function Catalog(a: Actions & { backlog: boolean }) {
  const schema = a.backlog ? schemas.backlog : schemas.library
  const games = useMemo(() => (a.backlog ? a.games.filter((g) => g.status === 'backlog') : a.games), [a.games, a.backlog])
  const c = useCollection(schema, games)
  const add = () => a.open({ kind: 'add', draft: { title: c.state.q } })
  return (
    <CollectionLayout schema={schema} c={c} items={games} noun={['jogo', 'jogos']} searchPlaceholder="Título, gênero ou etiqueta" extra={<Button icon="add" onClick={add}>Adicionar</Button>}>
      {!games.length ? (
        <EmptyState
          title={a.backlog ? 'O backlog está vazio' : 'Nenhum jogo por aqui'}
          hint="Adicione um título para começar."
          action={<Button variant="primary" icon="add" onClick={add}>Adicionar jogo</Button>}
        />
      ) : !c.result.count ? (
        <EmptyState
          icon="filter"
          title="Os filtros esconderam tudo"
          hint="Tire um deles ou limpe para ver a lista de novo."
          action={<Button onClick={c.clearAll}>Limpar filtros</Button>}
        />
      ) : a.backlog ? (
        <Roulette a={a} items={c.result.items} />
      ) : (
        <Shelf items={c.result.items} a={a} />
      )}
    </CollectionLayout>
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
          <span className="ft-log-actions">
            <IconButton icon="edit" label="Editar sessão" onClick={() => a.open({ kind: 'log', draft: { ...l, people: undefined, known: l.people } })} />
            <IconButton
              icon="delete"
              label="Excluir sessão"
              onClick={() =>
                a.run(
                  () => remove('/logs/' + l.id),
                  'Sessão excluída',
                  undefined,
                  () => post('/logs/' + l.id + '/restore'),
                )
              }
            />
          </span>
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
            const formEl = e.currentTarget
            const name = String(new FormData(formEl).get('name') ?? '').trim()
            if (!name) return
            a.run(() => post('/lists', { name }), 'Lista criada', () => formEl.reset())
          }}
        >
          <Input name="name" aria-label="Nome da lista" required placeholder="Nova lista" />
          <Button type="submit" variant="primary" icon="add" disabled={a.busy}>
            Criar
          </Button>
        </form>
        <Data load={() => get<{ lists: List[] }>('/lists')}>
          {(data) =>
            data.lists?.length ? (
              <div className="ft-stack">
                {data.lists.map((l) => (
                  <Button key={l.id} icon="list" onClick={() => a.go('listas/' + l.id)}>
                    {l.name}
                  </Button>
                ))}
              </div>
            ) : (
              <EmptyState
                icon="list"
                title="Nenhuma lista ainda"
                hint="Crie uma lista temática ou ranqueada acima para organizar seus jogos."
              />
            )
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
            // Nome e ordem na chave: depois de um Desfazer, os campos são montados de novo com o valor que voltou.
            key={JSON.stringify([list.name, list.ranked])}
            className="ds-card ft-stack"
            onSubmit={(e) => {
              e.preventDefault()
              const data = new FormData(e.currentTarget)
              a.run(() => patch(path, { name: data.get('name'), ranked: data.has('ranked') }), 'Lista atualizada')
            }}
          >
            <Field label="Nome da lista">
              {(ctrl) => <Input {...ctrl} name="name" required defaultValue={list.name} />}
            </Field>
            <div className="ft-actions">
              <label>
                <input name="ranked" type="checkbox" defaultChecked={list.ranked} /> Lista ordenada
              </label>
            </div>
            <div className="ft-actions">
              <Button type="submit" variant="primary" disabled={a.busy}>
                Salvar lista
              </Button>
            </div>
          </form>
          <Select
            aria-label="Adicionar à lista"
            value=""
            onChange={(e) => {
              const game_id = e.target.value
              if (!game_id) return
              a.run(() => post(path + '/items', { game_id, position: (games?.length ?? 0) + 1 }), 'Jogo adicionado à lista')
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
          {!games?.length && (
            <EmptyState icon="list" title="Lista vazia" hint="Escolha jogos no seletor acima para montar esta lista." />
          )}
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
                onClick={() => a.run(() => remove(path + '/items/' + g.id), 'Jogo tirado da lista')}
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
      <div className="ft-month-bar">
        <Field label="Mês">
          {(ctrl) => (
            <Select {...ctrl} aria-label="Mês" value={month} onChange={(e) => setMonth(e.target.value)}>
              <option value="">Ano inteiro</option>
              {Array.from({ length: 12 }, (_, i) => (
                <option key={i} value={i + 1}>
                  {new Intl.DateTimeFormat('pt-BR', { month: 'long' }).format(new Date(2020, i, 1))}
                </option>
              ))}
            </Select>
          )}
        </Field>
      </div>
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
    <details className="ft-connections">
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
