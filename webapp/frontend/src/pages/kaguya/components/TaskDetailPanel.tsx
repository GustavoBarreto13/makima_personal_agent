// Painel de detalhe da tarefa (estilo TickTick): abre ao lado da lista, salva POR CAMPO (sem botão Salvar) e nada se
// perde ao fechar. Cabeçalho (concluir, data, prioridade, Meu Dia), título, propriedades (lista, repetição, estimativa,
// adiar), notas em Markdown editadas no lugar, subtarefas, etiquetas, GTD/aguardando, dependências e histórico.

import { useEffect, useMemo, useState, type ReactNode } from 'react'
import {
  Button, DatePicker, EmptyState, ErrorState, Icon, IconButton, Input, ListPicker, LoadingState, Menu, Modal, Select, SegmentedControl, TagInput, Toggle, Field, toast, confirm, MarkdownEditor,
  type MentionSource,
} from '../../../design'
import { fmtDate } from '../../../design/core/format'
import { kaguyaApi } from '../api'
import { useKaguya } from '../context'
import * as act from '../lib/actions'
import { activityTime, describeActivity } from '../lib/activity'
import { DURATIONS } from '../lib/durations'
import { listOptions } from '../lib/listOptions'
import { parseEnd, presetLabels, presetOf, ruleFor, withEnd, type RecurrencePreset } from '../lib/recurrence'
import { deadlineInfo, dueInfo, PRIORITY_LABEL } from '../lib/taskView'
import { useLoad } from '../lib/useLoad'
import type { GtdStatus, Task, TaskExecutor } from '../types'
import { EFFORT_OPTIONS, EXECUTOR_OPTIONS, effortFromSelect } from '../lib/taskFields'
import { TaskFormLayout } from './TaskFormLayout'
import { useTaskExtras, usePeople } from './TaskPanelExtras'

// Opções do seletor GTD; valor vazio = tarefa ainda sem classificação.
const GTD_OPTIONS: { value: GtdStatus | ''; label: string }[] = [
  { value: '', label: 'Sem classificação' }, { value: 'next_action', label: 'Próxima ação' },
  { value: 'waiting', label: 'Aguardando' }, { value: 'someday', label: 'Algum dia' },
]

/** Edita o texto da mensagem de erro do servidor sem expor "HTTP 400". */
// Extrai uma mensagem de erro amigável sem expor códigos HTTP crus.
const reason = (e: unknown) => (e instanceof Error && e.message && !/^HTTP \d+$/.test(e.message) ? e.message : 'Não foi possível salvar.')

