// Editar uma sessão de leitura: onde parou (página, capítulo ou volume, conforme o livro), dia e a nota do dia
// (o EditLogModal do shell antigo). O servidor recalcula o avanço a partir da posição nova.

import { useState } from 'react'
import { Button, CancelButton, DatePicker, Field, Modal, NumberInput } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { SessionTextField } from '../../kurisu/components/SessionTextField'
import { toast } from '../../../design/headless/toast'
import { useFrieren } from '../context'
import { frierenApi } from '../frierenApi'
import { undoAction, undoOf } from '../lib/submit'
import { stoppedLabel } from '../lib/units'
import type { Session } from '../types'

export function SessionEditor({ session, onClose }: { session: Session; onClose: () => void }) {
  const frieren = useFrieren()
  // Estado local do formulário, começando pelos valores atuais da sessão; `page` é null enquanto o campo está vazio.
  const [page, setPage] = useState<number | null>(session.page)
  const [date, setDate] = useState(session.date)
  const [note, setNote] = useState(session.note)
  const [error, setError] = useState<{ field: string; message: string } | null>(null)
  const [saving, setSaving] = useState(false)

  // Posição em que a sessão começou: page_end − avanço da sessão.
  const onde = stoppedLabel(session.unit)
  const start = session.page - session.pages

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('leitura', { page, date, note }, (v) => { setPage(v.page); setDate(v.date); setNote(v.note) }, { item: session.id, title: (v) => v.note.trim() || 'mudanças nesta leitura' })
  const submit = async () => {
    // Validações na ordem em que o usuário preenche; a primeira que falha mostra o erro no campo certo e para.
    if (page === null || !Number.isInteger(page)) { setError({ field: 'page', message: 'Informe onde você parou.' }); return }
    if (page < start) { setError({ field: 'page', message: `A sessão começou ${onde} ${start}.` }); return }
    if (!date) { setError({ field: 'date', message: 'Escolha o dia.' }); return }
    // Datas ISO comparam como texto; `frieren.today` é o dia local (São Paulo), então "futuro" não erra depois das 21h.
    if (date > frieren.today) { setError({ field: 'date', message: 'A data não pode ser no futuro.' }); return }
    setSaving(true)
    try {
      // Só mandamos a posição; o servidor recalcula quantas páginas a sessão avançou (por isso `start` serve de piso).
      const done = await frierenApi.updateSession(session.bookId, session.id, { current_page: page, session_notes: note.trim(), log_date: date })
      frieren.reload()
      toast('Sessão atualizada', { tone: 'success', undo: undoAction(undoOf(frierenApi, session.bookId, [done]), frieren.reload) })
      kept.done()
      onClose()
    } catch (e) {
      kept.failed(e)
      setError({ field: 'form', message: e instanceof Error ? e.message : 'Não foi possível salvar.' })
      setSaving(false)
    }
  }

  return (
    <Modal
      title={`Editar sessão · ${session.title}`}
      draft={kept}
      onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button></>}
    >
      {/* Ctrl/Cmd + Enter salva de qualquer campo do formulário */}
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        <div className="ds-cols2">
          <Field label={`Parou ${onde}`} error={error?.field === 'page' ? error.message : null} hint={`Começou ${onde} ${start}.`}>
            {(a) => <NumberInput {...a} min={start} value={page ?? ''} onChange={(e) => { setPage(e.target.value === '' ? null : Math.round(Number(e.target.value))); setError(null) }} />}
          </Field>
          <Field label="Dia" error={error?.field === 'date' ? error.message : null}>
            {(a) => <DatePicker {...a} value={date} onChange={(v) => { setDate(v); setError(null) }} />}
          </Field>
        </div>
        <Field label="Nota do dia" hint="Deixe vazio para apagar.">
          {() => <SessionTextField label="Nota do dia" onSubmit={() => void submit()} value={note} onChange={setNote} />}
        </Field>
        {error?.field === 'form' && <p className="ds-errmsg" role="alert">{error.message}</p>}
      </div>
    </Modal>
  )
}
