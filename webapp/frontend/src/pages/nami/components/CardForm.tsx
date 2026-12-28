// Cartão: nome, conta que paga a fatura, limite, dia de fechamento, dia de vencimento e, se a pessoa souber, os juros.

import { useState } from 'react'
import { toast } from '../../../design/headless/toast'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, CancelButton, Field, Input, Modal, MoneyInput, NumberInput, Select } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { useNami } from '../context'
import { namiApi } from '../namiApi'
import type { Card } from '../types'
import { Word } from './Word'

// Rascunho do formulário: o que o usuário digitou, ainda não salvo. `limite` é null até ele preencher.
interface Draft { name: string; account: string; limite: number | null; closing: number; due: number; taxa: string }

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
    // Fração no servidor (0.145), porcentagem na tela (14.5). Zero = não informada: o campo fica vazio.
    taxa: card?.taxa_juros_mensal ? String(Math.round(card.taxa_juros_mensal * 10000) / 100) : '',
  }))
  const [errors, setErrors] = useState<Partial<Record<keyof Draft, string>>>({})
  const [saving, setSaving] = useState(false)
  // Qualquer edição marca o formulário como alterado e limpa os erros antigos.
  const set = (patch: Partial<Draft>) => { setD((c) => ({ ...c, ...patch })); setErrors({}) }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('cartao', d, setD, { item: card?.id, title: (v) => v.name.trim() || 'um cartão' })
  const save = async () => {
    // Valida tudo antes de chamar a API; a conta só é exigida na criação (na edição ela não muda).
    const e: Partial<Record<keyof Draft, string>> = {}
    if (!d.name.trim()) e.name = 'Dê um nome ao cartão (ex.: Nubank).'
    if (!card && !d.account) e.account = 'Escolha a conta que paga a fatura.'
    if (d.limite === null || !(d.limite > 0)) e.limite = 'Informe o limite do cartão.'
    if (!inDay(d.closing)) e.closing = 'Dia de 1 a 31.'
    if (!inDay(d.due)) e.due = 'Dia de 1 a 31.'
    const rate = Number(d.taxa || 0)
    if (!(rate >= 0 && rate <= 100)) e.taxa = 'De 0 a 100, ou deixe em branco.'
    if (Object.keys(e).length) { setErrors(e); return }
    setSaving(true)
    try {
      // Edição não envia a conta; criação envia o nome dela.
      const body = { name: d.name.trim(), limite: d.limite as number, closing_day: d.closing, due_day: d.due }
      if (card) {
        await namiApi.updateCard(card.id, { ...body, taxa_juros_mensal: rate / 100 })   // vazio volta para a média do mercado
        nami.offerUndo('Cartão atualizado', { type: 'card-edited', id: card.id, body: { name: card.name, limite: card.limite, closing_day: card.closing_day, due_day: card.due_day, taxa_juros_mensal: card.taxa_juros_mensal ?? 0 } })
      } else {
        await namiApi.createCard({ ...body, account_name: d.account, ...(rate > 0 ? { taxa_juros_mensal: rate / 100 } : {}) })
        nami.noUndo()
        toast(`Cartão ${d.name.trim()} cadastrado`, { tone: 'success' })
      }
      // já salvo: fechar não deve perguntar nada
      nami.reload() // recarrega os dados da Nami para o cartão aparecer na tela
      onSaved?.()
      kept.done()
      onClose()
    } catch (err) {
      kept.failed(err)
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
      draft={kept}
      footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" onClick={() => void save()} disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</Button></>}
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
      <Field label="Juros ao mês (%), se souber" hint={<>Está na fatura, em <Word id="rotativo">rotativo</Word>. Em branco, a Nami usa a média do mercado.</>} error={errors.taxa}>
        {(a) => <NumberInput {...a} min={0} max={100} step={0.01} value={d.taxa} placeholder="Ex.: 14,5" onChange={(e) => set({ taxa: e.target.value })} />}
      </Field>
    </Modal>
  )
}
