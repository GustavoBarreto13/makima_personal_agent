// Linha de um lugar do roteiro: hora, nome, endereço, o botão do mapa e o menu de ações.

import { useState } from 'react'
import { fmtMoney } from '../../../design/core/format'
import { Icon, IconButton, Menu } from '../../../design'
import { useYato } from '../context'
import { MODE, hhmm, mapUrl } from '../lib/trips'
import type { ItineraryItem, Trip } from '../types'
import { yatoApi } from '../yatoApi'

/** Abre o endereço no mapa. Sem endereço, não existe botão. O mapa só recebe o endereço, e só no toque. */
export function MapLink({ place, big }: { place: ItineraryItem; big?: boolean }) {
  if (!place.address?.trim()) return null
  return (
    <a className={big ? 'ds-btn ds-primary' : 'ds-iconbtn'} href={mapUrl(place.address)} target="_blank" rel="noopener noreferrer" aria-label={big ? undefined : `Abrir mapa: ${place.title}`} title="Abrir mapa">
      <Icon name="place" size={big ? 16 : 18} />{big && <span className="ds-lbl">Abrir mapa</span>}
    </a>
  )
}

export function PlaceRow({ trip, place }: { trip: Trip; place: ItineraryItem }) {
  const yato = useYato()
  const [menu, setMenu] = useState(false)
  const mode = place.transport_mode ? MODE[place.transport_mode] : null
  const edit = () => yato.openPlace(trip, { item: place })
  const remove = () => { void yato.act(() => yatoApi.deletePlace(place.id), `${place.title} saiu do roteiro`, () => yatoApi.restorePlace(place.id)) }
  const unschedule = () => { void yato.change(trip.id, () => yatoApi.updatePlace(place.id, { day_date: null }), `${place.title} guardado sem dia`) }
  return (
    <div className="ds-lrow yt-place">
      {place.start_time ? <span className="yt-time">{hhmm(place.start_time)}</span> : <span className="ds-lead"><Icon name={mode?.icon ?? 'place'} size={18} /></span>}
      <button type="button" className="yt-link ds-t" onClick={edit}>
        <b>{place.title}</b>
        <span>{[place.address, mode?.label, place.cost_estimate ? fmtMoney(place.cost_estimate) : null].filter(Boolean).join(' · ') || 'Sem endereço'}</span>
        {place.notes && <span>{place.notes}</span>}
      </button>
      <MapLink place={place} />
      <span className="yt-menu">
        <IconButton icon="more" label={`Ações de ${place.title}`} onClick={() => setMenu((v) => !v)} />
        {menu && <Menu label={`Ações de ${place.title}`} onClose={() => setMenu(false)} items={[
          { id: 'edit', label: 'Editar', icon: 'edit', onSelect: edit },
          ...(place.day_date ? [{ id: 'free', label: 'Deixar sem dia', icon: 'days' as const, onSelect: unschedule }] : []),
          { id: 'remove', label: 'Tirar do roteiro', icon: 'delete', onSelect: remove },
        ]} />}
      </span>
    </div>
  )
}
