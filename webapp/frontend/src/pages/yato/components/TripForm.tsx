// Criar uma viagem ou mudar seus dados. Encolher as datas com lugares de fora abre a pergunta: último dia, sem dia ou remover.

import { useEffect, useState } from 'react'
import { diffDays, fmtDate, pluralize } from '../../../design/core/format'
import { Button, CancelButton, DatePicker, Field, Icon, Input, Modal, MoreFields, SegmentedControl, Select, Textarea } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useYato } from '../context'
import { PROFILE_LABEL, STATUS_LABEL, UFS, localDay } from '../lib/trips'
import type { Trip, TripProfile, TripStatus } from '../types'
import { yatoApi, type OrphanAction } from '../yatoApi'

const EMPTY = { city: '', state_uf: '', start_date: '', end_date: '', profile: 'economia' as TripProfile, status: 'planejando' as TripStatus, title: '', notes: '' }
const LEFTOVER: [OrphanAction, string][] = [['move', 'Passar para o último dia'], ['unschedule', 'Guardar sem dia'], ['remove', 'Tirar do roteiro']]

export function TripForm({ trip, onClose }: { trip?: Trip; onClose: () => void }) {
  const yato = useYato()
  const [initial] = useState(() => (trip ? { ...EMPTY, ...trip, title: trip.title ?? '', notes: trip.notes ?? '' } : EMPTY))
  const [f, setF] = useState(initial)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  /** Quantos lugares ficariam fora das novas datas (0 = nada a perguntar). */
  const [leftover, setLeftover] = useState(0)
  /** Dia em que o dossiê da cidade foi checado, se já existe um. */
  const [known, setKnown] = useState('')
  const set = (patch: Partial<typeof EMPTY>) => { setF((cur) => ({ ...cur, ...patch })); setError(null); setLeftover(0) }

  // Cidade já pesquisada antes: avisa. Espera a digitação parar.
  const city = f.city.trim()
  useEffect(() => {
    setKnown('')
    if (trip || !city || !f.state_uf) return
    let live = true
    const timer = setTimeout(() => { yatoApi.getDossier(f.state_uf, city).then((r) => { if (live) setKnown(r.dossier.last_checked_at ? localDay(r.dossier.last_checked_at) : '') }).catch(() => { /* sem dossiê */ }) }, 500)
    return () => { live = false; clearTimeout(timer) }
  }, [trip, city, f.state_uf])

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('viagem', f, setF, { item: trip?.id, title: (v) => v.title.trim() || v.city.trim() || 'uma viagem' })
  const submit = async (orphan_action?: OrphanAction) => {
    if (!city || !f.state_uf) return setError('Diga a cidade e o estado: há muitas cidades com o mesmo nome.')
    if (!f.start_date || !f.end_date) return setError('Escolha a ida e a volta. Dá para mudar depois.')
    if (f.end_date < f.start_date) return setError('A volta não pode ser antes da ida.')
    if (diffDays(f.start_date, f.end_date) > 60) return setError('Mais de 60 dias: divida em duas viagens.')
    const body = { title: f.title.trim() || null, notes: f.notes.trim() || null, start_date: f.start_date, end_date: f.end_date, profile: f.profile }
    setSaving(true)
    if (!trip) {
      const made = await yato.act(() => yatoApi.createTrip({ ...body, city, state_uf: f.state_uf }), 'Viagem criada', (t) => yatoApi.deleteTrip(t.id))
      setSaving(false)
      if (made) { kept.done(); onClose(); yato.goto('trip', made.id) }
      return
    }
    try {
      const r = await yatoApi.updateTrip(trip.id, { ...body, status: f.status, orphan_action })
      // Nada foi gravado ainda: o servidor espera a resposta sobre o que ficou de fora.
      if (r.status === 'orphans_pending') { setLeftover(r.orphan_count); setSaving(false); return }
      await yato.change(trip.id, async () => r, 'Viagem atualizada')
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(e instanceof Error && e.message ? e.message : 'Não foi possível salvar. Tente de novo.'); setSaving(false) }
  }

  return (
    <Modal title={trip ? 'Dados da viagem' : 'Nova viagem'} draft={kept} onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving || leftover > 0} onClick={() => void submit()}>{trip ? 'Salvar' : 'Criar viagem'}</Button></>}>
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        {!trip && (
          <div className="yt-city">
            <Field label="Cidade">{(a) => <Input {...a} value={f.city} autoComplete="off" placeholder="Tiradentes" onChange={(e) => set({ city: e.target.value })} />}</Field>
            <Field label="Estado">{(a) => <Select {...a} value={f.state_uf} onChange={(e) => set({ state_uf: e.target.value })}><option value="">UF</option>{UFS.map((u) => <option key={u}>{u}</option>)}</Select>}</Field>
          </div>
        )}
        {known && <p className="yt-note"><Icon name="check" size={16} /> Esta cidade já tem dossiê de mobilidade, checado em {fmtDate(known)}.</p>}
        <div className="ds-cols2">
          <Field label="Ida">{(a) => <DatePicker {...a} value={f.start_date} onChange={(d) => set({ start_date: d, end_date: f.end_date && f.end_date >= d ? f.end_date : d })} />}</Field>
          <Field label="Volta">{(a) => <DatePicker {...a} value={f.end_date} onChange={(end_date) => set({ end_date })} />}</Field>
        </div>
        {leftover > 0 && (
          <div className="yt-ask" role="group" aria-label="O que fazer com o que ficou de fora">
            <p><b>{pluralize(leftover, 'lugar fica', 'lugares ficam')} fora das novas datas.</b> O que fazer? Dá para desfazer depois.</p>
            <div className="yt-actions">{LEFTOVER.map(([action, label]) => <Button key={action} disabled={saving} onClick={() => void submit(action)}>{label}</Button>)}</div>
          </div>
        )}
        <Field label="Perfil" hint="Muda só as sugestões de conforto.">
          {() => <SegmentedControl label="Perfil" value={f.profile} options={(Object.keys(PROFILE_LABEL) as TripProfile[]).map((value) => ({ value, label: PROFILE_LABEL[value] }))} onChange={(profile) => set({ profile })} />}
        </Field>
        {trip && <Field label="Situação">{(a) => <Select {...a} value={f.status} onChange={(e) => set({ status: e.target.value as TripStatus })}>{Object.entries(STATUS_LABEL).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>}</Field>}
        <MoreFields filled={!!(f.title || f.notes)}>
          <Field label="Nome da viagem" hint="Opcional.">{(a) => <Input {...a} value={f.title} placeholder="Barroco a pé" onChange={(e) => set({ title: e.target.value })} />}</Field>
          <Field label="Anotações" hint="Opcional.">{(a) => <Textarea {...a} rows={2} value={f.notes} onChange={(e) => set({ notes: e.target.value })} />}</Field>
        </MoreFields>
        {error && <p className="ds-errmsg" role="alert">{error}</p>}
      </div>
    </Modal>
  )
}
