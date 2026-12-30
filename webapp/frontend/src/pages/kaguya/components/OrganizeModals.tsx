// Organizar: criar/editar LISTA, GRUPO e SMART-LIST (filtro salvo) e gerenciar os LOCAIS (“Onde (@)”, os contextos de
// execução do GTD). Lista: nome, grupo, espaço (Trabalho/Pessoal), cadência de revisão, projeto sequencial, arquivar e excluir
// (as tarefas vão para o Inbox ou junto). Grupo: nome e espaço — listas novas herdam, e dá para aplicar a todas as de uma vez.
// Excluir sempre confirma e diz o que acontece; o que vai para a lixeira pode voltar de lá.

import { useEffect, useState } from 'react'
import { Button, CancelButton, Field, IconButton, Input, Modal, MoreFields, NumberInput, SegmentedControl, Select, Toggle, confirm, toast } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import type { FilterRules, Filter, Group, Project, TaskContext, WorkContext } from '../types'
import { FilterBuilder, SMARTLIST_FIELDS, useFilterLookups } from './FilterBuilder'
import { removeFilter } from './TaskFilters'
import { completeRules, countConditions } from '../lib/savedFilter'

// Usa a mensagem do erro quando é útil; esconde o genérico "HTTP 500" atrás do texto padrão.
const reason = (e: unknown, fallback: string) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : fallback)
// Espaços de uso das listas e grupos.
const SPACES: { value: WorkContext; label: string }[] = [{ value: 'personal', label: 'Pessoal' }, { value: 'work', label: 'Trabalho' }]

