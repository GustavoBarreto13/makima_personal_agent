// Aba Orçamento: estimado e gasto por categoria, a meta na Nami e os gastos lançados.

import { useEffect, useState } from 'react'
import { fmtDate, fmtMoney } from '../../../design/core/format'
import { Button, EmptyState, ErrorState, Field, Icon, IconButton, LoadingState, Modal, MoneyInput, ProgressBar, SectionHeader } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import { goalsApi, newRequestId } from '../../nami/goalsApi'
import { friendly } from '../../nami/lib/errors'
import { readSession, writeSession } from '../../nami/lib/session'
import { UNDO_WINDOW_MS } from '../../nami/lib/undo'
import { useYato } from '../context'
import { CATEGORIES, CATEGORY } from '../lib/trips'
import type { BudgetCategory, BudgetResponse, Trip, TripExpense } from '../types'
import { yatoApi } from '../yatoApi'

// O recibo da meta vive na aba do navegador: recarregar a página não pode tirar o Desfazer, e outra viagem não pode recebê-lo.
const UNDO_KEY = 'yato:desfazer-meta'
interface Receipt { trip: string; token: string; at: number }
const savedToken = (tripId: string): string => {
  const r = readSession<Receipt | null>(UNDO_KEY, null)
  return r && r.trip === tripId && Date.now() - r.at < UNDO_WINDOW_MS ? r.token : ''
}

function Goal({ trip, budget }: { trip: Trip; budget: BudgetResponse }) {
  const { reload } = useYato()
  const [saving, setSaving] = useState(false)
  // O mesmo número de pedido se a internet cair no meio: a Nami não cria duas metas.
  const [requestId, setRequestId] = useState(newRequestId)
  const [token, setToken] = useState(() => savedToken(trip.id))
  const [note, setNote] = useState('')
  const send = async (undoing: boolean) => {
    setSaving(true)
    setNote('')
    try {
      if (undoing) {
        await goalsApi.undo(token)
        writeSession(UNDO_KEY, null)
        setToken('')
        setRequestId(newRequestId())
      } else {
        const made = (await goalsApi.create({ trip_id: trip.id, request_id: requestId })).undo_token
        writeSession(UNDO_KEY, { trip: trip.id, token: made, at: Date.now() } satisfies Receipt)
        setToken(made)
      }
      reload()
    } catch (e) { setNote(friendly(e, undoing ? 'Não deu para desfazer agora. Tente de novo.' : 'Não consegui criar a meta agora. Tente de novo.')) } finally { setSaving(false) }
  }
  if (!budget.meta && budget.total_estimated <= 0) return null
  return (
    <div className="ds-panel ds-card yt-goal">
      <Icon name="money" size={18} />
      {budget.meta
        ? <span>Já juntei <b>{fmtMoney(budget.meta.juntado)}</b> de {fmtMoney(budget.meta.valor)} ({budget.meta.pct}%)</span>
        : <><span>Quer juntar aos poucos para esta viagem?</span><Button size="sm" disabled={saving} onClick={() => void send(false)}>Criar meta na Nami</Button></>}
      {budget.meta && token && <Button size="sm" icon="undo" disabled={saving} onClick={() => void send(true)}>Desfazer</Button>}
      {note && <span className="ds-errmsg" role="alert">{note}</span>}
    </div>
  )
}

/** Quanto pretende gastar em cada categoria. Vazio é "ainda não sei". */
function EstimateForm({ trip, budget, onClose }: { trip: Trip; budget: BudgetResponse; onClose: () => void }) {
  const yato = useYato()
  const [initial] = useState(() => Object.fromEntries(CATEGORIES.map((c) => [c, budget.items.find((i) => i.category === c)?.estimated || null])) as Record<BudgetCategory, number | null>)
  const [values, setValues] = useState(initial)
  const [saving, setSaving] = useState(false)
  const changed = CATEGORIES.filter((c) => values[c] !== initial[c])
  const submit = async () => {
    if (!changed.length) { onClose(); return }
    setSaving(true)
    const ok = await yato.change(trip.id, () => yatoApi.setBudget(trip.id, changed.map((category) => ({ category, estimated: values[category] ?? 0 }))), 'Orçamento atualizado')
    if (ok) onClose(); else setSaving(false)
  }
  return (
    <Modal title="Quanto pretendo gastar" dirty={changed.length > 0} onClose={onClose} footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" icon="check" disabled={saving} onClick={() => void submit()}>Salvar</Button></>}>
      <p className="ds-hint">Preencha só o que souber. O resto pode ficar vazio.</p>
      <div className="ds-cols2">
        {CATEGORIES.map((c) => <Field key={c} label={CATEGORY[c].label}>{(a) => <MoneyInput {...a} value={values[c]} onChange={(v) => setValues((cur) => ({ ...cur, [c]: v }))} />}</Field>)}
      </div>
    </Modal>
  )
}

