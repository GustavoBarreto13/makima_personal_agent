// Gasto da viagem: entra na viagem e na Nami ao mesmo tempo. Se um dos dois falhar, nada é salvo.

import { useState } from 'react'
import { fmtMoney } from '../../../design/core/format'
import { Button, CancelButton, DatePicker, Field, Input, Modal, MoneyInput, Select } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useLoad } from '../../mai/lib/useLoad'
import { namiApi } from '../../nami/namiApi'
import { useYato } from '../context'
import type { ExpenseDraft } from '../lib/expense'
import { CATEGORIES, CATEGORY } from '../lib/trips'
import type { BudgetCategory, Trip } from '../types'
import { yatoApi } from '../yatoApi'

export function ExpenseForm({ trip, draft, onClose }: { trip: Trip; draft?: ExpenseDraft; onClose: () => void }) {
  const yato = useYato()
  const [initial] = useState<ExpenseDraft>(() => draft ?? { category: 'alimentacao', amount: null, description: '', date: yato.today })
  const [f, setF] = useState(initial)
  const [account, setAccount] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const { state, retry } = useLoad(() => namiApi.getAccounts().then((r) => r.accounts), [])
  const accounts = state.status === 'ok' ? state.data : []
  // Sem escolha ainda: a última conta usada aqui, ou a primeira da lista.
  const chosen = account || (accounts.find((a) => a.name === yato.prefs.account) ?? accounts[0])?.name || ''
  const set = (patch: Partial<ExpenseDraft>) => { setF((cur) => ({ ...cur, ...patch })); setError(null) }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('viagem-gasto', f, setF, { within: trip.id, title: (v) => v.description.trim() || 'um gasto' })
  const submit = async () => {
    if (!f.amount || f.amount <= 0) return setError('Diga o valor.')
    if (!chosen) return setError('Escolha a conta de onde saiu.')
    // Sem descrição, vale o nome da categoria: um campo a menos para preencher.
    const description = f.description.trim() || CATEGORY[f.category].label
    setSaving(true)
    const ok = await yato.act(
      () => yatoApi.logExpense(trip.id, { category: f.category, amount: f.amount as number, description, account: chosen, date: f.date }),
      `${fmtMoney(f.amount)} em ${description}, também na Nami`,
      (r) => yatoApi.deleteExpense(trip.id, r.nami_transaction_id),
    )
    if (ok) { yato.setPrefs({ account: chosen }); kept.done(); onClose() } else setSaving(false)
  }

  return (
    <Modal title="Registrar gasto" draft={kept} onClose={onClose}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" icon="check" kbd="Ctrl+↵" disabled={saving} onClick={() => void submit()}>Salvar</Button></>}>
      <div className="ds-stack" onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); void submit() } }}>
        <Field label="Valor">{(a) => <MoneyInput {...a} value={f.amount} onChange={(amount) => set({ amount })} />}</Field>
        <Field label="Com o quê">{(a) => <Input {...a} value={f.description} autoComplete="off" placeholder={CATEGORY[f.category].label} onChange={(e) => set({ description: e.target.value })} />}</Field>
        <div className="ds-cols2">
          <Field label="Categoria">{(a) => <Select {...a} value={f.category} onChange={(e) => set({ category: e.target.value as BudgetCategory })}>{CATEGORIES.map((c) => <option key={c} value={c}>{CATEGORY[c].label}</option>)}</Select>}</Field>
          <Field label="Conta">
            {(a) => (
              <Select {...a} value={chosen} onChange={(e) => { setAccount(e.target.value); setError(null) }}>
                {!accounts.length && <option value="">{state.status === 'loading' ? 'Carregando…' : 'Nenhuma conta'}</option>}
                {accounts.map((x) => <option key={x.id} value={x.name}>{x.name}</option>)}
              </Select>
            )}
          </Field>
        </div>
        {state.status === 'error' && <p className="yt-note">As contas da Nami não carregaram. <Button size="sm" onClick={retry}>Tentar de novo</Button></p>}
        <Field label="Quando">{(a) => <DatePicker {...a} value={f.date} onChange={(date) => set({ date })} />}</Field>
        <p className="ds-hint">Entra na Nami junto. Se falhar, nada é salvo.</p>
        {error && <p className="ds-errmsg" role="alert">{error}</p>}
      </div>
    </Modal>
  )
}
