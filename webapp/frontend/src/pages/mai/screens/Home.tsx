// Início: o que está em andamento com o episódio à mão, a linha rápida e, abaixo, o resto do catálogo.

import { useState } from 'react'
import { addDaysISO, fmtNumber } from '../../../design/core/format'
import { Button, EmptyState, ErrorState, Hero, LoadingState, Page, QuickCapture, SectionHeader, hueFromName, type CaptureLegendItem } from '../../../design'
import { FavoritesPicker } from '../components/FavoritesPicker'
import { AdvanceButton, FavoriteShelf, QueueStrip, RecentPanel, StatusPanel, UpcomingPanel, WatchingShelf } from '../components/Shelves'
import { Spark, StatCard } from '../components/StatCard'
import { useMai } from '../context'
import { logParser, progressText } from '../lib/log'
import { useLoad } from '../lib/useLoad'
import { maiApi } from '../maiApi'

const LEGEND: CaptureLegendItem[] = [
  { kind: 'progress', sample: 'ep 5 · ep 5-6' },
  { kind: 'date', sample: 'ontem · sexta · 12/09' },
  { kind: 'rating', sample: '★4.5' },
]
/** Dias do mini-gráfico. */
const DAYS = 21

export function Home() {
  const mai = useMai()
  const [picking, setPicking] = useState(false)
  const year = Number(mai.today.slice(0, 4))
  // Só o catálogo é essencial; se um destes falhar, o bloco fica vazio e a tela continua.
  const { state } = useLoad(async () => {
    const [logs, upcoming, favorites, stats] = await Promise.all([
      maiApi.diary(200).catch(() => []), maiApi.upcoming().catch(() => []), maiApi.favorites().catch(() => []), maiApi.stats(year).catch(() => null),
    ])
    return { logs, upcoming, favorites, stats }
  }, [mai.rev, year])

  if (mai.seriesState.status === 'error') return <Page><ErrorState onRetry={mai.retrySeries} /></Page>
  if (mai.seriesState.status === 'loading' || state.status !== 'ok') return <Page><LoadingState variant="card" count={3} /></Page>
  if (mai.series.length === 0) {
    return <Page><EmptyState icon="series" title="Seu catálogo começa aqui" hint="Adicione a primeira série: pôster, canal e episódios vêm sozinhos." action={<Button variant="primary" icon="add" onClick={() => mai.openAdd()}>Adicionar série</Button>} /></Page>
  }

  const { logs, upcoming, favorites, stats } = state.data
  // Em andamento, com a última vista na frente (o diário já vem do mais novo para o mais antigo).
  const lastSeen = new Map([...logs].reverse().map((l, i) => [l.series_id, i]))
  const watching = mai.series.filter((s) => s.status === 'assistindo' || s.is_rewatching).sort((a, b) => (lastSeen.get(b.id) ?? -1) - (lastSeen.get(a.id) ?? -1))
  const now = watching[0]
  const spark = Array.from({ length: DAYS }, (_, i) => {
    const day = addDaysISO(mai.today, i - DAYS + 1)
    return logs.reduce((n, l) => n + (l.watched_date === day ? l.episodes_count ?? 0 : 0), 0)
  })
  const kpi = (key: string) => stats?.kpis.find((k) => k.key === key)?.value ?? 0

  return (
    <Page>
      <Hero
        eyebrow="Catálogo da Mai"
        eyebrowIcon="series"
        title={now ? `Continue ${now.title}` : 'O que vamos ver?'}
        tone={now ? { hue: hueFromName(now.title) } : undefined}
        meta={<p className="ma-now">{now ? `${progressText(now)} episódios${now.next_title ? ` · a seguir: ${now.next_title}` : ''}` : 'Nada em andamento. Escolha uma da fila, sem pressa.'}</p>}
        actions={now
          ? <><AdvanceButton series={now} /><Button variant="ghost" icon="series" onClick={() => mai.open(now.id)}>Ver série</Button></>
          : <Button variant="primary" icon="watchlist" onClick={() => mai.goto('watchlist')}>Abrir a fila</Button>}
      />
      <WatchingShelf series={watching} />
      <section aria-labelledby="ma-log">
        <SectionHeader title="Registrar" id="ma-log" />
        <QuickCapture
          parser={logParser}
          label="Registrar sessão em uma linha"
          placeholder="Ex.: Ruptura t2e5 ontem"
          examples={['Ruptura t2e5', 'The Bear ep 3-4', 'Ruptura t2e5 ★4.5 ontem']}
          legend={LEGEND}
          today={mai.today}
          onSubmit={mai.quickLog}
          onExpand={(r) => { mai.quickLog(r, true) }}
        />
      </section>
      <div className="ma-split">
        <div className="ma-main">
          <FavoriteShelf favorites={favorites} onPick={() => setPicking(true)} />
          <div className="ma-stats">
            <StatCard icon="episode" label="Episódios · 21 dias" value={spark.reduce((a, b) => a + b, 0)}><Spark data={spark} label="Episódios por dia nos últimos 21 dias" /></StatCard>
            <StatCard icon="star" label={`Nota média · ${year}`} value={kpi('avg_rating') ? fmtNumber(kpi('avg_rating'), 1) : '—'} foot={`${fmtNumber(kpi('episodes'))} episódios no ano`} />
          </div>
        </div>
        <div className="ma-side">
          <RecentPanel logs={logs} />
          <UpcomingPanel items={upcoming} />
          <StatusPanel series={mai.series} />
        </div>
      </div>
      <QueueStrip series={mai.series.filter((s) => s.status === 'quero_assistir')} />
      {picking && <FavoritesPicker current={favorites} onClose={() => setPicking(false)} />}
    </Page>
  )
}
