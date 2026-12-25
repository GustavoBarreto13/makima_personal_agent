/**
 * BudgetScreen.tsx — Yato · Viagens (fatia 066)
 *
 * 3 números grandes (estimado/realizado/saldo) + barra por categoria + tabela
 * de gastos com selo "→ Nami" (lançamento atômico, ver log_trip_expense).
 */

import { useEffect, useState } from 'react'
import type { Trip, BudgetResponse, TripExpense } from '../types'
import { yatoApi } from '../yatoApi'
import { fmtRange, fmtBR, money } from '../dateUtils'
import { BudgetBar, CAT_LABEL } from '../components/BudgetBar'
import { Icon } from '../components/Icon'
import { goalsApi, newRequestId } from '../../nami/goalsApi'
import { readSession, writeSession } from '../../nami/lib/session'
import { friendly } from '../../nami/lib/errors'
import { UNDO_WINDOW_MS } from '../../nami/lib/undo'

// O recibo da meta recém-criada fica na sessão da aba: recarregar a página não tira o Desfazer. Mesmo prazo da Nami.
const UNDO_KEY = 'yato:desfazer-meta'
interface Receipt { trip: string; token: string; at: number }
const savedToken = (tripId: string): string => {
  const r = readSession<Receipt | null>(UNDO_KEY, null)
  return r && r.trip === tripId && Date.now() - r.at < UNDO_WINDOW_MS ? r.token : ''
}

// `reloadKey` muda quando algo gravou fora desta tela (ex.: novo gasto); `onChanged` avisa o resto do app.
interface BudgetScreenProps {
  trip: Trip
  onLogExpense: () => void
  reloadKey: number
  onChanged: () => void
}