/** Painel de detalhe da tarefa: lateral (`side`) ou em modal (`center`), com abas Detalhes e Histórico. */
// Painel completo de visualização e edição instantânea de uma tarefa.
export function TaskDetailPanel({ taskId, onClose, mode = 'side' }: { taskId: number; onClose: () => void; mode?: 'side' | 'center' }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega os detalhes completos da tarefa selecionada.
  const { state, retry } = useLoad(() => kaguyaApi.getTask(taskId), [taskId, k.rev])
  // Aba ativa do painel (detalhes ou histórico).
  const [tab, setTab] = useState<'detalhes' | 'historico'>('detalhes') // aba aberta
  // Controla a abertura do menu de ações extras da tarefa.
  const [menu, setMenu] = useState(false) // menu “mais ações” aberto?
  // Nome do template em edição (null quando o modal está fechado).
  const [templateName, setTemplateName] = useState<string | null>(null) // nome do modelo ao salvar como template (null = diálogo fechado)

  // Voltar para "Detalhes" ao trocar de tarefa.
  useEffect(() => setTab('detalhes'), [taskId])

  const center = mode === 'center'
  // Moldura conforme o modo: modal no centro ou painel colado na lateral.
  const frame = (children: ReactNode) => center
    ? <Modal title="Tarefa" size="xl" onClose={onClose}>{children}</Modal>
    : <aside className="kn-panel">{children}</aside>
  if (state.status === 'loading') return frame(<LoadingState variant="row" count={4} />)
  if (state.status === 'error') return frame(<ErrorState onRetry={retry} />)
  const task = state.data

  // Grava só os campos alterados (PATCH); recarrega a tela e avisa o erro por toast, sem derrubar o painel.
  const save = async (patch: Parameters<typeof kaguyaApi.updateTask>[1], okMsg?: string) => {
    try {
      await kaguyaApi.updateTask(task.id, patch)
      k.reload()
      if (okMsg) toast(okMsg, { tone: 'success' })
    } catch (e) {
      toast(reason(e), { tone: 'error' })
    }
  }

  // Controles do cabeçalho (concluir, abas, menu "mais", alternar lateral/centro); no modo centro vão para o cabeçalho do modal.
  const controls = (
    <>
      <button
        type="button"
        className={`kn-check kn-big kn-p${task.priority}${task.completed_at ? ' kn-checked' : ''}`}
        role="checkbox"
        aria-checked={!!task.completed_at}
        aria-label={task.completed_at ? 'Reabrir tarefa' : 'Concluir tarefa'}
        onClick={() => void act.toggleComplete({ reload: k.reload }, task)}
      >
        {task.completed_at && <Icon name="check" size={14} strokeWidth={3} />}
      </button>
      <div className="kn-panel-tabs" role="tablist" aria-label="Seções do detalhe">
        {(['detalhes', 'historico'] as const).map((t) => (
          <button key={t} type="button" role="tab" aria-selected={tab === t} className={tab === t ? 'kn-on' : ''} onClick={() => setTab(t)}>
            {t === 'detalhes' ? 'Detalhes' : 'Histórico'}
          </button>
        ))}
      </div>
      <span className="kn-menu">
        <IconButton icon="more" label="Mais ações" onClick={() => setMenu((o) => !o)} />
        {menu && (
          <Menu
            label="Ações da tarefa"
            onClose={() => setMenu(false)}
            items={[
              { id: 'focus', label: 'Focar nesta tarefa', onSelect: () => k.startFocus({ task }) },
              { id: 'dup', label: 'Duplicar', onSelect: () => void act.duplicate({ reload: k.reload }, task).then((id) => id && k.openTask(id)) },
              { id: 'tpl', label: 'Salvar como template…', onSelect: () => setTemplateName(task.title) },
              { id: 'del', label: 'Excluir', onSelect: () => void act.deleteTasks({ reload: k.reload }, [task]).then((ok) => ok && onClose()) },
            ]}
          />
        )}
      </span>
      <IconButton
        icon="detail-panel"
        label={k.prefs.detailMode === 'center' ? 'Abrir ao lado da lista' : 'Abrir no centro da tela'}
        onClick={() => k.setPrefs({ detailMode: k.prefs.detailMode === 'center' ? 'side' : 'center' })}
      />
    </>
  )

  // Modal de "Salvar como template"; `templateName === null` significa fechado (por isso o `!== null`).
  const templateModal = templateName !== null && (
    <Modal
      title="Salvar como template"
      size="sm"
      onClose={() => setTemplateName(null)}
      dirty={templateName !== task.title}
      footer={<>
        <Button variant="ghost" onClick={() => setTemplateName(null)}>Cancelar</Button>
        <Button
          variant="primary"
          disabled={!templateName.trim()}
          onClick={() => kaguyaApi.saveTaskTemplate(task.id, templateName.trim()).then(() => { toast('Template salvo.', { tone: 'success' }); setTemplateName(null) }).catch((e) => toast(reason(e), { tone: 'error' }))}
        >Salvar</Button>
      </>}
    >
      <Field label="Nome do template" hint="A tarefa, as subtarefas, as etiquetas e a estimativa entram; as datas viram deslocamentos em dias.">
        {(c) => <Input {...c} value={templateName} onChange={(e) => setTemplateName(e.target.value)} autoFocus />}
      </Field>
    </Modal>
  )

  // Conteúdo da aba escolhida (igual nos dois modos de moldura).
  const body = tab === 'historico' ? <History taskId={task.id} /> : <Details task={task} save={save} wide={center} />

  if (center) {
    return (
      <>
        <Modal title="Tarefa" size="xl" onClose={onClose} headerExtra={<div className="kn-modal-extra">{controls}</div>}>{body}</Modal>
        {templateModal}
      </>
    )
  }
  return (
    <aside className="kn-panel" aria-label="Detalhe da tarefa">
      <header className="kn-panel-h">
        {controls}
        <IconButton icon="close" label="Fechar painel" onClick={onClose} />
      </header>
      {body}
      {templateModal}
    </aside>
  )
}

