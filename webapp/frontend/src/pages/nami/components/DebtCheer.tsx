// Comemoração de dívida zerada (FR-057): uma frase alegre e um convite para passar o valor dela para a próxima.

import { useState } from 'react'
import { Button } from '../../../design'
import { useNami } from '../context'
import { friendly } from '../lib/errors'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'

export function DebtCheerCard() {
  const nami = useNami()
  const { busy, run } = useTapLock('comemorar')
  const [note, setNote] = useState('')
  const { cheer } = nami
  if (!cheer) return null
  const { name, freed, next } = cheer

  // Passar o valor = somar o que foi liberado ao extra do plano. Sem plano, a pessoa escolhe um ritmo na tela.
  const pass = () => void run(['comemorar'], async () => {
    setNote('')
    try {
      const plan = (await namiApi.getDebts()).plano_ativo
      if (!plan) { nami.clearCheer(); nami.goto('debts'); return }
      const r = await namiApi.saveDebtPlan({ ritmo: 'personalizado', ordem: plan.ordem, extra_mensal: plan.extra_mensal + freed })
      nami.offerUndo(`${nami.money(freed)} por mês passam para ${next?.name}`, { type: 'debt', token: r.undo_token })
      nami.clearCheer()
      nami.reload()
    } catch (e) { setNote(friendly(e, 'Não consegui guardar agora. Confira a internet e tente de novo.')) }
  })
  const offers = next !== null && freed > 0
  return (
    <section className="ds-card nm-pend" role="status">
      <p className="nm-pend-top"><b>{name} zerou! Uma a menos.</b></p>
      <p className="nm-note">{offers ? `Os ${nami.money(freed)} por mês que iam para ela podem ir para ${next.name}.` : next ? `A próxima é ${next.name}.` : 'Era a última. Você está livre das dívidas daqui.'}</p>
      <div className="nm-two">
        {offers && <Button variant="primary" disabled={busy.size > 0} onClick={pass}>{busy.size > 0 ? 'Enviando…' : 'Passar para ela'}</Button>}
        <Button onClick={nami.clearCheer}>{offers ? 'Agora não' : 'Que bom'}</Button>
      </div>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
    </section>
  )
}
