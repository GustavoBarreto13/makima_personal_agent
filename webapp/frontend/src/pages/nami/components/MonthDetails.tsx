// "Ver detalhes do mês": o que não pede ação agora. Primeiro o bloco com setas (divisão do mês e pra onde foi o
// dinheiro), o único que muda ao trocar de mês. Depois o que é sempre de agora: contas a pagar, últimos
// lançamentos e "Recomeçar de hoje".

import { useState, type CSSProperties } from 'react'
import { addDaysISO, fmtDate, fmtRelative, MONTHS_LONG } from '../../../design/core/format'
import { toast } from '../../../design/headless/toast'
import { Button, ErrorState, Icon, IconButton, InfoRow, LoadingState, SectionHeader, StatusChip } from '../../../design'
import { cx } from '../../../design/ui/primitives'
import { useNami } from '../context'
import { categoryHue } from '../lib/categories'
import { friendly } from '../lib/errors'
import { payableKey, payRequestOf } from '../lib/pay'
import { useKeep } from '../lib/useKeep'
import { useTapLock } from '../lib/useTapLock'
import { kaguyaApi } from '../../kaguya/api'
import { namiApi } from '../namiApi'
import type { Plan, PlanPayable } from '../types'
import { TxRow } from './TxRow'

// "2026-12" → "dezembro de 2026".
const monthLabel = (ym: string) => `${MONTHS_LONG[Number(ym.slice(5, 7)) - 1]} de ${ym.slice(0, 4)}`

// Soma `delta` meses a "AAAA-MM" contando meses corridos (ano×12 + mês), o que resolve a virada de ano.
function shiftMonth(ym: string, delta: number): string {
  const idx = Number(ym.slice(0, 4)) * 12 + Number(ym.slice(5, 7)) - 1 + delta
  return `${Math.floor(idx / 12)}-${String((idx % 12) + 1).padStart(2, '0')}`
}

/** `asked`: contas que "Pra conferir" já está perguntando, com o texto que diz onde; aqui não dá para pagá-las também. */
export function MonthDetails({ current, today, asked }: { current: Plan; today: string; asked: ReadonlyMap<string, string> }) {
  const nami = useNami()
  const thisMonth = today.slice(0, 7)
  const [month, setMonth] = useState(thisMonth)
  // O mês atual já veio pronto da tela; os outros são buscados aqui.
  const other = useKeep(() => (month === thisMonth ? Promise.resolve(current) : namiApi.getPlan(month)), month, nami.rev)
  const plan = month === thisMonth ? current : other.data
  const recent = useKeep(() => namiApi.listTransactions({ start: addDaysISO(today, -60), end: today, limit: 5 }), 'recentes', nami.rev)

  return (
    <div className="nm-details">
      <div role="group" aria-labelledby="nm-mes" className="nm-bymonth">
        <section aria-labelledby="nm-mes">
          <SectionHeader title="Como o mês está dividido" id="nm-mes" />
          <div className="nm-month">
            <IconButton icon="left" label="Mês anterior" onClick={() => setMonth((m) => shiftMonth(m, -1))} />
            <span aria-live="polite">{monthLabel(month)}</span>
            <IconButton icon="right" label="Próximo mês" onClick={() => setMonth((m) => shiftMonth(m, 1))} />
          </div>
          {plan ? <Split plan={plan} /> : other.status === 'error' ? <ErrorState onRetry={other.retry} /> : <LoadingState count={2} />}
        </section>
        <section aria-labelledby="nm-onde">
          <SectionHeader title="Pra onde foi" id="nm-onde" />
          {!plan ? <LoadingState count={2} /> : plan.top_categorias.length === 0
            ? <p className="nm-note">Nenhum gasto em {monthLabel(month)}.</p>
            : <div className="ds-list">{plan.top_categorias.map((c) => <InfoRow key={c.categoria} title={nami.categories.find((x) => x.id === c.categoria)?.name ?? c.categoria} detail={`${Math.round(c.pct)}% do gasto`} value={nami.money(c.total)} />)}</div>}
        </section>
      </div>

      {current.a_pagar.length > 0 && (
        <section aria-labelledby="nm-pagar">
          <SectionHeader title="A pagar" id="nm-pagar" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => nami.goto('recurring')}>Ver recorrentes</Button>} />
          <div className="ds-list">{current.a_pagar.map((p) => <PayRow key={payableKey(p)} item={p} today={today} asked={asked.get(p.id)} />)}</div>
        </section>
      )}

      <section aria-labelledby="nm-ult">
        <SectionHeader title="Últimos lançamentos" id="nm-ult" action={<Button variant="ghost" size="sm" iconRight="right" onClick={() => nami.goto('transactions')}>Ver todos</Button>} />
        {recent.data === null
          ? recent.status === 'error' ? <ErrorState onRetry={recent.retry} /> : <LoadingState count={2} />
          : recent.data.transactions.length === 0
            ? <><p className="nm-note">O que você lançar aparece aqui.</p><Button icon="add" onClick={() => nami.openEntry()}>Lançar</Button></>
            : <div className="ds-list">{recent.data.transactions.map((tx) => <TxRow key={tx.id} tx={tx} today={today} onOpen={() => (tx.tipo === 'Transferencia' ? nami.goto('transactions') : nami.openEntry({ edit: tx }))} />)}</div>}
      </section>

      <Restart since={current.tracking_since} today={today} />
    </div>
  )
}

