// Criar, editar e excluir uma view do Kanban: quais adornos aparecem (medidor de capacidade, anel de subtarefas,
// rodapé, chips do card) e as 3 métricas do rodapé. A view cuida só da aparência: quem filtra é o painel de filtros,
// igual ao das outras telas. A view “Completa” é de sistema e não tem o botão de excluir.

import { useState } from 'react'
import { Button, Chip, Field, Input, Modal, Select, confirm, toast } from '../../../design'
import { kaguyaApi } from '../api'
import type { KanbanView, KanbanViewDisplay, SummaryMetric } from '../types'
import { DEFAULT_SLOTS } from './KanbanSummary'

// Os 4 adornos que cada view liga/desliga no quadro (chave = nome gravado em `display.adornos`).
const ADORNOS: { key: keyof KanbanViewDisplay['adornos']; label: string }[] = [
  { key: 'capacity_meter', label: 'Medidor de capacidade' }, { key: 'subtask_ring', label: 'Anel de subtarefas' },
  { key: 'summary_footer', label: 'Rodapé-resumo' }, { key: 'card_chips', label: 'Chips no card' },
]
// Métricas possíveis no rodapé-resumo; a view guarda exatamente 3 (os "slots").
const METRICS: { value: SummaryMetric; label: string }[] = [
  { value: 'abertas', label: 'Tarefas abertas' }, { value: 'tempo_estimado', label: 'Tempo estimado' }, { value: 'concluidas', label: 'Concluídas' },
  { value: 'concluidas_hoje', label: 'Concluídas hoje' }, { value: 'em_andamento', label: 'Em andamento' },
]
// Visual da view de sistema "Completa": tudo ligado e as métricas padrão. Também é o ponto de partida de uma view nova.
export const DEFAULT_DISPLAY: KanbanViewDisplay = {
  adornos: { capacity_meter: true, subtask_ring: true, summary_footer: true, card_chips: true },
  slots: DEFAULT_SLOTS,
}

// Mensagem útil do servidor, ou o texto padrão quando ela é só "HTTP 4xx".
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

/** Modal de criar/editar/excluir uma view do Kanban (adornos e 3 métricas). */
export function KanbanViewModal({ view, onClose, onSaved }: { view?: KanbanView; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(view?.name ?? '')
  const [adornos, setAdornos] = useState(view?.display.adornos ?? DEFAULT_DISPLAY.adornos)
  const [slots, setSlots] = useState<SummaryMetric[]>(view?.display.slots?.length === 3 ? view.display.slots : DEFAULT_DISPLAY.slots)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  // Valida antes de enviar: o nome é obrigatório.
  const save = async () => {
    if (!name.trim()) { setError('Dê um nome à view.'); return }
    setSaving(true)
    try {
      const display: KanbanViewDisplay = { adornos, slots: slots.slice(0, 3) }
      if (!view) await kaguyaApi.createKanbanView({ name: name.trim(), display })
      else await kaguyaApi.updateKanbanView(view.id, { name: name.trim(), display })
      toast(view ? 'View atualizada.' : 'View criada.', { tone: 'success' })
      onSaved()
      onClose()
    } catch (e) {
      setError(reason(e, 'Não foi possível salvar a view.'))
    } finally {
      setSaving(false)
    }
  }

  // A view de sistema "Completa" não chega aqui (o botão Excluir nem aparece para ela).
  const remove = async () => {
    if (!view) return
    const ok = await confirm({ title: `Excluir a view “${view.name}”?`, body: 'Os quadros que usavam esta view voltam para a “Completa”.', confirmLabel: 'Excluir view', danger: true })
    if (!ok) return
    try { await kaguyaApi.deleteKanbanView(view.id); toast('View excluída.', { tone: 'success' }); onSaved(); onClose() }
    catch (e) { toast(reason(e, 'Não foi possível excluir a view.'), { tone: 'error' }) }
  }

  return (
    <Modal
      title={view ? 'Editar view' : 'Nova view'}
      size="md"
      dirty
      onClose={onClose}
      footer={(
        <>
          {view && !view.is_builtin && <Button variant="danger" icon="delete" onClick={() => void remove()}>Excluir view</Button>}
          <Button variant="ghost" onClick={onClose}>Cancelar</Button>
          <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      )}
    >
      <Field label="Nome" error={error || undefined}>{(c) => (
        <Input {...c} autoFocus value={name} placeholder="Ex.: Foco, Mínima…" onChange={(e) => { setName(e.target.value); setError('') }} />
      )}</Field>

      <Field label="Adornos visíveis">{() => (
        <div className="kn-chips" role="group" aria-label="Adornos visíveis">
          {ADORNOS.map((a) => (
            <Chip key={a.key} on={adornos[a.key]} aria-pressed={adornos[a.key]} onClick={() => setAdornos((s) => ({ ...s, [a.key]: !s[a.key] }))}>{a.label}</Chip>
          ))}
        </div>
      )}</Field>

      <Field label="Rodapé — 3 métricas">{() => (
        <div className="kn-props">
          {[0, 1, 2].map((i) => (
            <Select key={i} aria-label={`Métrica ${i + 1} do rodapé`} value={slots[i]} onChange={(e) => setSlots((s) => s.map((m, idx) => (idx === i ? (e.target.value as SummaryMetric) : m)))}>
              {METRICS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </Select>
          ))}
        </div>
      )}</Field>
    </Modal>
  )
}
