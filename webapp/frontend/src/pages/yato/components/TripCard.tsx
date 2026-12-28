// Viagem em cartão e em linha.

import { ListRow, MediaCard, Tag, hueFromName } from '../../../design'
import { useYato } from '../context'
import { STATUS_LABEL, tripName, tripPlace, tripRange, whenText } from '../lib/trips'
import type { Trip } from '../types'

export function TripCard({ trip, index }: { trip: Trip; index?: number }) {
  const yato = useYato()
  return <MediaCard title={tripName(trip)} subtitle={trip.title ? tripPlace(trip) : trip.state_uf} icon="trip" hue={hueFromName(trip.city)} index={index} meta={tripRange(trip)} metaRight={whenText(trip, yato.today) || STATUS_LABEL[trip.status]} onOpen={() => yato.goto('trip', trip.id)} />
}

export function TripRow({ trip }: { trip: Trip }) {
  const yato = useYato()
  return <ListRow title={tripName(trip)} meta={`${tripPlace(trip)} · ${tripRange(trip)}`} icon="trip" hue={hueFromName(trip.city)} trailing={<Tag>{STATUS_LABEL[trip.status]}</Tag>} onOpen={() => yato.goto('trip', trip.id)} />
}
