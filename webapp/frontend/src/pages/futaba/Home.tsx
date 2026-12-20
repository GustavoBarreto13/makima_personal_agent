import { useState } from 'react'
import {
  Button,
  EmptyState,
  Hero,
  ProgressBar,
  QuickCapture,
  SectionHeader,
  Stars,
  Swap,
  hueFromName,
} from '../../design'
import { addDaysISO, fmtNumber, fmtRelative, MONTHS_SHORT } from '../../design/core/format'
import type { StatsPayload } from '../../design/core/stats'
import type { Actions } from './FutabaShell'
import { Cover, Data, playNow } from './Views'
import {
  draftFrom,
  duration,
  get,
  milestones,
  parse,
  platforms,
  post,
  statuses,
  today,
  type Game,
  type Log,
} from './games'

type Summary = {
  hero?: Game | null
  jogando?: Game[] | null
  continuo?: Game[] | null
  favorites?: Game[] | null
  recent_logs?: Log[] | null
  upcoming_releases?: Game[] | null
  counts?: Partial<Record<Game['status'], number>> | null
}

function Capture(a: Actions) {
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
    <section>
      <SectionHeader title="Logar" mono="Enter salva · Shift+Enter abre o formulário" />
      <QuickCapture
        label="Registro rápido"
        parser={parse}
        placeholder="Hades 45min ontem @steam"
        onSubmit={(r) => capture(r)}
        onExpand={(r) => capture(r, true)}
      />
    </section>
  )
}
const keys = Object.keys(statuses) as Game['status'][]
type StatusTone = 'accent' | `chart-${1 | 3 | 4 | 5 | 6 | 7 | 8}`
const tones: Record<Game['status'], StatusTone> = {
  jogando: 'accent',
  continuo: 'chart-6',
  backlog: 'chart-3',
  zerado: 'chart-1',
  pausado: 'chart-7',
  abandonado: 'chart-4',
  wishlist: 'chart-5',
  biblioteca: 'chart-8',
}
function StatCard({
  label,
  value,
  foot,
  children,
}: {
  label: string
  value: string | number
  foot: string
  children?: React.ReactNode
}) {
  return (
    <div className="ds-card ft-stat">
      <span>{label}</span>
      <strong>{value}</strong>
      {children}
      <small>{foot}</small>
    </div>
  )
}
function Weekly({ logs, date }: { logs?: Log[] | null; date: string }) {
  const totals = new Map<string, number>()
  for (const l of logs ?? [])
    totals.set(l.played_date, (totals.get(l.played_date) ?? 0) + (l.duration_minutes ?? 0))
  const days = Array.from({ length: 21 }, (_, i) => totals.get(addDaysISO(date, i - 20)) ?? 0)
  const sum = (start: number) => days.slice(start, start + 7).reduce((a, b) => a + b, 0)
  const now = sum(14),
    prev = sum(7),
    max = Math.max(...days, 1)
  const trend = !logs
    ? 'Diário indisponível'
    : now || prev
      ? 'Semana anterior: ' + duration(prev)
      : 'Quando quiser, registre uma sessão.'
  return (
    <StatCard label="Tempo · 7 dias" value={logs ? duration(now) : '—'} foot={trend}>
      {logs && (
        <div className="ft-spark" role="img" aria-label="Tempo jogado nos últimos 21 dias">
          {days.map((v, i) => (
            <i
              key={i}
              style={{
                height: Math.max(6, (v / max) * 100) + '%',
                background: v ? 'var(--ds-accent)' : 'var(--ds-line)',
              }}
            />
          ))}
        </div>
      )}
    </StatCard>
  )
}

