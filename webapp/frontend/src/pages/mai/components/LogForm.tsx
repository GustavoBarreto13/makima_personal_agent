// Registrar ou corrigir uma sessão: série, temporada e episódios, dia, nota e impressões. Ctrl+Enter salva.

import { useState } from 'react'
import { Button, CancelButton, DatePicker, Field, Input, Modal, NumberInput, RateInput } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { SessionTextField } from '../../kurisu/components/SessionTextField'
import { useMai } from '../context'
import { newDraft, searchSeries, validate, type LogDraft } from '../lib/log'
import { STATUS } from '../lib/status'
import { Poster } from './Poster'

export function LogForm({ initial, onClose }: { initial: LogDraft; onClose: () => void }) {
  const mai = useMai()
  const [d, setD] = useState(initial)
  const [query, setQuery] = useState(initial.seriesId ? '' : initial.title)
  const [error, setError] = useState<{ field: string; message: string } | null>(null)
  const [saving, setSaving] = useState(false)
  const editing = d.logId !== null
  const series = mai.series.find((s) => s.id === d.seriesId) ?? null
  const set = (patch: Partial<LogDraft>) => { setD((cur) => ({ ...cur, ...patch })); setError(null) }
  const err = (field: string) => (error?.field === field ? error.message : null)
  // Campo vazio é "não sei"; não é zero.
  const int = (v: string): number | null => (v === '' ? null : Number(v))

  const found = searchSeries(query, mai.series).slice(0, 30)
  const list = series && !found.includes(series) ? [series, ...found] : found
  const choose = (id: string) => {
    const { seriesId, season, epStart, epEnd } = newDraft(d.date, mai.series.find((s) => s.id === id))
    set({ seriesId, season, epStart, epEnd })
  }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('serie-sessao', d, setD, { item: d.logId, title: (v) => v.review.trim() || 'uma sessão' })
  const submit = async () => {
    const bad = validate(d, mai.today)
    if (bad) { setError(bad); return }
    setSaving(true)
    try { await mai.saveLog(d); kept.done(); onClose() } catch (e) {
      kept.failed(e)
      setError({ field: 'form', message: e instanceof Error ? e.message : 'Não foi possível salvar. Tente de novo.' })
      setSaving(false)
    }
  }

  return (
    <Modal title={editing ? 'Corrigir sessão' : 'Registrar sessão'} size="lg" draft={kept} onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button></>}>
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        {editing
          ? <p className="ma-row-t">{series?.title}</p>
          : (
            <>
              <Field label="Qual série?" error={err('series')} hint={series ? `${series.title} · ${series.status === 'concluida' && !series.is_rewatching ? 'salvar começa a reassistir' : STATUS[series.status].label}` : 'Busque pelo título e toque no pôster.'}>
                {(a) => <Input {...a} value={query} placeholder="Buscar por título ou canal" autoComplete="off" onChange={(e) => setQuery(e.target.value)} />}
              </Field>
              <div className="ma-pick" role="listbox" aria-label="Séries">
                {list.map((s) => (
                  <div key={s.id} className="ma-pick-i" role="option" aria-selected={s.id === d.seriesId}>
                    <Poster title={s.title} src={s.poster_url} selected={s.id === d.seriesId} label={`Escolher ${s.title}`} onOpen={() => choose(s.id)} />
                  </div>
                ))}
              </div>
              {list.length === 0 && <Button icon="add" onClick={() => mai.openAdd(query, true)}>Buscar “{query}” e adicionar</Button>}
            </>
          )}

        <Field label="Episódios" error={err('eps')} hint="Pode deixar vazio, se não lembrar.">
          {() => (
            <div className="ds-inline ma-eprow">
              <span>Temporada</span>
              <NumberInput aria-label="Temporada" min={0} value={d.season ?? ''} onChange={(e) => set({ season: int(e.target.value) })} />
              <span>do episódio</span>
              {/* Mudar o primeiro leva o último junto, quando ele ficaria para trás. */}
              <NumberInput aria-label="Primeiro episódio" min={1} value={d.epStart ?? ''} onChange={(e) => { const n = int(e.target.value); set({ epStart: n, epEnd: n === null || d.epEnd === null || d.epEnd < n ? n : d.epEnd }) }} />
              <span>até</span>
              <NumberInput aria-label="Último episódio" min={1} value={d.epEnd ?? ''} onChange={(e) => set({ epEnd: int(e.target.value) })} />
              <Button size="sm" disabled={d.epEnd === null} onClick={() => set({ epEnd: (d.epEnd ?? 0) + 1 })}>+1</Button>
            </div>
          )}
        </Field>

        <div className="ds-cols2">
          <Field label="Quando?" error={err('date')}>{(a) => <DatePicker {...a} value={d.date} onChange={(date) => set({ date })} />}</Field>
          <Field label="Nota da sessão" hint="Opcional.">
            {() => (
              <div className="ds-inline">
                <RateInput value={d.rating ?? 0} onChange={(v) => set({ rating: v || null })} />
                {d.rating !== null && <Button size="sm" variant="ghost" onClick={() => set({ rating: null })}>Limpar</Button>}
              </div>
            )}
          </Field>
        </div>
        <Field label="Impressões" hint="Opcional.">
          {() => <SessionTextField label="Impressões" value={d.review} placeholder="O que ficou da sessão?" onChange={(review) => set({ review })} onSubmit={() => void submit()} />}
        </Field>
        {err('form') && <p className="ds-errmsg" role="alert">{err('form')}</p>}
      </div>
    </Modal>
  )
}