/** Aba Detalhes: cada campo grava assim que muda (sem botão salvar). */
// Formulário de campos editáveis da tarefa na aba Detalhes.
function Details({ task, save, wide }: { task: Task; save: (p: Parameters<typeof kaguyaApi.updateTask>[1], ok?: string) => Promise<void>; wide?: boolean }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Rascunho local do título da tarefa.
  const [title, setTitle] = useState(task.title) // rascunho do título (grava ao sair do campo)
  // Rascunho local das notas em Markdown.
  const [notes, setNotes] = useState(task.description ?? '') // rascunho das notas
  // Texto digitado para criar uma nova subtarefa.
  const [newSub, setNewSub] = useState('') // título da nova subtarefa
  // `wait` é o rascunho do campo "Aguardando": só grava no servidor ao sair do campo (onBlur).
  const [wait, setWait] = useState(task.waiting_note ?? '')
  // Rascunhos locais ressincronizam quando a tarefa troca ou muda no servidor.
  useEffect(() => setTitle(task.title), [task.id, task.title])
  useEffect(() => setNotes(task.description ?? ''), [task.id, task.description])
  useEffect(() => setWait(task.waiting_note ?? ''), [task.id, task.waiting_note])

  // Opções do seletor de lista, agrupadas por grupo.
  const listOpts = useMemo(() => listOptions(k.projects, k.groups), [k.projects, k.groups])
  const people = usePeople(k.projects.find((p) => p.id === task.project_id)?.context)
  const x = useTaskExtras(task, save)
  // @pessoa (cadastro da Komi) e [[tarefa: o texto guarda `@[Nome](komi:id)` e `[[id|Título]]`, que o leitor desenha como link.
  const mentions = useMemo<MentionSource[]>(() => [
    { trigger: '@', search: (q) => people.search(q).map((p) => ({ id: p.id, label: p.name })), format: (i) => `@[${i.label}](komi:${i.id}) ` },
    {
      trigger: '[[',
      search: async (q) => (q.trim().length < 2 ? [] : (await kaguyaApi.search(q.trim())).filter((t) => t.id !== task.id).slice(0, 6).map((t) => ({ id: String(t.id), label: t.title, hint: t.project_name ?? undefined }))),
      format: (i) => `[[${i.id}|${i.label}]] `,
    },
  ], [people.search, task.id])
  // Valores derivados para exibir: texto do vencimento, preset de repetição, se está no Meu Dia de hoje e o rótulo do prazo.
  const due = dueInfo(task, k.today)
  const preset = presetOf(task.recurrence?.active ? task.recurrence.rrule : null, task.due_date)
  const myDay = task.my_day_date === k.today
  const deadlineLabel = deadlineInfo(task.deadline, k.today)

  // Repetição depende do vencimento (a regra nasce a partir dele); "custom" é tratado em outro controle.
  const setRecurrence = async (value: RecurrencePreset) => {
    if (value === 'none') return save({ clear_recurrence: true })
    if (value === 'custom') return
    if (!task.due_date) { toast('Defina uma data de vencimento antes de repetir.', { tone: 'error' }); return }
    await save({ recurrence: { rrule: withEnd(ruleFor(value, task.due_date), parseEnd(task.recurrence?.rrule)), mode: 'fixed' } })
  }

  // Promover: a subtarefa vira tarefa da própria lista (new_parent_id = null). Desfazer devolve ao pai de antes.
  const promote = async (id: number, parentId: number | null, title: string) => {
    try {
      await kaguyaApi.moveTask(id, { new_parent_id: null })
      toast(`“${title}” virou tarefa.`, {
        tone: 'success',
        undo: parentId != null ? () => { void kaguyaApi.moveTask(id, { new_parent_id: parentId }).then(k.reload).catch(() => toast('Não foi possível desfazer.', { tone: 'error' })) } : undefined,
      })
      k.reload()
    } catch (e) { toast(reason(e), { tone: 'error' }) }
  }

  // Cria subtarefa na mesma lista; texto vazio é ignorado.
  const addSub = async () => {
    const t = newSub.trim()
    if (!t) return
    try {
      await kaguyaApi.createTask({ title: t, parent_id: task.id, project_id: task.project_id })
      setNewSub('')
      k.reload()
    } catch (e) { toast(reason(e), { tone: 'error' }) }
  }

  // Mesma ordem do “Nova tarefa”: título · lista/coluna · tipo · prioridade · data/duração · horário · repete · etiquetas ·
  // pessoas · GTD/onde · Meu Dia. Aqui cada campo grava na hora.
  const fields = (
    <>
      {task.parent_id != null && (
        <div className="kn-parent">
          <Icon name="subtasks" size={14} />
          <span>Subtarefa de <button type="button" className="kn-link" onClick={() => k.openTask(task.parent_id!)}>{task.parent_title ?? 'tarefa'}</button></span>
          <Button size="sm" icon="up" onClick={() => void promote(task.id, task.parent_id, task.title)}>Promover a tarefa</Button>
        </div>
      )}

      <Field label="Título">{(c) => (
        <Input
          {...c}
          className="kn-title-in"
          value={title}
          placeholder="Título da tarefa"
          onChange={(e) => setTitle(e.target.value)}
          onBlur={() => { const t = title.trim(); if (!t) setTitle(task.title); else if (t !== task.title) void save({ title: t }) }}
          onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }}
        />
      )}</Field>

      <div className="kn-props">
        <Field label="Lista">{(c) => (
          <ListPicker id={c.id} value={String(task.project_id)} options={listOpts} onChange={(v) => void save({ project_id: Number(v) })} />
        )}</Field>
        {x.column}
      </div>

      {x.type}

      <Field label="Prioridade">{() => (
        <SegmentedControl
          label="Prioridade"
          value={String(task.priority)}
          options={[0, 1, 2, 3].map((p) => ({ value: String(p), label: PRIORITY_LABEL[p] }))}
          onChange={(v) => void save({ priority: Number(v) })}
        />
      )}</Field>

      <div className="kn-props">
        <Field label="Data">{(c) => (
          <span className="kn-quick-i">
            <DatePicker id={c.id} value={task.due_date ?? ''} onChange={(iso) => void save({ due_date: iso })} />
            {task.due_date && <IconButton icon="close" label="Remover data" onClick={() => void save({ due_date: null })} />}
            {due.label && <span className={`kn-due kn-due-${due.tone}`}>{due.label}</span>}
          </span>
        )}</Field>
        <Field label="Data fim" hint="Prazo: até quando preciso terminar.">{(c) => (
          <span className="kn-quick-i">
            <DatePicker id={c.id} value={task.deadline ?? ''} onChange={(iso) => void save({ deadline: iso })} />
            {task.deadline && <IconButton icon="close" label="Remover prazo" onClick={() => void save({ deadline: null })} />}
            {deadlineLabel && <span className={`kn-due kn-due-${deadlineLabel.tone}`}>{deadlineLabel.label}</span>}
          </span>
        )}</Field>
        <Field label="Duração">{(c) => (
          <Select {...c} value={task.duration_min ?? 0} onChange={(e) => void x.setDuration(Number(e.target.value))}>
            {task.duration_min != null && !DURATIONS.some((d) => d.v === task.duration_min) && <option value={task.duration_min}>{task.duration_min} min</option>}
            {DURATIONS.map((d) => <option key={d.v} value={d.v}>{d.label}</option>)}
          </Select>
        )}</Field>
      </div>

      {x.time}
      {x.remind}

      <div className="kn-props">
        <Field label="Repete">{(c) => (
          <Select {...c} value={preset} onChange={(e) => void setRecurrence(e.target.value as RecurrencePreset)}>
            {presetLabels(task.due_date).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            {preset === 'custom' && <option value="custom">{task.recurrence_text ?? 'Personalizada'}</option>}
          </Select>
        )}</Field>
        {x.recurrenceEnd}
      </div>

      <Field label="Adiar até" hint="Some do Meu Dia, das cobranças e das listas até este dia — não muda a data nem o prazo.">{(c) => (
        <span className="kn-quick-i">
          <DatePicker id={c.id} value={task.start_date ?? ''} onChange={(iso) => void save({ start_date: iso })} />
          {task.start_date && <IconButton icon="close" label="Remover adiamento" onClick={() => void save({ start_date: null })} />}
        </span>
      )}</Field>

      <Field label="Etiquetas">{(c) => (
        <TagInput id={c.id} value={(task.tags ?? []).map((t) => t.name)} onChange={(names) => void save({ tags: names })} />
      )}</Field>

      {x.people}

      <Field label="Esforço" hint="Quanta energia pede, não quanto tempo.">{() => (
        <SegmentedControl label="Esforço" value={task.effort ? String(task.effort) : ''} options={EFFORT_OPTIONS} onChange={(v) => void save({ effort: effortFromSelect(v) })} />
      )}</Field>
      <Field label="Quem faz">{() => (
        <SegmentedControl<TaskExecutor> label="Quem faz" value={task.executor ?? 'me'} options={EXECUTOR_OPTIONS} onChange={(v) => void save({ executor: v })} />
      )}</Field>

      <div className="kn-props">
        <Field label="Classificação GTD">{(c) => (
          <Select {...c} value={task.gtd_status ?? ''} onChange={(e) => void save({ gtd_status: (e.target.value || null) as GtdStatus | null })}>
            {GTD_OPTIONS.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </Select>
        )}</Field>
        {x.where}
      </div>
      {task.gtd_status === 'waiting' && (
        <>
          <Field label="Aguardando quem/o quê">{(c) => (
            <Input {...c} value={wait} placeholder="Ex.: resposta do cliente" onChange={(e) => setWait(e.target.value)}
              onBlur={() => { if (wait !== (task.waiting_note ?? '')) void save({ waiting_note: wait.trim() || null }) }} />
          )}</Field>
          {x.waiting}
          <Field label="Cobrar em" hint="No dia, ela volta para o Meu Dia.">{(c) => (
            <span className="kn-quick-i">
              <DatePicker id={c.id} value={task.follow_up_date ?? ''} onChange={(iso) => void save({ follow_up_date: iso })} />
              {task.follow_up_date && <IconButton icon="close" label="Remover cobrança" onClick={() => void save({ follow_up_date: null })} />}
            </span>
          )}</Field>
        </>
      )}

      <div className="kn-nt-myday">
        <span>Colocar no Meu Dia</span>
        <Toggle label="Colocar no Meu Dia" checked={myDay} onChange={(v) => void (v ? act.addToMyDay({ reload: k.reload }, [task.id]) : act.removeFromMyDay({ reload: k.reload }, [task.id]))} />
      </div>
    </>
  )

  // Coluna lateral (ou parte de baixo no celular): notas, subtarefas, dependências e experimento.
  const side = (
    <>
      <Field label="Notas">{() => (
        <MarkdownEditor
          value={notes}
          onChange={setNotes}
          onCommit={(v) => { if (v !== (task.description ?? '')) void save({ description: v.trim() ? v : null }) }}
          label="Notas"
          mentions={mentions}
          placeholder="Notas, links e checklists em Markdown…"
          renderLink={(href, children) => {
            if (href.startsWith('task:')) {
              const id = Number(href.slice(5))
              return <button type="button" className="kn-mention" onClick={() => k.openTask(id)}>{children}</button>
            }
            // @[Nome](komi:id) abre direto a pessoa na Komi (spec 077)
            if (href.startsWith('komi:')) return <a className="kn-mention" href={`/people#pessoa/${href.slice('komi:'.length)}`}>{children}</a>
            return undefined
          }}
        />
      )}</Field>

      <section aria-label="Subtarefas" className="kn-subs">
        <h3 className="kn-h3"><Icon name="subtasks" size={14} /> Subtarefas</h3>
        <ul className="kn-sublist">
          {(task.subtasks ?? []).map((s) => (
            <li key={s.id} className={s.completed_at ? 'kn-done' : ''}>
              <button type="button" className={`kn-check kn-p${s.priority}${s.completed_at ? ' kn-checked' : ''}`} role="checkbox" aria-checked={!!s.completed_at}
                aria-label={`${s.completed_at ? 'Reabrir' : 'Concluir'} “${s.title}”`} onClick={() => void act.toggleComplete({ reload: k.reload }, s)}>
                {s.completed_at && <Icon name="check" size={12} strokeWidth={3} />}
              </button>
              <button type="button" className="kn-main" onClick={() => k.openTask(s.id)}><span className="kn-title">{s.title}</span></button>
              <IconButton icon="up" label={`Tornar “${s.title}” uma tarefa`} size={14} onClick={() => void promote(s.id, task.id, s.title)} />
            </li>
          ))}
        </ul>
        <Input aria-label="Nova subtarefa" placeholder="Adicionar subtarefa e Enter" value={newSub} onChange={(e) => setNewSub(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); void addSub() } }} />
      </section>

      <Dependencies task={task} />

      <TaskExperiments task={task} />

      <p className="kn-foot">Criada em {fmtDate(task.created_at.slice(0, 10))}</p>
    </>
  )

  return <div className="kn-panel-b"><TaskFormLayout fields={fields} side={side} wide={!!wide} /></div>
}

