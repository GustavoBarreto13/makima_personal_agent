// Comemoração de dívida zerada (FR-057): uma frase alegre e um convite para passar o valor dela para a próxima.

import { useEffect, useRef, useState } from 'react'
import { motionMs } from '../../../design/headless/motion'
import { Button } from '../../../design'
import { useNami } from '../context'
import { friendly, isRefused } from '../lib/errors'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'

/** Tempo (ms) para o formulário de pagamento terminar de fechar e devolver o foco antes de a tela rolar. */
const SETTLE = 350

export function DebtCheerCard() {
  const nami = useNami()
  const { busy, run } = useTapLock('comemorar')
  const [note, setNote] = useState('')
  const [refused, setRefused] = useState(false)   // o valor sozinho não cobre os juros da próxima
  const box = useRef<HTMLElement>(null)
  const { cheer } = nami

  // Quem quitou lá embaixo (em "A pagar", por exemplo) não veria a comemoração: a tela vai até ela.
  useEffect(() => {
    setNote(''); setRefused(false)
    if (!cheer) return
    const timer = setTimeout(() => box.current?.scrollIntoView?.({ block: 'center', behavior: motionMs(box.current, 'dur-medium') ? 'smooth' : 'auto' }), SETTLE)
    return () => clearTimeout(timer)
  }, [cheer])
  if (!cheer) return null
  const { name, freed, next } = cheer

  // Passar o valor = somar o que foi liberado ao extra do plano. Sem plano, começa um só com esse valor. Os dois têm Desfazer.
  const pass = () => void run(['comemorar'], async () => {
    setNote('')
    try {
      const plan = (await namiApi.getDebts()).plano_ativo
      const r = await namiApi.saveDebtPlan({ ritmo: 'personalizado', ordem: plan?.ordem ?? 'mais_cara', extra_mensal: (plan?.extra_mensal ?? 0) + freed })
      nami.offerUndo(`${nami.money(freed)} por mês passam para ${next?.name}`, { type: 'debt', token: r.undo_token })
      nami.clearCheer()
      nami.reload()
    } catch (e) {
      if (isRefused(e)) { setRefused(true); return }
      setNote(friendly(e, 'Não consegui guardar agora. Confira a internet e tente de novo.'))
    }
  })
  const seePaces = () => { nami.clearCheer(); nami.goto('debts') }
  const offers = next !== null && freed > 0
  const text = refused ? `Só com ${nami.money(freed)} por mês, os juros de ${next?.name} ainda crescem. Um ritmo da lista resolve isso.`
    : offers ? `Os ${nami.money(freed)} por mês que iam para ela podem ir para ${next.name}.`
      : next ? `A próxima é ${next.name}.` : 'Era a última. Você está livre das dívidas daqui.'
  return (
    <section ref={box} className="ds-card nm-pend" role="status">
      <p className="nm-pend-top"><b>{name} zerou! Uma a menos.</b></p>
      <p className="nm-note">{text}</p>
      <div className="nm-two">
        {refused ? <Button variant="primary" onClick={seePaces}>Ver os ritmos</Button>
          : offers && <Button variant="primary" disabled={busy.size > 0} onClick={pass}>{busy.size > 0 ? 'Enviando…' : 'Passar para ela'}</Button>}
        <Button onClick={nami.clearCheer}>{offers ? 'Agora não' : 'Que bom'}</Button>
      </div>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
    </section>
  )
}
