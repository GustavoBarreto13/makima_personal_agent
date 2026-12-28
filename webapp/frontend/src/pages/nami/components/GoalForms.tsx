// Janelas das metas: criar (tipo, nome, valor e data opcional), editar, separar, usar numa compra e tirar dinheiro.

import { useState } from 'react'
import { todayISO } from '../../../design/core/format'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, CancelButton, Chip, DatePicker, ErrorState, Field, Input, LoadingState, Modal, MoneyInput, NumberInput, SegmentedControl, Select } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useNami } from '../context'
import { goalsApi, newRequestId, type Goal, type GoalAction, type GoalKind, type GoalPatch } from '../goalsApi'
import { keyOf } from '../lib/entry'
import { friendly } from '../lib/errors'
import { useKeep } from '../lib/useKeep'
import { useTapLock } from '../lib/useTapLock'
import { namiApi } from '../namiApi'

const OFFLINE = 'Não consegui guardar agora. Confira a internet e tente de novo.'
const KINDS: { value: GoalKind; label: string }[] = [{ value: 'juntar', label: 'Juntar' }, { value: 'comprar', label: 'Comprar' }, { value: 'divida', label: 'Quitar dívida' }]

/** O que toda janela daqui faz ao gravar: trava o toque duplo, oferece Desfazer, recarrega e fecha. */
function useSend(onDone: (r: GoalAction) => void) {
  const nami = useNami()
  const { busy, run } = useTapLock('meta')
  const [error, setError] = useState<string | null>(null)
  const send = (message: string, call: () => Promise<GoalAction>) => void run(['meta'], async () => {
    setError(null)
    try {
      const r = await call()
      nami.offerUndo(message, { type: 'goal', token: r.undo_token })
      nami.reload()
      onDone(r)
    } catch (e) { setError(friendly(e, OFFLINE)) }
  })
  return { sending: busy.size > 0, error, setError, send }
}