// Tela de orçamento da viagem: três totais, barras por categoria e a tabela de gastos espelhados na Nami.
export function BudgetScreen({ trip, onLogExpense, reloadKey, onChanged }: BudgetScreenProps) {
  const [budget, setBudget] = useState<BudgetResponse | null>(null)
  const [expenses, setExpenses] = useState<TripExpense[]>([])

  const [saving, setSaving] = useState(false)          // criando ou desfazendo a meta (evita o toque duplo)
  const [requestId, setRequestId] = useState(newRequestId)  // o mesmo pedido, se a internet cair no meio
  const [undoToken, setUndoToken] = useState(() => savedToken(trip.id))   // recibo para desfazer a meta recém-criada
  const [goalNote, setGoalNote] = useState('')

  // Busca orçamento e gastos em paralelo; erro vira estado vazio (a tela não quebra).
  const load = () => {
    yatoApi.getBudget(trip.id).then(setBudget).catch(() => setBudget(null))
    yatoApi.listExpenses(trip.id).then(res => setExpenses(res.expenses)).catch(() => setExpenses([]))
  }
  useEffect(load, [trip.id, reloadKey])
  // Trocou de viagem: o recibo e o pedido eram da outra.
  useEffect(() => { setUndoToken(savedToken(trip.id)); setGoalNote(''); setRequestId(newRequestId()) }, [trip.id])

  // Remover o gasto aqui também remove a transação da Nami (o lançamento é atômico nos dois sentidos), por isso confirma antes.
  const handleDelete = async (e: TripExpense) => {
    if (!window.confirm(`Remover o gasto "${e.description}" (${money(e.amount)})? A transação correspondente na Nami também será removida.`)) return
    await yatoApi.deleteExpense(trip.id, e.nami_transaction_id)
    onChanged()
    load()
  }

  // Meta na Nami com o valor do orçamento e a data da viagem (spec 092, FR-036). O Desfazer fica no próprio cartão:
  // os avisos da Yato só mostram texto, sem botão.
  const sendGoal = async (undoing: boolean) => {
    setSaving(true)
    setGoalNote('')
    try {
      if (undoing) {
        await goalsApi.undo(undoToken)
        writeSession(UNDO_KEY, null)
        setUndoToken('')
        setRequestId(newRequestId())
      } else {
        const token = (await goalsApi.create({ trip_id: trip.id, request_id: requestId })).undo_token
        writeSession(UNDO_KEY, { trip: trip.id, token, at: Date.now() } satisfies Receipt)
        setUndoToken(token)
      }
      load()
    } catch (e) { setGoalNote(friendly(e, undoing ? 'Não deu para desfazer agora. Tente de novo.' : 'Não consegui criar a meta agora. Tente de novo.')) } finally { setSaving(false) }
  }

  if (!budget) return <div className="page"><p className="dim">Carregando orçamento…</p></div>

  // Saldo negativo = estourou o orçamento; muda a cor e a frase do cartão.
  const neg = budget.total_balance < 0

  return (
    <div className="page">
      <div className="section-head" style={{ marginTop: 4 }}>
        <h2 className="section-title">Orçamento</h2>
        <span className="section-sub">{trip.city}/{trip.state_uf} · {fmtRange(trip.start_date, trip.end_date)}</span>
        <button className="btn btn-primary btn-sm" style={{ marginLeft: 'auto' }} onClick={onLogExpense}>
          <Icon name="cifrao" /> Registrar gasto
        </button>
      </div>

      <div className="big3">
        <div className="card big-num"><span className="bn-k">estimado</span><span className="bn-v mono">{money(budget.total_estimated)}</span><span className="bn-s">{budget.items.length} categorias</span></div>
        <div className="card big-num"><span className="bn-k">realizado</span><span className="bn-v mono">{money(budget.total_actual)}</span><span className="bn-s">{expenses.length} lançamentos</span></div>
        <div className="card big-num">
          <span className="bn-k">saldo</span>
          <span className="bn-v mono" style={{ color: neg ? 'var(--budget-over)' : 'var(--budget-ok)' }}>{money(budget.total_balance)}</span>
          <span className="bn-s">{neg ? 'estourou — reveja as categorias' : 'ainda cabe um passeio'}</span>
        </div>
      </div>

      {(budget.meta || budget.total_estimated > 0) && (
        <div className="section">
          <div className="card" style={{ padding: 16, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}>
            {budget.meta
              ? <span>Já juntei <b className="mono">{money(budget.meta.juntado)}</b> de <span className="mono">{money(budget.meta.valor)}</span> ({budget.meta.pct}%)</span>
              : <><span>Quer juntar aos poucos para esta viagem?</span><button className="btn btn-sm" style={{ marginLeft: 'auto' }} disabled={saving} onClick={() => void sendGoal(false)}>{saving ? 'Criando…' : 'Criar meta na Nami'}</button></>}
            {budget.meta && undoToken && <button className="btn btn-sm" style={{ marginLeft: 'auto' }} disabled={saving} onClick={() => void sendGoal(true)}>{saving ? 'Desfazendo…' : 'Desfazer'}</button>}
            {goalNote && <span role="alert">{goalNote}</span>}
          </div>
        </div>
      )}

      <div className="section">
        <div className="card">
          <div className="dos-head" style={{ padding: '13px 18px' }}>
            <div className="dos-head-top">
              <span className="dos-kicker">por categoria</span>
              <span className="dos-checked">realizado sobre o trilho do estimado</span>
            </div>
          </div>
          <div className="bud-list">
            {budget.items.map(b => <BudgetBar key={b.category} item={b} />)}
          </div>
        </div>
      </div>

      <div className="section">
        <div className="section-head">
          <h2 className="section-title">Gastos</h2>
          <span className="section-sub">cada linha já espelhada nas finanças</span>
        </div>
        <div className="card" style={{ overflow: 'hidden' }}>
          {expenses.length === 0 && <p className="dim" style={{ padding: 16 }}>Nenhum gasto registrado ainda.</p>}
          {expenses.length > 0 && (
            <table className="exp-table">
              <thead><tr><th>data</th><th>categoria</th><th>descrição</th><th className="num">valor</th><th></th><th></th></tr></thead>
              <tbody>
                {expenses.map(e => (
                  <tr key={e.nami_transaction_id}>
                    <td>{fmtBR(e.date)}</td>
                    <td>{CAT_LABEL[e.category]}</td>
                    <td style={{ fontFamily: 'var(--sans)' }}>{e.description}</td>
                    <td className="num">{money(e.amount)}</td>
                    <td><span className="nami-seal" title="lançada nas finanças (Nami) no ato do registro">→ Nami</span></td>
                    <td>
                      <button onClick={() => handleDelete(e)} title="Remover gasto"
                              style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--ink-4)', fontSize: 13, lineHeight: 1, padding: 0 }}>
                        ✕
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  )
}
