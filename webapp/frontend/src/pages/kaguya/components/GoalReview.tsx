// Pergunta leve sobre a meta: está te fazendo bem? Aparece no máximo uma vez por mês e no fim do prazo, e a pessoa pode
// abrir quando quiser. Nenhuma resposta é obrigatória, e "Deixar ir" é uma saída tão boa quanto as outras.

import { useState } from 'react'
import { Button, Chip, DatePicker, Field, Input, toast } from '../../../design'
import { addDaysISO } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import { reason } from '../lib/reason'
import type { Goal, GoalDecision } from '../types'

const DONE: Record<GoalDecision, string> = { continue: 'A meta continua.', change: 'Meta mantida. Agora é só ajustar.', let_go: 'Você deixou esta meta ir.' }

export function GoalReview({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const k = useKaguya()
  const ended = goal.deadline <= k.today // o prazo chegou: continuar pede uma data nova
  const [good, setGood] = useState<boolean | null>(null)
  const [note, setNote] = useState('')
  const [deadline, setDeadline] = useState(addDaysISO(k.today, 90))
  const [saving, setSaving] = useState(false)

  // Guarda a escolha (ou só dispensa, sem escolha) e oferece Desfazer.
  const answer = async (decision?: GoalDecision) => {
    setSaving(true)
    try {
      const res = await kaguyaApi.goals.review(goal.id, decision
        ? { decision, feels_good: good, note: note.trim() || null, new_deadline: decision === 'continue' && ended ? deadline : null }
        : {})
      toast(decision ? DONE[decision] : 'Fica para depois.', {
        tone: 'success',
        undo: () => { void kaguyaApi.goals.undoReview(goal.id, res.review_id).then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) },
      })
      onClose()
      k.reload()
      if (decision === 'change') k.goto({ view: 'goals', id: goal.id, mode: 'edit' })
    } catch (e) { toast(reason(e, 'Não foi possível guardar.'), { tone: 'error' }) } finally { setSaving(false) }
  }

  return (
    <section className="kn-ge-box" aria-labelledby="kn-gr-h">
      <h3 id="kn-gr-h">{ended ? 'O prazo que você escolheu chegou' : 'Esta meta está te fazendo bem?'}</h3>
      <div className="kn-chips" role="group" aria-label="Está te fazendo bem?">
        <Chip on={good === true} onClick={() => setGood(good === true ? null : true)}>Está me fazendo bem</Chip>
        <Chip on={good === false} onClick={() => setGood(good === false ? null : false)}>Nem tanto</Chip>
      </div>
      {good === false && <p>Outra atividade cuidaria da mesma coisa que importa para você?</p>}
      <Field label="O que você percebeu? (opcional)">{(c) => <Input {...c} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      {ended && <Field label="Se continuar, até quando?">{(c) => <DatePicker id={c.id} value={deadline} onChange={setDeadline} />}</Field>}
      <div className="kn-chips">
        <Button disabled={saving} onClick={() => void answer('continue')}>Continuar</Button>
        <Button disabled={saving} onClick={() => void answer('change')}>Mudar</Button>
        <Button disabled={saving} onClick={() => void answer('let_go')}>Deixar ir</Button>
        {/* Veio do convite: dispensar conta como resposta. Foi a pessoa que abriu: só fecha. */}
        <Button variant="ghost" disabled={saving} onClick={() => (goal.review_invite ? void answer() : onClose())}>Agora não</Button>
      </div>
    </section>
  )
}
