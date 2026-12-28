// Página da viagem: Roteiro, Orçamento, Checklist e Como me locomover, cada aba com endereço próprio.

import { useState } from 'react'
import { pluralize } from '../../../design/core/format'
import { Button, DetailPage, EmptyState, ErrorState, Icon, IconButton, LoadingState, Menu, Page, Select, Tag, hueFromName } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import { Comfort } from '../components/Comfort'
import { Dossier } from '../components/Dossier'
import { useYato } from '../context'
import { PROFILE_LABEL, STATUS_LABEL, defaultTrip, tripDays, tripName, tripPlace, tripRange, whenText } from '../lib/trips'
import type { Trip, TripStatus, YatoView } from '../types'
import { yatoApi } from '../yatoApi'
import { Budget } from './Budget'
import { Checklist } from './Checklist'
import { Plan } from './Plan'

function PlanTab({ trip }: { trip: Trip }) {
  const yato = useYato()
  const { state, retry } = useLoad(() => yatoApi.listItinerary(trip.id), [trip.id, yato.rev])
  if (state.status === 'loading') return <LoadingState variant="card" count={2} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  return <Plan trip={trip} itinerary={state.data} />
}

export function TripPage({ id }: { id: string | null }) {
  const yato = useYato()
  const [menu, setMenu] = useState(false)
  if (yato.tripsState.status === 'loading') return <Page><LoadingState variant="card" count={2} /></Page>
  if (yato.tripsState.status === 'error') return <Page><ErrorState onRetry={yato.retryTrips} /></Page>
  // Endereço antigo sem id (/yato/orcamento): vale a viagem da vez.
  const trip = id ? yato.trips.find((t) => t.id === id) : defaultTrip(yato.trips, yato.today)
  if (!trip) {
    return (
      <Page>
        {id
          ? <EmptyState icon="trip" title="Esta viagem não está aqui" hint="Ela pode ter sido excluída." action={<Button onClick={() => yato.goto('trips')}>Ver viagens</Button>} />
          : <EmptyState icon="trip" title="Nenhuma viagem ainda" hint="Crie a primeira e o roteiro, o orçamento e a lista aparecem aqui." action={<Button variant="primary" icon="add" onClick={() => yato.openTripForm()}>Nova viagem</Button>} />}
      </Page>
    )
  }
  const remove = async () => {
    if (await yato.act(() => yatoApi.deleteTrip(trip.id), `${tripName(trip)} excluída. Os gastos continuam na Nami`, () => yatoApi.restoreTrip(trip.id))) yato.goto('trips')
  }
  const when = whenText(trip, yato.today)
  return (
    <Page>
      <DetailPage
        backLabel="Viagens"
        onBack={() => yato.goto('trips')}
        title={tripName(trip)}
        subtitle={[tripPlace(trip), tripRange(trip), pluralize(tripDays(trip).length, 'dia', 'dias')].join(' · ')}
        chips={<>{when && trip.status !== 'cancelada' && trip.status !== 'concluida' && <Tag pr><Icon name="calendar" size={12} /> {when}</Tag>}<Tag>{PROFILE_LABEL[trip.profile]}</Tag></>}
        icon="trip"
        hue={hueFromName(trip.city)}
        tab={yato.nav.view}
        onTab={(tab) => yato.goto(tab as YatoView, trip.id)}
        actions={
          <span className="yt-actions">
            <Button icon="place" onClick={() => yato.openPlace(trip)}>Adicionar lugar</Button>
            <Button icon="money" onClick={() => yato.openExpense(trip)}>Registrar gasto</Button>
            <Select className="yt-select" aria-label="Situação da viagem" value={trip.status} onChange={(e) => { const status = e.target.value as TripStatus; void yato.change(trip.id, async () => { const r = await yatoApi.updateTrip(trip.id, { status }); if (r.status !== 'ok') throw new Error(r.message); return r }, `${tripName(trip)}: ${STATUS_LABEL[status].toLowerCase()}`) }}>
              {Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </Select>
            <span className="yt-menu">
              <IconButton icon="more" label="Mais ações da viagem" onClick={() => setMenu((v) => !v)} />
              {menu && <Menu label="Ações da viagem" onClose={() => setMenu(false)} items={[
                { id: 'edit', label: 'Mudar datas e dados', icon: 'edit', onSelect: () => yato.openTripForm(trip) },
                { id: 'delete', label: 'Excluir viagem', icon: 'delete', onSelect: () => { void remove() } },
              ]} />}
            </span>
          </span>
        }
        tabs={[
          { id: 'trip', label: 'Roteiro', content: <>{trip.notes && <p className="yt-note"><Icon name="pen" size={16} /> {trip.notes}</p>}<PlanTab trip={trip} /></> },
          { id: 'budget', label: 'Orçamento', content: <Budget trip={trip} /> },
          { id: 'checklist', label: 'Checklist', content: <Checklist trip={trip} /> },
          { id: 'arrive', label: 'Locomoção', content: <div className="ds-stack"><Dossier uf={trip.state_uf} city={trip.city} /><Comfort trip={trip} /></div> },
        ]}
      />
    </Page>
  )
}
