// Recorrente: UM formulário para conta fixa, assinatura e entrada (salário). Mesmos campos, tipo diferente.

import { useState } from 'react'
import { todayISO } from '../../../design/core/format'
import { confirm } from '../../../design/headless/confirm'
import { toast } from '../../../design/headless/toast'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, CancelButton, Field, Input, Modal, MoneyInput, NumberInput, SegmentedControl, SettingRow, Select, Toggle } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useNami } from '../context'
import { changeFrom, dueDay, KIND_ONE, kindOf, MAX_BUSINESS_DAY, nextBillingDate } from '../lib/recurring'
import { namiApi } from '../namiApi'
import type { RecurringKind, RecurringStatusItem } from '../types'
import { BusinessDayHint, DayRule } from './BusinessDay'

// Rascunho do formulário (tudo que a pessoa pode editar). `valor` é null enquanto o campo está vazio; `auto` = lançar a despesa sozinho no vencimento.
// `util` = cai num dia útil (`nth`), e não num dia fixo (`day`); os dois ficam guardados ao trocar de um para o outro.
interface Draft { name: string; kind: RecurringKind; valor: number | null; day: number; util: boolean; nth: number; ciclo: 'mensal' | 'anual'; conta: string; categoria: string; auto: boolean }
// Mensagem de erro por campo (campo ausente = sem erro).
type Errors = Partial<Record<'name' | 'valor' | 'day' | 'conta', string>>

// Categoria sugerida ao trocar o tipo (só vale para recorrente novo; editar mantém a categoria gravada).
const DEFAULT_CATEGORY: Record<RecurringKind, string> = { assinatura: 'Assinaturas', conta_fixa: 'Moradia', renda: 'Receita' }

/** Como o recorrente estava, para o Desfazer da edição e o da remoção. */
const before = (item: RecurringStatusItem) => ({
  name: item.name, valor: item.valor_cadastrado ?? item.valor, ciclo: item.ciclo, conta: item.conta, kind: kindOf(item), auto_lancar: item.auto_lancar,
  next_billing: item.next_billing, ...(item.dia_util ? { dia_util: item.dia_util } : { dia_util: 0, next_billing_day: dueDay(item) }),
})

