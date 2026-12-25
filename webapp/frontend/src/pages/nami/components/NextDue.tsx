// Próximo vencimento: UMA conta por vez, com "Paguei" em um toque (lança o valor esperado, com Desfazer).
// Valor diferente do esperado, outra data ou outra conta: "Outro valor" abre o formulário completo.

import { useRef, useState } from 'react'
import { fmtRelative } from '../../../design/core/format'
import { toast } from '../../../design/headless/toast'
import { Button, SectionHeader } from '../../../design'
import { useNami } from '../context'
import { friendly } from '../lib/errors'
import { useReturnFocus } from '../lib/useReturnFocus'
import { useTapLock } from '../lib/useTapLock'
import { ALREADY_PAID, payRequestOf } from '../lib/pay'
import { namiApi } from '../namiApi'
import type { PlanPayable } from '../types'
import { Word } from './Word'

/** `asked`: "Pra conferir" já pergunta se uma compra é esta conta, e o texto diz onde; pagar aqui também lançaria duas vezes.
 * `onTouch` avisa que a pessoa agiu aqui: se a seção sumir por isso, a tela sabe que precisa cuidar do foco. */
export function NextDue({ item, itemKey, today, stale, asked, onTouch, onPaid }: { item: PlanPayable; itemKey: string; today: string; stale: boolean; asked?: string; onTouch: () => void; onPaid: () => void }) {
  const nami = useNami()
  const [note, setNote] = useState<{ key: string; text: string } | null>(null)
  const { busy, run } = useTapLock(`${itemKey} ${asked ?? ''} ${note?.text ?? ''}`)
  const box = useRef<HTMLDivElement>(null)
  const payButton = useRef<HTMLDivElement>(null)
  const goFocus = useReturnFocus()
  const sending = busy.has(itemKey)
  const off = sending || stale
  const invoice = item.kind === 'fatura' && !item.plano_divida   // com plano, é só a parte combinada do mês
  // Parcela de empréstimo paga em um toque. Dívida com pessoa abre o formulário: falta dizer de qual conta saiu.
  const loan = item.kind === 'emprestimo'
  const form = item.kind === 'fatura' || item.kind === 'pessoa'
  const part = loan && item.parcela_numero ? `parcela ${item.parcela_numero} de ${item.num_parcelas}` : ''
  const open = () => { onTouch(); nami.openPay(payRequestOf(item)) }

  const pay = () => void run([itemKey], async () => {
    setNote(null)
    onTouch()
    try {
      if (loan) {
        await nami.payDebt({ tipo: 'emprestimo', debt_id: item.id, valor: item.valor, data: today, vencimento: item.due }, item.name)
        onPaid()
        goFocus(() => box.current, box.current)
        return
      }
      const r = await namiApi.paySubscription(item.id, { valor: item.valor, data: today, vencimento: item.due })
      onPaid()
      // O foco vai para o cartão, não para o botão: assim a próxima conta é lida antes de poder ser paga.
      goFocus(() => box.current, box.current)
      if (r.already) toast(ALREADY_PAID)
      else nami.offerUndo(`Pago: ${item.name}`, { type: 'pay', id: item.id, transactionId: r.transaction_id })
      nami.reload()
    } catch (e) {
      goFocus(() => payButton.current?.querySelector('button'))
      setNote({ key: itemKey, text: friendly(e, 'Não consegui registrar agora. Confira a internet e tente de novo.') })
    }
  })

  return (
    <section aria-labelledby="nm-vence">
      <SectionHeader title="Próximo vencimento" id="nm-vence" />
      <div ref={box} tabIndex={-1} role="group" aria-labelledby="nm-vence" className="ds-card nm-pend nm-box" aria-busy={sending || undefined}>
        <p className="nm-pend-top"><b>{item.name}</b><span className="nm-amt">{nami.money(item.valor)}</span></p>
        <p className="nm-note"><Word id="vencimento">{item.due < today ? 'Venceu' : 'Vence'}</Word> {fmtRelative(item.due, today)}{item.plano_divida ? ' · a parte deste mês no plano' : invoice ? '' : part ? ` · ${part}` : item.kind === 'pessoa' ? ' · combinado com a pessoa' : ' · valor esperado'}</p>
        {asked ? <p className="nm-dup">{asked}</p> : form
          ? <Button variant="primary" block disabled={off} onClick={open}>{invoice ? 'Pagar' : 'Paguei'}</Button>
          : (
            <div className="nm-two" ref={payButton}>
              <Button variant="primary" disabled={off} aria-label={`Paguei: ${item.name}`} onClick={pay}>{sending ? 'Enviando…' : 'Paguei'}</Button>
              <Button disabled={off} aria-label={`Outro valor: ${item.name}`} onClick={open}>Outro valor</Button>
            </div>
          )}
        {note?.key === itemKey && <p className="nm-pend-note" role="alert">{note.text}</p>}
      </div>
    </section>
  )
}
