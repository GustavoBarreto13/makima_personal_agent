// Lugar do roteiro: só o nome é obrigatório. Sem dia, ele fica guardado em "Sem dia" até a hora de encaixar.

import { useState } from 'react'
import { WEEKDAYS_SHORT, fmtDate, parseISODate } from '../../../design/core/format'
import { Button, CancelButton, Chip, Field, Input, Modal, MoneyInput, SegmentedControl, Select, Textarea, TimePicker } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useYato, type PlacePreset } from '../context'
import { MODE, PERIODS, PERIOD_LABEL, hhmm, periodAt, tripDays } from '../lib/trips'
import type { Period, TransportMode, Trip } from '../types'
import { yatoApi, type PlaceBody } from '../yatoApi'

export function PlaceForm({ trip, preset = {}, onClose }: { trip: Trip; preset?: PlacePreset; onClose: () => void }) {
  const yato = useYato()
  const { item } = preset
  const [initial] = useState(() => ({
    title: item?.title ?? preset.title ?? '', day: (item ? item.day_date : preset.day) ?? '', period: item?.period ?? preset.period ?? ('manha' as Period), time: hhmm(item?.start_time ?? null),
    address: item?.address ?? '', mode: item?.transport_mode ?? ('' as TransportMode | ''), cost: item?.cost_estimate ?? null, notes: item?.notes ?? preset.notes ?? '',
  }))
  const [f, setF] = useState(initial)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  // Os campos raros só aparecem quando pedidos, ou quando já têm algo escrito.
  const [more, setMore] = useState(Boolean(item && (item.transport_mode || item.cost_estimate || item.notes)))
  const set = (patch: Partial<typeof f>) => { setF((cur) => ({ ...cur, ...patch })); setError(null) }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('viagem-lugar', f, setF, { item: item?.id, within: trip.id, title: (v) => v.title.trim() || 'um lugar' })
  const submit = async () => {
    const title = f.title.trim()
    if (!title) return setError('Dê um nome ao lugar.')
    const body: PlaceBody = {
      title, day_date: f.day || null, ...(f.day ? { period: f.period } : {}), start_time: (f.day && f.time) || null, address: f.address.trim() || null,
      transport_mode: f.mode || null, cost_estimate: f.cost, notes: f.notes.trim() || null,
    }
    setSaving(true)
    const ok = await yato.change(trip.id, () => (item ? yatoApi.updatePlace(item.id, body) : yatoApi.addPlace(trip.id, body)), item ? `${title}: alterado` : `${title} no roteiro`)
    if (ok) { kept.done(); onClose() } else setSaving(false)
  }

  return (
    <Modal title={item ? 'Editar lugar' : 'Adicionar lugar'} draft={kept} onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button></>}>
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        <Field label="Nome" error={error}>{(a) => <Input {...a} autoFocus value={f.title} autoComplete="off" placeholder="Igreja São Francisco de Assis" onChange={(e) => set({ title: e.target.value })} />}</Field>
        <Field label="Endereço" hint="Opcional. É ele que abre no mapa.">{(a) => <Input {...a} value={f.address} autoComplete="off" placeholder="R. Padre Toledo, 71" onChange={(e) => set({ address: e.target.value })} />}</Field>
        <Field label="Dia">
          {(a) => (
            <Select {...a} value={f.day} onChange={(e) => set({ day: e.target.value })}>
              <option value="">Sem dia por enquanto</option>
              {tripDays(trip).map((d, i) => <option key={d} value={d}>{`Dia ${i + 1} · ${WEEKDAYS_SHORT[parseISODate(d).getDay()]}, ${fmtDate(d)}`}</option>)}
            </Select>
          )}
        </Field>
        {f.day && (
          <>
            <Field label="Período">{() => <SegmentedControl label="Período" value={f.period} options={PERIODS.map((value) => ({ value, label: PERIOD_LABEL[value] }))} onChange={(period) => set({ period })} />}</Field>
            <Field label="Horário" hint="Opcional. Deixe vazio se não estiver confirmado.">
              {(a) => <div className="ds-inline"><TimePicker id={a.id} value={f.time} onChange={(time) => set({ time, period: periodAt(time) })} />{f.time && <Button size="sm" variant="ghost" onClick={() => set({ time: '' })}>Tirar horário</Button>}</div>}
            </Field>
          </>
        )}
        {!more ? <Button variant="ghost" icon="add" onClick={() => setMore(true)}>Como chego, custo e anotações</Button> : (
          <>
            <Field label="Como chego">{() => <div className="yt-actions">{(Object.keys(MODE) as TransportMode[]).map((m) => <Chip key={m} icon={MODE[m].icon} on={f.mode === m} onClick={() => set({ mode: f.mode === m ? '' : m })}>{MODE[m].label}</Chip>)}</div>}</Field>
            <Field label="Custo estimado" hint="Opcional. Não vira gasto na Nami.">{(a) => <MoneyInput {...a} value={f.cost} onChange={(cost) => set({ cost })} />}</Field>
            <Field label="Anotações" hint="Opcional.">{(a) => <Textarea {...a} rows={2} value={f.notes} onChange={(e) => set({ notes: e.target.value })} />}</Field>
          </>
        )}
      </div>
    </Modal>
  )
}