export function Budget({ trip }: { trip: Trip }) {
  const yato = useYato()
  const [editing, setEditing] = useState(false)
  const { state, retry } = useLoad(async () => {
    const [budget, expenses] = await Promise.all([yatoApi.getBudget(trip.id), yatoApi.listExpenses(trip.id)])
    return { budget, expenses: expenses.expenses }
  }, [trip.id, yato.rev])
  // Se a pessoa troca de viagem com a aba aberta, o formulário não pode mostrar os valores da outra.
  useEffect(() => setEditing(false), [trip.id])
  if (state.status === 'loading') return <LoadingState variant="stat" count={3} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const { budget, expenses } = state.data
  const rows = budget.items.filter((i) => i.estimated || i.actual)
  const remove = (e: TripExpense) => { void yato.act(() => yatoApi.deleteExpense(trip.id, e.nami_transaction_id), `${e.description} saiu daqui e da Nami`, () => yatoApi.restoreExpense(trip.id, e.nami_transaction_id, e.category)) }
  const edit = <Button size="sm" icon="edit" onClick={() => setEditing(true)}>{budget.total_estimated ? 'Editar valores' : 'Estimar valores'}</Button>
  return (
    <div className="ds-stack">
      <div className="yt-nums">
        <div className="ds-panel ds-card"><small>Pretendo gastar</small><b>{fmtMoney(budget.total_estimated)}</b></div>
        <div className="ds-panel ds-card"><small>Já gastei</small><b>{fmtMoney(budget.total_actual)}</b></div>
        {budget.total_estimated > 0 && <div className="ds-panel ds-card"><small>{budget.total_balance < 0 ? 'Acima do previsto' : 'Ainda tenho'}</small><b>{fmtMoney(Math.abs(budget.total_balance))}</b></div>}
      </div>
      <Goal key={trip.id} trip={trip} budget={budget} />
      <section className="ds-panel ds-card" aria-labelledby="yt-cat">
        <SectionHeader title="Por categoria" id="yt-cat" action={edit} />
        {rows.length === 0 ? <p className="ds-hint">Nada estimado ainda. Dá para registrar gastos mesmo assim.</p> : rows.map((i) => (
          <div key={i.category} className="yt-cat">
            <Icon name={CATEGORY[i.category].icon} size={16} />
            <span>{CATEGORY[i.category].label}</span>
            <span className="ds-num">{fmtMoney(i.actual)}{i.estimated > 0 && <small> de {fmtMoney(i.estimated)}</small>}</span>
            {i.estimated > 0 && <ProgressBar value={Math.min(i.actual, i.estimated)} max={i.estimated} label={`${CATEGORY[i.category].label}: ${fmtMoney(i.actual)} de ${fmtMoney(i.estimated)}`} />}
          </div>
        ))}
      </section>
      <section aria-labelledby="yt-gastos">
        <SectionHeader title="Gastos" id="yt-gastos" mono={expenses.length || undefined} action={<Button icon="add" size="sm" onClick={() => yato.openExpense(trip)}>Registrar gasto</Button>} />
        {expenses.length === 0 ? <EmptyState icon="invoice" title="Nenhum gasto ainda" hint="O que você registrar aqui entra na Nami na mesma hora." /> : (
          <div className="ds-list">
            {expenses.map((e) => (
              <div key={e.nami_transaction_id} className="ds-lrow yt-place">
                <span className="ds-lead"><Icon name={CATEGORY[e.category].icon} size={18} /></span>
                <span className="ds-t"><b>{e.description}</b><span>{fmtDate(e.date)} · {CATEGORY[e.category].label} · na Nami</span></span>
                <b className="ds-num">{fmtMoney(e.amount)}</b>
                <IconButton icon="delete" label={`Remover ${e.description}`} onClick={() => remove(e)} />
              </div>
            ))}
          </div>
        )}
      </section>
      {editing && <EstimateForm trip={trip} budget={budget} onClose={() => setEditing(false)} />}
    </div>
  )
}
