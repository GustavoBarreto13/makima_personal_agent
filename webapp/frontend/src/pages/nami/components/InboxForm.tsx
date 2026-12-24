// Completar um aviso que a Nami não entendeu, ou corrigir uma pendência: o que foi, quanto e de onde saiu.
// Devolve só o que mudou. O rascunho mora no componente pai, para não se perder quando a lista recarrega.

import { useId, useState, type FormEvent } from 'react'
import { Button, Field, Input, MoneyInput, SegmentedControl, Select } from '../../../design'
import { useNami } from '../context'
import { categoriesFor, NO_CATEGORY } from '../lib/categories'
import type { InboxItem, InboxPatch } from '../types'

type Kind = 'gasto' | 'entrada' | 'estorno'
export interface FormDraft {
  kind: Kind; valor: number | null; merchant: string; origin: string
  /** Categoria escolhida aqui, ou null se a pessoa não mexeu nela (vale a da pendência). */
  categoria: string | null
}

/** Origem em um texto só ("card:c1"), porque os ids de conta e cartão podem se repetir entre si. */
const originOf = (i: InboxItem) => (i.card_id ? `card:${i.card_id}` : i.account_id ? `account:${i.account_id}` : '')

/** Rascunho inicial a partir do que já se sabe da pendência. */
export const formOf = (i: InboxItem): FormDraft => ({ kind: i.kind === 'nao_entendi' ? 'gasto' : i.kind, valor: i.valor, merchant: i.merchant ?? '', origin: originOf(i), categoria: null })

export function InboxForm({ item, draft, onDraft, disabled, submitLabel, onSubmit, onClose }: {
  item: InboxItem; draft: FormDraft; onDraft: (d: FormDraft) => void; disabled: boolean
  submitLabel: string; onSubmit: (patch: InboxPatch) => void; onClose: () => void
}) {
  const nami = useNami()
  const formId = useId()
  const [errors, setErrors] = useState<{ valor?: string; merchant?: string; origin?: string }>({})
  const set = (patch: Partial<FormDraft>) => { onDraft({ ...draft, ...patch }); setErrors({}) }
  // A escolha continua no rascunho mesmo quando não serve para o tipo atual: voltar de "Entrada" para "Gasto" a traz de volta.
  const categories = categoriesFor(draft.kind, nami.categories)
  const wanted = draft.categoria ?? item.categoria
  const categoria = categories.some((c) => c.id === wanted) ? wanted : ''

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (disabled) return
    const merchant = draft.merchant.trim()
    const found = {
      ...(draft.valor === null || !(draft.valor > 0) ? { valor: 'Ponha um valor. Pode ser aproximado.' } : {}),
      ...(merchant ? {} : { merchant: 'Escreva o que foi, do seu jeito.' }),
      ...(draft.origin ? {} : { origin: 'Escolha o cartão ou a conta.' }),
    }
    if (Object.keys(found).length > 0) { setErrors(found); return }
    const patch: InboxPatch = {}
    if (draft.kind !== item.kind) patch.kind = draft.kind
    if (draft.valor !== item.valor) patch.valor = draft.valor
    if (merchant !== item.merchant) patch.merchant = merchant
    // Só vai se a pessoa escolheu: sem isso, o servidor pode sugerir uma pelo nome.
    if (draft.categoria !== null && categoria && categoria !== item.categoria) patch.categoria = categoria
    if (draft.origin && draft.origin !== originOf(item)) {
      // Só uma origem vale por vez: escolher um cartão limpa a conta, e o contrário.
      const [kind, id] = draft.origin.split(/:(.*)/)
      patch.card_id = kind === 'card' ? id : null
      patch.account_id = kind === 'account' ? id : null
    }
    onSubmit(patch)
  }

  return (
    <form id={formId} className="nm-pend-panel" onSubmit={submit} noValidate>
      <SegmentedControl
        label="O que foi"
        value={draft.kind}
        onChange={(kind) => set({ kind })}
        options={[{ value: 'gasto', label: 'Gasto' }, { value: 'entrada', label: 'Entrada' }, { value: 'estorno', label: 'Estorno' }]}
      />
      <Field label="Valor" error={errors.valor}>{(a) => <MoneyInput {...a} value={draft.valor} onChange={(valor) => set({ valor })} />}</Field>
      <Field label="Nome" error={errors.merchant}>{(a) => <Input {...a} value={draft.merchant} placeholder="Ex.: Padaria" autoComplete="off" onChange={(e) => set({ merchant: e.target.value })} />}</Field>
      <Field label={draft.kind === 'gasto' ? 'Saiu de' : 'Entrou em'} error={errors.origin}>
        {(a) => (
          <Select {...a} value={draft.origin} onChange={(e) => set({ origin: e.target.value })}>
            <option value="">Escolha o cartão ou a conta</option>
            {nami.sources.map((s) => <option key={`${s.kind}:${s.id}`} value={`${s.kind}:${s.id}`}>{s.name}</option>)}
          </Select>
        )}
      </Field>
      {/* Com uma opção só (entrada), não há o que escolher: o campo não aparece. */}
      {categories.length > 1 && (
        <Field label="Categoria" hint={!categoria || categoria === NO_CATEGORY ? 'Se não escolher, a Nami tenta pelo nome.' : undefined}>
          {(a) => (
            <Select {...a} value={categoria} onChange={(e) => set({ categoria: e.target.value })}>
              {!categoria && <option value="">Escolher depois</option>}
              {categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </Select>
          )}
        </Field>
      )}
      <div className="nm-two">
        <Button type="submit" variant="primary" disabled={disabled}>{submitLabel}</Button>
        <Button onClick={onClose}>Fechar</Button>
      </div>
    </form>
  )
}
