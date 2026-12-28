// Aba Checklist: grupos, com o que veio do dossiê primeiro. Riscar, renomear, adicionar e remover, sempre com Desfazer.

import { useState } from 'react'
import { Button, EmptyState, ErrorState, Field, Icon, IconButton, Input, LoadingState, Modal, ProgressBar, SectionHeader, Tag } from '../../../design'
import { useLoad } from '../../mai/lib/useLoad'
import { useYato } from '../context'
import type { Trip, TripChecklistItem } from '../types'
import { yatoApi } from '../yatoApi'

const GENERAL = 'geral'
const GROUP: Record<string, string> = { geral: 'Geral', app: 'Apps', contato: 'Contatos', seguranca: 'Segurança' }
const label = (g: string) => GROUP[g] ?? g

export function CheckRow({ trip, item, onRename }: { trip: Trip; item: TripChecklistItem; onRename?: () => void }) {
  const yato = useYato()
  const toggle = () => { void yato.change(trip.id, () => yatoApi.updateCheckItem(item.id, { done: !item.done }), item.done ? `${item.label}: de volta à lista` : `${item.label}: feito`) }
  return (
    <div className={`ds-lrow yt-check${item.done ? ' yt-done' : ''}`}>
      <button type="button" className="yt-link yt-tick" role="checkbox" aria-checked={item.done} onClick={toggle}>
        <span className="yt-box">{item.done && <Icon name="check" size={14} />}</span>
        <span>{item.label}</span>
      </button>
      {onRename && item.origin === 'dossie' && <Tag>Dossiê</Tag>}
      {onRename && (
        <>
          <IconButton icon="edit" size={16} label={`Renomear ${item.label}`} onClick={onRename} />
          <IconButton icon="delete" size={16} label={`Remover ${item.label}`} onClick={() => { void yato.act(() => yatoApi.deleteCheckItem(item.id), `${item.label} saiu da lista`, () => yatoApi.restoreCheckItem(item.id)) }} />
        </>
      )}
    </div>
  )
}

/** Novo item (com grupo) ou novo nome para um que já existe. */
function ItemForm({ trip, item, groups, onClose }: { trip: Trip; item?: TripChecklistItem; groups: string[]; onClose: () => void }) {
  const yato = useYato()
  const [name, setName] = useState(item?.label ?? '')
  const [group, setGroup] = useState('')
  const [error, setError] = useState<string | null>(null)
  const submit = async () => {
    const text = name.trim()
    if (!text) { setError('Escreva o que é.'); return }
    const typed = group.trim()
    // "Apps" digitado é o grupo `app` que já existe, não um novo.
    const category = Object.keys(GROUP).find((k) => GROUP[k].toLowerCase() === typed.toLowerCase()) ?? typed
    const ok = await yato.change(trip.id, () => (item ? yatoApi.updateCheckItem(item.id, { label: text }) : yatoApi.addCheckItem(trip.id, { label: text, category: category && category !== GENERAL ? category : null })), item ? 'Item renomeado' : `${text} na lista`)
    if (ok) onClose()
  }
  return (
    <Modal size="sm" title={item ? 'Renomear item' : 'Novo item'} dirty={name !== (item?.label ?? '')} onClose={onClose} footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" icon="check" onClick={() => void submit()}>Salvar</Button></>}>
      <form className="ds-stack" onSubmit={(e) => { e.preventDefault(); void submit() }}>
        <Field label="Item" error={error}>{(a) => <Input {...a} autoFocus value={name} onChange={(e) => { setName(e.target.value); setError(null) }} />}</Field>
        {!item && <Field label="Grupo" hint="Opcional. Escolha um ou escreva outro.">{(a) => <><Input {...a} list="yt-grupos" value={group} placeholder="Geral" onChange={(e) => setGroup(e.target.value)} /><datalist id="yt-grupos">{groups.map((g) => <option key={g} value={label(g)} />)}</datalist></>}</Field>}
        <button type="submit" hidden />
      </form>
    </Modal>
  )
}

export function Checklist({ trip }: { trip: Trip }) {
  const yato = useYato()
  const [form, setForm] = useState<{ item?: TripChecklistItem } | null>(null)
  const { state, retry } = useLoad(() => yatoApi.listChecklist(trip.id).then((r) => r.items), [trip.id, yato.rev])
  if (state.status === 'loading') return <LoadingState count={5} />
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  const items = state.data
  const done = items.filter((i) => i.done).length
  const groups = [...new Set([...Object.keys(GROUP), ...items.map((i) => i.category || GENERAL)])]
  const regenerate = () => { void yato.change(trip.id, () => yatoApi.regenerateChecklist(trip.id), (r) => (r.added ? `${r.added} ${r.added === 1 ? 'item novo' : 'itens novos'} do dossiê` : 'A lista já tem tudo do dossiê')) }
  const actions = <div className="yt-actions"><Button icon="add" onClick={() => setForm({})}>Novo item</Button><Button variant="ghost" icon="refresh" onClick={regenerate}>Trazer do dossiê</Button></div>
  return (
    <div className="ds-stack">
      {actions}
      {items.length === 0 ? <EmptyState icon="checklist" title="A lista está vazia" hint="“Trazer do dossiê” sugere o que combinar antes de ir: apps, contatos e segurança." /> : (
        <div className="yt-prog"><ProgressBar value={done} max={items.length} label={`${done} de ${items.length} feitos`} /><span className="ds-mono">{done} de {items.length}</span></div>
      )}
      {groups.map((g) => {
        // Do dossiê primeiro: é o que faz falta quando já se está lá.
        const here = items.filter((i) => (i.category || GENERAL) === g).sort((a, b) => Number(b.origin === 'dossie') - Number(a.origin === 'dossie'))
        return here.length > 0 && (
          <section key={g} aria-label={label(g)}>
            <SectionHeader title={label(g)} />
            <div className="ds-list">{here.map((i) => <CheckRow key={i.id} trip={trip} item={i} onRename={() => setForm({ item: i })} />)}</div>
          </section>
        )
      })}
      {form && <ItemForm trip={trip} item={form.item} groups={groups} onClose={() => setForm(null)} />}
    </div>
  )
}