/** Criar ou editar. Ao criar, `onDone` recebe a meta pronta para a tela abrir o detalhe dela. */
export function GoalForm({ goal, onClose, onDone }: { goal?: Goal; onClose: () => void; onDone?: (g: Goal | null) => void }) {
  const [requestId] = useState(newRequestId)
  const [kind, setKind] = useState<GoalKind>(goal?.tipo ?? 'juntar')
  const [name, setName] = useState(goal?.name ?? '')
  const [value, setValue] = useState<number | null>(goal?.valor ?? null)
  const [date, setDate] = useState(goal?.data_alvo ?? '')
  const [weekly, setWeekly] = useState<number | null>(goal?.valor_semanal ?? null)
  const [compare, setCompare] = useState(Boolean(goal?.compra))
  const [times, setTimes] = useState(goal?.compra?.parcelado.parcelas ?? 12)
  const [each, setEach] = useState<number | null>(goal?.compra?.parcelado.valor_parcela ?? null)
  const [debt, setDebt] = useState('')
  const debts = useKeep(() => (kind === 'divida' && !goal ? namiApi.getDebts() : Promise.resolve(null)), `dividas-${kind}`, 0)
  const { sending, error, setError, send } = useSend((r) => { kept.done(); onClose(); onDone?.(r.meta) })
  const isDebt = kind === 'divida'
  const chosen = debts.data?.dividas.find((d) => `${d.tipo}:${d.id}` === debt)

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('meta-dinheiro', { kind, name, value, date, weekly, compare, times, each, debt }, (v) => { setKind(v.kind); setName(v.name); setValue(v.value); setDate(v.date); setWeekly(v.weekly); setCompare(v.compare); setTimes(v.times); setEach(v.each); setDebt(v.debt) }, { item: goal?.id, title: (v) => v.name.trim() || 'uma meta' })
  const save = () => {
    if (isDebt && !goal) {
      if (!chosen) { setError('Escolha a dívida.'); return }
      send(`Meta ${chosen.name} criada`, () => goalsApi.create({ tipo: 'divida', divida: chosen.id, request_id: requestId }))
      return
    }
    if (!name.trim()) { setError('Dê um nome para a meta.'); return }
    if (goal && isDebt) { send('Nome da meta mudado', () => goalsApi.update(goal.id, { name: name.trim() })); return }
    if (value === null || !(value > 0)) { setError('Ponha o valor.'); return }
    if (date && date < todayISO() && date !== goal?.data_alvo) { setError('Escolha uma data de hoje em diante.'); return }
    if (compare && (each === null || !(each > 0) || !(times >= 2 && times <= 120))) { setError('Para comparar, ponha as vezes (2 a 120) e o valor de cada uma.'); return }
    const terms = compare ? { parcelas: times, valor_parcela: each ?? 0 } : {}
    if (!goal) {
      send(`Meta ${name.trim()} criada`, () => goalsApi.create({ tipo: kind, name: name.trim(), valor: value, data_alvo: date || null, valor_semanal: date ? 0 : weekly ?? 0, ...terms, request_id: requestId }))
      return
    }
    // Só o que mudou vai para o servidor: assim o Desfazer desta edição não mexe no resto.
    const patch: GoalPatch = {}
    if (name.trim() !== goal.name) patch.name = name.trim()
    if (value !== goal.valor) patch.valor = value
    if (date !== (goal.data_alvo ?? '')) patch.data_alvo = date || null
    if (!date && weekly !== goal.valor_semanal) patch.valor_semanal = weekly ?? 0
    if (compare) Object.assign(patch, terms)
    else if (goal.compra) Object.assign(patch, { parcelas: 0, valor_parcela: 0 })
    if (Object.keys(patch).length === 0) { kept.done(); onClose(); return }
    send(`Meta ${name.trim()} mudada`, () => goalsApi.update(goal.id, patch))
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (e) => { e.preventDefault(); save() } }])

  return (
    <Modal size="sm" title={goal ? 'Editar meta' : 'Nova meta'} onClose={onClose} draft={kept}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" disabled={sending} onClick={save}>{sending ? 'Guardando…' : goal ? 'Guardar' : 'Criar meta'}</Button></>}>
      {!goal && <SegmentedControl label="Tipo da meta" value={kind} options={KINDS} onChange={(k) => { setKind(k); setError(null) }} />}
      {isDebt && !goal ? (
        debts.status === 'error' ? <ErrorState onRetry={debts.retry} />
          : !debts.data ? <LoadingState count={1} />
            : debts.data.dividas.length === 0 ? <p className="nm-note">Não há dívidas em Minhas dívidas. Cadastre uma lá e volte aqui.</p>
              : <Field label="Qual dívida" hint="O valor vem da dívida de verdade e anda sozinho a cada pagamento.">{(a) => (
                <Select {...a} data-autofocus="" value={debt} onChange={(e) => { setDebt(e.target.value); setError(null) }}>
                  <option value="">Escolha</option>
                  {debts.data?.dividas.map((d) => <option key={`${d.tipo}:${d.id}`} value={`${d.tipo}:${d.id}`}>{d.name}</option>)}
                </Select>)}</Field>
      ) : (
        <>
          <Field label="Nome">{(a) => <Input {...a} data-autofocus="" maxLength={80} placeholder={kind === 'comprar' ? 'Notebook' : 'Viagem de julho'} value={name} onChange={(e) => { setName(e.target.value); setError(null) }} />}</Field>
          {!isDebt && <>
            <Field label={kind === 'comprar' ? 'Preço à vista' : 'Quanto'}>{(a) => <MoneyInput {...a} value={value} onChange={(v) => { setValue(v); setError(null) }} />}</Field>
            <Field label="Para quando (opcional)">{(a) => <DatePicker {...a} value={date} onChange={(d) => { setDate(d); setError(null) }} />}</Field>
            {/* Com data, a Nami calcula o valor da semana; sem data, só ela sabe quanto consegue. Nunca os dois. */}
            {date ? <Button variant="ghost" size="sm" onClick={() => setDate('')}>Tirar a data</Button>
              : <Field label="Quanto por semana? (opcional)">{(a) => <MoneyInput {...a} value={weekly} onChange={setWeekly} />}</Field>}
            {kind === 'comprar' && <div><Chip on={compare} onClick={() => setCompare(!compare)}>Comparar com parcelado</Chip></div>}
            {kind === 'comprar' && compare && (
              <div className="nm-two">
                <Field label="Em quantas vezes">{(a) => <NumberInput {...a} min={2} max={120} value={times} onChange={(e) => setTimes(Number(e.target.value))} />}</Field>
                <Field label="Valor de cada uma">{(a) => <MoneyInput {...a} value={each} onChange={setEach} />}</Field>
              </div>
            )}
          </>}
        </>
      )}
      {error && <p className="nm-pend-note" role="alert">{error}</p>}
    </Modal>
  )
}

