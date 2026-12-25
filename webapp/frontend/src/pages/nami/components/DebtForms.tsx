// Janelas de "Minhas dívidas": registrar que o banco parcelou a fatura e comparar uma proposta de renegociação.

import { useState } from 'react'
import { fmtPercent } from '../../../design/core/format'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, Field, Modal, MoneyInput, NumberInput } from '../../../design'
import { useNami } from '../context'
import { monthName, offerText } from '../lib/debts'
import { friendly } from '../lib/errors'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'
import type { RenegotiationResult } from '../types'

const OFFLINE = 'Não consegui enviar agora. Confira a internet e tente de novo.'

/** Os dois números que o banco informa: em quantas vezes e quanto cada uma. Usado pelas duas janelas. */
function Terms({ times, each, error, onTimes, onEach }: { times: number; each: number | null; error: string | null; onTimes: (n: number) => void; onEach: (v: number | null) => void }) {
  return (
    <div className="nm-two">
      <Field label="Em quantas vezes">{(a) => <NumberInput {...a} data-autofocus="" min={1} max={60} value={times} onChange={(e) => onTimes(Number(e.target.value))} />}</Field>
      <Field label="Valor de cada uma" error={error}>{(a) => <MoneyInput {...a} value={each} onChange={onEach} />}</Field>
    </div>
  )
}

/** "Parcelei com o banco": a fatura sai do atraso e as parcelas entram nos próximos meses (FR-054). */
export function InvoicePlanForm({ cardId, cardName, invoiceId, valor, onClose }: { cardId: string; cardName: string; invoiceId: string; valor: number; onClose: () => void }) {
  const nami = useNami()
  const { busy, run } = useTapLock('parcelar')
  const [times, setTimes] = useState(12)
  const [each, setEach] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const save = () => {
    if (!(times >= 2 && times <= 60)) { setError('Precisa ser de 2 a 60 vezes.'); return }
    if (each === null || !(each > 0)) { setError('Ponha o valor da parcela.'); return }
    void run(['parcelar'], async () => {
      try {
        const r = await namiApi.parcelInvoice(cardId, invoiceId, { num_parcelas: times, valor_parcela: each })
        nami.offerUndo(`Fatura do ${cardName} em ${times}x`, { type: 'debt', token: r.undo_token })
        nami.reload()
        onClose()
      } catch (e) { setError(friendly(e, OFFLINE)) }
    })
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (e) => { e.preventDefault(); save() } }])
  return (
    <Modal size="sm" title="Parcelei com o banco" onClose={onClose} dirty={each !== null || times !== 12} footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={busy.size > 0} onClick={save}>{busy.size > 0 ? 'Salvando…' : 'Registrar'}</Button></>}>
      <p className="nm-note">Fatura de {monthName(invoiceId)} do {cardName}, {nami.money(valor)}. Ela sai do atraso e as parcelas entram nos próximos meses.</p>
      <Terms times={times} each={each} error={error} onTimes={(n) => { setTimes(n); setError(null) }} onEach={(v) => { setEach(v); setError(null) }} />
      {each !== null && each > 0 && <p className="nm-note" role="status">No total: {nami.money(times * each)}</p>}
    </Modal>
  )
}

/** "O banco me fez uma proposta": compara com o plano de hoje. Só consulta, nada é gravado. */
export function OfferForm({ onClose }: { onClose: () => void }) {
  const nami = useNami()
  const { busy, run } = useTapLock('comparar')
  const [times, setTimes] = useState(12)
  const [each, setEach] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<RenegotiationResult | null>(null)
  const change = (fn: () => void) => { fn(); setError(null); setResult(null) }
  const compare = () => {
    if (each === null || !(each > 0) || !(times >= 1)) { setError('Ponha as vezes e o valor de cada uma.'); return }
    void run(['comparar'], async () => {
      try { setResult(await namiApi.compareRenegotiation(times, each)) } catch (e) { setError(friendly(e, OFFLINE)) }
    })
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (e) => { e.preventDefault(); compare() } }])
  return (
    <Modal size="sm" title="Comparar uma proposta" onClose={onClose} footer={<><Button onClick={onClose}>Fechar</Button><Button variant="primary" disabled={busy.size > 0} onClick={compare}>{busy.size > 0 ? 'Comparando…' : 'Comparar'}</Button></>}>
      <p className="nm-note">Vale para as dívidas de juros altos ou atrasadas. Aqui é só uma conta: nada é gravado.</p>
      <Terms times={times} each={each} error={error} onTimes={(n) => change(() => setTimes(n))} onEach={(v) => change(() => setEach(v))} />
      {result && (
        <div className="ds-card nm-pend" role="status">
          <p className="nm-pend-top"><b>{result.vale_a_pena ? 'Parece valer a pena' : 'Dá para pedir algo melhor'}</b></p>
          <p className="nm-dup">{offerText(result, nami.money)}</p>
          <p className="nm-note">Total {nami.money(result.proposta.total_pago)} · {fmtPercent(result.proposta.taxa_implicita_mensal, 1)} ao mês · acaba em {monthName(result.proposta.data_termino)}. Estimativa.</p>
        </div>
      )}
    </Modal>
  )
}
