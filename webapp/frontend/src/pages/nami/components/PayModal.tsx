// "Paguei": confirma uma conta fixa/assinatura com o valor REAL, ou paga a fatura de um cartão.
// Os dois abrem o mesmo modal, com o valor já preenchido, a data de hoje e a conta que paga.

import { useMemo, useRef, useState } from 'react'
import { todayISO } from '../../../design/core/format'
import { toast } from '../../../design/headless/toast'
import { ALREADY_PAID } from '../lib/pay'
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
  const isDebt = req.kind === 'divida'
  const isPerson = isDebt && req.tipo === 'pessoa'

  // Fatura: a conta vinculada ao cartão. Conta fixa/assinatura: vazio = a conta já cadastrada nela.
  const linked = useMemo(() => {
    // Pessoa não tem conta cadastrada: sugere a de sempre, à vista, para a pessoa trocar se quiser.
    if (isPerson) return nami.defaultSource?.kind === 'account' ? nami.defaultSource.name : accounts[0]?.name ?? ''
    const cardId = req.kind === 'fatura' ? req.cardId : isDebt && req.tipo === 'cartao' ? req.id : null
    if (!cardId) return ''
    const card = nami.cards.find((c) => c.id === cardId)
    return accounts.find((a) => a.id === card?.account_id)?.name ?? ''
  }, [req, isDebt, isPerson, nami.cards, nami.defaultSource, accounts])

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
      } else if (req.kind === 'divida') {
        await nami.payDebt({ tipo: req.tipo, debt_id: req.id, valor, data: date, from_account: from, vencimento: req.vencimento, ...(isPerson ? { lanca_despesa: from !== '' } : {}) }, req.name)
      } else {
        const r = await namiApi.paySubscription(req.id, { valor, data: date, conta: from || undefined, vencimento: req.vencimento })
        if (r.already) toast(ALREADY_PAID)
        else nami.offerUndo(`${isIncome ? 'Recebido' : 'Pago'}: ${req.name}`, { type: 'pay', id: req.id, transactionId: r.transaction_id })
      }
    })
  }
  // "Pular este mês" avança o vencimento sem lançar nada; não existe para fatura.
  const skip = () => {
    if (req.kind === 'fatura' || req.kind === 'divida') return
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
      title={isInvoice ? `Pagar fatura do ${req.name}` : isDebt ? `Pagar ${req.name}` : isIncome ? `Receber ${req.name}` : `Confirmar ${req.name}`}
      onClose={onClose}
      footer={
        <>
          {!isInvoice && !isDebt && <Button variant="ghost" onClick={skip} disabled={busy}>Pular este mês</Button>}
          <Button onClick={onClose}>Cancelar</Button>
          <Button variant="primary" onClick={confirmPay} disabled={busy}>{busy ? 'Salvando…' : isInvoice ? 'Pagar' : isDebt ? 'Paguei' : isIncome ? 'Recebi' : 'Confirmar'}</Button>
        </>
      }
    >
      <Field label={isInvoice || isDebt ? 'Valor pago' : isIncome ? 'Valor recebido' : 'Valor real'} hint={isInvoice ? 'Pode ser a fatura toda ou só uma parte.' : isDebt ? 'Se foi outro valor, é só trocar.' : isIncome ? 'Pode ser diferente do esperado.' : 'Pode ser diferente do esperado (conta de luz, por exemplo).'} error={error}>
        {(a) => <MoneyInput {...a} value={valor} onChange={(v) => { setValor(v); setError(null) }} />}
      </Field>
      <Field label="Data">{(a) => <DatePicker {...a} value={date} onChange={setDate} />}</Field>
      <Field label={isIncome ? 'Caiu em' : 'Pago com'} hint={isInvoice ? 'Sai desta conta e abate a dívida do cartão.' : undefined}>
        {(a) => (
          <Select {...a} value={from} onChange={(e) => setFrom(e.target.value)}>
            {isPerson ? <option value="">Só marcar como pago, sem lançar</option> : !isInvoice && !linked && <option value="">A conta cadastrada nele</option>}
            {accounts.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}
          </Select>
        )}
      </Field>
    </Modal>
  )
}