/** "Depende de…": lista os bloqueadores e permite adicionar (busca por título) ou remover. */
/** Seção "só começa depois de…": lista dependências e busca tarefas para adicionar (o backend barra ciclos). */
// Seção de gerenciamento de dependências (bloqueadores) da tarefa.
function Dependencies({ task }: { task: Task }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega as dependências atuais da tarefa.
  const { state } = useLoad(() => kaguyaApi.dependencies(task.id), [task.id, k.rev])
  // Termo de busca para encontrar tarefas bloqueadoras.
  const [q, setQ] = useState('') // texto da busca de tarefa
  // Resultados da busca de tarefas para vincular como dependência.
  const [found, setFound] = useState<Task[]>([]) // resultados da busca

  // Busca com debounce de 250ms e ignora respostas atrasadas (`live`); exclui a própria tarefa.
  useEffect(() => {
    if (q.trim().length < 2) { setFound([]); return }
    // `live` vira false se a busca mudar antes da resposta chegar, para não mostrar resultado velho.
    let live = true
    const t = window.setTimeout(() => {
      kaguyaApi.search(q.trim()).then((r) => { if (live) setFound(r.filter((x) => x.id !== task.id).slice(0, 5)) }).catch(() => {})
    }, 250)
    return () => { live = false; window.clearTimeout(t) }
  }, [q, task.id])

  // Dependências já carregadas (null enquanto carrega).
  const deps = state.status === 'ok' ? state.data : null
  // Cria a dependência (o servidor recusa ciclos) e recarrega.
  const add = (id: number) => kaguyaApi.addDependency(task.id, id).then(() => { setQ(''); k.reload() }).catch((e) => toast(reason(e), { tone: 'error' }))

  return (
    <section aria-label="Dependências" className="kn-subs">
      <h3 className="kn-h3"><Icon name="dependency" size={14} /> Depende de</h3>
      {deps?.blocked_by.length ? (
        <ul className="kn-sublist">
          {deps.blocked_by.map((d) => (
            <li key={d.id} className={d.completed ? 'kn-done' : ''}>
              <Icon name={d.completed ? 'unblocked' : 'blocked'} size={14} />
              <button type="button" className="kn-main" onClick={() => k.openTask(d.id)}><span className="kn-title">{d.title}</span></button>
              <IconButton icon="close" label={`Remover dependência de ${d.title}`} onClick={() => void kaguyaApi.removeDependency(task.id, d.id).then(k.reload)} />
            </li>
          ))}
        </ul>
      ) : <p className="ds-hint">Nenhuma. Use para encadear tarefas: esta só libera quando a outra terminar.</p>}
      {deps?.blocking.length ? <p className="ds-hint">Bloqueia: {deps.blocking.map((b) => b.title).join(', ')}</p> : null}
      <Input aria-label="Buscar tarefa bloqueadora" placeholder="Buscar tarefa para depender…" value={q} onChange={(e) => setQ(e.target.value)} />
      {found.length > 0 && (
        <ul className="kn-sublist kn-found">
          {found.map((f) => <li key={f.id}><button type="button" className="kn-main" onClick={() => void add(f.id)}><span className="kn-title">{f.title}</span><span className="kn-snippet">{f.project_name}</span></button></li>)}
        </ul>
      )}
    </section>
  )
}

