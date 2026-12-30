// Todas as viagens, com busca, filtros, agrupamento e ordem.

import { useEffect, useMemo } from 'react'
import { useCollection } from '../../../design/headless/useCollection'
import { Button, CollectionBody, CollectionLayout, EmptyState, Page } from '../../../design'
import { TripCard, TripRow } from '../components/TripCard'
import { useYato } from '../context'
import { makeTripsSchema } from '../lib/schemas'

const NOUN: [string, string] = ['viagem', 'viagens']

export function Trips() {
  const yato = useYato()
  const schema = useMemo(() => makeTripsSchema(yato.trips), [yato.trips])
  const c = useCollection(schema, yato.trips, { today: yato.today })
  const { topQuery, clearTopQuery } = yato
  const { setQ } = c
  // Busca do topo: entra uma vez no filtro da lista.
  useEffect(() => { if (topQuery) { setQ(topQuery); clearTopQuery() } }, [topQuery, clearTopQuery, setQ])
  const add = <Button icon="add" onClick={() => yato.openTripForm()}>Nova viagem</Button>
  return (
    <Page wide>
      <CollectionLayout schema={schema} c={c} items={yato.trips} noun={NOUN} view={yato.prefs.layout} onView={(layout) => yato.setPrefs({ layout })} searchPlaceholder="Buscar viagem" extra={add}>
        <CollectionBody
          c={c}
          view={yato.prefs.layout}
          renderCard={(t, i) => <TripCard key={t.id} trip={t} index={i} />}
          renderRow={(t) => <TripRow key={t.id} trip={t} />}
          loading={yato.tripsState.status === 'loading'}
          error={yato.tripsState.status === 'error'}
          onRetry={yato.retryTrips}
          emptyTitle="Nenhuma viagem com esses filtros"
          firstRun={<EmptyState icon="trip" title="Nenhuma viagem ainda" hint="Basta a cidade e as datas. O resto pode ficar para depois." action={add} />}
        />
      </CollectionLayout>
    </Page>
  )
}
