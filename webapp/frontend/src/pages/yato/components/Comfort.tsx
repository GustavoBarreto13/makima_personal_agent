// Poltrona do trecho: quanto tempo de viagem, se passa a noite, e o que compensa pagar a mais.

import { useState } from 'react'
import { Field, NumberInput, SectionHeader, Tag, Toggle } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import type { ComfortClass, Trip } from '../types'
import { yatoApi } from '../yatoApi'

const CLASSES: [ComfortClass, string, string][] = [
  ['convencional', 'Convencional', '45°'], ['executivo', 'Executivo', '130 a 140°'], ['semi_leito', 'Semi-leito', '135 a 145°'], ['leito', 'Leito', '150 a 160°'], ['leito_cama', 'Leito-cama', '180°'],
]
const ROI: Record<string, string> = { transfer_privativo: 'Transfer privativo na chegada', upgrade_hospedagem: 'Hospedagem mais bem localizada', passeio_privativo: 'Passeio privativo', executiva_domestica: 'Executiva em voo doméstico' }

export function Comfort({ trip }: { trip: Trip }) {
  const [hours, setHours] = useState('8')
  const [night, setNight] = useState(false)
  const n = Math.min(72, Math.max(0.5, Number(hours) || 1))
  const { state } = useLoad(async () => {
    // Com app de corrida confirmado na cidade, transfer privativo deixa de ser prioridade.
    const checks = await yatoApi.getDossier(trip.state_uf, trip.city).then((r) => r.checks).catch(() => [])
    const has_ride_app = checks.some((c) => ['uber', '99', 'indrive'].includes(c.check_key) && c.verdict === 'confirmado')
    return yatoApi.getComfort({ hours: n, night, profile: trip.profile, has_ride_app })
  }, [n, night, trip.id, trip.profile])
  const best = state.status === 'ok' ? state.data.recommended_class : null
  return (
    <section className="ds-panel ds-card" aria-labelledby="yt-conforto">
      <SectionHeader title="Qual poltrona compensa" id="yt-conforto" />
      <div className="ds-inline yt-comfort">
        <Field label="Horas de viagem">{(a) => <NumberInput {...a} min={0.5} max={72} step={0.5} value={hours} onChange={(e) => setHours(e.target.value)} />}</Field>
        <div className="ds-inline"><Toggle label="Passa a noite" checked={night} onChange={setNight} /><span>Passa a noite</span></div>
      </div>
      <ul className="yt-classes" aria-live="polite">
        {CLASSES.map(([id, name, angle]) => <li key={id} className={id === best ? 'yt-best' : undefined}><b>{name}</b><span>{angle}</span>{id === best && <Tag pr>Compensa</Tag>}</li>)}
      </ul>
      {state.status === 'ok' && (
        <>
          <p>{state.data.rationale}</p>
          {state.data.roi_queue.length > 0 && <p className="ds-hint">Se sobrar dinheiro, nesta ordem: {state.data.roi_queue.map((r) => ROI[r] ?? r).join(', ')}.</p>}
        </>
      )}
      {state.status === 'error' && <p className="ds-hint">A sugestão não carregou agora.</p>}
    </section>
  )
}