/** "Separei" com outro valor, ou devolver dinheiro da meta para o livre. */
export function GoalMoneyForm({ goal, taking, onClose }: { goal: Goal; taking: boolean; onClose: () => void }) {
  const nami = useNami()
  const [requestId] = useState(newRequestId)
  const [value, setValue] = useState<number | null>(taking ? goal.guardado : goal.sugestao_semana || null)
  const { sending, error, setError, send } = useSend(onClose)
  const save = () => {
    if (value === null || !(value > 0)) { setError('Ponha o valor.'); return }
    if (taking && value > goal.guardado) { setError(`Há ${nami.money(goal.guardado)} guardados nesta meta.`); return }
    if (taking) send(`${nami.money(value)} tirados de ${goal.name}`, () => goalsApi.take(goal.id, value, requestId))
    else send(`${nami.money(value)} separados para ${goal.name}`, () => goalsApi.save(goal.id, value, requestId))
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (e) => { e.preventDefault(); save() } }])
  return (
    <Modal size="sm" title={taking ? 'Tirar dinheiro' : 'Separar dinheiro'} onClose={onClose} footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={sending} onClick={save}>{sending ? 'Guardando…' : taking ? 'Tirar da meta' : 'Separei'}</Button></>}>
      <p className="nm-note">{taking ? 'O valor volta para o livre do mês. Se foi para comprar, escolha “Usei o dinheiro”.' : 'Não é gasto: o dinheiro continua seu, só sai do livre.'}</p>
      <Field label="Quanto" error={error}>{(a) => <MoneyInput {...a} data-autofocus="" value={value} onChange={(v) => { setValue(v); setError(null) }} />}</Field>
    </Modal>
  )
}

/** "Usei o dinheiro da meta": lança o gasto e tira da meta juntos, com um Desfazer só. */
export function GoalUseForm({ goal, onClose }: { goal: Goal; onClose: () => void }) {
  const nami = useNami()
  const [requestId] = useState(newRequestId)
  const [value, setValue] = useState<number | null>(goal.guardado)
  const [source, setSource] = useState(keyOf(nami.defaultSource))
  const [finish, setFinish] = useState(goal.situacao === 'pronta')
  const { sending, error, setError, send } = useSend(onClose)
  const from = nami.sources.find((s) => keyOf(s) === source)
  const cards = nami.sources.filter((s) => s.kind === 'card')
  const save = () => {
    if (value === null || !(value > 0)) { setError('Ponha o valor.'); return }
    if (value > goal.guardado) { setError(`Há ${nami.money(goal.guardado)} guardados nesta meta. O que passar disso, lance como um gasto comum.`); return }
    if (!from) { setError('Escolha de onde o dinheiro saiu.'); return }
    send(`Compra de ${nami.money(value)} com ${goal.name}`, () => goalsApi.use(goal.id, { valor: value, ...(from.kind === 'card' ? { card_id: from.id } : { conta: from.name }), encerrar: finish, request_id: requestId }))
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (e) => { e.preventDefault(); save() } }])
  return (
    <Modal size="sm" title="Usei o dinheiro da meta" onClose={onClose} footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={sending} onClick={save}>{sending ? 'Lançando…' : 'Lançar compra'}</Button></>}>
      <p className="nm-note">Lança o gasto e tira da meta de uma vez. O seu livre não muda.</p>
      <Field label="Quanto">{(a) => <MoneyInput {...a} data-autofocus="" value={value} onChange={(v) => { setValue(v); setError(null) }} />}</Field>
      <Field label="Saiu de">{(a) => (
        <Select {...a} value={source} onChange={(e) => { setSource(e.target.value); setError(null) }}>
          <option value="">Escolha</option>
          <optgroup label="Contas">{nami.sources.filter((s) => s.kind === 'account').map((s) => <option key={s.id} value={keyOf(s)}>{s.name}</option>)}</optgroup>
          {cards.length > 0 && <optgroup label="Cartões">{cards.map((s) => <option key={s.id} value={keyOf(s)}>{s.name}</option>)}</optgroup>}
        </Select>)}</Field>
      <div><Chip on={finish} onClick={() => setFinish(!finish)}>Terminei esta meta, pode arquivar</Chip></div>
      {error && <p className="nm-pend-note" role="alert">{error}</p>}
    </Modal>
  )
}