/** Barra do mês: já gastou | ainda vai sair | livre, com a renda explicada embaixo. */
function Split({ plan }: { plan: Plan }) {
  const { money } = useNami()
  // Base da barra: a maior entre a renda e (gasto + a sair), para a barra nunca passar de 100% quando o mês estoura.
  const metas = plan.metas_mes ?? { guardado: 0, saiu: 0 }
  const base = Math.max(plan.renda_total + metas.saiu, plan.barra.gasto + plan.barra.a_sair + metas.guardado)
  const segs = [
    { key: 'gasto', label: 'Já gastou', value: plan.barra.gasto, cls: 'nm-seg-gasto' },
    { key: 'asair', label: 'Ainda vai sair', value: plan.barra.a_sair, cls: 'nm-seg-asair' },
    // Separado não é gasto nem conta a pagar: tem o pedaço dele, e só aparece para quem usa metas.
    ...(metas.guardado > 0 ? [{ key: 'metas', label: 'Para as metas', value: metas.guardado, cls: 'nm-seg-metas' }] : []),
    { key: 'livre', label: 'Livre', value: plan.barra.livre, cls: 'nm-seg-livre' },
  ]
  return (
    <div className="ds-card nm-pend">
      <div className="nm-bar" role="img" aria-label={`Renda ${money(plan.renda_total)}: ${segs.map((s) => `${s.label.toLowerCase()} ${money(s.value)}`).join(', ')}`}>
        {base > 0 && segs.filter((s) => s.value > 0).map((s) => <span key={s.key} className={cx('nm-seg', s.cls)} style={{ flex: s.value / base }} />)}
      </div>
      <ul className="nm-legend">
        {segs.map((s) => <li key={s.key}><i className={cx('nm-sw', s.cls)} /> {s.label} <b>{money(s.value)}</b></li>)}
      </ul>
      <p className="nm-note">
        Renda do mês: {money(plan.renda_total)}
        {plan.renda_pendente > 0 && ` (${money(plan.renda_recebida)} já entrou, ${money(plan.renda_pendente)} ainda vai entrar)`}{metas.saiu > 0 && `, mais ${money(metas.saiu)} que vieram das metas`}.
        {plan.estourou && ` Saiu ${money(-plan.livre)} a mais do que entrou.`} Compras no cartão já contam; pagar a fatura não é gasto.
      </p>
      {plan.saldo_contas !== null && plan.is_current && <p className="nm-note">Saldo nas contas: {money(plan.saldo_contas)}</p>}
      {plan.loans_fora_do_livre && <p className="nm-note">O “livre” ainda não desconta as parcelas de empréstimo.</p>}
    </div>
  )
}