// `item = null` cria um recorrente novo; com item, edita (e libera "Remover").
export function RecurringForm({ item, onClose }: { item: RecurringStatusItem | null; onClose: () => void }) {
  const nami = useNami()
  const today = todayISO()
  // Valores iniciais calculados uma vez: no novo, dia = hoje e assinatura nasce com lançamento automático ligado.
  const [d, setD] = useState<Draft>(() => {
    const kind = item ? kindOf(item) : 'conta_fixa'
    return {
      name: item?.name ?? '', kind, valor: item?.valor_cadastrado ?? item?.valor ?? null, day: item ? dueDay(item) : Number(today.slice(8)),
      util: Boolean(item?.dia_util), nth: item?.dia_util ?? 5,
      ciclo: (item?.ciclo as 'mensal' | 'anual') ?? 'mensal', conta: item?.conta ?? nami.defaultSource?.name ?? '',
      categoria: item?.categoria ?? DEFAULT_CATEGORY[kind], auto: item?.auto_lancar ?? kind === 'assinatura',
    }
  })
  const [errors, setErrors] = useState<Errors>({})
  const [saving, setSaving] = useState(false)
  // Todo ajuste passa por aqui: aplica, marca o formulário como alterado (pergunta antes de fechar) e limpa erros antigos.
  const set = (patch: Partial<Draft>) => { setD((c) => ({ ...c, ...patch })); setErrors({}) }

  // Entrada cai numa conta; despesa pode sair de conta ou cartão.
  const options = nami.sources.filter((s) => d.kind !== 'renda' || s.kind === 'account')
  const categories = nami.categories.filter((c) => (d.kind === 'renda' ? c.kind === 'in' : c.kind === 'out'))

  // Trocar o tipo reaplica categoria e lançamento automático padrão; se virou "Entrada" e a conta escolhida era cartão, limpa
  // a conta (entrada só cai em conta, nunca em cartão).
  const changeKind = (kind: RecurringKind) => set({ kind, categoria: DEFAULT_CATEGORY[kind], auto: kind === 'assinatura', conta: kind === 'renda' && nami.sources.find((s) => s.name === d.conta)?.kind === 'card' ? '' : d.conta })

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('recorrente', d, setD, { item: item?.id, title: (v) => v.name.trim() || 'uma conta que se repete' })
  // Valida tudo de uma vez (mostra todos os erros juntos) e grava. Na edição, só manda a data do próximo vencimento
  // se o dia mudou, para não reiniciar o ciclo à toa.
  const save = async () => {
    const e: Errors = {}
    if (!d.name.trim()) e.name = 'Dê um nome (ex.: Luz, Netflix, Salário).'
    if (d.valor === null || !(d.valor > 0)) e.valor = 'Informe o valor.'
    if (d.util) { if (!Number.isInteger(d.nth) || d.nth < 1 || d.nth > MAX_BUSINESS_DAY) e.day = `De 1 a ${MAX_BUSINESS_DAY}.` }
    else if (!Number.isInteger(d.day) || d.day < 1 || d.day > 31) e.day = 'Dia de 1 a 31.'
    if (!d.conta) e.conta = d.kind === 'renda' ? 'Escolha a conta que recebe.' : 'Escolha a conta ou o cartão.'
    if (Object.keys(e).length) { setErrors(e); return }
    setSaving(true)
    try {
      const body = { name: d.name.trim(), valor: d.valor as number, ciclo: d.ciclo, conta: d.conta, kind: d.kind, auto_lancar: d.auto }
      // No dia útil, a data de cada mês é conta do servidor.
      const fixed = (from: string) => ({ next_billing_day: d.day, next_billing: nextBillingDate(d.day, from) })
      if (item) {
        const ruleChanged = d.util ? d.nth !== item.dia_util : Boolean(item.dia_util) || d.day !== dueDay(item)
        const when = !ruleChanged ? {} : d.util ? { dia_util: d.nth } : { ...fixed(changeFrom(item.next_billing, today)), dia_util: 0 }
        await namiApi.updateSubscription(item.id, { ...body, ...when })
      } else {
        await namiApi.createSubscription({ ...body, categoria: d.categoria, ...(d.util ? { dia_util: d.nth } : fixed(today)) })
      }
      if (item) nami.offerUndo(`Editado: ${item.name}`, { type: 'subscription-edited', id: item.id, body: before(item) })
      else { nami.noUndo(); toast(`${KIND_ONE[d.kind]} cadastrada: ${d.name.trim()}`, { tone: 'success' }) }
      nami.reload()
      kept.done()
      onClose()
    } catch (err) {
      kept.failed(err)
      setErrors({ name: err instanceof Error ? err.message : 'Não foi possível salvar. Tente de novo.' })
    } finally {
      setSaving(false)
    }
  }

  // Remove com confirmação; o Desfazer recria o recorrente com os mesmos dados.
  const remove = async () => {
    if (!item) return
    const ok = await confirm({ title: `Remover ${item.name}?`, body: 'Ele sai da lista e do plano do mês. Você poderá desfazer logo depois.', confirmLabel: 'Remover', danger: true })
    if (!ok) return
    try {
      await namiApi.deleteSubscription(item.id)
      nami.reload()
      nami.offerUndo(`Removido: ${item.name}`, {
        type: 'subscription-deleted',
        id: item.id,
        body: { ...before(item), categoria: item.categoria },
      })
      
      kept.done()
      
      onClose()
    } catch (err) {
      toast(err instanceof Error ? err.message : 'Não foi possível remover.', { tone: 'error' })
    }
  }
  // Ctrl/Cmd+Enter salva de qualquer campo.
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])

  return (
    <Modal
      title={item ? `Editar ${item.name}` : 'Novo recorrente'}
      onClose={onClose}
      draft={kept}
      footer={
        <>
          {item && <Button variant="ghost" icon="delete" onClick={() => void remove()} disabled={saving}>Remover</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" onClick={() => void save()} disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      }
    >
      <SegmentedControl
        label="Tipo"
        value={d.kind}
        onChange={changeKind}
        options={[{ value: 'conta_fixa', label: 'Conta fixa', icon: 'invoice' }, { value: 'assinatura', label: 'Assinatura', icon: 'recurring' }, { value: 'renda', label: 'Entrada', icon: 'income' }]}
      />
      <Field label="Nome" error={errors.name}>{(a) => <Input {...a} data-autofocus="" value={d.name} placeholder={d.kind === 'renda' ? 'Ex.: Salário' : d.kind === 'assinatura' ? 'Ex.: Netflix' : 'Ex.: Luz'} autoComplete="off" onChange={(e) => set({ name: e.target.value })} />}</Field>
      <DayRule util={Boolean(d.util)} onChange={(util) => set({ util })} />
      <div className="ds-cols2" style={{ gap: 12 }}>
        <Field label={d.kind === 'conta_fixa' ? 'Valor esperado' : 'Valor'} hint={d.kind === 'conta_fixa' ? 'Você confirma o valor real quando pagar.' : undefined} error={errors.valor}>
          {(a) => <MoneyInput {...a} value={d.valor} onChange={(valor) => set({ valor })} />}
        </Field>
        {d.util
          ? <Field label="Qual dia útil" hint={<BusinessDayHint n={d.nth} />} error={errors.day}>{(a) => <NumberInput {...a} min={1} max={MAX_BUSINESS_DAY} value={d.nth} onChange={(e) => set({ nth: Number(e.target.value) })} />}</Field>
          : <Field label="Dia do mês" error={errors.day}>{(a) => <NumberInput {...a} min={1} max={31} value={d.day} onChange={(e) => set({ day: Number(e.target.value) })} />}</Field>}
      </div>
      <div className="ds-cols2" style={{ gap: 12 }}>
        <Field label={d.kind === 'renda' ? 'Cai em' : 'Paga com'} error={errors.conta}>
          {(a) => (
            <Select {...a} value={d.conta} onChange={(e) => set({ conta: e.target.value })}>
              <option value="">Escolha…</option>
              {options.map((s) => <option key={`${s.kind}${s.id}`} value={s.name}>{s.name}</option>)}
            </Select>
          )}
        </Field>
        <Field label="Repete">
          {(a) => <Select {...a} value={d.ciclo} onChange={(e) => set({ ciclo: e.target.value as 'mensal' | 'anual' })}><option value="mensal">Todo mês</option><option value="anual">Todo ano</option></Select>}
        </Field>
      </div>
      {!item && (
        <Field label="Categoria">
          {(a) => <Select {...a} value={d.categoria} onChange={(e) => set({ categoria: e.target.value })}>{categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>}
        </Field>
      )}
      <SettingRow title="Lançar sozinho no vencimento" help={d.kind === 'assinatura' ? 'Valor fixo: a Nami lança no dia, sem perguntar.' : 'Desligado: você confirma o valor quando chegar o dia.'}>
        <Toggle label="Lançar sozinho no vencimento" checked={d.auto} onChange={(auto) => set({ auto })} />
      </SettingRow>
    </Modal>
  )
}
