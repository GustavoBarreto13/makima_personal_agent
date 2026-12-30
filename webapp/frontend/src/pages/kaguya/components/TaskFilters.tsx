// As partes do painel de filtros que só a Kaguya tem: filtros salvos, regras avançadas (E/OU) e a janela de salvar.

import { useState } from 'react'
import { Button, Field, FilterGroup, Input, Modal, toast } from '../../../design'
import { pluralize } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import { completeRules, countConditions } from '../lib/savedFilter'
import type { Filter, FilterRules } from '../types'
import { FilterBuilder, SMARTLIST_FIELDS, useFilterLookups } from './FilterBuilder'

const EMPTY: FilterRules = { combinator: 'and', conditions: [] }
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)

/** Filtros salvos com nome: um por vez, somado aos outros. Tocar no marcado desliga. */
export function SavedFilters({ filters, current, onPick }: { filters: Filter[]; current: number | null; onPick: (id: number | null) => void }) {
  if (!filters.length) return null
  return (
    <FilterGroup
      label="Filtros salvos" single options={filters.map((f) => ({ value: String(f.id), label: f.name }))}
      selected={current ? [String(current)] : []} onToggle={(id) => onPick(Number(id) === current ? null : Number(id))}
    />
  )
}

/** As regras do construtor completo. Cada condição vale assim que fica pronta; a incompleta espera sem filtrar. */
export function AdvancedRules({ rules, onChange }: { rules: FilterRules | null; onChange: (next: FilterRules) => void }) {
  const k = useKaguya()
  const lookups = useFilterLookups()
  const total = countConditions(rules)
  const missing = total - countConditions(completeRules(rules))
  return (
    <FilterGroup label="Regras avançadas" summary={total ? pluralize(total, 'regra', 'regras') : ''}>
      <div className="kn-fadv">
        <p className="ds-hint">Para o que não está acima: estimativa, responsável, datas exatas.</p>
        <FilterBuilder value={rules ?? EMPTY} onChange={onChange} today={k.today} fields={SMARTLIST_FIELDS} projects={k.projects} groups={k.groups} contexts={lookups.contexts} people={lookups.people} />
        {missing > 0 && <p className="ds-hint" role="status">{missing === 1 ? 'Uma regra ainda não vale: falta escolher o valor.' : `${missing} regras ainda não valem: falta escolher o valor.`}</p>}
      </div>
    </FilterGroup>
  )
}

/** Dá nome aos filtros ligados e guarda como smart-list: fica na barra lateral e no painel das quatro telas. */
export function SaveFilterModal({ rules, left, onClose }: { rules: FilterRules | null; left: string[]; onClose: () => void }) {
  const k = useKaguya()
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const save = async () => {
    if (!rules) return
    if (!name.trim()) { setError('Dê um nome ao filtro.'); return }
    setBusy(true)
    try {
      const { id } = await kaguyaApi.createFilter({ name: name.trim(), rules })
      k.reload()
      onClose()
      toast('Filtro salvo.', {
        tone: 'success',
        undo: id == null ? undefined : () => { void kaguyaApi.deleteFilter(id).then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) },
      })
    } catch (e) { setError(reason(e, 'Não foi possível salvar o filtro.')) } finally { setBusy(false) }
  }
  return (
    <Modal
      title="Salvar filtro" size="sm" onClose={onClose}
      footer={<><Button variant="ghost" onClick={onClose}>Cancelar</Button><Button variant="primary" disabled={busy || !rules} onClick={() => void save()}>{busy ? 'Salvando…' : 'Salvar'}</Button></>}
    >
      <Field label="Nome" error={error || undefined} hint="Ele aparece na barra lateral e no painel de filtros das outras telas.">{(p) => (
        <Input {...p} autoFocus value={name} placeholder="Ex.: Casa, sem pressa" onChange={(e) => { setName(e.target.value); setError('') }} onKeyDown={(e) => { if (e.key === 'Enter') void save() }} />
      )}</Field>
      {left.length > 0 && <p className="ds-hint" role="status">{left.join(', ')} não dá para guardar e fica de fora.</p>}
    </Modal>
  )
}

/**
 * Exclui um filtro salvo e oferece Desfazer, que o recria igual (nome, regras e lugar na barra).
 *
 * @param after chamado depois de excluir e depois de desfazer, para a tela se atualizar.
 */
export async function removeFilter(filter: Filter, after: () => void): Promise<void> {
  await kaguyaApi.deleteFilter(filter.id)
  after()
  toast(`“${filter.name}” excluído.`, {
    undo: () => {
      void (async () => {
        try {
          const { id } = await kaguyaApi.createFilter({ name: filter.name, rules: filter.rules, default_view: filter.default_view, icon: filter.icon })
          // Quem é criado vai para o fim: devolve ao lugar de antes.
          if (id != null) await kaguyaApi.updateFilter(id, { position: filter.position })
          after()
        } catch { toast('Não foi possível desfazer.', { tone: 'error' }) }
      })()
    },
  })
}
