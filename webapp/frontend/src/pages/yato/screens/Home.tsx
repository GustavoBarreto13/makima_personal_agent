// Início: em viagem, o que vem agora com o mapa à mão; fora dela, a próxima viagem e até 3 pendências.

import { useEffect, useState } from 'react'
import { fmtRelative, pluralize } from '../../../design/core/format'
import { Button, EmptyState, ErrorState, Hero, LoadingState, Page, ProgressBar, QuickCapture, SectionHeader, hueFromName, type CaptureLegendItem } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import { MapLink, PlaceRow } from '../components/Places'
import { TripCard } from '../components/TripCard'
import { useYato } from '../context'
import { draftFromCapture, expenseParser } from '../lib/expense'
import { PERIOD_LABEL, hhmm, nextPlace, ongoing, periodAt, tripDays, tripName, tripPlace, tripRange, upcoming, whenText } from '../lib/trips'
import type { Trip } from '../types'
import { yatoApi } from '../yatoApi'
import { CheckRow } from './Checklist'

const LEGEND: CaptureLegendItem[] = [{ kind: 'amount', sample: '45 · R$ 12,50' }, { kind: 'date', sample: 'ontem · sexta' }]

/** Hora local "14:05", conferida a cada minuto para a próxima atividade andar sozinha. */
function useNow(): string {
  const read = () => { const d = new Date(); return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}` }
  const [now, setNow] = useState(read)
  useEffect(() => { const t = setInterval(() => setNow(read()), 60_000); return () => clearInterval(t) }, [])
  return now
}

function Travelling({ trip }: { trip: Trip }) {
  const yato = useYato()
  const now = useNow()
  const { state, retry } = useLoad(() => yatoApi.listItinerary(trip.id), [trip.id, yato.rev])
  if (state.status === 'loading') return <LoadingState variant="card" count={2} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const next = nextPlace(state.data, yato.today, now)
  const today = state.data.days.find((d) => d.day_date === yato.today)?.items ?? []
  const day = tripDays(trip).includes(yato.today) ? yato.today : null
  const when = next && [next.day_date !== yato.today && next.day_date ? fmtRelative(next.day_date, yato.today) : null, hhmm(next.start_time) || (next.period && PERIOD_LABEL[next.period].toLowerCase())].filter(Boolean).join(', ')
  return (
    <>
      <Hero
        eyebrow={[tripName(trip), whenText(trip, yato.today)].filter(Boolean).join(' · ')}
        eyebrowIcon="trip"
        title={next ? next.title : 'O resto do dia é livre'}
        tone={{ hue: hueFromName(trip.city) }}
        meta={<p className="yt-now">{next ? [when, next.address].filter(Boolean).join(' · ') : 'Nada mais marcado no roteiro. Dá para só andar por aí.'}</p>}
        actions={<>{next && <MapLink place={next} big />}<Button variant={next?.address ? 'ghost' : 'primary'} icon="place" onClick={() => yato.openPlace(trip, { day, period: periodAt(now) })}>Adicionar lugar</Button><Button variant="ghost" icon="days" onClick={() => yato.goto('trip', trip.id)}>Ver roteiro</Button></>}
      />
      <section aria-labelledby="yt-gasto">
        <SectionHeader title="Gastei" id="yt-gasto" />
        <QuickCapture
          parser={expenseParser}
          label="Registrar gasto em uma linha"
          placeholder="Ex.: Almoço 45"
          examples={['Almoço 45', 'Uber 18,50', 'Ingresso do museu 20 ontem']}
          legend={LEGEND}
          today={yato.today}
          // Sempre passa pelo formulário já preenchido: é dinheiro de verdade, e a conta precisa ser conferida.
          onSubmit={(r) => yato.openExpense(trip, draftFromCapture(r, yato.today))}
          onExpand={(r) => yato.openExpense(trip, draftFromCapture(r, yato.today))}
        />
      </section>
      {today.length > 0 && (
        <section aria-labelledby="yt-hoje">
          <SectionHeader title="Hoje" id="yt-hoje" />
          <div className="ds-list">{today.map((p) => <PlaceRow key={p.id} trip={trip} place={p} />)}</div>
        </section>
      )}
    </>
  )
}

function Preparing({ trip }: { trip: Trip }) {
  const yato = useYato()
  const { state, retry } = useLoad(async () => {
    const [ready, items] = await Promise.all([yatoApi.getReadiness(trip.id), yatoApi.listChecklist(trip.id, false).then((r) => r.items)])
    return { ready, items }
  }, [trip.id, yato.rev])
  const data = state.status === 'ok' ? state.data : null
  return (
    <>
      <Hero
        eyebrow={whenText(trip, yato.today) || 'Próxima viagem'}
        eyebrowIcon="trip"
        title={tripName(trip)}
        tone={{ hue: hueFromName(trip.city) }}
        meta={<p className="yt-now">{tripPlace(trip)} · {tripRange(trip)}</p>}
        actions={<><Button variant="primary" icon="days" onClick={() => yato.goto('trip', trip.id)}>Ver roteiro</Button><Button variant="ghost" icon="place" onClick={() => yato.openPlace(trip)}>Adicionar lugar</Button></>}
      />
      {state.status === 'loading' && <LoadingState count={3} />}
      {state.status === 'error' && <ErrorState onRetry={retry} />}
      {data && (
        <section className="ds-panel ds-card" aria-labelledby="yt-preparo">
          <SectionHeader title="Preparação" id="yt-preparo" action={<Button size="sm" variant="ghost" iconRight="right" onClick={() => yato.goto('checklist', trip.id)}>Ver a lista</Button>} />
          <div className="yt-prog"><ProgressBar value={data.ready.readiness_pct} label={`${data.ready.readiness_pct}% pronto`} /><span className="ds-mono">{data.ready.readiness_pct}%</span></div>
          {/* No máximo três: a lista inteira fica a um toque. */}
          {data.items.length > 0 ? <div className="ds-list">{data.items.slice(0, 3).map((i) => <CheckRow key={i.id} trip={trip} item={i} />)}</div> : <p className="ds-hint">Nada pendente na lista.</p>}
          {data.ready.dossier_pending > 0 && <Button variant="ghost" icon="car" onClick={() => yato.goto('arrive', trip.id)}>Como me locomover: {pluralize(data.ready.dossier_pending, 'passo', 'passos')} de poucos minutos</Button>}
        </section>
      )}
    </>
  )
}

export function Home() {
  const yato = useYato()
  if (yato.tripsState.status === 'loading') return <Page><LoadingState variant="card" count={3} /></Page>
  if (yato.tripsState.status === 'error') return <Page><ErrorState onRetry={yato.retryTrips} /></Page>
  const now = ongoing(yato.trips, yato.today)
  const next = upcoming(yato.trips, yato.today)
  const main = now[0] ?? next[0]
  const others = [...now.slice(1), ...next.filter((t) => t !== main)].slice(0, 3)
  return (
    <Page>
      {now[0] ? <Travelling trip={now[0]} /> : next[0] ? <Preparing trip={next[0]} /> : (
        <EmptyState icon="trip" title="Nenhuma viagem marcada" hint="Basta a cidade e as datas para começar." action={<Button variant="primary" icon="add" onClick={() => yato.openTripForm()}>Nova viagem</Button>} />
      )}
      {others.length > 0 && (
        <section aria-labelledby="yt-outras">
          <SectionHeader title={now.length > 1 ? 'Também em viagem ou marcadas' : 'Depois'} id="yt-outras" action={<Button size="sm" variant="ghost" iconRight="right" onClick={() => yato.goto('trips')}>Ver todas</Button>} />
          <div className="ds-grid">{others.map((t, i) => <TripCard key={t.id} trip={t} index={i} />)}</div>
        </section>
      )}
    </Page>
  )
}
