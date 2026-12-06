// Estatísticas do Caderno: o ano em notas. Tudo vem do backend no contrato StatsPayload (GET /api/kurisu/stats):
// notas e palavras escritas, dias com atividade, notas órfãs e as mais linkadas. O que veio do espelho Git não conta
// como escrita (importar o vault não é escrever).

import { useState } from 'react'
import { ErrorState, LoadingState, Page, StatsPage } from '../../../design'
import { fmtNumber } from '../../../design/core/format'
import { useKurisu } from '../context'
import { kurisuApi } from '../kurisuApi'
import { useLoad } from '../lib/useLoad'

export function Stats() {
  const k = useKurisu()
  const maxYear = Number(k.today.slice(0, 4))
  const [year, setYear] = useState(maxYear)
  const { state, retry } = useLoad(() => kurisuApi.stats(year, k.prefs.space), [year, k.rev, k.prefs.space])

  if (state.status === 'loading') return <Page wide><LoadingState variant="stat" count={4} /></Page>
  if (state.status === 'error') return <Page wide><ErrorState onRetry={retry} /></Page>

  const p = state.data
  const kpi = (key: string) => p.kpis.find((x) => x.key === key)?.value ?? 0
  const notes = kpi('notes_created')
  const orphans = kpi('orphans')

  const summary = (
    <>
      <span>{fmtNumber(notes)} {notes === 1 ? 'nota escrita' : 'notas escritas'}</span>
      <span>·</span>
      <span>{fmtNumber(kpi('words'))} palavras</span>
      {orphans > 0 && <><span>·</span><span>{fmtNumber(orphans)} {orphans === 1 ? 'nota órfã' : 'notas órfãs'}</span></>}
    </>
  )

  return (
    <StatsPage
      payload={p}
      hero={{ eyebrow: 'Seu ano em notas', summary }}
      minYear={p.first_year}
      maxYear={maxYear}
      onYear={setYear}
      today={k.today}
      // Quantas notas criadas ou editadas num dia: 1–2, 3–5, 6–9 e 10 ou mais.
      heatThresholds={[1, 3, 6, 10]}
      formatDaily={(v) => `${v} ${v === 1 ? 'nota' : 'notas'}`}
      heatmapTitle="Dias escrevendo"
      monthlyTitle="Notas criadas ou editadas por mês"
      emptyHint="Escreva uma nota neste ano para ver as estatísticas."
    />
  )
}
