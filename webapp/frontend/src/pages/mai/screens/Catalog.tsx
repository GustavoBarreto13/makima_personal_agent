// Catálogo (todas as séries) e Quero assistir (a fila): a mesma coleção, com filtros próprios de cada uma.

import { useEffect, useMemo, useState } from 'react'
import { useCollection } from '../../../design/headless/useCollection'
import { Button, CollectionBody, CollectionMeta, CollectionToolbar, EmptyState, FilterSheet, Page } from '../../../design'
import { SeriesCard, SeriesRow } from '../components/SeriesCard'
import { useMai } from '../context'
import { makeSeriesSchema } from '../lib/schemas'

export function Catalog({ queue = false }: { queue?: boolean }) {
  const mai = useMai()
  const items = useMemo(() => (queue ? mai.series.filter((s) => s.status === 'quero_assistir') : mai.series), [mai.series, queue])
  const schema = useMemo(() => makeSeriesSchema(items, queue ? 'added' : mai.prefs.sort, queue), [items, queue, mai.prefs.sort])
  const c = useCollection(schema, items, { today: mai.today })
  const [filters, setFilters] = useState(false)
  const { topQuery, clearTopQuery, nav, goto } = mai
  const { setQ, clearAll, toggleValue } = c

  // Busca do topo e /catalogo/<situação>: entram como filtro uma vez, e a URL volta ao Catálogo.
  useEffect(() => { if (topQuery && !queue) { setQ(topQuery); clearTopQuery() } }, [topQuery, clearTopQuery, setQ, queue])
  useEffect(() => { if (nav.param && !queue) { clearAll(); toggleValue('status', nav.param); goto('catalog') } }, [nav.param, clearAll, toggleValue, goto, queue])

  const noun: [string, string] = queue ? ['série na fila', 'séries na fila'] : ['série', 'séries']
  const add = <Button icon="add" onClick={() => mai.openAdd()}>Adicionar série</Button>
  return (
    <Page wide className={`ma-dens-${mai.prefs.density}`}>
      <CollectionToolbar schema={schema} c={c} onOpenFilters={() => setFilters(true)} view={mai.prefs.layout} onView={(layout) => mai.setPrefs({ layout })} searchPlaceholder={queue ? 'Buscar na fila' : 'Buscar no catálogo'} extra={add} />
      <CollectionMeta c={c} noun={noun} />
      <CollectionBody
        c={c}
        view={mai.prefs.layout}
        gridClass="ds-grid-poster"
        renderCard={(s, i) => <SeriesCard key={s.id} series={s} index={i} showStatus={!queue} />}
        renderRow={(s) => <SeriesRow key={s.id} series={s} />}
        loading={mai.seriesState.status === 'loading'}
        error={mai.seriesState.status === 'error'}
        onRetry={mai.retrySeries}
        emptyTitle="Nenhuma série com esses filtros"
        firstRun={queue
          ? <EmptyState icon="watchlist" title="A fila está vazia" hint="Guarde aqui o que quer ver um dia. A série sai da fila quando você registra o primeiro episódio." action={add} />
          : <EmptyState icon="series" title="O catálogo está vazio" hint="Adicione a série que você está vendo ou uma que quer ver." action={add} />}
      />
      {filters && <FilterSheet schema={schema} c={c} items={items} onClose={() => setFilters(false)} noun={noun} />}
    </Page>
  )
}
