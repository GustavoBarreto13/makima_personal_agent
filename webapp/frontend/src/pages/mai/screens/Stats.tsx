// Estatísticas: o ano em séries. Os números vêm prontos de agents/mai/tools_stats.py.

import { useState } from 'react'
import { fmtNumber } from '../../../design/core/format'
import { ErrorState, LoadingState, MediaCard, Page, StatsPage, hueFromName } from '../../../design'
import { useMai } from '../context'
import { useLoad } from '../lib/useLoad'
import { maiApi } from '../maiApi'

export function Stats() {
  const mai = useMai()
  const maxYear = Number(mai.today.slice(0, 4))
  const [year, setYear] = useState(maxYear)
  const { state, retry } = useLoad(() => maiApi.stats(year), [year, mai.rev])
  if (state.status === 'loading') return <Page wide><LoadingState variant="stat" count={4} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState onRetry={retry} /></Page>
  const p = state.data
  const kpi = (key: string) => fmtNumber(p.kpis.find((k) => k.key === key)?.value ?? 0)
  return (
    <StatsPage
      payload={p}
      hero={{ eyebrow: 'Seu ano em séries', summary: `${kpi('episodes')} episódios de ${kpi('series')} séries, em ${kpi('hours')} h de tela` }}
      minYear={p.first_year}
      maxYear={maxYear}
      onYear={setYear}
      today={mai.today}
      heatThresholds={[1, 3, 5, 8]}
      formatDaily={(v) => `${v} ${v === 1 ? 'episódio' : 'episódios'}`}
      emptyHint="Quando houver sessões neste ano, os números aparecem aqui."
      momentsClass="ds-grid-poster"
      renderMoment={(m, i) => <MediaCard key={m.id} cover="poster" title={m.title} subtitle={m.subtitle} image={m.image} icon="series" hue={hueFromName(m.title)} rating={m.rating} index={i} onOpen={() => mai.open(String(m.id))} />}
    />
  )
}