/** Modal de criar/editar uma lista (nome, grupo, espaço, cadência de revisão), com arquivar e excluir. */
export function ProjectModal({ project, groupId, onClose, onSaved }: { project?: Project; groupId?: number; onClose: () => void; onSaved?: (id?: number) => void }) {
  const k = useKaguya()
  const inbox = project?.is_inbox === true
  const [name, setName] = useState(project?.name ?? '') // nome da lista
  const [group, setGroup] = useState<number | null>(project?.group_id ?? groupId ?? null) // grupo escolhido (null = sem grupo)
  // O espaço de uma lista nova segue o do grupo escolhido (a menos que o usuário troque).
  const [context, setContext] = useState<WorkContext>(project?.context ?? k.groups.find((g) => g.id === (groupId ?? -1))?.context ?? 'personal')
  const [review, setReview] = useState(project?.review_interval_days != null ? String(project.review_interval_days) : '') // cadência de revisão em dias (texto; vazio = sem cadência)
  const [sequential, setSequential] = useState(project?.sequential === true) // lista sequencial: só a próxima tarefa fica disponível
  const [saving, setSaving] = useState(false) // salvando (trava o botão)
  const [error, setError] = useState('') // mensagem de erro do formulário
  const [deleting, setDeleting] = useState(false) // excluindo a lista

  // Lista nova herda o espaço do grupo escolhido; lista existente mantém o seu.
  const pickGroup = (id: number | null) => {
    setGroup(id)
    const inherited = k.groups.find((g) => g.id === id)?.context
    if (!project && inherited) setContext(inherited)
  }

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('lista', { name, group, context, review, sequential }, (v) => { setName(v.name); setGroup(v.group); setContext(v.context); setReview(v.review); setSequential(v.sequential) }, { item: project?.id, title: (v) => v.name.trim() || 'uma lista' })
  // Valida nome e cadência de revisão (dias > 0 ou vazio) antes de salvar.
  const save = async () => {
    if (!name.trim()) { setError('Dê um nome à lista.'); return }
    const days = review.trim() ? Number(review) : null
    if (review.trim() && !(days != null && days > 0)) { setError('A cadência de revisão precisa ser maior que zero.'); return }
    setSaving(true)
    try {
      if (!project) {
        const r = await kaguyaApi.createProject({ name: name.trim(), group_id: group ?? undefined, context })
        if (r.status === 'error') { setError(r.message ?? 'Não foi possível criar a lista.'); return }
        // Cadência e sequencial não vão na criação: gravam em seguida, se foram escolhidos.
        if (r.id && (days || sequential)) await kaguyaApi.updateProject(r.id, { review_interval_days: days, sequential })
        toast('Lista criada.', { tone: 'success' })
        k.reload()
        onSaved?.(r.id)
      } else {
        await kaguyaApi.updateProject(project.id, { name: name.trim(), ...(group !== null ? { group_id: group } : {}), ...(inbox ? {} : { context }), review_interval_days: days, sequential })
        toast('Lista atualizada.', { tone: 'success' })
        k.reload()
        onSaved?.(project.id)
      }
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(reason(e, 'Não foi possível salvar a lista.')) } finally { setSaving(false) }
  }

  // Se a lista aberta some (arquivada/excluída), volta para o Meu Dia.
  const leave = () => { if (k.route.view === 'list' || k.route.view === 'kanban') k.goto({ view: 'today' }) }
  // Arquivar não mexe nas tarefas e é reversível (Desfazer restaura).
  const archive = async () => {
    if (!project) return
    try { await kaguyaApi.archiveProject(project.id); toast('Lista arquivada.', { tone: 'success', undo: () => { void kaguyaApi.restoreProject(project.id).then(k.reload) } }); k.reload(); leave(); kept.done(); onClose() }
    catch (e) { toast(reason(e, 'Não foi possível arquivar a lista.'), { tone: 'error' }) }
  }
  // Excluir manda a lista para a Lixeira; `mode` decide se as tarefas vão para o Inbox ou também são excluídas.
  const remove = async (mode: 'move_to_inbox' | 'delete_tasks') => {
    if (!project) return
    try {
      await kaguyaApi.deleteProject(project.id, mode)
      toast('Lista excluída — está na Lixeira.', { tone: 'success' })
      k.reload(); leave(); kept.done(); onClose()
    } catch (e) { toast(reason(e, 'Não foi possível excluir a lista.'), { tone: 'error' }) }
  }

  return (
    <>
      <Modal
        title={project ? 'Editar lista' : 'Nova lista'}
        size="md"
        draft={kept}
        onClose={onClose}
        footer={(
          <>
            {project && !inbox && <Button icon="archive" onClick={() => void archive()}>Arquivar</Button>}
            {project && !inbox && <Button variant="danger" icon="delete" onClick={() => setDeleting(true)}>Excluir</Button>}
            <CancelButton draft={kept} onClose={onClose} />
            <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
          </>
        )}
      >
        <Field label="Nome" error={error || undefined}>{(c) => <Input {...c} autoFocus value={name} placeholder="Ex.: Casa, Estudos…" onChange={(e) => { setName(e.target.value); setError('') }} onKeyDown={(e) => { if (e.key === 'Enter') void save() }} />}</Field>
        <Field label="Grupo">{(c) => (
          <Select {...c} value={group ?? ''} onChange={(e) => pickGroup(e.target.value ? Number(e.target.value) : null)}>
            <option value="">Sem grupo</option>
            {k.groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </Select>
        )}</Field>
        {!inbox && (
          <Field label="Espaço" hint="Trabalho ou Pessoal: filtra todas as telas e define quando a lista aparece no digest.">{() => (
            <SegmentedControl<WorkContext> label="Espaço da lista" value={context} onChange={setContext} options={SPACES} />
          )}</Field>
        )}
        <MoreFields filled={!!review || sequential}>
          <div className="kn-props">
            <Field label="Revisar a cada (dias)" hint="Vazio = sem cadência. A revisão semanal destaca as listas vencidas.">{(c) => <NumberInput {...c} min={1} value={review} placeholder="Ex.: 7" onChange={(e) => setReview(e.target.value)} />}</Field>
          </div>
          <Toggle checked={sequential} onChange={setSequential} label="Lista sequencial (só a próxima tarefa aparece)" />
        </MoreFields>
      </Modal>
      {deleting && project && (
        <Modal
          title={`Excluir “${project.name}”?`}
          size="sm"
          onClose={() => setDeleting(false)}
          footer={(
            <>
              <Button variant="ghost" onClick={() => setDeleting(false)}>Cancelar</Button>
              <Button onClick={() => void remove('move_to_inbox')}>Mover tarefas para o Inbox</Button>
              <Button variant="danger" onClick={() => void remove('delete_tasks')}>Excluir as tarefas junto</Button>
            </>
          )}
        >
          <p>O que fazer com as {project.open_count} tarefas abertas desta lista? A lista vai para a Lixeira e pode ser restaurada de lá.</p>
        </Modal>
      )}
    </>
  )
}

/** Modal de criar/editar um grupo de listas, com o espaço padrão e a opção de aplicá-lo às listas existentes. */
export function GroupModal({ group, onClose, onSaved }: { group?: Group; onClose: () => void; onSaved?: (id?: number) => void }) {
  const k = useKaguya()
  const [name, setName] = useState(group?.name ?? '') // nome do grupo
  const [context, setContext] = useState<WorkContext>(group?.context ?? 'personal') // espaço: Pessoal ou Trabalho
  const [saving, setSaving] = useState(false) // salvando (trava o botão)
  const [error, setError] = useState('') // mensagem de erro do formulário
  // Quantas listas o grupo tem (usado no aviso ao excluir).
  const lists = group ? k.projects.filter((p) => p.group_id === group.id).length : 0

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('grupo', { name, context }, (v) => { setName(v.name); setContext(v.context) }, { item: group?.id, title: (v) => v.name.trim() || 'um grupo' })
  // Cria ou atualiza o grupo; nome é obrigatório.
  const save = async () => {
    if (!name.trim()) { setError('Dê um nome ao grupo.'); return }
    setSaving(true)
    try {
      if (!group) {
        const r = await kaguyaApi.createGroup(name.trim(), context)
        toast('Grupo criado.', { tone: 'success' })
        k.reload()
        onSaved?.(r.id)
      } else {
        await kaguyaApi.updateGroup(group.id, { name: name.trim() })
        toast('Grupo atualizado.', { tone: 'success' })
        k.reload()
        onSaved?.(group.id)
      }
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(reason(e, 'Não foi possível salvar o grupo.')) } finally { setSaving(false) }
  }

  // Marca todas as listas do grupo com o espaço escolhido (ação em massa no backend).
  const applyToLists = async () => {
    if (!group) return
    try {
      const r = await kaguyaApi.setGroupContext(group.id, context)
      toast(`${r.updated} lista(s) marcada(s) como ${context === 'work' ? 'Trabalho' : 'Pessoal'}.`, { tone: 'success' })
      k.reload()
    } catch (e) { toast(reason(e, 'Não foi possível atualizar as listas do grupo.'), { tone: 'error' }) }
  }

  // Exclui o grupo (as listas voltam para “Sem grupo”), após confirmar.
  const remove = async () => {
    if (!group) return
    const ok = await confirm({ title: `Excluir o grupo “${group.name}”?`, body: lists ? `As ${lists} listas dele voltam para “Sem grupo” (não são apagadas).` : 'O grupo está vazio.', confirmLabel: 'Excluir grupo', danger: true })
    if (!ok) return
    try {
      await kaguyaApi.deleteGroup(group.id)
      toast('Grupo excluído.', { tone: 'success' })
      k.reload()
      if (k.route.view === 'group' || k.route.view === 'group-list') k.goto({ view: 'today' })
      kept.done()
      onClose()
    } catch (e) { toast(reason(e, 'Não foi possível excluir o grupo.'), { tone: 'error' }) }
  }

  return (
    <Modal
      title={group ? 'Editar grupo' : 'Novo grupo'}
      size="sm"
      draft={kept}
      onClose={onClose}
      footer={(
        <>
          {group && <Button variant="danger" icon="delete" onClick={() => void remove()}>Excluir</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      )}
    >
      <Field label="Nome" error={error || undefined}>{(c) => <Input {...c} autoFocus value={name} placeholder="Ex.: Pessoal, Trabalho…" onChange={(e) => { setName(e.target.value); setError('') }} onKeyDown={(e) => { if (e.key === 'Enter') void save() }} />}</Field>
      <Field label="Espaço do grupo" hint={group ? 'As listas novas deste grupo herdam o espaço. Use o botão para aplicar às listas que já existem.' : 'As listas novas deste grupo herdam o espaço.'}>{() => (
        <div className="kn-quick">
          <SegmentedControl<WorkContext> label="Espaço do grupo" value={context} onChange={setContext} options={SPACES} />
          {group && lists > 0 && <Button size="sm" onClick={() => void applyToLists()}>Aplicar às {lists} listas</Button>}
        </div>
      )}</Field>
    </Modal>
  )
}

/** Modal de criar/editar uma smart-list (filtro salvo por regras). */
export function SmartListModal({ filter, onClose, onSaved }: { filter?: Filter; onClose: () => void; onSaved?: (id?: number) => void }) {
  const k = useKaguya()
  const lookups = useFilterLookups()
  const [name, setName] = useState(filter?.name ?? '') // nome da smart-list
  // Regras do filtro; uma smart-list nova começa com “prioridade ≥ 2”.
  const [rules, setRules] = useState<FilterRules>(filter?.rules?.conditions?.length ? filter.rules : { combinator: 'and', conditions: [{ field: 'priority', op: 'gte', value: 2 }] })
  const [saving, setSaving] = useState(false) // salvando (trava o botão)
  const [error, setError] = useState('') // mensagem de erro do formulário

  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('filtro', { name, rules }, (v) => { setName(v.name); setRules(v.rules) }, { item: filter?.id, title: (v) => v.name.trim() || 'uma smart-list' })
  // Exige nome e ao menos uma condição, senão o filtro casaria tudo.
  const save = async () => {
    if (!name.trim()) { setError('Dê um nome à smart-list.'); return }
    if (rules.conditions.length === 0) { setError('Adicione ao menos uma condição.'); return }
    if (countConditions(completeRules(rules)) < countConditions(rules)) { setError('Falta escolher o valor de uma condição.'); return }
    setSaving(true)
    try {
      if (!filter) {
        const r = await kaguyaApi.createFilter({ name: name.trim(), rules })
        toast('Smart-list criada.', { tone: 'success' })
        k.reload()
        onSaved?.(r.id)
      } else {
        await kaguyaApi.updateFilter(filter.id, { name: name.trim(), rules })
        toast('Smart-list atualizada.', { tone: 'success' })
        k.reload()
        onSaved?.(filter.id)
      }
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(reason(e, 'Não foi possível salvar a smart-list.')) } finally { setSaving(false) }
  }

  // Exclui só o filtro salvo (nenhuma tarefa é apagada). O aviso oferece Desfazer, então não precisa perguntar antes.
  const remove = async () => {
    if (!filter) return
    try {
      await removeFilter(filter, k.reload)
      if (k.route.view === 'filter' && k.route.id === filter.id) k.goto({ view: 'today' })
      kept.done()
      onClose()
    } catch (e) { toast(reason(e, 'Não foi possível excluir a smart-list.'), { tone: 'error' }) }
  }

  return (
    <Modal
      title={filter ? 'Editar smart-list' : 'Nova smart-list'}
      size="lg"
      draft={kept}
      onClose={onClose}
      footer={(
        <>
          {filter && <Button variant="danger" icon="delete" onClick={() => void remove()}>Excluir</Button>}
          <CancelButton draft={kept} onClose={onClose} />
          <Button variant="primary" disabled={saving} onClick={() => void save()}>{saving ? 'Salvando…' : 'Salvar'}</Button>
        </>
      )}
    >
      <Field label="Nome" error={error || undefined}>{(c) => <Input {...c} autoFocus value={name} placeholder="Ex.: Urgentes de trabalho" onChange={(e) => { setName(e.target.value); setError('') }} />}</Field>
      <Field label="Regras" hint="A smart-list mostra as tarefas que cumprem as condições, sempre atualizadas.">{() => (
        <FilterBuilder value={rules} onChange={setRules} today={k.today} fields={SMARTLIST_FIELDS} projects={k.projects} groups={k.groups} contexts={lookups.contexts} people={lookups.people} />
      )}</Field>
    </Modal>
  )
}

/** Os locais de execução do GTD (“Onde (@)”): criar, renomear, reordenar e excluir. */
export function ContextsModal({ onClose }: { onClose: () => void }) {
  const k = useKaguya()
  const [items, setItems] = useState<TaskContext[]>([]) // locais existentes, em ordem
  const [loading, setLoading] = useState(true) // primeira carga
  const [name, setName] = useState('') // nome do local novo
  const [editing, setEditing] = useState<{ id: number; name: string } | null>(null) // local sendo renomeado

  // Carrega os locais ordenados pela posição.
  const load = async () => {
    try { setItems((await kaguyaApi.listContexts()).sort((a, b) => a.position - b.position)) } catch { toast('Não foi possível carregar os locais.', { tone: 'error' }) } finally { setLoading(false) }
  }
  // Carrega os locais ao abrir o modal.
  useEffect(() => { void load() }, [])

  // Executa uma ação; trata tanto exceção quanto `status: error` do backend e recarrega a lista. Devolve se deu certo.
  const run = async (fn: () => Promise<{ status?: string; message?: string } | unknown>, fallback: string) => {
    try {
      const r = (await fn()) as { status?: string; message?: string }
      if (r?.status === 'error') { toast(r.message ?? fallback, { tone: 'error' }); return false }
      await load(); k.reload(); return true
    } catch (e) { toast(reason(e, fallback), { tone: 'error' }); return false }
  }
  // Cria o local digitado e limpa o campo.
  const add = async () => { if (name.trim() && (await run(() => kaguyaApi.createContext({ name: name.trim() }), 'Não foi possível criar o local.'))) setName('') }
  // Grava o novo nome do local em edição.
  const rename = async () => { if (editing?.name.trim() && (await run(() => kaguyaApi.updateContext(editing.id, { name: editing.name.trim() }), 'Não foi possível renomear.'))) setEditing(null) }
  // Excluir um local só desassocia das tarefas; elas não são apagadas.
  const remove = async (c: TaskContext) => {
    if (!(await confirm({ title: `Excluir “${c.name}”?`, body: 'As tarefas que usam este local ficam sem local (não são apagadas).', confirmLabel: 'Excluir', danger: true }))) return
    await run(() => kaguyaApi.deleteContext(c.id), 'Não foi possível excluir.')
  }
  // Sobe/desce um local trocando a posição com o vizinho.
  const move = async (i: number, dir: -1 | 1) => {
    const a = items[i]
    const b = items[i + dir]
    if (!b) return
    // Troca as posições dos dois (as posições podem ter lacunas, então não basta somar 1).
    await run(async () => { await kaguyaApi.updateContext(a.id, { position: b.position }); await kaguyaApi.updateContext(b.id, { position: a.position }) }, 'Não foi possível reordenar.')
  }

  return (
    <Modal title="Onde (@)" size="sm" onClose={onClose} footer={<Button variant="primary" onClick={onClose}>Fechar</Button>}>
      <p className="ds-hint">Os lugares ou ferramentas onde uma tarefa pode ser feita (casa, computador, rua…). Use para filtrar o que dá para fazer agora.</p>
      <div className="kn-quick-i">
        <Input aria-label="Novo local" value={name} placeholder="Ex.: casa" onChange={(e) => setName(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter') void add() }} />
        <Button variant="primary" icon="add" disabled={!name.trim()} onClick={() => void add()}>Adicionar</Button>
      </div>
      {loading && <p className="ds-hint">Carregando…</p>}
      {!loading && items.length === 0 && <p className="ds-hint">Nenhum local ainda.</p>}
      <ul className="kn-sublist" aria-label="Locais">
        {items.map((c, i) => (
          <li key={c.id}>
            <span className="kn-quick-i">
              <IconButton icon="up" label={`Subir ${c.name}`} size={14} disabled={i === 0} onClick={() => void move(i, -1)} />
              <IconButton icon="down" label={`Descer ${c.name}`} size={14} disabled={i === items.length - 1} onClick={() => void move(i, 1)} />
            </span>
            {editing?.id === c.id ? (
              <Input aria-label={`Novo nome de ${c.name}`} autoFocus value={editing.name} onChange={(e) => setEditing({ id: c.id, name: e.target.value })} onKeyDown={(e) => { if (e.key === 'Enter') void rename(); if (e.key === 'Escape') setEditing(null) }} onBlur={() => void rename()} />
            ) : <span className="kn-title">{c.name}</span>}
            <IconButton icon="edit" label={`Renomear ${c.name}`} size={14} onClick={() => setEditing({ id: c.id, name: c.name })} />
            <IconButton icon="delete" label={`Excluir ${c.name}`} size={14} onClick={() => void remove(c)} />
          </li>
        ))}
      </ul>
    </Modal>
  )
}
