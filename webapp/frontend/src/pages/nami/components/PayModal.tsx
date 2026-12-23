// "Paguei": confirma uma conta fixa/assinatura com o valor REAL, ou paga a fatura de um cartão.
// Os dois abrem o mesmo modal, com o valor já preenchido, a data de hoje e a conta que paga.

import { useMemo, useRef, useState } from 'react'
import { todayISO } from '../../../design/core/format'
import { toast } from '../../../design/headless/toast'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, DatePicker, Field, Modal, MoneyInput, Select } from '../../../design'
import { useNami, type PayRequest } from '../context'
import { namiApi } from '../namiApi'

/** Modal único para pagar fatura, confirmar conta fixa/assinatura ou receber uma renda. */
export function PayModal({ req, onClose }: { req: PayRequest; onClose: () => void }) {
  const nami = useNami()
  // Só contas podem pagar (ou receber).
  const accounts = nami.sources.filter((s) => s.kind === 'account')
  const isInvoice = req.kind === 'fatura'
  const isIncome = req.kind === 'renda'

  // Fatura: a conta vinculada ao cartão. Conta fixa/assinatura: vazio = a conta já cadastrada nela.
  const linked = useMemo(() => {
    if (req.kind !== 'fatura') return ''
    const card = nami.cards.find((c) => c.id === req.cardId)
    return accounts.find((a) => a.id === card?.account_id)?.name ?? ''
  }, [req, nami.cards, accounts])

  // O valor vem preenchido com o esperado, mas o usuário pode corrigir para o real (ex.: conta de luz).
  const [valor, setValor] = useState<number | null>(req.valor)
  const [date, setDate] = useState(todayISO())
  const [from, setFrom] = useState(linked)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const sending = useRef(false)   // trava na hora: dois toques rápidos não pagam duas vezes

  // Roda a ação com "ocupado" ligado; no sucesso recarrega a Nami e fecha, na falha mostra o erro no campo de valor.
  const run = async (action: () => Promise<void>) => {
    if (sending.current) return
    sending.current = true
    setBusy(true)
    try { await action(); nami.reload(); onClose() }
    catch (e) { setError(e instanceof Error ? e.message : 'Não foi possível concluir. Tente de novo.') }
    finally { sending.current = false; setBusy(false) }
  }

  // Fatura = transferência da conta para o cartão (com Desfazer); demais = lança a conta fixa/assinatura/renda.
  const confirmPay = () => {
    if (valor === null || !(valor > 0)) { setError('Informe o valor pago.'); return }
    void run(async () => {
      if (req.kind === 'fatura') {
        const r = await namiApi.payCardBill(req.cardId, valor, { data: date, fromAccount: from || undefined })
        nami.offerUndo(`Fatura paga: ${req.name}`, { type: 'transfer', id: r.transfer_id })
      } else {
        const r = await namiApi.paySubscription(req.id, { valor, data: date, conta: from || undefined })
        nami.offerUndo(`${isIncome ? 'Recebido' : 'Pago'}: ${req.name}`, { type: 'pay', id: req.id, transactionId: r.transaction_id })
      }
    })
  }
  // "Pular este mês" avança o vencimento sem lançar nada; não existe para fatura.
  const skip = () => {
    if (req.kind === 'fatura') return
    void run(async () => {
      await namiApi.skipSubscriptionCycle(req.id)
      const message = `${req.name}: este mês foi pulado`
      // Desfazer = devolver o vencimento que a conta tinha antes de pular.
      if (req.due) nami.offerUndo(message, { type: 'skip', id: req.id, due: req.due })
      else { nami.noUndo(); toast(message) }
    })
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (e) => { e.preventDefault(); confirmPay() } }])

  return (
    <Modal
      size="sm"
      title={isInvoice ? `Pagar fatura do ${req.name}` : isIncome ? `Receber ${req.name}` : `Confirmar ${req.name}`}
      onClose={onClose}
      footer={
        <>
          {!isInvoice && <Button variant="ghost" onClick={skip} disabled={busy}>Pular este mês</Button>}
          <Button onClick={onClose}>Cancelar</Button>
          <Button variant="primary" onClick={confirmPay} disabled={busy}>{busy ? 'Salvando…' : isInvoice ? 'Pagar' : isIncome ? 'Recebi' : 'Confirmar'}</Button>
        </>
      }
    >
      <Field label={isInvoice ? 'Valor pago' : isIncome ? 'Valor recebido' : 'Valor real'} hint={isInvoice ? 'Pode ser a fatura toda ou só uma parte.' : isIncome ? 'Pode ser diferente do esperado.' : 'Pode ser diferente do esperado (conta de luz, por exemplo).'} error={error}>
        {(a) => <MoneyInput {...a} value={valor} onChange={(v) => { setValor(v); setError(null) }} />}
      </Field>
      <Field label="Data">{(a) => <DatePicker {...a} value={date} onChange={setDate} />}</Field>
      <Field label={isIncome ? 'Caiu em' : 'Pago com'} hint={isInvoice ? 'Sai desta conta e abate a dívida do cartão.' : undefined}>
        {(a) => (
          <Select {...a} value={from} onChange={(e) => setFrom(e.target.value)}>
            {!isInvoice && <option value="">A conta cadastrada nele</option>}
            {accounts.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
          </Select>
        )}
      </Field>
    </Modal>
  )
}
