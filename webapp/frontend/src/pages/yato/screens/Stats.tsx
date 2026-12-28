// Estatísticas: o ano em viagens. Os números vêm prontos de agents/yato/tools_stats.py.

import { useState } from 'react'
import { fmtNumber, pluralize } from '../../../design/core/format'
import { ErrorState, LoadingState, MediaCard, Page, StatsPage, hueFromName } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import { useYato } from '../context'
import { yatoApi } from '../yatoApi'

export function Stats() {
  const yato = useYato()
  const maxYear = Number(yato.today.slice(0, 4))
  const [year, setYear] = useState(maxYear)
  const { state, retry } = useLoad(() => yatoApi.stats(year), [year, yato.rev])
  if (state.status === 'loading') return <Page wide><LoadingState variant="stat" count={4} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState onRetry={retry} /></Page>
  const p = state.data
  const kpi = (key: string) => p.kpis.find((k) => k.key === key)?.value ?? 0
  return (
    <StatsPage
      payload={p}
      hero={{ eyebrow: 'Seu ano em viagens', summary: `${fmtNumber(kpi('days'))} dias fora de casa, em ${pluralize(kpi('cities'), 'cidade', 'cidades')}` }}
      minYear={p.first_year}
      maxYear={maxYear}
      onYear={setYear}
      today={yato.today}
      heatmapTitle="Dias viajando"
      monthlyTitle="Dias por mês"
      formatDaily={(v) => (v ? 'viajando' : 'em casa')}
      // Menos viagens que no ano passado não é notícia ruim: sem comparação.
      compare={false}
      emptyHint="Viagens que já aconteceram neste ano aparecem aqui."
      renderMoment={(m, i) => <MediaCard key={m.id} title={m.title} subtitle={m.subtitle} icon="trip" hue={hueFromName(m.title)} index={i} onOpen={() => yato.goto('trip', String(m.id))} />}
    />
  )
}
