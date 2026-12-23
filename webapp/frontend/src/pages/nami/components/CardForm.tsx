// Cartão em 5 campos: nome, conta que paga a fatura, limite, dia de fechamento e dia de vencimento.

import { useState } from 'react'
import { toast } from '../../../design/headless/toast'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, Field, Input, Modal, MoneyInput, NumberInput, Select } from '../../../design'
import { useNami } from '../context'
import { namiApi } from '../namiApi'
import type { Card } from '../types'

// Rascunho do formulário: o que o usuário digitou, ainda não salvo. `limite` é null até ele preencher.
interface Draft { name: string; account: string; limite: number | null; closing: number; due: number }

// Dia de fechamento/vencimento só faz sentido de 1 a 31 (e inteiro).
const inDay = (n: number) => Number.isInteger(n) && n >= 1 && n <= 31

export function CardForm({ card, onClose, onSaved }: { card: Card | null; onClose: () => void; onSaved?: () => void }) {
  const nami = useNami()
  // Só contas (não cartões) podem pagar a fatura.
  const accounts = nami.sources.filter((s) => s.kind === 'account')
  // Valores iniciais: o cartão existente (edição) ou padrões (fecha dia 6, vence dia 13) para um cartão novo.
  const [d, setD] = useState<Draft>(() => ({
    name: card?.name ?? '',
    account: accounts.find((a) => a.id === card?.account_id)?.name ?? accounts[0]?.name ?? '',
    limite: card?.limite ?? null,
    closing: card?.closing_day ?? 6,
    due: card?.due_day ?? 13,
  }))
  const [errors, setErrors] = useState<Partial<Record<keyof Draft, string>>>({})
  const [saving, setSaving] = useState(false)
  // `dirty` faz o Modal pedir confirmação antes de descartar alterações.
  const [dirty, setDirty] = useState(false)
  // Qualquer edição marca o formulário como alterado e limpa os erros antigos.
  const set = (patch: Partial<Draft>) => { setD((c) => ({ ...c, ...patch })); setDirty(true); setErrors({}) }

  const save = async () => {
    // Valida tudo antes de chamar a API; a conta só é exigida na criação (na edição ela não muda).
    const e: Partial<Record<keyof Draft, string>> = {}
    if (!d.name.trim()) e.name = 'Dê um nome ao cartão (ex.: Nubank).'
    if (!card && !d.account) e.account = 'Escolha a conta que paga a fatura.'
    if (d.limite === null || !(d.limite > 0)) e.limite = 'Informe o limite do cartão.'
    if (!inDay(d.closing)) e.closing = 'Dia de 1 a 31.'
    if (!inDay(d.due)) e.due = 'Dia de 1 a 31.'
    if (Object.keys(e).length) { setErrors(e); return }
    setSaving(true)
    try {
      // Edição não envia a conta; criação envia o nome dela.
      if (card) await namiApi.updateCard(card.id, { name: d.name.trim(), limite: d.limite as number, closing_day: d.closing, due_day: d.due })
      else await namiApi.createCard({ name: d.name.trim(), account_name: d.account, limite: d.limite as number, closing_day: d.closing, due_day: d.due })
      nami.noUndo()
      toast(card ? 'Cartão atualizado' : `Cartão ${d.name.trim()} cadastrado`, { tone: 'success' })
      setDirty(false) // já salvo: fechar não deve perguntar nada
      nami.reload() // recarrega os dados da Nami para o cartão aparecer na tela
      onSaved?.()
      onClose()
    } catch (err) {
      setErrors({ name: err instanceof Error ? err.message : 'Não foi possível salvar. Tente de novo.' })
    } finally {
      setSaving(false)
    }
  }
  // Ctrl/Cmd+Enter salva sem tirar a mão do teclado.
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])

  return (
    <Modal
      size="sm"
      title={card ? 'Editar cartão' : 'Novo cartão'}
      onClose={onClose}
      dirty={dirty}
      footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" onClick={() => void save()} disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button></>}
    >
      <Field label="Nome" error={errors.name}>{(a) => <Input {...a} data-autofocus="" value={d.name} placeholder="Ex.: Nubank" autoComplete="off" onChange={(e) => set({ name: e.target.value })} />}</Field>
      {!card && (
        <Field label="Conta que paga a fatura" error={errors.account}>
          {(a) => <Select {...a} value={d.account} onChange={(e) => set({ account: e.target.value })}>{accounts.map((s) => <option key={s.id} value={s.name}>{s.name}</option>)}</Select>}
        </Field>
      )}
      <Field label="Limite" error={errors.limite}>{(a) => <MoneyInput {...a} value={d.limite} onChange={(limite) => set({ limite })} />}</Field>
      <div className="ds-cols2" style={{ gap: 12 }}>
        <Field label="Fecha no dia" error={errors.closing} hint="Compras até este dia entram na fatura do mês.">
          {(a) => <NumberInput {...a} min={1} max={31} value={d.closing} onChange={(e) => set({ closing: Number(e.target.value) })} />}
        </Field>
        <Field label="Vence no dia" error={errors.due}>
          {(a) => <NumberInput {...a} min={1} max={31} value={d.due} onChange={(e) => set({ due: Number(e.target.value) })} />}
        </Field>
      </div>
    </Modal>
  )
}