function PayRow({ item, today, asked }: { item: PlanPayable; today: string; asked?: string }) {
  const nami = useNami()
  const late = item.status === 'atrasada'
  const icon = item.kind === 'fatura' ? 'card' : item.kind === 'emprestimo' ? 'loan' : item.kind === 'pessoa' ? 'person' : item.kind === 'assinatura' ? 'recurring' : 'invoice'
  const [reminded, setReminded] = useState(false)
  // Lembrete na Kaguya (spec 047): vira tarefa com a data de vencimento. A proteção contra duplicata é do servidor.
  const remind = async () => {
    try {
      const r = await kaguyaApi.createReminder({ title: item.kind === 'fatura' ? `Pagar fatura ${item.name.replace(/^Fatura /, '')}` : `Pagar ${item.name}`, due_date: item.due, amount: item.valor })
      setReminded(true)
      if (!r.duplicate) nami.noUndo()
      toast(r.duplicate ? 'Já existe um lembrete para este vencimento' : 'Lembrete criado na Kaguya', { tone: 'success' })
    } catch { toast('Não foi possível criar o lembrete.', { tone: 'error' }) }
  }
  return (
    <div className="ds-lrow nm-act" style={{ '--ds-ch': categoryHue(item.kind) } as CSSProperties}>
      <span className="ds-lead"><Icon name={icon} size={18} /></span>
      <span className="ds-t"><b>{item.name}</b><span>{late ? 'venceu' : 'vence'} {fmtRelative(item.due, today)}{item.plano_divida ? ' · parte do plano' : ''}</span></span>
      <StatusChip status="planned" label={late ? 'Em aberto' : 'Pendente'} />
      <span className="nm-amt">{nami.money(item.valor)}</span>
      <IconButton icon={reminded ? 'check' : 'bell'} label={reminded ? `Lembrete de ${item.name} criado` : `Lembrar de ${item.name} na Kaguya`} onClick={() => void remind()} disabled={reminded} />
      {asked ? <span className="nm-note">{asked}</span> : <Button size="sm" onClick={() => nami.openPay(payRequestOf(item))}>{item.kind === 'fatura' && !item.plano_divida ? 'Pagar' : 'Paguei'}</Button>}
    </div>
  )
}

/** "Recomeçar de hoje": os números passam a contar só de hoje em diante. Nada é apagado. */
function Restart({ since, today }: { since: string | null; today: string }) {
  const nami = useNami()
  const { busy, run } = useTapLock('recomecar')
  const [note, setNote] = useState('')
  const sending = busy.has('recomecar')
  const restart = () => void run(['recomecar'], async () => {
    setNote('')
    try {
      const r = await namiApi.restartSetup()
      nami.offerUndo('Pronto: contando a partir de hoje', { type: 'setup', token: r.undo_token })
      nami.reload()
    } catch (e) { setNote(friendly(e, 'Não consegui recomeçar agora. Confira a internet e tente de novo.')) }
  })
  return (
    <section aria-labelledby="nm-recomecar">
      <SectionHeader title="Recomeçar de hoje" id="nm-recomecar" />
      <p className="nm-note">Os números passam a contar só de hoje em diante. Nada é apagado: o que já foi lançado continua em Lançamentos.{since && since !== today ? ` Hoje a conta começa em ${fmtDate(since)}` : ''}</p>
      <Button icon="refresh" disabled={sending} onClick={restart}>{sending ? 'Enviando…' : 'Recomeçar de hoje'}</Button>
      {note && <p className="nm-pend-note" role="alert">{note}</p>}
    </section>
  )
}
