// Aba Roteiro: um cartão por dia, com manhã, tarde e noite, e os lugares ainda sem dia.

import { WEEKDAYS_LONG, fmtDate, fmtMoney, parseISODate } from '../../../design/core/format'
import { Button, IconButton, SectionHeader, Tag } from '../../../design'
import { PlaceRow } from '../components/Places'
import { useYato } from '../context'
import { PERIODS, PERIOD_LABEL, tripDays } from '../lib/trips'
import type { Itinerary, Trip } from '../types'

export function Plan({ trip, itinerary }: { trip: Trip; itinerary: Itinerary }) {
  const yato = useYato()
  const byDay = new Map(itinerary.days.map((d) => [d.day_date, d.items]))
  return (
    <div className="yt-days">
      {itinerary.unscheduled.length > 0 && (
        <section className="ds-panel ds-card" aria-labelledby="yt-solto">
          <SectionHeader title="Sem dia" id="yt-solto" mono={itinerary.unscheduled.length} />
          <p className="ds-hint">Lugares guardados. Toque em um para escolher o dia.</p>
          <div className="ds-list">{itinerary.unscheduled.map((p) => <PlaceRow key={p.id} trip={trip} place={p} />)}</div>
        </section>
      )}
      {tripDays(trip).map((day, i) => {
        const items = byDay.get(day) ?? []
        const cost = items.reduce((sum, p) => sum + (p.cost_estimate ?? 0), 0)
        return (
          <section key={day} className="ds-panel ds-card" aria-labelledby={`yt-${day}`}>
            {/* Número, dia da semana e data na mesma linha, para o dia ocupar pouco. */}
            <div className="yt-dayhead">
              <h3 id={`yt-${day}`}>Dia {i + 1} <small>{WEEKDAYS_LONG[parseISODate(day).getDay()]}, {fmtDate(day)}</small></h3>
              {day === yato.today && <Tag pr>Hoje</Tag>}
              {cost > 0 && <span className="ds-mono">{fmtMoney(cost)}</span>}
              <IconButton icon="add" label={`Adicionar lugar no dia ${i + 1}`} onClick={() => yato.openPlace(trip, { day })} />
            </div>
            {PERIODS.map((period) => {
              const here = items.filter((p) => (p.period ?? 'manha') === period)
              return here.length > 0 && (
                <div key={period}>
                  <div className="yt-period">{PERIOD_LABEL[period]}</div>
                  <div className="ds-list">{here.map((p) => <PlaceRow key={p.id} trip={trip} place={p} />)}</div>
                </div>
              )
            })}
            {items.length === 0 && <Button variant="ghost" icon="add" onClick={() => yato.openPlace(trip, { day })}>Dia livre. Adicionar lugar</Button>}
          </section>
        )
      })}
    </div>
  )
}
