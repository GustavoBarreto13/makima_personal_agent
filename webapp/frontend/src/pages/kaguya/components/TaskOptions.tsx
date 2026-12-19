import { useState, useEffect, useRef } from 'react'
import { Button, Input, Select, Field, IconButton, SegmentedControl, toast } from '../../../design'
import { kaguyaApi } from '../api'
import { useLoad } from '../lib/useLoad'
import { DEFAULT_LEAD_MIN, leadToSelect, selectToLead, leadOptionsFor } from '../lib/reminder'
import type { TaskValues } from '../lib/taskForm'
import { useKaguya } from '../context'

const clean = (name: string) => name.trim().replace(/^@+/, '').trim().replace(/\s+/g, ' ')
type Props = { value: TaskValues; change: (patch: TaskValues) => void }
export function TaskLocation({ value, change }: Props) {
  const { state, retry } = useLoad(async () => kaguyaApi.listContexts(), [])
  const k = useKaguya()
  const [adding, setAdding] = useState(false),
    [draft, setDraft] = useState(''),
    [busy, setBusy] = useState(false)
  const name = clean(draft)
  const places = state.status === 'ok' ? (state.data ?? []) : []
  const match = places.find((c) => clean(c.name).localeCompare(name, 'pt-BR', { sensitivity: 'base' }) === 0)
  function cancel() {
    setDraft('')
    setAdding(false)
  }
  async function add() {
    if (!name || busy) return
    setBusy(true)
    try {
      const { id } = match ?? (await kaguyaApi.createContext({ name }))
      if (id == null) throw Error('Não foi possível criar o local.')
      if (!match) {
        retry()
        k.reload()
      }
      change({ context_id: id })
      cancel()
    } catch (e) {
      toast(e instanceof Error ? e.message : 'Não foi possível criar o local.', { tone: 'error' })
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className={'locations ' + (places.length > 4 ? 'many' : '')}>
      <Field label="Local (@)">
        {() => (
          <SegmentedControl
            label="Local (@)"
            value={String(value.context_id ?? '')}
            options={[
              { value: '', label: 'Sem local' },
              ...places.map((p) => ({ value: String(p.id), label: clean(p.name) })),
              { value: 'new', label: 'Novo', icon: 'add', ariaLabel: 'Adicionar novo local' },
            ]}
            onChange={(v) => {
              if (v === 'new') {
                setAdding(true)
                return
              }
              cancel()
              change({ context_id: v ? Number(v) : null })
            }}
          />
        )}
      </Field>
      {state.status === 'error' && <Button onClick={retry}>Recarregar locais</Button>}
      {adding && (
        <div
          className="addPlace"
          onKeyDown={(e) => {
            e.stopPropagation()
            if (e.key === 'Enter') {
              e.preventDefault()
              void add()
            }
            if (e.key === 'Escape') cancel()
          }}
        >
          <Input
            aria-label="Nome do local"
            autoFocus
            maxLength={80}
            placeholder="Nome do local"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <Button variant="ghost" disabled={busy} onClick={cancel}>
            Cancelar
          </Button>
          <Button variant="primary" disabled={busy || !name} onClick={() => void add()}>
            {match ? 'Usar existente' : 'Adicionar'}
          </Button>
        </div>
      )}
    </div>
  )
}

function rows(minutes: number[]) {
  return minutes.map((m) => {
    const unit = m && m % 1440 === 0 ? 1440 : m && m % 60 === 0 ? 60 : 1
    return { amount: String(m / unit), unit }
  })
}
export function TaskReminders({ value, change, creating }: Props & { creating: boolean }) {
  const old = value.reminder_lead_min
  const leads = value.reminder_leads_min ?? (old === -1 ? [] : [old ?? DEFAULT_LEAD_MIN])
  const signature = leads.join(',')
  const [alerts, setAlerts] = useState(() => rows(leads))
  const [custom, setCustom] = useState(value.reminder_leads_min != null)
  const last = useRef(signature)
  useEffect(() => {
    if (signature !== last.current) {
      last.current = signature
      setAlerts(rows(leads))
    }
  }, [signature])
  const minutes = alerts.map((a) => Number(a.amount) * a.unit)
  const error =
    alerts.some((a) => !a.amount || !Number.isInteger(+a.amount) || +a.amount < 0) || minutes.some((m) => m > 10080)
      ? 'Use inteiros entre zero e sete dias de antecedência.'
      : new Set(minutes).size !== minutes.length
        ? 'Escolha horários diferentes.'
        : ''
  useEffect(() => {
    if (creating && !!value.reminderError !== !!error) change({ reminderError: !!error })
  }, [creating, error, value.reminderError, change])
  function apply(next: typeof alerts) {
    setAlerts(next)
    const list = next.map((a) => Number(a.amount) * a.unit)
    if (
      next.some((a) => !a.amount || !Number.isInteger(+a.amount) || +a.amount < 0) ||
      list.some((m) => m > 10080) ||
      new Set(list).size !== list.length
    )
      return
    last.current = list.join(',')
    change({ reminder_leads_min: list })
  }
  function add() {
    let m = 10
    while (minutes.includes(m)) m += 5
    setCustom(true)
    apply([...alerts, { amount: String(m), unit: 1 }])
  }
  return (
    <>
      {!custom ? (
        <Field label="Avisar">
          {(c) => (
            <Select
              {...c}
              value={leadToSelect(old)}
              onChange={(e) => change({ reminder_lead_min: selectToLead(e.target.value) })}
            >
              {leadOptionsFor(old).map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
      ) : (
        <>
          {!alerts.length && <small>Sem lembretes</small>}
          {alerts.map(({ amount, unit }, i) => (
            <div className="rem" key={i}>
              <Input
                aria-label={'Antecedência ' + (i + 1)}
                type="number"
                min={0}
                max={10080 / unit}
                value={amount}
                onChange={(e) => setAlerts(alerts.map((a, j) => (j === i ? { ...a, amount: e.target.value } : a)))}
                onBlur={() => {
                  if (minutes.join(',') !== last.current) apply(alerts)
                }}
              />
              <Select
                aria-label={'Unidade ' + (i + 1)}
                value={unit}
                onChange={(e) => apply(alerts.map((a, j) => (j === i ? { ...a, unit: Number(e.target.value) } : a)))}
              >
                <option value="1">min antes</option>
                <option value="60">{+amount === 1 ? 'hora' : 'horas'} antes</option>
                <option value="1440">{+amount === 1 ? 'dia' : 'dias'} antes</option>
              </Select>
              <IconButton
                icon="close"
                label={'Remover lembrete ' + (i + 1)}
                onClick={() => apply(alerts.filter((_, j) => j !== i))}
              />
            </div>
          ))}
          {error && <small role="alert">{error} A alteração não foi salva.</small>}
          <small className="ds-hint">Zero avisa na hora.</small>
        </>
      )}
      <Button variant="ghost" size="sm" icon="add" onClick={add}>
        Adicionar lembrete
      </Button>
      {!custom && (
        <Button size="sm" variant="ghost" onClick={() => setCustom(true)}>
          Personalizar
        </Button>
      )}
    </>
  )
}