function Backlog({ items, a }: { items: Game[]; a: Actions }) {
  const [pick, setPick] = useState<Game>()
  function draw() {
    const pool = items.filter((g) => g.id !== pick?.id)
    setPick(pool[Math.floor(Math.random() * pool.length)])
  }
  if (!items.length) return null
  return (
    <section>
      <SectionHeader
        title="Esperando no backlog"
        action={
          <div className="ft-actions">
            {!pick && (
              <Button icon="dice" onClick={draw}>
                Sortear
              </Button>
            )}
            <Button variant="ghost" onClick={() => a.go('backlog')}>
              Ver tudo
            </Button>
          </div>
        }
      />
      {pick && (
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
          {items.length > 1 && <Button onClick={draw}>Outro</Button>}
          <Button variant="ghost" onClick={() => setPick(undefined)}>
            Fechar
          </Button>
        </div>
      )}
      <div className="ft-strip">
        {items.slice(0, 12).map((g) => (
          <Poster key={g.id} game={g} a={a} />
        ))}
      </div>
    </section>
  )
}
function Poster({ game: g, a, progress = false }: { game: Game; a: Actions; progress?: boolean }) {
  return (
    <button className="ft-open" aria-label={g.title} onClick={() => a.go('jogo/' + g.id)}>
      <Cover game={g} />
      {progress && (
        <>
          <span>
            <strong>{g.title}</strong>
            <small>{[duration(g.total_minutes), platforms[g.platform_played]].filter(Boolean).join(' · ')}</small>
          </span>
          {g.hltb_main_hours && g.hltb_main_hours > 0 ? (
            <ProgressBar
              value={Math.min(g.total_minutes ?? 0, g.hltb_main_hours * 60)}
              max={g.hltb_main_hours * 60}
              label="Tempo em relação à história principal"
            />
          ) : null}
        </>
      )}
    </button>
  )
}
function Activity({ home, a, date }: { home: Summary; a: Actions; date: string }) {
  const logs = home.recent_logs ?? [],
    releases = home.upcoming_releases ?? []
  return (
    <>
      <section className="ds-card">
        <SectionHeader
          title="Atividade recente"
          action={
            <Button variant="ghost" onClick={() => a.go('diario')}>
              Diário
            </Button>
          }
        />
        {!logs.length && <p className="ft-muted">Suas sessões vão aparecer aqui.</p>}
        {logs.slice(0, 5).map((l) => (
          <button className="ft-open ft-entry" key={l.id} onClick={() => a.go('jogo/' + l.game_id)}>
            <span>
              {l.game_title || a.games.find((g) => g.id === l.game_id)?.title || 'Jogo'}
              <small>
                {[
                  duration(l.duration_minutes),
                  l.milestone && milestones[l.milestone],
                  l.played_date && fmtRelative(l.played_date, date),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </small>
            </span>
            {!!l.rating && <Stars value={l.rating} />}
          </button>
        ))}
      </section>
      <section className="ds-card">
        <SectionHeader title="Próximos lançamentos" />
        {!releases.length && <p className="ft-muted">Sem datas previstas por enquanto.</p>}
        {releases.map((g) => {
          const [, month, day] = (g.release_date ?? '').split('-')
          return (
            <button key={g.id} className="ft-open ft-entry" onClick={() => a.go('jogo/' + g.id)}>
              <span className="ft-calendar">
                {day || '—'}
                <small>{MONTHS_SHORT[Number(month) - 1]}</small>
              </span>
              {g.title}
            </button>
          )
        })}
      </section>
    </>
  )
}

const beatenLabel = (n: number) => (n === 1 ? '1 zerado' : n + ' zerados')

export function Home(a: Actions) {
  const date = today(),
    year = date.slice(0, 4)
  const add = () => a.open({ kind: 'add', draft: {} })
  return (
    <Data
      load={() =>
        Promise.all([
          get<Summary>('/home'),
          get<{ logs: Log[] }>('/logs?limit=200').catch(() => null),
          get<StatsPayload>('/stats?year=' + year).catch(() => null),
        ])
      }
    >
      {([home, diary, stats]) => {
        const count = (s: Game['status']) => home.counts?.[s] ?? a.games.filter((g) => g.status === s).length
        const groups = keys
          .map((key) => ({ key, n: count(key), color: 'var(--ds-' + tones[key] + ')' }))
          .filter((x) => x.n > 0)
        const total = groups.reduce((n, x) => n + x.n, 0)
        const playing = [
          ...(home.jogando ?? a.games.filter((g) => g.status === 'jogando')),
          ...(home.continuo ?? a.games.filter((g) => g.status === 'continuo')),
        ]
        const g = home.hero ?? playing[0]
        const favorites = home.favorites ?? []
        if (
          !total &&
          !a.games.length &&
          !g &&
          !favorites.length &&
          !home.recent_logs?.length &&
          !home.upcoming_releases?.length
        )
          return (
            <EmptyState
              icon="game"
              title="Sua jogoteca começa aqui"
              hint="Adicione um jogo que você curte. A Futaba guarda onde você parou."
              action={
                <Button variant="primary" icon="add" onClick={add}>
                  Adicionar jogo
                </Button>
              }
            />
          )
        const kpi = (key: string) => stats?.kpis?.find((k) => k.key === key)?.value
        const avg = kpi('avg_rating'),
          hours = kpi('hours'),
          beaten = kpi('beaten')
        const edit = () => a.open({ kind: 'favorites' })
        return (
          <>
            <Hero
              eyebrow="Jogoteca da Futaba"
              eyebrowIcon="game"
              title={g ? 'Continue ' + g.title : 'Sua jogoteca'}
              tone={g ? { hue: hueFromName(g.title) } : undefined}
              meta={
                <div className="ft-herometa">
                  {g && (
                    <div className="ft-actions">
                      {[
                        platforms[g.platform_played],
                        duration(g.total_minutes),
                        g.hltb_main_hours && 'HLTB ' + g.hltb_main_hours + 'h',
                        g.current_cycle > 1 && 'Run ' + g.current_cycle,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                      {!!g.rating && <Stars value={g.rating} />}
                    </div>
                  )}
                  <blockquote className="ft-quote">
                    “Pode explorar à vontade. Eu marco onde você parou.”
                  </blockquote>
                </div>
              }
              actions={
                <>
                  <Button
                    variant="primary"
                    icon="add"
                    onClick={() =>
                      a.open({
                        kind: 'log',
                        draft: g ? { game_id: g.id, title: g.title, platform: g.platform_played } : {},
                      })
                    }
                  >
                    Nova sessão
                  </Button>
                  <Button variant="ghost" onClick={() => a.go(g ? 'jogo/' + g.id : 'diario')}>
                    {g ? 'Ver ficha' : 'Abrir diário'}
                  </Button>
                </>
              }
            />
            <div className="ft-stats">
              <StatCard
                label="Jogoteca"
                value={total}
                foot={`${count('jogando') + count('continuo')} em andamento · ${beatenLabel(count('zerado'))}`}
              />
              <Weekly date={date} logs={diary?.logs} />
              <StatCard
                label={'Nota média · ' + year}
                value={avg ? fmtNumber(avg, 1) : '—'}
                foot={
                  [hours != null && fmtNumber(hours, 1) + 'h', beaten != null && beatenLabel(beaten)]
                    .filter(Boolean)
                    .join(' · ') || 'Estatísticas indisponíveis'
                }
              />
            </div>
            <Capture {...a} />
            <div className="ft-split">
              <div className="ft-main">
                <section>
                  <SectionHeader
                    title="Jogos favoritos"
                    action={
                      favorites.length ? (
                        <Button variant="ghost" icon="edit" onClick={edit}>
                          Editar
                        </Button>
                      ) : undefined
                    }
                  />
                  {favorites.length ? (
                    <div className="ft-favorites">
                      {favorites.slice(0, 4).map((game) => (
                        <Poster key={game.id} game={game} a={a} />
                      ))}
                    </div>
                  ) : (
                    <Button icon="add" onClick={edit}>
                      Escolher até quatro favoritos
                    </Button>
                  )}
                </section>
                <section>
                  <SectionHeader title="Jogando agora" />
                  {playing.length ? (
                    <div className="ft-playing">
                      {playing.slice(0, 6).map((game) => (
                        <Poster key={game.id} game={game} a={a} progress />
                      ))}
                    </div>
                  ) : (
                    <p className="ft-muted">Os jogos em andamento aparecem aqui.</p>
                  )}
                </section>
              </div>
              <div className="ft-side">
                <Activity home={home} a={a} date={date} />
                <section className="ds-card">
                  <SectionHeader title="Seu acervo" />
                  <div className="ft-bar" aria-hidden="true">
                    {groups.map((x) => (
                      <i key={x.key} style={{ flex: x.n, background: x.color }} />
                    ))}
                  </div>
                  {groups.map((x) => (
                    <div key={x.key} className="ft-row">
                      <i className="ft-dot" style={{ background: x.color }} />
                      <span className="ft-grow">{statuses[x.key]}</span>
                      <span className="ft-count">{x.n}</span>
                    </div>
                  ))}
                </section>
              </div>
            </div>
            <Backlog items={a.games.filter((game) => game.status === 'backlog')} a={a} />
          </>
        )
      }}
    </Data>
  )
}
