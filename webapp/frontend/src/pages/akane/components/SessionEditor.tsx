// Editar uma sessão do diário: data, nota, onde, com quem, etiquetas e resenha.

import { useState } from 'react'
import { Button, CancelButton, DatePicker, Field, Modal, MoreFields, PersonPicker, RateInput, TagInput, type PersonOption } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { toast } from '../../../design/headless/toast'
import { komiApi } from '../../komi/komiApi'
import { SessionTextField } from '../../kurisu/components/SessionTextField'
import { akaneApi } from '../akaneApi'
import { useAkane } from '../context'
import { undoWith } from '../lib/undo'
import type { DiaryEntry } from '../types'
import { PlacePicker } from './PlacePicker'

// Modal de edição. Cada campo tem seu estado local; só grava quando o usuário clica em Salvar.
export function SessionEditor({ entry, onClose }: { entry: DiaryEntry; onClose: () => void }) {
  const akane = useAkane()
  // Cada campo começa com o valor atual da sessão; só vai ao servidor no Salvar.
  const [date, setDate] = useState(entry.watched_date)
  const [rating, setRating] = useState<number | null>(entry.rating)
  const [review, setReview] = useState(entry.review ?? '')
  const [tags, setTags] = useState(entry.tags)
  const [place, setPlace] = useState<string | null>(entry.watch_location?.id ?? null)
  const [people, setPeople] = useState<PersonOption[]>(entry.companions)
  // `error` mostra a mensagem junto do campo certo (data) ou no rodapé; `saving` trava o botão durante a gravação.
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)


  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('sessao-filme', { date, rating, review, tags, place, people }, (v) => { setDate(v.date); setRating(v.rating); setReview(v.review); setTags(v.tags); setPlace(v.place); setPeople(v.people) }, { item: entry.id, title: () => 'mudanças nesta sessão' })
  // Valida a data (obrigatória e nunca no futuro), grava e recarrega o diário; em erro, mostra a mensagem e deixa tentar de novo.
  const save = async () => {
    if (!date) { setError('Escolha a data.'); return }
    if (date > akane.today) { setError('A data não pode ser no futuro.'); return }
    setSaving(true)
    try {
      const { previous } = await akaneApi.updateDiaryEntry(entry.id, {
        watched_date: date, ...(rating ? { rating } : {}), review, tags, companion_ids: people.map((p) => p.id), watch_location_id: place,
      })
      akane.reload()
      toast('Sessão atualizada', {
        tone: 'success',
        // Com `previous`, o servidor devolve tudo como era. Sem ele (gravado sem internet), manda os valores antigos.
        undo: undoWith(() => (previous ? akaneApi.undoDiaryEdit(entry.id, previous) : akaneApi.updateDiaryEntry(entry.id, {
          watched_date: entry.watched_date, ...(entry.rating ? { rating: entry.rating } : {}), review: entry.review ?? '', tags: entry.tags,
          companion_ids: entry.companions.map((p) => p.id), watch_location_id: entry.watch_location?.id ?? null,
        })), akane.reload),
      })
      kept.done()
      onClose()
    } catch (e) {
      kept.failed(e)
      setError(e instanceof Error ? e.message : 'Não foi possível salvar.')
      setSaving(false)
    }
  }

  return (
    <Modal
      title={`Editar sessão · ${entry.movie_title ?? 'Filme'}`}
      draft={kept}
      onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" disabled={saving} onClick={() => void save()}>Salvar</Button></>}
    >
      {/* Campos do formulário, empilhados; data e nota lado a lado. */}
      <div className="ds-stack">
        <div className="ds-cols2">
          <Field label="Data" error={error?.includes('data') ? error : null}>{(a) => <DatePicker {...a} value={date} onChange={(v) => { setDate(v); setError(null) }} />}</Field>
          <Field label="Nota">{() => <RateInput value={rating ?? 0} onChange={(v) => setRating(v || null)} />}</Field>
        </div>
        <MoreFields filled={!!place || people.length > 0 || tags.length > 0}>
          <Field label="Onde assisti">
            {(a) => <PlacePicker id={a.id} value={place} onChange={setPlace} known={entry.watch_location ? [entry.watch_location] : []} />}
          </Field>
          <Field label="Com quem">
            {(a) => (
              <PersonPicker
                id={a.id}
                value={people}
                onChange={setPeople}
                // Busca pessoas na Komi; `onCreate` cadastra uma nova na hora se o nome não existir.
                search={async (q) => (await komiApi.search(q)).matches.map((m) => ({ id: m.id, name: m.name, hint: m.relationship }))}
                onCreate={async (name) => ({ id: (await komiApi.create({ name })).id, name })}
              />
            )}
          </Field>
          <Field label="Etiquetas">{(a) => <TagInput id={a.id} value={tags} onChange={setTags} />}</Field>
        </MoreFields>
        <Field label="Resenha">{() => <SessionTextField size="roomy" label="Resenha" value={review} onChange={setReview} />}</Field>
        {error && !error.includes('data') && <p className="ds-errmsg" role="alert">{error}</p>}
      </div>
    </Modal>
  )
}
