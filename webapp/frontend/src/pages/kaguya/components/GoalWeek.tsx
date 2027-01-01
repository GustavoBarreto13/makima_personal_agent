// O dia a dia da meta: quantas vezes já foi feita, a semana, o plano que a pessoa escreveu e os botões de registrar.
// Nada aqui mostra sequência, falha ou o que faltou. O mínimo conta igual, e todo toque tem Desfazer.

import { useState } from 'react'
import { Button, Chip, Icon, Input, toast } from '../../../design'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import { reason } from '../lib/reason'
import type { Goal, GoalLogKind } from '../types'

const times = (n: number) => `${n} ${n === 1 ? 'vez' : 'vezes'}`

/** Registra o dia e oferece Desfazer, que devolve o que havia antes (inclusive "nada"). */
export async function logGoal(goal: Pick<Goal, 'id'>, kind: GoalLogKind, reload: () => void): Promise<void> {
  try {
    const res = await kaguyaApi.goals.log(goal.id, kind)
    toast(kind === 'minimum' ? 'O mínimo foi feito. Vale igual.' : 'Fiz hoje: registrado.', {
      tone: 'success',
      undo: () => { void kaguyaApi.goals.removeLog(goal.id, res.done_on, res.previous).then(reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) },
    })
    reload()
  } catch (e) { toast(reason(e, 'Não foi possível registrar.'), { tone: 'error' }) }
}

/** Uma frase sobre a semana, sem dizer o que falta. */
export function weekText(goal: Pick<Goal, 'week'>): string {
  const { done, target, cared } = goal.week
  if (cared) return 'Esta semana já está cuidada.'
  if (done) return `Nesta semana, ${times(done)}.`
  return target ? `Seu ritmo: ${times(target)} por semana.` : 'Registre quando fizer.'
}

export function GoalWeek({ goal, onEdit, askLastWeek = true }: { goal: Goal; onEdit: () => void; askLastWeek?: boolean }) {
  const k = useKaguya()
  const [note, setNote] = useState('') // o que atrapalhou na semana passada
  const last = goal.previous_week

  // Muda uma semana (difícil ou anotação) e oferece Desfazer com o que havia antes.
  const setWeek = async (monday: string, body: { hard?: boolean; note?: string | null }, ok: string) => {
    try {
      const res = await kaguyaApi.goals.setWeek(goal.id, monday, body)
      toast(ok, { tone: 'success', undo: () => { void kaguyaApi.goals.setWeek(goal.id, monday, res.previous).then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
      k.reload()
    } catch (e) { toast(reason(e, 'Não foi possível salvar.'), { tone: 'error' }) }
  }
  // Tira o registro de hoje (também com Desfazer).
  const removeToday = async () => {
    try {
      await kaguyaApi.goals.removeLog(goal.id, k.today)
      toast('Registro de hoje retirado.', { undo: () => { void kaguyaApi.goals.log(goal.id, goal.logged_today ?? 'normal').then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } })
      k.reload()
    } catch (e) { toast(reason(e, 'Não foi possível retirar.'), { tone: 'error' }) }
  }

  return (
    <section className="kn-gw" aria-label="Minha semana">
      <p className="kn-gw-total">{goal.total_done ? <>Você já fez isto <b>{times(goal.total_done)}</b>.</> : 'O começo pode ser bem pequeno.'}</p>
      <p className="kn-ic">{goal.week.cared && <Icon name="check" size={16} />} {weekText(goal)}</p>

      {(goal.starter_text || goal.minimum_text || goal.obstacle_text) && (
        <dl className="kn-gw-plan">
          {goal.starter_text && <><dt>Para começar</dt><dd>{goal.starter_text}</dd></>}
          {goal.minimum_text && <><dt>Em semana ruim</dt><dd>{goal.minimum_text}</dd></>}
          {goal.obstacle_text && <><dt>Se travar</dt><dd>{goal.obstacle_text}</dd></>}
        </dl>
      )}

      <div className="kn-chips">
        {goal.logged_today !== 'normal' && <Button variant="primary" icon="check" onClick={() => void logGoal(goal, 'normal', k.reload)}>Fiz hoje</Button>}
        {!goal.logged_today && goal.minimum_text && <Button icon="check" onClick={() => void logGoal(goal, 'minimum', k.reload)}>Fiz o mínimo</Button>}
        {goal.logged_today && <Button icon="undo" onClick={() => void removeToday()}>{goal.logged_today === 'minimum' ? 'Mínimo feito hoje. Desfazer' : 'Feito hoje. Desfazer'}</Button>}
        <Chip on={goal.week.hard} onClick={() => void setWeek(goal.week.start, { hard: !goal.week.hard }, goal.week.hard ? 'Semana normal de novo.' : 'Semana difícil marcada. Qualquer passo já vale.')}>Semana difícil</Chip>
      </div>
      {goal.week.hard && <p className="kn-note">{goal.minimum_text ? 'Nesta semana, o mínimo basta.' : 'Nesta semana, qualquer passo basta.'}</p>}

      {last.ask && askLastWeek && (
        <div className="kn-ge-result" role="group" aria-label="Semana passada">
          <p>A semana passada ficou em branco. O que atrapalhou?</p>
          <Input aria-label="O que atrapalhou (opcional)" value={note} placeholder="Se quiser contar" onChange={(e) => setNote(e.target.value)} />
          <div className="kn-chips">
            {note.trim()
              ? <Button variant="primary" onClick={() => void setWeek(last.start, { note: note.trim() }, 'Anotado.')}>Guardar</Button>
              : <Button onClick={() => void setWeek(last.start, { hard: true, note: '' }, 'Semana passada marcada como difícil.')}>Foi uma semana difícil</Button>}
            <Button onClick={onEdit}>Diminuir o passo</Button>
            <Button variant="ghost" onClick={() => void setWeek(last.start, { note: '' }, 'Tudo bem.')}>Agora não</Button>
          </div>
        </div>
      )}
      {last.note && <p className="kn-note">Semana passada, você anotou: “{last.note}”</p>}
    </section>
  )
}
