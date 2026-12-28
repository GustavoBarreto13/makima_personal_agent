// Bloco do modo Viagem: a próxima atividade com o endereço, o gasto e os documentos, tudo do Yato.

import { Button, EmptyState, LoadingState } from '../../../design'
import { fmtMoney, fmtRelative } from '../../../design/core/format'
import { readJSON } from '../../../design/core/ports'
import { webStorage } from '../../../design/headless/web'
import { MapLink } from '../../yato/components/Places'
import { PERIOD_LABEL, hhmm, nextPlace, ongoing, tripName, upcoming, whenText } from '../../yato/lib/trips'
import { yatoApi } from '../../yato/yatoApi'
import { formatClock, useLoad } from '../lib'
import { Failed } from './Line'
import type { BlockProps } from './ProjectBlock'

/** Itens da lista de viagem que são documento ou comprovante. */
const DOCUMENT = /document|passagem|passaporte|reserva|ingresso|voucher|bilhete|\brg\b|\bcnh\b|identidade|seguro/i

/** Viagem da vez, com o que o bloco mostra. Roteiro, gasto e lista falham sozinhos: `null` = não veio. */
async function read(today: string) {
  const { trips } = await yatoApi.listTrips()
  const trip = ongoing(trips, today)[0] ?? upcoming(trips, today)[0]
  if (!trip) return null
  const [plan, budget, list] = await Promise.all([
    yatoApi.listItinerary(trip.id).catch(() => null), yatoApi.getBudget(trip.id).catch(() => null), yatoApi.listChecklist(trip.id).catch(() => null),
  ])
  return { trip, plan, budget, documents: list?.items.filter((i) => DOCUMENT.test(`${i.category ?? ''} ${i.label}`)) ?? null }
}

export function TripBlock({ go, hide, today }: BlockProps & { today: string }) {
  const { state, retry } = useLoad(() => read(today))
  if (state.status === 'loading') return <LoadingState variant="row" count={3} />
  if (state.status === 'error') return <Failed text="A viagem não carregou agora." onRetry={retry} />
  if (!state.data) {
    return <EmptyState icon="trip" title="Nenhuma viagem marcada" hint="Quando houver uma, a próxima parada e os gastos aparecem aqui."
      action={<Button variant="primary" icon="add" onClick={() => go('/yato?registrar=1')}>Criar viagem</Button>} />
  }
  const { trip, plan, budget, documents } = state.data
  const next = plan && nextPlace(plan, today, formatClock(new Date()))
  const when = next && [next.day_date && next.day_date !== today ? fmtRelative(next.day_date, today) : null, hhmm(next.start_time) || (next.period && PERIOD_LABEL[next.period].toLowerCase())].filter(Boolean).join(', ')
  const money = fmtMoney(budget?.total_actual ?? 0, { mask: hide || readJSON(webStorage, 'ds:prefs:nami', { hide: false }).hide })
  const href = `/yato/viagem/${trip.id}`
  return (
    <div className="mk-block">
      <p>{[hide ? 'Viagem' : tripName(trip), whenText(trip, today)].filter(Boolean).join(' · ')}</p>
      {plan === null ? <Failed text="O roteiro não carregou agora." onRetry={retry} /> : (
        <div className="mk-now">
          <h3>{hide ? 'Detalhes ocultos' : next ? next.title : 'Nada marcado no roteiro'}</h3>
          {next && !hide && <p>{[when, next.address].filter(Boolean).join(' · ')}</p>}
          {next?.address && !hide && <MapLink place={next} big />}
        </div>
      )}
      <ul className="mk-rows">
        {budget && <li><button type="button" className="mk-t" onClick={() => go(href)}><b>Gasto até agora: {money}</b></button></li>}
        {documents && documents.length > 0 && <li><button type="button" className="mk-t" onClick={() => go(href)}><b>Documentos</b><span>{hide ? 'Detalhes ocultos' : documents.map((d) => d.label).join(', ')}</span></button></li>}
      </ul>
      <Button size="sm" icon="trip" onClick={() => go(href)}>Abrir viagem</Button>
    </div>
  )
}