/** Experimento de que esta tarefa é o check-in (cada ocorrência = um período), ou usá-la como check-in de um. */
/** Vínculo da tarefa recorrente com um Tiny Experiment (check-in automático). Subtarefas não mostram. */
// Seção de vínculo da tarefa com um experimento de acompanhamento.
function TaskExperiments({ task }: { task: Task }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega o experimento vinculado e os disponíveis para esta tarefa.
  const { state } = useLoad(() => kaguyaApi.experiments.forTask(task.id), [task.id, k.rev])
  // Filtro de busca para experimentos disponíveis.
  const [q, setQ] = useState('') // texto do filtro de experimentos
  const info = state.status === 'ok' ? state.data : null
  const exp = info?.experiment ?? null
  const needle = q.trim().toLowerCase()
  // Até 5 experimentos disponíveis que casam com o texto digitado.
  const options = (info?.available ?? []).filter((e) => !needle || e.title.toLowerCase().includes(needle)).slice(0, 5)
  // Executa vínculo/desvínculo, limpa a busca e avisa o resultado.
  // (ver acima) a função abaixo evita repetir o mesmo then/catch em vincular e desvincular.
  const run = (fn: () => Promise<unknown>, ok: string) => fn().then(() => { setQ(''); toast(ok, { tone: 'success' }); k.reload() }).catch((e) => toast(reason(e), { tone: 'error' }))
  // Desvincula o experimento, após confirmar.
  const detach = async (id: number) => {
    const ok = await confirm({ title: 'Desvincular do experimento?', body: 'A tarefa continua com a repetição dela; o check-in do experimento volta a ser manual.', confirmLabel: 'Desvincular' })
    if (ok) void run(() => kaguyaApi.experiments.detachTask(id), 'Tarefa desvinculada do experimento.')
  }
  // Hooks já rodaram acima (regra do React); só agora escondemos a seção nas subtarefas.
  if (task.parent_id) return null

  return (
    <section aria-label="Experimento" className="kn-subs">
      <h3 className="kn-h3"><Icon name="experiment" size={14} /> Experimento</h3>
      {exp ? (
        <ul className="kn-sublist">
          <li>
            <Icon name="experiment" size={14} />
            <button type="button" className="kn-main" onClick={() => k.goto({ view: 'experiments', id: exp.id })}>
              <span className="kn-title">Check-in de “{exp.title}”</span>
              <span className="kn-snippet">{exp.cadence === 'weekly' ? 'semanal' : 'diário'} · {fmtDate(exp.start_date)} → {fmtDate(exp.end_date)}{exp.status === 'paused' ? ' · pausado' : ''}</span>
            </button>
            {exp.status !== 'completed' && <IconButton icon="close" label={`Desvincular do experimento ${exp.title}`} onClick={() => void detach(exp.id)} />}
          </li>
        </ul>
      ) : (
        <>
          <p className="ds-hint">Usada como check-in de um experimento, cada ocorrência vira um período: concluir marca “fiz”; o dia passar sem ela, “não fiz”.</p>
          {(info?.available?.length ?? 0) > 0 && (
            <>
              <Input aria-label="Usar como check-in de um experimento" placeholder="Usar como check-in de um experimento…" value={q} onChange={(e) => setQ(e.target.value)} />
              {(needle || options.length > 0) && (
                <ul className="kn-sublist kn-found">
                  {options.map((e) => (
                    <li key={e.id}><button type="button" className="kn-main" onClick={() => void run(() => kaguyaApi.experiments.attachTask(e.id, task.id), 'A repetição da tarefa agora é a do experimento.')}><span className="kn-title">{e.title}</span><span className="kn-snippet">a repetição da tarefa vira a do experimento</span></button></li>
                  ))}
                  {options.length === 0 && <li><span className="ds-hint">Nenhum experimento com esse nome.</span></li>}
                </ul>
              )}
            </>
          )}
        </>
      )}
    </section>
  )
}

/** Aba Histórico: linha do tempo de tudo que aconteceu com a tarefa. */
// Lista cronológica de eventos e alterações registradas para a tarefa.
function History({ taskId }: { taskId: number }) {
  // Contexto global da Kaguya.
  const k = useKaguya()
  // Carrega a linha do tempo de atividades da tarefa.
  const { state, retry } = useLoad(() => kaguyaApi.activity(taskId), [taskId, k.rev])
  if (state.status === 'loading') return <div className="kn-panel-b"><LoadingState variant="row" count={3} /></div>
  if (state.status === 'error') return <div className="kn-panel-b"><ErrorState onRetry={retry} /></div>
  if (!state.data.length) {
    return <div className="kn-panel-b"><EmptyState icon="history" title="Sem histórico ainda" hint="O que acontecer com esta tarefa a partir de agora aparece aqui." /></div>
  }
  return (
    <ol className="kn-history kn-panel-b" aria-label="Histórico">
      {state.data.map((e, i) => (
        <li key={i}>
          <span className="ds-mono">{fmtDate(e.at.slice(0, 10))} · {activityTime(e.at)}</span>
          <span>{describeActivity(e, k.projectNames)}</span>
        </li>
      ))}
    </ol>
  )
}
